"""The question builder: turns the engine's reading into the engineer's picture cards (spec 6.1, the focused rule).

    cards = build_cards("reading", state, model)                    # symbol_role, room_kind_label, room_kind_unnamed
    cards = build_cards("crossing", state, model, network)          # crossing, after the first drafted route
    write_questions(cards, out_dir, state=state)                    # questions.json and questions/<card id>.png

Only what changes the result is asked:
  1. ``symbol_role`` for families neither confirmed nor rejected that make at least one unsettled position;
  2. ``room_kind_label`` for each distinct label (case and spacing ignored) of a room holding unsettled positions;
     ``room_kind_unnamed``: one card per floor for the unnamed rooms holding unsettled positions that the picture
     task did not settle with confidence;
  3. ``crossing``: one card per floor for the unnamed rooms a drafted pipe crosses that the picture task did not settle.
Everything else keeps its stated default. Each card carries its ``default`` ("assumed, not asked") and, when the agent
gave a reply that was not confident enough to apply, a ``suggestion`` the app pre-selects. Region cards carry each
room's signature (floor name, centroid in metres, label) so that an answers file can be written without recomputing it.

``state`` is what ``understand.engine.load_state`` returns, ``model`` is ``understanding.json``; nothing here calls the
agent. Cards, their order and their ids are deterministic. Thresholds and sizes live in ``config/questions.json``, the
kinds, their answers and defaults in ``config/question_catalogue.json``.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, is_dataclass
from pathlib import Path

from . import answers as AN
from .understand import region_pictures as RP
from .understand import rooms as RM

CATALOGUE = json.loads((Path(__file__).parent / "config" / "question_catalogue.json").read_text(encoding="utf-8"))
FORMAT = CATALOGUE["format"]
KIND_ORDER = CATALOGUE["kind_order"]
UNSETTLED = ("ambiguous", "unresolved")
FAMILY_SETTLED = ("confirmed", "rejected")
ALL_AS_SUGGESTED = ("all_as_suggested", "All as suggested")


def norm_label(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def _threshold():
    return RP.CONFIG["picture_confidence"]


# ---- crossed rooms -------------------------------------------------------------------------------------------------

def crossed_unsettled(network, spaces, kinds=("unlabelled",)):
    """floor -> ids of regions of the given kinds (default: unnamed rooms) that a drafted pipe passes through, in
    first-crossing order. Each edge is sampled every half grid cell."""
    out = {}
    for fid, fl in (network.get("floors") or {}).items():
        sp = spaces.get(fid)
        if sp is None:
            continue
        seen = []
        for e in fl.get("edges") or []:
            pts = e.get("pts") or []
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / (sp.cell / 2)))
                for k in range(n + 1):
                    r = sp.region_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                    if r is not None and r.kind in kinds and r.id not in seen:
                        seen.append(r.id)
        out[fid] = seen
    return out


# ---- reading the inputs --------------------------------------------------------------------------------------------

def _registry(state):
    return [x if isinstance(x, dict) else (asdict(x) if is_dataclass(x) else dict(vars(x))) for x in state["demands"]]


def _floor_names(state):
    return {fl.id: fl.name for fl in state["floors"]}


def _pictures(model):
    return {(p["floor"], p["region"]): p for p in model.get("pictures") or []}


def _confident(pictures, key):
    p = pictures.get(key)
    return bool(p) and p.get("kind") not in (None, "unknown") and (p.get("confidence") or 0) >= _threshold()


def _card_id(kind, floor, keys):
    blob = json.dumps([kind, floor, sorted(keys)], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _answers(kind, with_all_as_suggested=False):
    spec = CATALOGUE["kinds"][kind]
    out = [{"value": v, "text": t} for v, t in spec["answers"]]
    if with_all_as_suggested and spec.get("all_as_suggested"):
        out.append({"value": ALL_AS_SUGGESTED[0], "text": ALL_AS_SUGGESTED[1]})
    return out


def _offered(kind, value):
    """The card's answer value for an agent decision, or None when the card does not offer it."""
    spec = CATALOGUE["kinds"][kind]
    value = spec.get("decision_aliases", {}).get(value, value)
    return value if value in {v for v, _ in spec["answers"]} else None


