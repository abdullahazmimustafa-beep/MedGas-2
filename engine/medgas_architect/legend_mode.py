"""The legend mode of engine 5.0: recognise or propose the engineer's standard blocks, ask, route in corridors only.

    stage = run_stage(arch, out, state, model, project)          # called by pipeline.run(..., legend=True)
    answers = settle_recommended(arch, out, unit=..., project=...)    # tests and reports: every card as suggested

``run_stage`` writes ``questions.json`` (stage "legend", cards in asking order, 25 to a page), one picture per card under
``questions/``, and ``legend-stage.json`` (what was recognised, proposed, accepted, and why the run is not ready).
When every routing question is answered it returns the equipment and the corridor masks the existing planner and
router take. Answers come from ``project["legend_answers"]`` (the "legend" section of the answers file) and, for
questions whose evidence matches exactly, from the learning store (``project["learning_store"]``, learning.py).
Nothing is accepted without one of the two.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .legend import library
from .plan import proposals as PR
from .plan import from_legend as FLg

PAGE_SIZE = 25


def _json(path, obj):
    from .pipeline import _default
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=_default), encoding="utf-8")


def _pendant_rule(project):
    from .rules import load_rules
    book = load_rules((project or {}).get("rules_file"))
    pr = book.of("terminal.theatre_pendants")
    return (pr[0].id, pr[0].params) if pr else None


def _recognise(arch, f):
    import ezdxf
    from .legend.recognise import recognise
    doc = ezdxf.readfile(str(arch))
    return recognise(doc, f)


def picture(card, state, path, proposal=None, px=1100):
    """The card's picture: the line work of its area, the regions it asks about tinted and numbered, its marks."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Rectangle
    pic = card["picture"]
    x0, y0, x1, y1 = pic["bbox"]
    A = state.get("_seg_array")
    if A is None:
        segs = state["drawing"].segments
        A = np.fromiter((v for s in segs for v in s[:4]), float, count=4 * len(segs)).reshape(len(segs), 4)
        state["_seg_array"] = A
    m = (np.minimum(A[:, 0], A[:, 2]) <= x1) & (np.maximum(A[:, 0], A[:, 2]) >= x0) & (np.minimum(A[:, 1], A[:, 3]) <= y1) & (np.maximum(A[:, 1], A[:, 3]) >= y0)
    S = A[m]
    if len(S) > 150000:                                     # a whole large floor: thin the line work evenly
        S = S[:: len(S) // 150000 + 1]
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    k = px / 100 / max(w, h)
    fig = plt.figure(figsize=(max(w * k, 2), max(h * k, 2)), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
    sp = state["spaces"].get(pic["floor"])
    if sp is not None and pic.get("regions"):
        ids = [int(r[1:]) for r in pic["regions"]]
        r0, c0 = sp.cell_of(x0, y0); r1, c1 = sp.cell_of(x1, y1)
        r0, c0 = max(r0, 0), max(c0, 0)
        sub = sp.labels[r0:r1 + 1, c0:c1 + 1]
        step = max(1, int(max(sub.shape) / 900))
        sub = sub[::step, ::step]
        img = np.ones(sub.shape + (4,)); img[..., 3] = 0
        sug = ((card.get("suggestion") or {}).get("answers") or {})
        for s_ in card["subjects"]:
            if "region" not in s_:
                continue
            yes = sug.get(s_["key"]) == "corridor"
            img[sub == int(s_["region"][1:])] = (0.2, 0.7, 0.9, 0.45) if yes else (1.0, 0.75, 0.2, 0.35)
        if not any("region" in s_ for s_ in card["subjects"]):
            img[np.isin(sub, ids)] = (0.2, 0.7, 0.9, 0.3)
        for pc in pic.get("pieces") or []:                  # 5.1: corridor pieces, each in its own colour
            rgb = tuple(int(pc["colour"][i:i + 2], 16) / 255 for i in (1, 3, 5))
            img[np.isin(sub, [int(r[1:]) for r in pc["regions"]])] = rgb + (0.85,)
        ax.imshow(img, origin="lower", extent=(sp.origin[0] + c0 * sp.cell, sp.origin[0] + (c0 + sub.shape[1] * step) * sp.cell,
                                               sp.origin[1] + r0 * sp.cell, sp.origin[1] + (r0 + sub.shape[0] * step) * sp.cell), zorder=1)
    ax.add_collection(LineCollection(S.reshape(-1, 2, 2), colors="#333333", linewidths=0.4, zorder=2))
    if pic.get("pipes"):                                    # the pipes already drawn (taken out of the line work), in colour
        P = [p for p in state.get("drawn_pipe_segments") or [] if min(p[0], p[2]) <= x1 and max(p[0], p[2]) >= x0 and min(p[1], p[3]) <= y1 and max(p[1], p[3]) >= y0]
        if P:
            ax.add_collection(LineCollection([[(p[0], p[1]), (p[2], p[3])] for p in P], colors="#d81b60", linewidths=1.6, zorder=3))
    for pg in pic.get("polygons") or []:                    # 5.1: corridor areas suggested by the visual reading
        from matplotlib.patches import Polygon as MPoly
        ax.add_patch(MPoly(pg["points"], closed=True, facecolor=(0.2, 0.7, 0.9, 0.25), edgecolor="#0277bd", linewidth=1.4,
                           linestyle="--", hatch="//", zorder=3))
    for b in pic.get("units") or []:
        ax.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=True, facecolor="#00b7c7", edgecolor="#005f6b", linewidth=1.0, zorder=3))
    if pic.get("outline"):
        b = pic["outline"]
        ax.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, edgecolor="red", linewidth=2.0, zorder=3))
    for x0_, y0_, x1_, y1_ in pic.get("lines") or []:           # 5.1: the direct line a branch could not take
        ax.plot([x0_, x1_], [y0_, y1_], color="red", linewidth=1.4, linestyle="--", zorder=4)
    colour_of = {pc["label"]: pc["colour"] for pc in pic.get("pieces") or []}
    for mx, my, text in pic.get("marks") or []:
        col = colour_of.get(str(text), "red")
        ax.plot([mx], [my], marker="o", color=col, markersize=4, zorder=4)
        ax.annotate(str(text), (mx, my), color=col, fontsize=11 if col != "red" else 9, fontweight="bold" if col != "red" else None,
                    xytext=(4, 4), textcoords="offset points", zorder=4)
    fig.savefig(path, dpi=100)
    write_transform(fig, ax, (x0, y0, x1, y1), Path(path).with_suffix(".json"), state.get("f"))
    plt.close(fig)


