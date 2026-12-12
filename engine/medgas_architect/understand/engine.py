"""Stage 1 — UNDERSTAND THE HOSPITAL. One deep module, one call:

    model = understand(dxf, outdir, unit="m", decisions=None, project=None, provider=None)

Steps: vector extraction -> unit check -> floors -> rooms/spaces per floor -> symbol families -> agent
(classify unresolved families; cached/replayed) -> demand registry -> diagnostic maps and summary counts.
No pipe is generated here. Outputs in ``outdir``:
  understanding.json   floors, regions, families, registry, counts, open questions, provenance
  demand-registry.json the Engineering Demand Registry alone
  maps/understanding-<floor>.png  high-resolution diagnostic map per floor (+ .viewport.json)
  vision/ ...          agent crops and pending requests (when no provider/cached decision)
"""
from __future__ import annotations

import json
import pickle
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from . import extract as X
from . import floors as FL
from . import rooms as RM
from . import classify as CL
from . import demand as DM
from . import vision as V
from ..agent.exchange import Exchange

VERSION = "architect-3.0"


def _preflight(d, f, unit_ev, plan_floors, spaces, classes, demands):
    """v2.1: a profile of how this drawing carries its information, with warnings that explain a weak result
    before planning starts (where room names live, how many spaces are named, how symbols were read)."""
    n_txt = len(d.texts); n_blk = sum(1 for t in d.texts if t.owner is not None)
    regs = [r for sp in spaces.values() for r in sp.regions.values() if r.kind not in ("outside",) and r.area_m2 >= 4]
    named = sum(1 for r in regs if r.labels)
    st = {}
    for c in classes.values():
        st[c.status] = st.get(c.status, 0) + c.count
    from collections import Counter
    dem = Counter(x.status for x in demands)
    pf = {"metres_per_unit": f, "unit_evidence": unit_ev, "plan_floors": len(plan_floors),
          "texts_total": n_txt, "texts_in_blocks": n_blk, "room_names_from_tags": len(RM.TAG_NAME_IDS),
          "regions": len(regs), "named_regions_fraction": round(named / len(regs), 3) if regs else 0.0,
          "symbol_instances_by_status": st, "demands_by_status": dict(dem), "warnings": []}
    w = pf["warnings"]
    if n_txt and n_blk / n_txt > 0.8 and not RM.TAG_NAME_IDS:
        w.append(f"{n_blk} of {n_txt} texts are inside blocks and no room-name tags were recognised")
    if regs and pf["named_regions_fraction"] < 0.2:
        w.append(f"only {named} of {len(regs)} spaces carry a room name: departments will rely on the agent or the engineer")
    if not dem.get("confirmed_required") and not dem.get("proposed"):
        w.append("no demand is confirmed or proposed: planning cannot start without agent or engineer answers")
    return pf