def _default(kind, listed):
    return dict(CATALOGUE["kinds"][kind]["default"], listed=sorted(listed))


def _suggestion(kind, answers, reasons=None, confidences=None):
    """Suggestion keyed by subject key; values the card does not offer are dropped (and the suggestion with them)."""
    answers = {k: _offered(kind, v) for k, v in (answers or {}).items()}
    answers = {k: v for k, v in answers.items() if v is not None}
    if not answers:
        return None
    reasons = {k: v for k, v in (reasons or {}).items() if k in answers}
    confidences = {k: v for k, v in (confidences or {}).items() if k in answers}
    s = {"by": "agent", "answers": dict(sorted(answers.items()))}
    if reasons:
        s["reasons"] = dict(sorted(reasons.items()))
    if confidences:
        s["confidences"] = dict(sorted(confidences.items()))
    return s


# ---- the picture of a card -----------------------------------------------------------------------------------------

def _picture(state, floor, region_ids):
    """{"floor", "bbox", "marks": [[x, y, text]]}: the area to enlarge (drawing units) and the ids written on it."""
    sp = state["spaces"][floor]
    ids = [i for i in region_ids if i in sp.regions]
    if not ids:
        fl = next((x for x in state["floors"] if x.id == floor), None)
        return {"floor": floor, "bbox": [round(v, 3) for v in fl.bbox] if fl is not None else None, "marks": []}
    bbox = RP._extent([(i, *sp.regions[i].bbox) for i in ids], RP.MARGIN_M / state["f"])
    return {"floor": floor, "bbox": [round(v, 3) for v in bbox],
            "marks": [[round(sp.regions[i].centroid[0], 3), round(sp.regions[i].centroid[1], 3), i] for i in ids]}


def _example_regions(open_, pick):
    """The regions of the first floor (by id) that holds positions selected by ``pick``, at most ``max_marks_per_card``."""
    picked = sorted((d for d in open_ if pick(d)), key=lambda d: (d["floor"], str(d.get("region") or ""), d["id"]))
    rows = sorted({(d["floor"], d["region"]) for d in picked if d.get("region")})
    if not rows:
        return (picked[0]["floor"] if picked else None), []
    floor = rows[0][0]
    return floor, [r for f, r in rows if f == floor][:RP.CONFIG["max_marks_per_card"]]


def _region_subject(state, names, floor, rid, positions):
    reg = state["spaces"][floor].regions[rid]
    sig = AN.signature_of(reg, names.get(floor), state["f"])
    return {"key": f"{floor}|{rid}", "floor": floor, "region": rid, "label": sig["label"], "signature": sig, "positions": positions}


# ---- the cards -----------------------------------------------------------------------------------------------------

def _card(kind, floor, subjects, picture, suggestion, default):
    cid = _card_id(kind, floor, [s["key"] for s in subjects])
    spec = CATALOGUE["kinds"][kind]
    card = {"id": cid, "kind": kind, "floor": floor, "subjects": subjects, "picture": picture, "image": f"questions/{cid}.png",
            "answers": _answers(kind, bool(suggestion)), "suggestion": suggestion, "default": default, "writes": spec["writes"]}
    if suggestion and spec.get("all_as_suggested"):          # subjects without a suggestion keep their default
        card["all_as_suggested_scope"] = spec["all_as_suggested_scope"]
    return card


def _symbol_cards(state, model, open_):
    classes = model.get("families") or {}
    agent = (model.get("agent") or {}).get("accepted_family_decisions") or {}
    fams = sorted({r.get("family") for d in open_ for r in d.get("representations") or []
                   if r.get("family") and (classes.get(r.get("family")) or {}).get("status") not in FAMILY_SETTLED})
    cards = []
    for fam in fams:
        mine = [d for d in open_ if any(r.get("family") == fam for r in d.get("representations") or [])]
        floor, regs = _example_regions(open_, lambda d, fam=fam: any(r.get("family") == fam for r in d.get("representations") or []))
        picture = _picture(state, floor, regs) if floor else {"floor": None, "bbox": None, "marks": []}
        a = agent.get(fam)
        sug = _suggestion("symbol_role", {fam: a["decision"]}, {fam: a.get("why")}) if a and a.get("decision") != "cannot_tell" else None
        subject = {"key": fam, "family": fam, "role": (classes.get(fam) or {}).get("role"), "positions": len(mine)}
        cards.append(_card("symbol_role", None, [subject], picture, sug, _default("symbol_role", [d["id"] for d in mine])))
    return cards