def write_transform(fig, ax, bbox, path, f=None):
    """The picture's own world-to-pixel transform beside the PNG (``<card id>.json``), read after drawing so the aspect
    the axes applied is the one written. A pixel (px, py), counted from the picture's top-left corner, is the drawing
    point x = origin[0] + px * scale[0], y = origin[1] - py * scale[1] (flip_y: rows go down, y goes up), in drawing
    units; metres_per_unit converts to metres. The app turns a click on the picture into drawing coordinates with it."""
    W, H = fig.canvas.get_width_height()
    x0, y0, x1, y1 = bbox
    (X0, Y0), (X1, Y1) = ax.transData.transform([(x0, y0), (x1, y1)])
    sx = (x1 - x0) / max(X1 - X0, 1e-12)
    sy = (y1 - y0) / max(Y1 - Y0, 1e-12)
    doc = {"format": "medgas-picture-transform/1.0", "width_px": int(W), "height_px": int(H),
           "origin": [x0 - X0 * sx, y0 + (H - Y0) * sy], "scale": [sx, sy], "flip_y": True, "unit": "drawing",
           "metres_per_unit": f, "bbox": [x0, y0, x1, y1]}
    Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")


def visual_stage(arch, out, state, project, rec, provider=None, cache_dir=None, lib=None):
    """Engine 5.1: the visual reading of every plan floor (understand/visual.py), its replies cached by request hash in
    ``<cache_dir>/visual-replies.json`` (else in the run folder). Returns (stage result, {floor id: proposals})."""
    from .agent.exchange import Exchange
    from .understand import visual as VI
    cache = Path(cache_dir) / "visual-replies.json" if cache_dir else Path(out) / "visual-replies.json"
    ex = Exchange(out, provider=provider, decisions_file=cache)
    res = VI.read(state, out, ex, rec, project, arch=arch, lib=lib)
    return res, {fid: v for fid, v in res["floors"].items() if v.get("status") == "read"}