def _chunks(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def _agent_status(role, it):
    """Engineer-chosen policy: a 'high' agent answer confirms (labelled agent downstream); anything less proposes."""
    if not role:
        return "rejected"
    return "confirmed" if it.get("confidence") == "high" else "candidate_agent"


def understand(dxf, outdir, *, unit=None, project=None, provider=None, decisions_file=None, cache_dir=None, maps=True):
    t0 = time.time()
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    project = project or {}
    d = _cached_extract(dxf, cache_dir)
    f, unit_ev = FL.determine_unit(d, unit or project.get("unit"))
    from . import frames as FR                             # 5.0: sheet frames and far-off entities leave the reading
    d, frame_report = FR.clean(d, f, project.get("frame_answers"))
    from . import drawn_pipes as DP
    pipes = []
    if project.get("drawn_pipes_out"):                     # 5.0 (legend mode): pipes already drawn are not walls
        d, pipes = DP.split(d)
    floors = [x for x in FL.find_floors(d, f)]
    # a detail drawn outside a floor's sheet frame: asked; cut from the floor when the engineer says so
    outside_sheets = FR.bound_floors(floors, frame_report, d, f, project.get("floor_part_answers"))
    plan_floors = [x for x in floors if not x.auxiliary]
    drawn_pipes = DP.measure(pipes, floors, f) if project.get("drawn_pipes_out") else None
    # Room labels no vocabulary reads go to the agent once per distinct text (never per room).
    RM.LABEL_OVERRIDES.clear()
    RM.LABEL_SOURCE.clear()
    RM.TAG_NAME_IDS.clear()
    RM.TAG_NAME_IDS |= RM.tag_name_ids(d)               # v2.1: room names inside annotation-tag blocks
    RM.TAG_NAME_IDS |= RM.plan_text_ids(d, f)           # v3.0: room names written inside inserted plan blocks
    ex = Exchange(out, provider=provider, decisions_file=decisions_file)
    room_agent = {}
    for norm, it in ex.recall("room_label", V.PROMPT_ROOMS).items():
        if it["decision"] != "cannot_tell":
            RM.LABEL_OVERRIDES[norm] = it["decision"]; RM.LABEL_SOURCE[norm] = ("agent", it.get("confidence", "low"))
        room_agent[norm] = it
    for txt, dep in project.get("room_label_departments", {}).items():
        RM.LABEL_OVERRIDES[RM._norm(txt)] = dep              # engineer decisions outrank agent decisions
        RM.LABEL_SOURCE[RM._norm(txt)] = ("engineer", "high")
    unknown = {}
    for fl in plan_floors:
        for t in d.texts:
            if RM.is_room_name(t, fl.bbox) and RM._norm(t.text) not in RM.LABEL_OVERRIDES and RM._norm(t.text) not in room_agent \
                    and RM.label_class(t.text) == "unknown":
                k_ = RM._norm(t.text)
                if len(k_) >= 2 and not k_.replace(" ", "").isdigit():
                    e = unknown.setdefault(k_, [t.text.replace("\n", " "), 0, []]); e[1] += 1
    for req, index in (V.room_label_batches([(k_, v[0], v[1], v[2]) for k_, v in unknown.items()]) if unknown else []):
        acc = ex.ask("room_department", V.PROMPT_ROOMS, req, set(index))
        for lid, it in acc.items():
            ex.remember("room_label", index[lid], it, V.PROMPT_ROOMS)
            if it["decision"] != "cannot_tell" and RM.LABEL_SOURCE.get(index[lid], ("",))[0] != "engineer":
                RM.LABEL_OVERRIDES[index[lid]] = it["decision"]
                RM.LABEL_SOURCE[index[lid]] = ("agent", it.get("confidence", "low"))
            room_agent[index[lid]] = it
    swings = None
    if project.get("door_swings"):                         # 5.0 (legend mode): doors drawn with their swing arcs
        from . import corridors as CO
        swings = CO.door_swings(d, f)
    spaces = {fl.id: RM.interpret_rooms(d, fl, f, max_opening_m=project.get("max_opening_m", RM.MAX_OPENING_M), swings=swings)
              for fl in plan_floors}
    from .. import answers as AN
    overrides = project.get("region_overrides") or {}
    orphans = AN.apply_region_overrides(spaces, overrides, f, {fl.id: fl.name for fl in plan_floors}) if overrides else []
    answers_info = {"applied": sum(len(v) for v in overrides.values()) - len(orphans), "orphans": orphans}
    eng_dec = project.get("family_decisions", {})          # engineer decisions by family name (project data)
    classes = CL.classify_families(d, f, decisions=eng_dec)
    agent_used = {}
    for fam, it in ex.recall("symbol_family", V.PROMPT_FAMILIES).items():
        if fam in classes and fam not in eng_dec and it["decision"] != "cannot_tell":
            role = it["decision"] if it["decision"] not in ("furniture", "not_a_medical_gas_element") else None
            classes[fam].role, classes[fam].status = role, _agent_status(role, it)
            classes[fam].basis = f"agent ({it['confidence']}): {it['why']}"
            agent_used[fam] = it
    pending = [c for c in CL.needs_agent(classes) if c.family not in agent_used]
    for batch in _chunks(pending, 20):                    # v2.1: at most 20 images per request
        req, index = V.family_crops(d, f, batch, out / "vision" / "families")
        accepted = ex.ask("classify_symbol_families", V.PROMPT_FAMILIES, req, set(index))
        for fid, it in accepted.items():
            fam = index[fid][0]
            ex.remember("symbol_family", fam, it, V.PROMPT_FAMILIES)
            if it["decision"] in ("cannot_tell",):
                classes[fam].notes.append(f"agent could not tell: {it['why']}")
                continue
            role = it["decision"] if it["decision"] not in ("furniture", "not_a_medical_gas_element") else None
            if fam in eng_dec:
                continue                                   # the engineer's decision outranks the agent
            classes[fam].role = role
            classes[fam].status = _agent_status(role, it)
            classes[fam].basis = f"agent ({it['confidence']}): {it['why']}"
            if it.get("gas_count"):
                classes[fam].gas_count = it["gas_count"]
            agent_used[fam] = it
    programme = project.get("programme", {}).get("by_department") or DM.default_programme()
    approved = bool(project.get("programme", {}).get("approved"))
    demands = DM.build_registry(d, f, plan_floors, spaces, classes, programme, approved_programme=approved)
    RM.note_bedded_shape_circulation(spaces, demands)     # B1: notes only; kinds and routing unchanged
    pictures = _picture_task(ex, {"drawing": d, "f": f, "floors": plan_floors, "spaces": spaces, "classes": classes},
                             demands, out, project)
    if pictures["applied"]:                                # exactly one extra demand pass, with the answers in
        demands = DM.build_registry(d, f, plan_floors, spaces, classes, programme, approved_programme=approved)
    summ = DM.summary(demands)
    model = {
        "version": VERSION, "source": str(dxf), "metres_per_unit": f, "unit_evidence": unit_ev,
        "floors": [asdict(x) for x in floors],
        "regions": {fid: {rid: asdict(r) for rid, r in sp.regions.items()} for fid, sp in spaces.items()},
        "families": {k: asdict(v) for k, v in classes.items() if v.role or v.status != "unread" or v.count >= 2},
        "agent": {"log": ex.log, "live_calls": ex.calls, "accepted_family_decisions": agent_used,
                  "accepted_room_label_decisions": room_agent, "unknown_room_labels": len(unknown)},
        "answers": answers_info,
        "frames": {"rectangles": [dict(r, bbox=list(r["bbox"])) for r in frame_report["rectangles"] if r["verdict"] in ("frame", "uncertain")],
                   "questions": frame_report["questions"], "far_off": frame_report["far_off"],
                   "removed_segments": frame_report["removed_segments"], "outside_sheets": outside_sheets},
        "drawn_pipes": drawn_pipes,
        "pictures": pictures["entries"],
        "registry_summary": summ,
        "programme": {"by_department": programme, "approved": approved,
                      "basis": project.get("programme", {}).get("source", "default derived from approved flow formulas")},
        "open_questions": _questions(classes, demands, approved),
        "elapsed_s": round(time.time() - t0, 1),
    }
    pf = _preflight(d, f, unit_ev, plan_floors, spaces, classes, demands)
    (out / "preflight.json").write_text(json.dumps(pf, indent=1, ensure_ascii=False, default=str))
    model["preflight"] = pf
    (out / "understanding.json").write_text(json.dumps(model, indent=1, ensure_ascii=False, default=str))
    (out / "demand-registry.json").write_text(json.dumps(DM.registry_json(demands), indent=1, ensure_ascii=False, default=str))
    with open(out / "state.pkl", "wb") as fh:
        pickle.dump({"drawing": d, "f": f, "floors": floors, "spaces": spaces, "classes": classes, "demands": demands,
                     "drawn_pipes": drawn_pipes, "drawn_pipe_segments": pipes}, fh)
    if maps:
        from . import maps as M
        (out / "maps").mkdir(exist_ok=True)
        for fl in plan_floors:
            M.understanding_map(d, f, fl, spaces[fl.id], demands, classes, out / "maps" / f"understanding-{_slug(fl.name)}.png")
    return model


def _picture_task(ex, state, demands, out, project):
    """Ask what kind of room each unnamed region is, for the regions holding positions that are still unsettled.
    Confident answers become agent overrides (the engineer's answers are applied again afterwards and win).
    Returns {"entries": [...], "applied": number of regions changed}."""
    from . import region_pictures as RP
    from .. import answers as AN
    cfg = RP.CONFIG
    names = {fl.id: fl.name for fl in state["floors"]}
    unsettled = {(x.floor, x.region) for x in demands if x.status in ("ambiguous", "unresolved") and x.region}
    ask = {}
    for fl in state["floors"]:
        sp = state["spaces"][fl.id]
        ids = [rid for rid, r in sp.regions.items()
               if (r.kind == "unlabelled" or any(str(n).startswith(RM.BEDDED_NOT_CIRCULATION) for n in r.notes))
               and r.area_m2 >= cfg["min_region_area_m2"] and (fl.id, rid) in unsettled]
        if ids:
            ask[fl.id] = sorted(ids)
    return _ask_pictures(ex, state, ask, out, project)


def ask_pictures(state, region_ids_by_floor, out_dir, provider=None, decisions_file=None, project=None):
    """The picture task for chosen regions outside ``understand`` (the crossing stage asks it for the rooms a drafted pipe
    crosses). Same questions, same answer cache (``decisions_file`` or ``<out_dir>/agent-decisions.json``), same rules as
    inside ``understand``; confident answers are applied to ``state["spaces"]`` in memory. Regions below the minimum area
    and unknown floors or regions are not asked. Returns {"entries", "applied", "calls", "log"}."""
    from . import region_pictures as RP
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    ex = Exchange(out, provider=provider, decisions_file=decisions_file)
    ask = {}
    for fid, ids in region_ids_by_floor.items():
        sp = state["spaces"].get(fid)
        keep = sorted({r for r in ids if sp is not None and r in sp.regions and sp.regions[r].area_m2 >= RP.CONFIG["min_region_area_m2"]})
        if keep:
            ask[fid] = keep
    res = _ask_pictures(ex, state, ask, out, project or {})
    return dict(res, calls=ex.calls, log=ex.log)


def _ask_pictures(ex, state, ask, out, project):
    from . import region_pictures as RP
    from .. import answers as AN
    cfg = RP.CONFIG
    names = {fl.id: fl.name for fl in state["floors"]}
    asked = sorted((fid, rid) for fid, ids in ask.items() for rid in ids)
    answers = {}
    recalled = ex.recall("region_kind", RP.PROMPT)
    for fid, ids in list(ask.items()):                      # earlier answers are reused region by region
        sp = state["spaces"][fid]
        for rid in list(ids):
            key = _region_key(fid, sp.regions[rid], names[fid], state["f"])
            it = recalled.get(key)
            if not it:
                continue
            if not RP.valid_answer(it.get("decision"), it.get("confidence")):
                ex.log.append({"task": RP.TASK, "status": "recalled_item_rejected", "floor": fid, "region": rid,
                               "reason": "kind or confidence not valid"})
                continue                                    # never applied; the region is asked again
            answers[(fid, rid)] = it; ids.remove(rid)
    failures = []
    ask = {k: v for k, v in ask.items() if v}
    for req, index in RP.picture_requests(state, ask, out / "vision" / "regions", failures):
        for ref, it in ex.ask(RP.TASK, RP.PROMPT, req, set(index)).items():
            fid, rid = index[ref]
            ex.remember("region_kind", _region_key(fid, state["spaces"][fid].regions[rid], names[fid], state["f"]), it, RP.PROMPT)
            answers[(fid, rid)] = it
    for fl in failures:
        ex.log.append({"task": RP.TASK, "status": "render_failed", **fl})
    accepted = {k: {"kind": it["decision"], "confidence": it["confidence"], "reason": it["why"]} for k, it in answers.items()}
    applied = RP.apply_picture_answers(state["spaces"], accepted, cfg["picture_confidence"], f=state["f"], floor_names=names)
    if applied:                                             # the engineer's answers outrank the agent's: apply them again
        eng = {fl: {r: e for r, e in regs.items() if e.get("by", "engineer") == "engineer"}
               for fl, regs in (project.get("region_overrides") or {}).items()}
        AN.apply_region_overrides(state["spaces"], eng, state["f"], names)
    entries = []                                            # one entry per asked region; no answer = null, never zero
    for fid, rid in asked:
        a = accepted.get((fid, rid)) or {"kind": None, "confidence": None, "reason": None}
        entries.append({"floor": fid, "region": rid, "kind": a["kind"], "confidence": a["confidence"], "reason": a["reason"],
                        "applied": (fid, rid) in applied})
    return {"entries": entries, "applied": len(applied)}


def _region_key(floor, region, floor_name, f):
    from .. import answers as AN
    s = AN.signature_of(region, floor_name, f)
    return f"{floor}|{region.id}|{s['centroid_m'][0]}|{s['centroid_m'][1]}|{s['label']}"


def load_state(outdir):
    with open(Path(outdir) / "state.pkl", "rb") as fh:
        return pickle.load(fh)


def _slug(s):
    import re
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower() or "floor"


def _cached_extract(dxf, cache_dir):
    from .. import stagecache as cache
    if not cache_dir:
        return X.extract(dxf)
    key = cache.digest({"format": "extract/2", "engine": cache.engine_identity(), "drawing": cache.file_sha(dxf)})
    p = Path(cache_dir) / f"extract-{key}.pkl"
    if p.is_file():
        try:
            with p.open("rb") as fh:
                cached_key, drawing = pickle.load(fh)
            if cached_key == key:
                if isinstance(drawing, X.Drawing):
                    drawing.source = str(dxf)
                return drawing
        except (OSError, EOFError, pickle.UnpicklingError, AttributeError, TypeError, ValueError, ImportError, OverflowError):
            pass  # Rebuild incomplete or incompatible extraction files from the untouched input.
    d = X.extract(dxf)
    cache.write_pickle(p, (key, d))
    return d


def _questions(classes, demands, approved):
    """Grouped questions that materially affect the design (mission 9). Each names the affected ids."""
    qs = []
    cand = [c for c in classes.values() if c.status in ("candidate_geometry", "conflict")]
    if cand:
        qs.append({"id": "Q-SYMBOLS", "kind": "group_confirmation", "about": "symbol families read by geometry only",
                   "families": [{"family": c.family, "count": c.count, "role": c.role, "basis": c.basis} for c in cand],
                   "answers": ["confirm", "reject", "per-family exception", "unknown"], "impact": "patient positions counted"})
    if not approved:
        qs.append({"id": "Q-PROGRAMME", "kind": "approval", "about": "gases supplied per department (default from approved flow formulas)",
                   "answers": ["approve", "edit", "unknown"], "impact": "every demand's gases"})
    amb = [x for x in demands if x.status in ("ambiguous", "unresolved")]
    if amb:
        by_room = Counter((x.floor_name, x.room_label or "-") for x in amb)
        qs.append({"id": "Q-ROOMS", "kind": "selection", "about": "positions whose clinical department is not established",
                   "groups": [{"floor": a, "room_label": b, "positions": n} for (a, b), n in sorted(by_room.items())],
                   "answers": ["department per group", "not a gas position", "unknown"], "impact": "department formula and gases"})
    exc = [x for x in demands if x.status == "excluded"]
    if exc:
        qs.append({"id": "Q-EXCLUDED", "kind": "group_confirmation", "about": "patient symbols in non-clinical spaces (excluded)",
                   "positions": [x.id for x in exc], "answers": ["keep excluded", "include as department ...", "unknown"],
                   "impact": "demand count"})
    qs.append({"id": "Q-SOURCE", "kind": "confirmation", "about": "source / plant room and riser shafts proposed from room names and plant symbols",
               "answers": ["confirm", "select another", "unknown"], "impact": "network root and floor transitions"})
    return qs