def _own_label(d):
    """B1: the normalised room label a position is asked under, or "" when it is asked as an unnamed room. A position
    standing in a region of its own whose label was reached by line of sight (from another region, through an
    opening: the engine associates by line of sight only when the position's region carries no name) is asked in the
    unnamed card of its own region: an answer to that other room's label must not decide it."""
    if d.get("containment") == "line_of_sight" and d.get("region"):
        return ""
    return RM._norm(str(d.get("room_label") or ""))


def _label_cards(state, model, open_):
    agent = (model.get("agent") or {}).get("accepted_room_label_decisions") or {}
    by_key = {RM._norm(k): v for k, v in agent.items()}          # the engine's own key for a room text
    groups = {}
    for d in open_:
        n = _own_label(d)
        if n:
            groups.setdefault(n, []).append(d)
    cards = []
    for n in sorted(groups):
        ds = sorted(groups[n], key=lambda d: d["id"])
        floor, regs = _example_regions(ds, lambda d: True)
        picture = _picture(state, floor, regs) if floor else {"floor": None, "bbox": None, "marks": []}
        a = by_key.get(n)
        sug = _suggestion("room_kind_label", {n: a["decision"]}, {n: a.get("why")}) if a and a.get("decision") != "cannot_tell" else None
        subject = {"key": n, "label": str(ds[0]["room_label"]).strip(), "positions": len(ds)}
        cards.append(_card("room_kind_label", None, [subject], picture, sug, _default("room_kind_label", [d["id"] for d in ds])))
    return cards


def _suggest_regions(kind, subjects, pictures, mapping=None):
    ans, why, conf = {}, {}, {}
    for s in subjects:
        p = pictures.get((s["floor"], s["region"]))
        if not p or p.get("kind") in (None, "unknown"):
            continue
        value = p["kind"] if mapping is None else mapping.get(p["kind"])
        if value is None:
            continue
        ans[s["key"]], why[s["key"]], conf[s["key"]] = value, p.get("reason"), p.get("confidence")
    return _suggestion(kind, ans, why, conf)


def _unnamed_cards(state, model, open_):
    pictures, names = _pictures(model), _floor_names(state)
    rows = {}
    for d in open_:
        if not _own_label(d) and d.get("region") and not _confident(pictures, (d["floor"], d["region"])):
            rows.setdefault(d["floor"], {}).setdefault(d["region"], []).append(d["id"])
    cards = []
    for floor in sorted(rows):
        subjects = [_region_subject(state, names, floor, rid, len(ids)) for rid, ids in sorted(rows[floor].items())]
        listed = [i for ids in rows[floor].values() for i in ids]
        cards.append(_card("room_kind_unnamed", floor, subjects, _picture(state, floor, [s["region"] for s in subjects]),
                           _suggest_regions("room_kind_unnamed", subjects, pictures), _default("room_kind_unnamed", listed)))
    return cards


def _crossing_cards(state, model, network):
    if not network:
        return []
    pictures, names = _pictures(model), _floor_names(state)
    mapping = CATALOGUE["kinds"]["crossing"]["suggestion_from_picture"]
    cards = []
    for floor, rids in sorted(crossed_unsettled(network, state["spaces"]).items()):
        rids = sorted(r for r in rids if not _confident(pictures, (floor, r)))
        if not rids:
            continue
        subjects = [_region_subject(state, names, floor, rid, 0) for rid in rids]
        for s in subjects:
            del s["positions"]
        cards.append(_card("crossing", floor, subjects, _picture(state, floor, rids),
                           _suggest_regions("crossing", subjects, pictures, mapping), _default("crossing", rids)))
    return cards