def run_stage(arch, out, state, model, project, pictures=True, recognised=None, provider=None, cache_dir=None, stage_cache=None, reading_key=None):
    out = Path(out)
    lib = library.load()
    f = state["f"]
    from . import stagecache as SCm
    sc = stage_cache or SCm.StageCache.off()
    if recognised is not None:
        rec = recognised
    else:                                               # 5.1: the legend recognition reads the drawing only
        k_ = sc.key("recognition", f=f)
        rec = sc.get("recognition", k_)
        if rec is None:
            rec = _recognise(arch, f)
            sc.put("recognition", k_, rec)
    answers = json.loads(json.dumps((project or {}).get("legend_answers") or {}))
    learned = {"applied": [], "disputed": [], "store": None}
    vcache = Path(cache_dir) / "visual-replies.json" if cache_dir else Path(out) / "visual-replies.json"
    from .understand.visual import reading_identity

    def visual_key():
        return sc.key("visual", reading=reading_key, identity=reading_identity(provider),
                      replies=SCm.file_sha(vcache) if vcache.is_file() else None,
                      setting=(project or {}).get("visual_reading"))

    vkey = visual_key()
    vhit = sc.get("visual", vkey) if reading_key else None
    if vhit is not None:                                # 5.1: the reading, the provider and its replies are the same
        vis_res, visual = vhit["res"], vhit["visual"]
        SCm.write_files(out, vhit["files"])
    else:
        vis_res, visual = visual_stage(arch, out, state, project, rec, provider=provider, cache_dir=cache_dir, lib=lib)
        # A temporary outage or rejected reply must not suppress the next reading.
        if reading_key and all(v.get("status") == "read" for v in vis_res.get("floors", {}).values()):
            vdir = out / "visual"
            pend = [str(p_.relative_to(out)) for p_ in sorted((out / "agent-requests").glob("floor_reading-*.json"))] if (out / "agent-requests").exists() else []
            files = SCm.read_files(out, ["visual-reading.json"] + ([str(p_.relative_to(out)) for p_ in sorted(vdir.rglob("*.json"))] if vdir.exists() else []) + pend)
            # stored under the key of the reply cache as it is AFTER this stage (a live reply may have been added to it)
            sc.put("visual", visual_key(), {"res": vis_res, "visual": visual, "files": files})
    R = PR.propose(state, rec, answers, lib, frames=model.get("frames"), pendant_rule=_pendant_rule(project), visual=visual)
    store_path = (project or {}).get("learning_store")
    for u in R["units"] + R["proposed_units"]:
        u["learned"] = False
    if store_path:
        from . import learning as LN
        store = LN.Store.load(store_path)
        learned["store"] = str(store_path)
        rule = _pendant_rule(project)
        engineer = {k: v for k, v in answers.items() if not k.startswith("_")}
        if engineer and not answers.get("_recommended") and (project or {}).get("learning_record", True):
            # the engineer's own answers of this drawing are stored first (a recommended test run is never stored)
            import datetime
            learned["recorded"] = LN.record_run(
                lambda a: PR.propose(state, rec, a, lib, frames=model.get("frames"), pendant_rule=rule, visual=visual)["cards"], engineer, store,
                source=Path(str(arch)).name, date=(project or {}).get("learning_date") or datetime.date.today().isoformat())
        # the drawing run the uses are counted for: the application's project, else this drawing file
        import hashlib
        run_key = (project or {}).get("learning_key") or "file:" + hashlib.sha256(str(Path(str(arch)).resolve()).encode("utf-8")).hexdigest()[:16]
        def reuse(cards, current):
            revised, used, disputed = LN.apply_learned(cards, current, store, run_key=run_key)
            learned["applied"] += used
            conflicts = {d["signature_id"]: d for d in learned["disputed"] + disputed}
            learned["disputed"] = [conflicts[k] for k in sorted(conflicts)]
            return revised

        for _ in range(8):
            revised = reuse(R["cards"], answers)
            if revised == answers:
                break
            answers = revised
            R = PR.propose(state, rec, answers, lib, frames=model.get("frames"), pendant_rule=rule, visual=visual)
    note_cards = {c["id"]: c for c in R["cards"] if c.get("described")}
    one_round = None
    if (project or {}).get("one_round"):
        # 5.2 (owner, 2026-12-12): ONE round of at most ``question_budget`` questions; everything else is the engine's
        # default, ASSUMED; after the round (answers marker ``_round_done``) nothing is asked again and everything is drawn
        from .plan import budget as BG
        eng = answers
        why0 = list(R.get("why_not_ready") or [])        # what the engineer's own answers leave open, before the defaults
        def prop(a, advice=visual):
            return PR.propose(state, rec, a, lib, frames=model.get("frames"), pendant_rule=_pendant_rule(project), visual=advice)

        R, settled, assumed, seen = BG.settle(prop, eng, engine_only=(lambda a: prop(a, {})) if visual else None,
                                             apply_learning=reuse if store_path else None)
        note_cards.update((k, c) for k, c in seen.items() if c.get("described"))
        cap = int((project or {}).get("question_budget", BG.BUDGET))
        done = bool(eng.get("_round_done"))
        asked, rest = BG.select(seen, R, cap) if not done else ([], list(seen.values()))
        one_round = {"budget": cap, "round_done": done, "candidates": len(seen), "asked": len(asked),
                     "assumed": len(rest) if asked else len(assumed)}
        if done:
            # integration 10: the record of the page the engineer saw (answers ``_round_cards``, written by the app on
            # Continue): asked N, answered A, skipped S (still open: the suggestion was used), not asked R
            page = [str(x) for x in eng.get("_round_cards") or []]
            skipped = sorted(set(page) & set(seen))
            one_round.update(asked=len(page), answered=len(page) - len(skipped), skipped=len(skipped),
                             not_asked=len([c for c in seen if c not in set(page)]), candidates=len(page) + len([c for c in seen if c not in set(page)]))
            for cid, a in assumed.items():
                a["on_page"] = cid in set(page)
        if asked:                                       # the one page of questions: nothing is routed before it is answered
            one_round["will_assume"] = [assumed[c["id"]] for c in rest if c["id"] in assumed]
            R["cards"] = asked
            R["ready"] = False
            R["why_not_ready"] = [f"one round of {len(asked)} question(s) (of {len(seen)} candidates; the rest take the engine's default, ASSUMED)"] + why0
        else:
            answers = settled
            R["assumptions"] = sorted(assumed.values(), key=lambda a: (BG.PR.CARD_ORDER.index(a["kind"]) if a["kind"] in BG.PR.CARD_ORDER else 99, a["card"]))
            R["open_assumed"] = [c["id"] for c in R["cards"]]
            one_round["left_open"] = sorted({c["kind"] for c in R["cards"]})     # kept as read (an uncertain sheet frame)
            R["cards"] = []                             # nothing waits: what stayed open is kept as read and listed
            for a in R["assumptions"]:
                reason = "skipped" if a.get("on_page") else "not asked"
                R["items"].append({"code": "L-ASSUMED", "level": "look", "floor": a["floor"], "assumption": a,
                                   "message": f"ASSUMED, {reason}: {a['question']} ({', '.join(a['subjects'][:3])}"
                                              f"{' and ' + str(a['subjects_count'] - 3) + ' more' if a['subjects_count'] > 3 else ''}): "
                                              f"{json.dumps(a['value'], ensure_ascii=False) if a['value'] is not None else 'no answer'} - {a['basis']}."})
            one_round["assumptions"] = R["assumptions"]
    if one_round:
        R["described"] = []
        R["items"] = [item for item in R["items"] if item.get("code") != "L-DESCRIBED"]
        for cid, card in sorted(note_cards.items()):
            note = {"card": cid, "kind": card["kind"], "text": card["described"], "signature": card["signature"],
                    "subject": ", ".join(str(v["key"]) for v in card["subjects"][:3])}
            R["described"].append(note)
            R["items"].append({"code": "L-DESCRIBED", "level": "look", "floor": card.get("floor"), "card": cid,
                               "message": f"Engineer note on {card['title']} ({note['subject']}), for review only: {note['text']}"})
    if store_path:
        if not answers.get("_recommended") and (project or {}).get("learning_record", True):
            import datetime
            for c in note_cards.values():
                store.describe(c, c["described"], source=Path(str(arch)).name,
                               date=(project or {}).get("learning_date") or datetime.date.today().isoformat())
        # Settlement regenerates units and the selected page. Stamp the final objects, not their precursors.
        LN.mark_learned(R, learned["applied"])
        for card in R["cards"]:
            LN.annotate(card, store)
        store.save()
    from .legend.recognise import summary as rec_summary
    R["items"] = R["items"] + list(vis_res.get("items") or [])     # 5.1: a floor whose visual reading failed, listed
    cards = R["cards"]
    doc = write_questions(out, state, cards, pictures=pictures, sc=sc, reading_key=reading_key, one_round=one_round)
    ready = R["ready"]
    stage = {"recognised": rec_summary(rec), "rooms_with_a_legend_kind": len(R["rooms"]),
             "units_accepted": len(R["units"]), "units_proposed": len(R["proposed_units"]),
             "valve_boxes": [{k: b[k] for k in ("id", "floor_name", "block", "gases", "rooms", "accepted", "block_basis")} for b in R["valve_boxes"]],
             "risers": {k: {"xy_m": [round(v["xy"][0] * f, 2), round(v["xy"][1] * f, 2)], "basis": v["basis"],
                        "provenance": v.get("provenance", "engineer"), "source": v.get("source", "answer")} for k, v in R["risers"].items()},
             "corridors": {fid: {"confirmed": a["confirmed"], "proposed": [p["region"] for p in a["corridors"] if p["proposal"] == "corridor"],
                                 "possible": [p["region"] for p in a["corridors"] if p["proposal"] == "possible"],
                                 "area_m2": round(sum(p["area_m2"] for p in a["corridors"] if p["proposal"] == "corridor"), 1),
                                 "openings": len(a["openings"]),
                                 "access": {s: sum(1 for x in a["access"].values() if x["state"] == s) for s in sorted({x["state"] for x in a["access"].values()})}}
                           for fid, a in R["analysis"].items()},
             "items": R["items"], "stop": R.get("stop"), "plant": R.get("plant") or {}, "kept": kept_as_placed(R, rec, lib, state),
             "ready": ready, "why_not_ready": R["why_not_ready"], "questions": doc["summary"],
             "learned": learned, "answers_used": answers, "described": R.get("described", []),
             "visual_reading": {"status": vis_res["status"], "reason": vis_res.get("reason"),
                                "floors": {k: {"status": v.get("status"), "source": v.get("source"), "provider": v.get("provider"), "model": v.get("model"), "corridors": len(v.get("corridors") or []),
                                               "declared_corridors": len(v.get("declared_corridors") or []), "riser": bool((v.get("riser") or {}).get("point_m")),
                                               "block_corrections": len(v.get("block_corrections") or []), "rejected": v.get("rejected"),
                                               "reason": v.get("reason")} for k, v in vis_res["floors"].items()},
                                "cost": vis_res.get("cost", {})},
             "corridor_polygons": {k: v for k, v in (state.get("_corridor_polygons") or {}).items()},
             "one_round": one_round}
    _json(out / "legend-stage.json", stage)
    res = {"R": R, "ready": ready, "stage": stage, "answers": answers, "learned": learned, "recognised": rec, "visual": visual,
           "_sc": (sc, reading_key)}
    if ready:
        res["equipment"] = FLg.equipment(state, R, lib)
        res["masks"] = FLg.corridor_masks(state, R)
    return res


def write_questions(out, state, cards, pictures=True, only=None, sc=None, reading_key=None, one_round=None):
    """``questions.json`` (stage "legend") with ``cards`` in asking order and the pictures of ``only`` (ids; None = all)."""
    out = Path(out)
    by_kind = {}
    for c in cards:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    doc = {"format": "medgas-questions/1.0", "stage": "legend", "page_size": PAGE_SIZE,
           "summary": {"cards": len(cards), "by_kind": dict(sorted(by_kind.items())), "without_suggestion": sum(1 for c in cards if not c["suggestion"]),
                       # a question the engineer described in his own words keeps its default and no longer waits
                       "described": sum(1 for c in cards if c.get("described")), "open": sum(1 for c in cards if not c.get("described")),
                       "after_routing": sum(1 for c in cards if c.get("recovery"))},
           "cards": cards}
    if one_round is not None:                           # 5.2: one page; what is not asked takes its default, ASSUMED
        doc["one_round"] = {k: v for k, v in one_round.items() if k != "assumptions"}
    _json(out / "questions.json", doc)
    if pictures:
        (out / "questions").mkdir(exist_ok=True)
        from . import stagecache as SCm
        sc = sc or SCm.StageCache.off()
        rasters = {}
        for c in cards:
            if only is None or c["id"] in only:
                if sc.on and reading_key:               # 5.1: a picture whose card and floor raster are unchanged is reused
                    fid = c["picture"]["floor"]
                    if fid not in rasters:
                        rasters[fid] = SCm.space_digest(state["spaces"][fid]) if fid in state["spaces"] else None
                    k_ = sc.key("picture", reading=reading_key, card=c, raster=rasters[fid])
                    hit = sc.get("picture", k_)
                    if hit is not None:
                        SCm.write_files(out, hit)
                        continue
                    picture(c, state, out / c["image"])
                    sc.put("picture", k_, SCm.read_files(out, [c["image"], c["image"][:-4] + ".json"]))
                else:
                    picture(c, state, out / c["image"])
    state.pop("_seg_array", None)
    return doc


def recovery(out, state, stage, net, prefs=None, pictures=True):
    """Engine 5.1, item 4: after routing, the causes the router met become new cards of this run (plan/recovery.py);
    questions.json, the stage summary and legend-stage.json are written again. Returns the new cards."""
    from .plan import recovery as RC
    R = stage["R"]
    new = RC.cards(state, R, net, stage.get("masks") or {}, prefs, answers=stage.get("answers") or {})
    desc = (stage.get("answers") or {}).get("descriptions") or {}
    for c in new:                                       # the engineer's own words on such a card: kept, not applied
        if str(desc.get(c["id"]) or "").strip():
            c["described"] = str(desc[c["id"]]).strip()
    have = {c["id"] for c in R["cards"]}
    new = [c for c in new if c["id"] not in have]
    if not new:
        return []
    R["cards"] = R["cards"] + new
    sc_, rk_ = stage.get("_sc") or (None, None)
    doc = write_questions(out, state, R["cards"], pictures=pictures, only={c["id"] for c in new}, sc=sc_, reading_key=rk_)
    stage["stage"]["questions"] = doc["summary"]
    stage["stage"]["after_routing"] = [{"id": c["id"], "kind": c["kind"], "floor": c["floor"], "cause": c["recovery"]["cause"],
                                        "units": c["recovery"]["units"]} for c in new]
    _json(Path(out) / "legend-stage.json", stage["stage"])
    return new


def one_round_items(stage, net, f):
    """5.2: after the one routing run, the pieces routed outside the strict rules are items: one per wall crossing (place
    and floor) and one per unit whose route is assumed. Returns True when anything of the run was assumed."""
    R = stage["R"]
    names = {u["floor"]: u["floor_name"] for u in R["units"]}
    lv = {}
    for fn in net.floors.values():
        lv.update((fn.get("routes") or {}).get("units") or {})
    for fid, fn in sorted(net.floors.items()):
        rt = fn.get("routes") or {}
        if rt.get("riser") not in (None, "strict"):
            R["items"].append({"code": "L-ASSUMED-RISER-CELL", "level": "look", "floor": names.get(fid, fid), "route": rt["riser"],
                               "message": f"{names.get(fid, fid)}: the riser point is not in a confirmed corridor; it is taken at the nearest {rt['riser']}-level cell (ASSUMED)."})
        for v in rt.get("violations") or []:          # a mandatory rule broken by an ASSUMED-DIRECT piece: to fix
            R["items"].append({"code": "L-RULE-BROKEN", "level": "fix", "floor": names.get(fid, fid), "where_m": v["xy_m"], "rule": v["rule"], "who": v["who"],
                               "message": f"{names.get(fid, fid)}: the ASSUMED-DIRECT pipe of {v['who']} {v['rule']} at ({v['xy_m'][0]}, {v['xy_m'][1]}) m "
                                          "(no legal route was found). Fix it at the edit stage."})
        for c in rt.get("crossings") or []:
            R["items"].append({"code": "L-WALL-CROSSING", "level": "look", "floor": names.get(fid, fid), "where_m": c["xy_m"], "route": c["level"],
                               "message": f"{names.get(fid, fid)}: an ASSUMED pipe ({c['level']} route) crosses a wall at ({c['xy_m'][0]}, {c['xy_m'][1]}) m. "
                                          "Move it at the edit stage, or confirm the penetration."})
    by = {}
    for u in R["units"]:
        l_ = lv.get(u["id"])
        if l_ and l_ != "strict":
            by.setdefault(l_, []).append(u["id"])
    for l_, ids in sorted(by.items()):
        R["items"].append({"code": "L-ASSUMED-ROUTE", "level": "look", "route": l_, "n": len(ids), "units": ", ".join(ids[:12]) + (f" (+{len(ids) - 12})" if len(ids) > 12 else ""),
                           "layer": dict(room='MG-ASSUMED-ROOM', wall='MG-ASSUMED-WALL', direct='MG-ASSUMED-DIRECT')[l_],
                           "message": f"{len(ids)} unit(s) routed outside the strict rules ({l_} route, ASSUMED; drawn on {dict(room='MG-ASSUMED-ROOM', wall='MG-ASSUMED-WALL', direct='MG-ASSUMED-DIRECT')[l_]}): "
                                      + ", ".join(ids[:12]) + (f" and {len(ids) - 12} more" if len(ids) > 12 else "") + "."})
    nogas = [u["id"] for u in R["units"] if not u.get("gases")]
    if nogas:
        R["items"].append({"code": "L-NO-GAS", "level": "look", "n": len(nogas), "units": ", ".join(nogas[:12]), "message": f"{len(nogas)} unit(s) state no gas: no pipe is drawn to them: " + ", ".join(nogas[:12]) + "."})
    risers_assumed = any(v.get("provenance") == "assumed" for v in R["risers"].values())
    # a unit place "ASSUMED" by 5.0's rule is confirmed by its own card (unit_place); when that card was not asked, its
    # default is among R["assumptions"]
    return bool(R.get("assumptions")) or bool(by) or risers_assumed or any(str(u.get("basis", "")).startswith("ASSUMED (best guess)") for u in R["units"])