def build_cards(stage, state, model, network=None):
    """The cards of one stage, in a stable order: kind, then floor, then id."""
    if stage not in CATALOGUE["stages"]:
        raise ValueError(f"unknown stage {stage!r}; expected one of {sorted(CATALOGUE['stages'])}")
    if stage == "crossing":
        cards = _crossing_cards(state, model, network)
    else:
        open_ = [d for d in _registry(state) if d.get("status") in UNSETTLED]
        cards = _symbol_cards(state, model, open_) + _label_cards(state, model, open_) + _unnamed_cards(state, model, open_)
    return sorted(cards, key=lambda c: (KIND_ORDER.index(c["kind"]), c["floor"] or "", c["id"]))


# ---- files ---------------------------------------------------------------------------------------------------------

def _thumbnail(state, floor, bbox, px):
    """RGB array: the whole floor's line work, small, the card's area outlined in red."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Rectangle

    fl = next(x for x in state["floors"] if x.id == floor)
    x0, y0, x1, y1 = fl.bbox
    segs = [((s[0], s[1]), (s[2], s[3])) for s in state["drawing"].segments
            if min(s[0], s[2]) <= x1 and max(s[0], s[2]) >= x0 and min(s[1], s[3]) <= y1 and max(s[1], s[3]) >= y0]
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    k = px / 100 / max(w, h)
    fig = plt.figure(figsize=(w * k, h * k), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
    ax.add_collection(LineCollection(segs, colors="#444444", linewidths=0.3))
    if bbox:
        ax.add_patch(Rectangle((bbox[0], bbox[1]), bbox[2] - bbox[0], bbox[3] - bbox[1], fill=False, edgecolor="red", linewidth=1.4))
    fig.canvas.draw()
    arr = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
    plt.close(fig)
    return arr


def _write_png(card, state, path):
    from PIL import Image, ImageOps
    pic = card["picture"]
    floor = pic["floor"]
    if floor is None or floor not in state["spaces"]:
        raise ValueError(f"card {card['id']} has no floor to draw")
    ids = [m[2] for m in pic["marks"]]
    thumb = Image.fromarray(_thumbnail(state, floor, pic["bbox"], RP.CONFIG["thumbnail_px"]))
    thumb = ImageOps.expand(thumb, border=2, fill=(90, 90, 90))
    if ids:
        tmp = Path(str(path) + ".tmp.png")
        RP.render({"regions": ids}, state["drawing"], state["spaces"][floor], state["f"], tmp, px=RP.CONFIG["card_px"])
        big = Image.open(tmp).convert("RGB"); big.load()
        tmp.unlink()
    else:
        big = Image.new("RGB", (RP.CONFIG["card_px"], RP.CONFIG["card_px"]), "white")
    if big.width < thumb.width + 20 or big.height < thumb.height + 20:
        big = ImageOps.expand(big, border=0).resize((max(big.width, thumb.width + 20), max(big.height, thumb.height + 20)))
    big.paste(thumb, (0, 0))
    big.save(path, optimize=False)


def write_questions(cards, out_dir, state=None, stage=None):
    """Write ``<out_dir>/questions.json`` and, with ``state``, one picture per card at ``<out_dir>/questions/<id>.png``
    (the enlarged area with the room ids, the whole floor as a small thumbnail in the top-left corner)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if stage is None:
        stage = "crossing" if cards and all(c["kind"] == "crossing" for c in cards) else "reading"
    if state is not None:
        (out / "questions").mkdir(exist_ok=True)
        for c in cards:
            _write_png(c, state, out / c["image"])
    by_kind = {}
    for c in cards:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    summary = {"cards": len(cards), "by_kind": dict(sorted(by_kind.items())),
               "without_suggestion": sum(1 for c in cards if not c["suggestion"])}
    doc = {"format": FORMAT, "stage": stage, "summary": summary, "cards": cards}
    (out / "questions.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    return out / "questions.json"