V_KIND = {"passes through a prohibited space": "prohibited space", "crosses structure (column/concrete)": "structure",
          "outside the building envelope": "outside the building", "outside every floor": "outside the building",
          "outside the floor raster": "outside the building"}
IV_KIND = {"G1_exterior": "outside the building", "G2_exterior_space": "outside the building", "G5_prohibited_room": "prohibited space",
           "G6_structure": "structure"}
V_CODE = {"prohibited space": "V-PROHIBITED", "structure": "V-STRUCTURE", "outside the building": "V-OUTSIDE"}


def violation_items(V, IV, floors, f, cell_m=2.0, *, rules=(), checks=None, calc=None, units=(), unresolved=()):
    """5.2 (integration test 10): every rule violation the validator (``V["violations"]``, metres) and the independent check
    (``IV["items"]`` FAIL entries, drawing units) find, as items with their place: one per kind, floor and 2 m cell of
    the piece's middle (the gases of one bundle are one item). ``floors``: [{"id", "name", "bbox"}] in drawing units.
    Returns {"items", "by_kind" (items per kind), "valid_routes" ("X of Y" from the validator's connection rate)}."""
    def floor_of(x, y):
        return next((fl for fl in floors if fl["bbox"][0] <= x <= fl["bbox"][2] and fl["bbox"][1] <= y <= fl["bbox"][3]), None)
    seen, items = set(), []

    def add(kind, fid, fname, mx_m, my_m, length_m, source):
        key = (kind, fid, int(mx_m // cell_m), int(my_m // cell_m))
        if key in seen:
            return
        seen.add(key)
        items.append({"code": V_CODE[kind], "level": "fix", "kind": kind, "floor": fname, "where_m": [round(mx_m, 2), round(my_m, 2)],
                      "length_m": length_m, "source": source,
                      "message": f"{fname}: a pipe {('passes through a prohibited space' if kind == 'prohibited space' else 'crosses structure' if kind == 'structure' else 'runs outside the building')} "
                                 f"at ({mx_m:.1f}, {my_m:.1f}) m ({source}). Move it at the edit stage."})
    for v in (V or {}).get("violations") or []:
        kind = V_KIND.get(v.get("violation"))
        if not kind:
            continue
        mx, my = (v["from_m"][0] + v["to_m"][0]) / 2, (v["from_m"][1] + v["to_m"][1]) / 2
        fl = floor_of(mx / f, my / f) or {}
        add(kind, fl.get("id"), fl.get("name", "?"), mx, my, round(math.dist(v["from_m"], v["to_m"]), 2), "validator")
    names = {fl["id"]: fl["name"] for fl in floors}
    for chk, kind in IV_KIND.items():
        for it in ((IV or {}).get("items") or {}).get(chk) or []:
            if it.get("status") != "FAIL" or not it.get("seg"):
                continue
            (ax, ay), (bx, by) = it["seg"]
            add(kind, it.get("floor"), names.get(it.get("floor"), it.get("floor") or "?"), (ax + bx) / 2 * f, (ay + by) / 2 * f, it.get("len_m"), "independent check")
    # The routed graph alone cannot certify the exported drawing, the gas schedule or the calculation.
    # A rule can fail without a point (e.g. an aggregate threshold). Keep it visible in that case too.
    for rule in rules:
        if rule["status"] not in ("FAIL", "REVIEW"):
            continue
        for loc in (rule.get("locations") or [{}]):
            xy = loc.get("xy")
            pos = [round(v * f, 2) for v in xy] if xy is not None else None
            fid = loc.get("floor")
            key = (rule["id"], fid, loc.get("id"), tuple(int(v // cell_m) for v in pos) if pos else None)
            if key in seen:
                continue
            seen.add(key)
            failed = rule["status"] == "FAIL"
            subject = f" ({loc['id']})" if loc.get("id") else ""
            items.append({"code": "V-RULE" if failed else "L-RULE-REVIEW", "level": "fix" if failed else "look",
                          "kind": "engineer rule", "rule": rule["id"], "floor": names.get(fid, fid),
                          "where_m": pos, "unit": loc.get("id"),
                          "message": f"{rule['id']} {rule['status']}{subject}. {rule.get('measured') or rule['type']}"})
    by_id = {u["id"]: u for u in units}
    for d in (V or {}).get("demands") or []:
        if d.get("final") not in ("unconnected", "invalid connection", "blocked by a constraint"):
            continue
        u = by_id.get(d["demand"], {})
        items.append({"code": "V-DEMAND", "level": "fix", "kind": "invalid outlet", "unit": d["demand"],
                      "floor": u.get("floor_name", u.get("floor")),
                      "where_m": [round(v * f, 2) for v in u["xy"]] if u.get("xy") is not None else None,
                      "message": f"{d['demand']} {d['final']} in the exported drawing. {d.get('detail', '')}"})
    for issue in (checks or {}).get("items") or []:
        if issue.get("code") != "I-PRESSURE":
            continue
        gas = issue.get("gas")
        gv = ((calc or {}).get("gases") or {}).get(gas, {})
        bounded = gv.get("pressure_scope_only") or gv.get("pressure_lower_bound_only")
        items.append(dict(issue, kind="pressure", level="look" if bounded else "fix"))
    for decision in unresolved:
        if decision["id"].startswith(("P-ZONEDEPT-", "P-AVSUGAS-")):
            items.append({"code": decision["id"], "kind": "zone review",
                          "level": "fix" if decision["id"].startswith("P-AVSUGAS-") else "look",
                          "message": f"{decision['decision']}. {decision['proposal']}"})
    by_kind = {}
    for i in items:
        if i.get("level") == "fix":
            by_kind[i["kind"]] = by_kind.get(i["kind"], 0) + 1
    ok, _, n = str(((V or {}).get("summary") or {}).get("connection_rate", "")).partition("/")
    return {"items": items, "by_kind": by_kind, "valid_routes": f"{ok} of {n}" if n else None}


def pressure_notice(completeness, calculation):
    """Keep the routing verdict separate from pressure approval, even for a usable lower bound."""
    review, causes = {}, set()
    for gas, gv in sorted((calculation.get("gases") or {}).items()):
        if not gv.get("pressure"):
            continue
        failed = any(t.get("within_limit") is False for t in gv.get("terminals") or [])
        if not failed and gv.get("pressure_state") != "incomplete":
            continue
        review[gas] = {"state": "failed" if failed else "not judged", "reasons": gv.get("not_judged_because") or []}
        if failed:
            causes.add("pressure limit exceeded")
        if gv.get("source_provisional"):
            causes.add("plant-to-riser loss unknown")
        if gv.get("pressure_lower_bound_only") and not gv.get("pressure_scope_only"):
            causes.add("terminal drop unknown")
        elif not gv.get("pressure_scope_only") and gv.get("pressure_state") == "incomplete":
            causes.add("incomplete calculation, see Legend items")
    if review:
        completeness["pressure_review"] = review
        completeness["headline"] += (". Routing status only. Pressure not approved for " + ", ".join(review)
                                     + " (" + ", ".join(sorted(causes)) + ")")
    return completeness


_TEXTS_AR = None


def _riser_basis_ar(b, T):
    m = re.match(r"ASSUMED \(best guess\): (.*), taken at the nearest (confirmed corridor point|free point)", str(b or ""))
    if not m:
        return T["basis_ar"].get(b, b)
    return f"أفضل تخمين: {m.group(1)}، في " + ("أقرب نقطة من ممر مؤكد" if m.group(2).startswith("confirmed") else "أقرب نقطة حرّة")


def with_xy(items, f):
    """5.2 (integration 10): ``xy`` in drawing units beside ``where_m`` on every located item, so the application can show
    each one on the drawing (runner/preview.py reads drawing units)."""
    for i in items:
        w = i.get("where_m")
        if isinstance(w, (list, tuple)) and len(w) == 2 and None not in w and "xy" not in i:
            i["xy"] = [float(w[0]) / f, float(w[1]) / f]
    return items


def add_arabic(items):
    """5.2 (integration test 10): ``message_ar`` on every item of a one-round run whose code has an Arabic text
    (config/texts-ar.json); the application shows it when its language is Arabic, the workbook beside the English."""
    global _TEXTS_AR
    if _TEXTS_AR is None:
        _TEXTS_AR = json.loads((Path(__file__).parent / "config" / "texts-ar.json").read_text(encoding="utf-8"))
    tpl, T = _TEXTS_AR["templates"], _TEXTS_AR["tables"]
    for i in items:
        t = tpl.get(str(i.get("code")))
        if not t or i.get("message_ar"):
            continue
        a = i.get("assumption") or {}
        w = i.get("where_m") or [None, None]
        v = a.get("value")
        f = dict(i, floor=i.get("floor") or "", x=w[0], y=w[1], level_ar=T["level_ar"].get(i.get("route"), i.get("route") or ""),
                 rule_ar=T["rule_ar"].get(i.get("rule"), i.get("rule")), how_ar=T["how_ar"].get(i.get("how"), i.get("how")),
                 source_ar=T["source_ar"].get(i.get("source"), i.get("source")),
                 basis_ar=_riser_basis_ar(i.get("basis") or a.get("basis"), T),
                 question_ar=T["question_ar"].get(a.get("kind"), a.get("question")),
                 subjects=", ".join((a.get("subjects") or [])[:3]) + (f" (+{a['subjects_count'] - 3})" if (a.get("subjects_count") or 0) > 3 else ""),
                 value=json.dumps(v, ensure_ascii=False) if v is not None else "بلا جواب")
        try:
            i["message_ar"] = t.format(**{k: ("" if val is None else val) for k, val in f.items()})
        except (KeyError, IndexError, ValueError):
            pass
    return items


def kept_as_placed(R, rec, lib, state):
    """What the drawing already holds of the legend and what becomes of it: counts by role of the recognised blocks on
    the floors, the drawn units used as placed and the drawn valve boxes accepted so far."""
    floors = [fl for fl in state["floors"] if not fl.auxiliary and fl.id in state["spaces"]]
    mid = lambda r: ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2)
    on = lambda r: any(fl.bbox[0] <= mid(r)[0] <= fl.bbox[2] and fl.bbox[1] <= mid(r)[1] <= fl.bbox[3] for fl in floors)
    by_role = {}
    for r in R["found"]:
        role = lib.by_name[r["block"]]["role"]
        e = by_role.setdefault(role, {"on_floors": 0, "outside_floors": 0})
        e["on_floors" if on(r) else "outside_floors"] += 1
    return {"by_role": dict(sorted(by_role.items())),
            "units_kept_as_placed": sum(1 for u in R["units"] if u.get("drawn")),
            "valve_boxes_drawn": by_role.get("valve_box", {}).get("on_floors", 0),
            "valve_boxes_kept_as_placed": sum(1 for b in R["valve_boxes"] if b.get("drawn") and b["accepted"]),
            "valve_boxes_note": "a drawn valve box is offered with the units nearest to it once the floor's corridors and riser are settled; it is used when accepted",
            "shaft_marks": by_role.get("shaft_mark", {}).get("on_floors", 0),
            "plant_answered": sum((R.get("plant") or {}).values())}


def check(arch, out, *, unit, project=None, cache_dir=None):
    """The drawing check of the legend mode (the app's check stage for a 5.0 project): read the drawing, recognise the
    standard blocks, and say what will be asked. Nothing is routed, nothing is answered, no picture is drawn and the
    learning store is not touched. Returns a JSON-safe report in the legend's own terms (no marked-drawing vocabulary):

      {"mode": "legend", "ready": True, "floors": [...], "frames": {...}, "outside_sheets": [...],
       "recognised": [{"block", "role", "unit_type", "count", "evidence": {level: n}, "floors": {name: n}, "gases"}],
       "to_ask": [{"name", "count", "kind": "legend_block" | "unknown_block", "reason" | "clues", "candidates", "floors", "where"}],
       "outside_floors": [{"name", "count"}], "drawn_pipes": {...} | None, "pipes_question": bool,
       "questions": {"cards", "by_kind"}, "items": [...], "counts": {...}, "seconds"}"""
    import time
    from .understand.engine import understand, load_state
    from .legend.recognise import summary as rec_summary
    t0 = time.time()
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    project = dict(project or {}, door_swings=True, drawn_pipes_out=True)
    model = understand(str(arch), out, unit=unit, project=project, cache_dir=cache_dir, maps=False)
    state = load_state(out)
    lib = library.load()
    f = state["f"]
    rec = _recognise(arch, f)
    R = PR.propose(state, rec, {}, lib, frames=model.get("frames"), pendant_rule=_pendant_rule(project))
    floors = [fl for fl in state["floors"] if not fl.auxiliary and fl.id in state["spaces"]]
    fl_of = lambda xy: next((fl for fl in floors if fl.bbox[0] <= xy[0] <= fl.bbox[2] and fl.bbox[1] <= xy[1] <= fl.bbox[3]), None)
    mid = lambda r: ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2)
    name_of = lambda xy: (lambda fl: fl.name if fl else "outside the floors")(fl_of(xy))
    recog = {}
    for r in rec:
        if not r["block"]:
            continue
        b = lib.by_name[r["block"]]
        e = recog.setdefault(b["name"], {"block": b["name"], "role": b["role"], "unit_type": b.get("unit_type"), "gases": list(b.get("gases") or []),
                                         "count": 0, "evidence": {}, "floors": {}, "drawn_as": {}})
        e["count"] += 1
        ev = r["evidence"] + (" (content close to the legend's)" if r.get("content") == "close" else "")
        e["evidence"][ev] = e["evidence"].get(ev, 0) + 1
        e["floors"][name_of(mid(r))] = e["floors"].get(name_of(mid(r)), 0) + 1
        e["drawn_as"][r["name"]] = e["drawn_as"].get(r["name"], 0) + 1
    order = {b["name"]: i for i, b in enumerate(lib.blocks)}
    to_ask, outside = {}, {}
    fr = model.get("frames") or {}
    pending = [o["bbox"] for o in fr.get("outside_sheets") or [] if not o.get("answer")]       # areas asked about first
    waiting = 0
    for r in rec:
        clues = r.get("gas_clues") or []
        if r["block"] or not (r["question"] or clues) or (not r["question"] and r.get("role_by_name") == "annotation"):
            continue
        fl = fl_of(mid(r))
        if fl is None and not r["question"]:
            outside[r["name"]] = outside.get(r["name"], 0) + 1
            continue
        if not r["question"] and any(b[0] <= mid(r)[0] <= b[2] and b[1] <= mid(r)[1] <= b[3] for b in pending):
            waiting += 1                                    # asked only if the engineer says its area is part of the floor
            continue
        e = to_ask.setdefault(r["name"], {"name": r["name"], "count": 0, "kind": "legend_block" if r["question"] else "unknown_block",
                                          "reason": (r["question"] or {}).get("reason"), "clues": clues, "candidates": list(r["candidates"]),
                                          "floors": {}, "where": []})
        e["count"] += 1
        e["floors"][name_of(mid(r))] = e["floors"].get(name_of(mid(r)), 0) + 1
        if len(e["where"]) < 60:
            e["where"].append({"floor": fl.id if fl else None, "xy": [round(mid(r)[0], 3), round(mid(r)[1], 3)], "id": r["handle"], "name": r["name"]})
    by_kind = {}
    page_cards, candidates = R["cards"], len(R["cards"])
    if (project or {}).get("one_round", True):
        # 5.2 (integration 10): the check announces the page the draw will ask: the same planner (every card answered by
        # its default, ranked, at most the budget); before, it counted the first round of cards only
        from .plan import budget as BG
        rule = _pendant_rule(project)
        R2, _, _, seen = BG.settle(lambda a: PR.propose(state, rec, a, lib, frames=model.get("frames"), pendant_rule=rule), {})
        page_cards, _ = BG.select(seen, R2, int((project or {}).get("question_budget", BG.BUDGET)))
        candidates = len(seen)
    for c in page_cards:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    units = sum(e["count"] for e in recog.values() if e["role"] == "terminal_unit")
    rep = {"mode": "legend", "ready": True,
           "floors": [{"id": fl.id, "name": fl.name} for fl in floors],
           "frames": {"removed": sum(1 for x in fr.get("rectangles", []) if x["verdict"] == "frame"), "asked": len(fr.get("questions") or []),
                      "removed_segments": fr.get("removed_segments", 0)},
           "outside_sheets": [{k: v for k, v in o.items() if k != "bbox"} for o in fr.get("outside_sheets") or []],
           "recognised": sorted(recog.values(), key=lambda e: order[e["block"]]),
           "recognition": rec_summary(rec),
           "to_ask": sorted(to_ask.values(), key=lambda e: (e["kind"], -e["count"], e["name"])),
           "outside_floors": [{"name": k, "count": v} for k, v in sorted(outside.items())], "waiting_for_floor_part": waiting,
           "drawn_pipes": state.get("drawn_pipes"), "pipes_question": any(c["kind"] == "drawn_pipes" for c in R["cards"]),
           "questions": {"cards": len(page_cards), "page": len(page_cards), "candidates": candidates, "by_kind": dict(sorted(by_kind.items()))},
           "kept": kept_as_placed(R, rec, lib, state),
           "items": R["items"],
           "counts": {"units": units, "valve_boxes": sum(e["count"] for e in recog.values() if e["role"] == "valve_box"),
                      "standard_blocks": sum(e["count"] for e in recog.values()), "block_names_to_ask": len(to_ask),
                      "questions": len(page_cards), "floors": len(floors)},
           "seconds": round(time.time() - t0, 1)}
    _json(out / "legend-check.json", rep)
    return rep


def plan_block(stage, state):
    """What the export and the completeness check need, JSON-safe, stored in the plan as ``plan["legend"]``."""
    from .export import labels as LB
    R = stage["R"]
    keep = ("id", "floor", "floor_name", "region", "room_label", "room_kind", "block", "xy", "angle", "bbox", "basis", "assumed", "evidence",
            "services", "services_basis", "gases", "unit_type", "serves_positions", "drawn", "learned", "department", "access")
    heights = [t.height for sp in state["spaces"].values() for t in sp.room_texts if t.height]
    return {"units": [{k: u.get(k) for k in keep} for u in R["units"]],
            "valve_boxes": [{k: b.get(k) for k in ("id", "floor", "floor_name", "block", "gases", "rooms", "units", "xy", "accepted", "block_basis", "key", "drawn", "handle")}
                            for b in R["valve_boxes"]],
            "scale": LB.scale_of_texts([t.text for t in state["drawing"].texts if len(t.text) <= 40]),
            "room_text_heights": heights, "items": R["items"], "open_cards": len(R["cards"]),
            "recommended": bool((stage.get("answers") or {}).get("_recommended")),
            "learned": stage["learned"]}


def access_of(stage, state=None):
    """(access per floor, the name of every region per floor). 5.1: with ``state`` every region is named as on the cards
    and pictures, "WARD 1 (R2)" (recovery.region_name), so reasons and options name a region the same way."""
    R = stage["R"]
    if state is not None:
        from .plan.recovery import region_name
        names = {fid: {rid: region_name(state["spaces"][fid], rid) for rid in state["spaces"][fid].regions} for fid in R["analysis"]}
    else:
        names = {fid: {r["region"]: r["label"] for r in R["rooms"] if r["floor"] == fid} for fid in R["analysis"]}
    return ({fid: a["access"] for fid, a in R["analysis"].items()}, names)


def workbook(xlsx, plan):
    """Completeness first in the Summary sheet; sheets "Completeness" and "Legend items"."""
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill, Font
    L = plan["legend"]; comp = L["completeness"]
    wb = load_workbook(xlsx)
    ws = wb["Summary"]
    ws.insert_rows(2, 2 if L.get("recommended") else 1)
    ws.cell(2, 1, "Completeness"); ws.cell(2, 2, comp["headline"])
    ws.cell(2, 2).fill = PatternFill("solid", fgColor={"COMPLETE": "C6EFCE", "COMPLETE-WITH-ASSUMPTIONS": "FFEB9C"}.get(comp["status"], "FFC7CE"))
    ws.cell(2, 2).font = Font(bold=True)
    if L.get("recommended"):
        ws.cell(3, 1, "Answers"); ws.cell(3, 2, "TEST RUN: every question was answered as the engine suggested, not by the engineer")
    c = wb.create_sheet("Completeness", 1)
    c.append([comp["headline"]]); c["A1"].font = Font(bold=True)
    c.append(["Unit", "Block", "Floor", "Room", "x (m)", "y (m)", "State", "Connected", "Missing", "Reason", "Place basis"])
    reasons = {i["unit"]: i["reason"] for i in comp["items"] if i.get("code") == "C-UNIT"}
    units = {u["id"]: u for u in L["units"]}
    for r in comp["rows"]:
        u = units.get(r["unit"], {})
        c.append([r["unit"], r["block"], r["floor"], r["room"], r["where_m"][0], r["where_m"][1], r["state"], ", ".join(r["connected"]),
                  "unknown" if r["missing"] is None else ", ".join(r["missing"]), reasons.get(r["unit"], ""),
                  str(u.get("basis", "")) + (" (learned answer)" if u.get("learned") else "")])
    for col, w in zip("ABCDEFGHIJK", (16, 34, 22, 22, 9, 9, 13, 22, 22, 70, 46)):
        c.column_dimensions[col].width = w
    it = wb.create_sheet("Legend items", 2)
    it.append(["Code", "Level", "Floor", "x (m)", "y (m)", "What to check", "ما يجب مراجعته"])
    for i in comp.get("other_items", []):
        w = i.get("where_m") or [None, None]
        it.append([i.get("code"), i.get("level"), i.get("floor", ""), w[0], w[1], i.get("message"), i.get("message_ar") or ""])
    ex = L.get("export") or {}
    if ex.get("labels"):
        it.append(["LABELS", "look", "", None, None,
                   f"{ex['labels']['placed']} diameter labels drawn, {ex['labels']['omitted']} omitted for lack of a free place "
                   f"(their sizes are in the Sections sheet). Text height: {ex['label_height']['basis']}."])
    for a in (L.get("learned") or {}).get("applied", []):
        it.append(["LEARNED", "look", "", None, None, f"Answered from the learning store: {a['kind']} {a['subject']} = {a['answer']} (learned on {a.get('source', '?')})"])
    for a in (L.get("learned") or {}).get("disputed", []):
        it.append(["DISPUTED", "fix", "", None, None, f"The learning store holds different answers for {a['kind']} {a['subject']}: not applied, asked again."])
    it.column_dimensions["F"].width = 120
    it.column_dimensions["G"].width = 120
    if comp.get("route_levels") is not None:            # 5.2: the route levels and the sections on assumed routes
        lv = comp["route_levels"]
        ws.insert_rows(3, 2)
        ws.cell(3, 1, "Routes by level"); ws.cell(3, 2, ", ".join(f"{k} {v}" for k, v in lv.items()) + f"; wall crossings {len(L.get('crossings') or [])}")
        vi = L.get("violations") or {}
        ws.cell(4, 1, "Valid routes")
        review = ", ".join(f"{k} {v}" for k, v in sorted((vi.get("by_kind") or {}).items()))
        failed_rules = sorted({i["rule"] for i in comp.get("other_items", []) if i.get("code") == "V-RULE" and i.get("rule")})
        if failed_rules:
            review += " (" + ", ".join(failed_rules) + ")"
        ws.cell(4, 2, (vi.get("valid_routes") or "not checked") + (". Check " + review if review else ""))
        if vi.get("by_kind"):
            ws.cell(4, 2).fill = PatternFill("solid", fgColor="FFC7CE")
        if "Sections" in wb.sheetnames:
            sec = wb["Sections"]
            col = sec.max_column + 1
            sec.cell(1, col, "Route")
            route = {}
            for g, gv in (plan.get("_calc_routes") or {}).items():
                route.update(gv)
            warn = PatternFill("solid", fgColor="FFEB9C")
            for r in range(2, sec.max_row + 1):
                lvl = route.get(sec.cell(r, 2).value)
                if lvl and lvl != "strict":
                    sec.cell(r, col, f"assumed route ({lvl}): lengths and diameters provisional").fill = warn
                elif lvl:
                    sec.cell(r, col, "strict")
            sec.column_dimensions[sec.cell(1, col).column_letter].width = 52
        rc = wb.create_sheet("Assumptions", 3)
        rc.append(["Question", "On the page", "Kind", "Floor", "Subjects", "Value used", "Basis", "بالعربية"])
        for a in (L.get("one_round") or {}).get("assumptions") or []:
            rc.append([a["question"], "skipped, default applied" if a.get("on_page") else "not asked",
                       a["kind"], a.get("floor") or "", ", ".join(a["subjects"][:6]) + (f" (+{a['subjects_count'] - 6})" if a["subjects_count"] > 6 else ""),
                       json.dumps(a["value"], ensure_ascii=False)[:300], a["basis"], add_arabic([{"code": "L-ASSUMED", "assumption": a, "floor": a.get("floor")}])[0].get("message_ar", "")])
        rc.append([])
        rc.append(["Wall crossings of assumed routes", "", "", "Floor", "x (m)", "y (m)", "Level"])
        for c in L.get("crossings") or []:
            rc.append(["wall crossing", "", "", c["floor"], c["xy_m"][0], c["xy_m"][1], c["level"]])
        for col_, w in zip("ABCDEFG", (48, 30, 14, 14, 40, 50, 70)):
            rc.column_dimensions[col_].width = w
    wb.save(xlsx)


def settle_recommended(arch, out, *, unit, project=None, cache_dir=None, rounds=8, provider=None):
    """Answer every card as the engine suggests until no new card can be answered. Returns the legend answers (marked
    ``_recommended``): a test harness's answers, never the engineer's."""
    from .understand.engine import understand, load_state
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    project = dict(project or {}, door_swings=True, drawn_pipes_out=True)
    model = understand(str(arch), out, unit=unit, project=project, cache_dir=cache_dir, maps=False)
    state = load_state(out)
    rec = _recognise(arch, state["f"])
    ans = {}
    rule = _pendant_rule(project)
    visual = {}
    if provider is not None or (project or {}).get("visual_reading") is True:
        _, visual = visual_stage(arch, out, state, project, rec, provider=provider, cache_dir=cache_dir)
    for _ in range(rounds):
        # An automated test run never substitutes an agent suggestion for an engineer's confirmation.
        R = PR.propose(state, rec, ans, frames=model.get("frames"), pendant_rule=rule)
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            break
        ans = more
    ans["_recommended"] = True
    _json(out / "recommended-answers.json", {"format": "medgas-answers/1.0", "legend": ans})
    return ans
