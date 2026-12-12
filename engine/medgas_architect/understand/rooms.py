"""Room and space interpretation on a floor: a layered, barrier-aware raster method.

Interface: ``interpret_rooms(drawing, floor, f, cfg) -> FloorSpace``.

Layers of evidence, strongest first (section 7.4 of the mission):
1. **Barrier raster.** Wall-role line work, wall hatches and structure blocks are rasterised at ``cell_m``.
2. **Reconstructed rooms.** Openings narrower than ``max_opening_m`` (doors) are closed by a morphological
   closing of the barrier mask; the connected free regions are room candidates. A region gets the room-name
   texts that fall inside it (``containment: verified_region``). Nothing is closed wider than the opening
   limit, so open-plan areas stay open (reported, not forced).
3. **Barrier-aware association.** A point whose region has no label takes the nearest label reachable without
   crossing a barrier cell (line of sight on the raster), ``containment: line_of_sight``. A label across a wall
   is never used.
4. Otherwise the point is ``unresolved`` and goes to the agent / engineer.

Region kinds: ``circulation`` when a label says so, or when the region is long and narrow (corridor shape
test on the medial width and the long side of the minimum-area rectangle, both independent of the drawing's
rotation); ``prohibited`` when a label matches the prohibited vocabulary; ``shaft`` / ``source``
from their vocabularies; ``clinical`` when a label gives a department; ``non_clinical``; ``unlabelled``.
B1: a ``non_clinical`` region whose names no vocabulary reads and nobody decided carries the note
``room name not recognised``; a region that is circulation by shape alone keeps that kind. In both, a position whose
patient role is confirmed stays open (demand registry) and the engineer is asked; the kind used for routing is unchanged.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from functools import lru_cache

import numpy as np

from .extract import conventions

CELL_M = 0.10
MAX_OPENING_M = 1.30         # widest opening closed as a door (assumption; config `max_opening_m`)
WALL_THICKEN_M = 0.05


@dataclass
class Region:
    id: str
    floor: str
    kind: str
    labels: list             # [(text_id, text)]
    department: str | None
    department_basis: str
    area_m2: float
    bbox: tuple
    centroid: tuple
    corridor_width_m: float | None = None
    notes: list = field(default_factory=list)


@dataclass
class FloorSpace:
    floor: str
    origin: tuple
    cell: float              # drawing units per cell
    shape: tuple
    barrier: np.ndarray      # bool [ny, nx]
    structure: np.ndarray    # bool: columns / concrete (hard obstacles)
    labels: np.ndarray       # int region id per cell (0 = none / barrier)
    regions: dict            # id -> Region
    inside: np.ndarray       # bool: inside the building envelope
    room_texts: list         # [Text] accepted as room names

    def cell_of(self, x, y):
        return (int((y - self.origin[1]) / self.cell), int((x - self.origin[0]) / self.cell))

    def xy_of(self, r, c):
        return (self.origin[0] + (c + 0.5) * self.cell, self.origin[1] + (r + 0.5) * self.cell)

    def region_at(self, x, y):
        r, c = self.cell_of(x, y)
        if 0 <= r < self.shape[0] and 0 <= c < self.shape[1]:
            k = int(self.labels[r, c])
            return self.regions.get(f"R{k}") if k else None
        return None


def fold(s):
    """task M: text without diacritics (NFKD, combining marks dropped): ŞAFT -> SAFT, KORİDOR -> KORIDOR, oxygène -> oxygene.
    Text without combining marks is returned unchanged."""
    s = str(s or "")
    if s.isascii():
        return s
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


class _Folded:
    """A vocabulary pattern matched ignoring case and diacritics (task M): pattern and text are both folded."""
    __slots__ = ("rx",)

    def __init__(self, rx):
        self.rx = rx

    def search(self, text, *a):
        return self.rx.search(fold(text), *a)


def _rx(words):
    return _rx_of(tuple(words))


@lru_cache(maxsize=None)
def _rx_of(words):
    # 5.3: one compiled pattern per word list (the same pattern was built again for every line and block read)
    return _Folded(re.compile("|".join(f"(?:{fold(w)})" for w in words), re.I))


def layer_role(layer, cfg=None):
    cfg = cfg or conventions()
    for role in ("gas_network", "annotation", "site", "hidden", "structure", "door", "window", "wall"):
        if _rx(cfg["layer_role_patterns"][role]).search(layer):
            return role
    # 5.1: grid axes and centre lines, whole words, after walls and structure (A-WALL-AXIS is a wall): annotation
    if cfg["layer_role_patterns"].get("grid_axis") and _rx(cfg["layer_role_patterns"]["grid_axis"]).search(layer):
        return "annotation"
    return "other"


def symbol_role(name, cfg=None):
    cfg = cfg or conventions()
    for role in ("headwall_unit", "ceiling_pendant", "terminal_outlet", "avsu", "operating_table", "delivery_bed",
                 "infant_cot_or_incubator", "examination_couch", "patient_bed", "source_plant", "door", "window",
                 "lift", "stair", "column", "furniture"):
        if _rx(cfg["symbol_vocabulary"][role]).search(name):
            return role
    return None


LABEL_SOURCE: dict = {}       # normalised room text -> (decided_by, confidence) for LABEL_OVERRIDES entries
TAG_NAME_IDS: set = set()     # ids of texts that are room names carried inside annotation-tag blocks (per run)
LABEL_OVERRIDES: dict = {}      # normalised room text -> department, from accepted agent/engineer decisions (per run)


def department_of_text(text, cfg=None):
    """(department, matched word) from a room text; None when no clinical vocabulary matches. Accepted decisions
    for a label (agent task room_department, or the engineer) take precedence over the vocabulary."""
    cfg = cfg or conventions()
    key = _norm(text)
    if key in LABEL_OVERRIDES:
        dep = LABEL_OVERRIDES[key]
        return (dep, f"decision for label '{text}'") if dep not in (None, "non_clinical", "circulation", "prohibited") else (None, None)
    u = text.upper()
    if _rx(cfg["non_clinical_room_vocabulary"]).search(u) and not _rx(sum(cfg["room_vocabulary"].values(), [])).search(u):
        return None, None
    for dept in ("nicu", "critical", "newborn", "theatre", "recovery", "ldr", "emergency", "radiology", "treatment", "ward"):
        m = _rx(cfg["room_vocabulary"][dept]).search(u)
        if m:
            return dept, m.group(0)
    return None, None


_TITLE = re.compile(conventions()["floor_title_pattern"], re.I)
_AREA = re.compile(r"^\s*[\d.,]+\s*(m|m2|m²|sqm)?\s*$|^\s*m\s*$|^\s*²\s*$|^\s*\d+\s*$", re.I)


PLAN_BLOCK_M = 20.0     # a block longer than this is an inserted plan (department, core, structure), not a symbol
MAX_BLOCK_M = 1000.0    # a block larger than any building (a mis-scaled detail) adds nothing (assumption)


def _equipment_sized(b, f):
    """An unnamed block whose footprint is furniture-sized (0.3–3 m long, under 1.5 m wide) is equipment, not wall."""
    return 0.3 <= b.obb[2] * f <= 3.0 and b.obb[3] * f <= 1.5


def label_class(text, cfg=None):
    """'clinical' | 'non_clinical' | 'circulation' | 'prohibited' | 'unknown' by vocabulary alone."""
    cfg = cfg or conventions()
    if department_of_text(text, cfg)[0]:
        return "clinical"
    u = text.upper()
    for k, key in (("circulation", "circulation_vocabulary"), ("prohibited", "prohibited_vocabulary"),
                   ("non_clinical", "non_clinical_room_vocabulary"), ("non_clinical", "shaft_vocabulary"),
                   ("non_clinical", "source_room_vocabulary")):
        if _rx(cfg[key]).search(u):
            return k
    return "unknown"


def looks_like_name(text):
    """True when a text reads as a space name: it has a purely alphabetic token of at least two letters and is not
    a code. Codes, finish marks, areas and numbers (W1, C1.1, TYPE2, F.S.H.-free codes such as AB1-L03-OPR-103,
    60.03m²) are rejected: a string without whitespace that contains a digit is a code."""
    s = text.strip()
    if not s or _AREA.match(s) or re.fullmatch(r"[\d.,\s]+(m²|m2)?", s):
        return False
    if not re.search(r"\s", s) and re.search(r"\d", s):
        return False
    return any(re.fullmatch(r"[^\W\d_]{2,}", tok) for tok in re.split(r"[\s,;/()\-.:]+", s))


def tag_name_ids(d, min_instances=5):
    """Room names carried by annotation tags. A tag family is a block family whose instances have no geometry of
    their own (texts/attributes only), occur at least ``min_instances`` times and carry a word-like text in most
    instances. In each instance the name is the tallest word-like text (ties: the longer one). Nothing here depends
    on a block, layer or attribute name."""
    owned = {}
    for t in d.texts:
        if t.owner is not None:
            owned.setdefault(t.owner, []).append(t)
    fam = {}
    for b in d.blocks:
        if b.obb[2] == 0 and b.obb[3] == 0 and owned.get(b.id):
            fam.setdefault(b.family, []).append(b)
    out = set()
    for f_, inst in fam.items():
        names = []
        for b in inst:
            cand = [t for t in owned[b.id] if looks_like_name(t.text)]
            if cand:
                names.append(max(cand, key=lambda t: (t.height, len(t.text), t.id)))
        if len(inst) >= min_instances and len(names) >= 0.6 * len(inst) and len({_norm(t.text) for t in names}) >= 3:
            out |= {t.id for t in names}
    return out


def plan_text_ids(d, f):
    """Ids of texts written directly inside an inserted plan (a block longer than PLAN_BLOCK_M and no larger than
    any building, at every level up): they name rooms like top-level texts. Texts inside symbols stay out."""
    by = {b.id: b for b in d.blocks}

    def size(b):
        return max(b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1]) * f
    out = set()
    for t in d.texts:
        b = by.get(t.owner) if t.owner else None
        if b is None or size(b) <= PLAN_BLOCK_M:
            continue
        chain = [b]
        while chain[-1].parent:
            chain.append(by[chain[-1].parent])
        if all(size(x) <= MAX_BLOCK_M for x in chain):
            out.add(t.id)
    return out


def _zone_layer_rx():
    """Final review I1: the layers that carry the engineer's AVSU group rings and their labels (config
    zone_layer_patterns, the same spellings the equipment reader accepts). A text there is a zone mark."""
    z = conventions().get("zone_layer_patterns") or {}
    pats = list(dict.fromkeys((z.get("rings") or []) + (z.get("labels") or []))) or ["MG[-_ ]?ZONES?"]
    return re.compile("^(?:" + "|".join(pats) + ")$", re.I)


_ZONE_LAYER = _zone_layer_rx()


def is_zone_mark(t):
    """Final review I1: a text on a zone layer is the engineer's group mark (e.g. "Z01"), never a room name."""
    return bool(_ZONE_LAYER.match(str(getattr(t, "layer", "") or "").strip()))


def is_room_name(t, floor_bbox):
    s = t.text.strip()
    if not s or len(s) > 60 or _AREA.match(s):
        return False
    if is_zone_mark(t):
        return False                                # final review I1: a zone mark names a group, not a room
    if _TITLE.search(s) and re.search(r"\b(FLOOR|PLAN|LEVEL)\b", s, re.I):
        return False                                # v2.1: a floor title is not a room name
    if t.owner is not None and t.id not in TAG_NAME_IDS:
        return False
    if len(s.strip()) < 2 or re.fullmatch(r"(UP|DN|DOWN|N|S|E|W|\W+)", s.strip(), re.I):
        return False                       # stair arrows, north points and symbols are not room names
    return floor_bbox[0] <= t.x <= floor_bbox[2] and floor_bbox[1] <= t.y <= floor_bbox[3]


def find_x_marks(d, bbox, f, min_m=0.8, max_m=12.0):
    """Rectangles drawn with both diagonals (the drafting convention for a shaft or void: 'a rectangle with an X').
    Two top-level segments qualify when they cross near both midpoints, are not axis-parallel, have equal length
    (5%), and their four endpoints are the corners of an axis-aligned rectangle of side min_m..max_m."""
    diag = []
    for s in d.segments:
        if s[5] is not None or not (bbox[0] <= s[0] <= bbox[2] and bbox[1] <= s[1] <= bbox[3]):
            continue
        dx, dy = s[2] - s[0], s[3] - s[1]
        L = math.hypot(dx, dy) * f
        if L < min_m * 1.4 or L > max_m * 1.5 or abs(dx) * f < min_m or abs(dy) * f < min_m:
            continue
        diag.append(s)
    diag.sort(key=lambda s: (min(s[0], s[2]), min(s[1], s[3])))
    out = []
    tol = 0.05 / f
    for i, a in enumerate(diag):
        ax0, ax1 = sorted((a[0], a[2])); ay0, ay1 = sorted((a[1], a[3]))
        for b in diag[i + 1:]:
            if min(b[0], b[2]) > ax0 + tol:
                break
            bx0, bx1 = sorted((b[0], b[2])); by0, by1 = sorted((b[1], b[3]))
            if max(abs(ax0 - bx0), abs(ax1 - bx1), abs(ay0 - by0), abs(ay1 - by1)) > tol:
                continue
            sa = (a[3] - a[1]) * (a[2] - a[0]); sb = (b[3] - b[1]) * (b[2] - b[0])
            if sa * sb >= 0:
                continue                     # same slope sign: parallel, not an X
            w, h = (ax1 - ax0) * f, (ay1 - ay0) * f
            if min_m <= w <= max_m and min_m <= h <= max_m:
                out.append((ax0, ay0, ax1, ay1))
    return out


def block_owner_reader(d, f):
    """How a segment drawn inside a block is read: returns ``symbol_owner(block_id)`` giving None when the segment is
    drawn directly inside an inserted plan (a block longer than PLAN_BLOCK_M) and is read by its own layer like
    top-level work; False when it belongs to a block larger than any building (it adds nothing); otherwise the
    symbol it belongs to (the highest enclosing block that is not an inserted plan). Shared by the room reader and
    the independent verifier so both see the same building."""
    bid = {b.id: b for b in d.blocks}
    plan_sized = {}
    owner_memo = {}

    def kind(b):
        if b.id not in plan_sized:
            size = max(b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1]) * f
            plan_sized[b.id] = "huge" if size > MAX_BLOCK_M else ("plan" if size > PLAN_BLOCK_M else "symbol")
        return plan_sized[b.id]

    def resolve(o):
        b = bid[o]
        chain = [b]
        while chain[-1].parent:
            chain.append(bid[chain[-1].parent])
        if any(kind(x) == "huge" for x in chain):
            return False
        if kind(b) == "plan":
            return None
        while b.parent and kind(bid[b.parent]) != "plan":
            b = bid[b.parent]
        return b

    def symbol_owner(o):
        if o not in owner_memo:
            owner_memo[o] = resolve(o)
        return owner_memo[o]
    return symbol_owner


def interpret_rooms(d, floor, f, *, max_opening_m=MAX_OPENING_M, cell_m=CELL_M, symbols=None, swings=None) -> FloorSpace:
    from scipy import ndimage
    cfg = conventions()
    bb = floor.bbox
    cell = cell_m / f
    nx = int((bb[2] - bb[0]) / cell) + 3; ny = int((bb[3] - bb[1]) / cell) + 3
    origin = (bb[0] - cell, bb[1] - cell)
    barrier = np.zeros((ny, nx), bool)
    structure = np.zeros((ny, nx), bool)
    roles = {L: layer_role(L, cfg) for L in d.layers}
    bid = {b.id: b for b in d.blocks}

    def top_owner(o):
        while o and bid[o].parent:
            o = bid[o].parent
        return bid[o] if o else None

    def raster(mask, x0, y0, x1, y1):
        L = math.hypot(x1 - x0, y1 - y0) / cell
        n = max(2, int(L * 2) + 1)
        tx = np.linspace(x0, x1, n); ty = np.linspace(y0, y1, n)
        r = ((ty - origin[1]) / cell).astype(int); c = ((tx - origin[0]) / cell).astype(int)
        ok = (r >= 0) & (r < ny) & (c >= 0) & (c < nx)
        mask[r[ok], c[ok]] = True

    sym_role_cache = {}
    pad = 1.0 / f                     # inclusion margin: a wall exactly on the floor's bounding edge must not be lost to rounding
    inb = lambda x, y: bb[0] - pad <= x <= bb[2] + pad and bb[1] - pad <= y <= bb[3] + pad
    symbol_owner = block_owner_reader(d, f)

    for s in d.segments:
        if not (inb(s[0], s[1]) or inb(s[2], s[3])):
            continue
        role = roles.get(s[4], "other")
        if role in ("gas_network", "annotation", "site", "hidden"):
            continue
        owner = symbol_owner(s[5]) if s[5] else None
        if owner is False:
            continue
        if owner is not None:
            fam = owner.family
            if fam not in sym_role_cache:
                sym_role_cache[fam] = symbol_role(fam, cfg) or symbol_role(owner.layer, cfg)
            srole = sym_role_cache[fam]
            if srole == "column" or (srole is None and roles.get(owner.layer) == "structure"):
                raster(structure, *s[:4]); raster(barrier, *s[:4])
            elif srole in ("window", "lift", "stair") or (srole is None and roles.get(owner.layer) in ("wall", "window")
                                                         and not _equipment_sized(owner, f)):
                raster(barrier, *s[:4])
            continue                                 # furniture, patient and equipment symbols never form walls
        if role == "structure":
            raster(structure, *s[:4])
        raster(barrier, *s[:4])
    for h in d.hatches:
        if h[3] is not None:
            continue
        role = roles.get(h[0], "other")
        if role in ("gas_network", "annotation", "site", "hidden"):
            continue
        xs = [p[0] for p in h[2]]; ys = [p[1] for p in h[2]]
        if not inb(xs[0], ys[0]):
            continue
        if (max(xs) - min(xs)) * f > 8 and (max(ys) - min(ys)) * f > 8:
            continue                                 # a large area hatch is a floor finish, not a wall
        for p, q in zip(h[2], h[2][1:] + h[2][:1]):
            raster(barrier, p[0], p[1], q[0], q[1])
    # filled solid columns: fill holes of structure outlines
    structure = ndimage.binary_fill_holes(structure)
    barrier |= structure
    # 5.0: doors drawn with their swing. The leaf and the arc are not walls; the closed door line closes the opening
    # for the room reading whatever its width (understand/corridors.py). Only with ``swings`` (the legend mode).
    door_closed = np.zeros((ny, nx), bool)
    door_lines = []
    if swings:
        from .corridors import door_masks
        ink, door_closed, door_lines = door_masks(swings, bb, origin, cell, (ny, nx), barrier, structure, f)
        barrier &= ~ink

    # envelope: the building inside = holes enclosed by the closed barrier at a coarse opening (windows/doors)
    k_out = max(1, int(round(1.0 / cell_m)))
    big_closed = ndimage.binary_closing(barrier, iterations=k_out)
    inside = ndimage.binary_fill_holes(big_closed) & ~barrier

    room_texts = [t for t in d.texts if is_room_name(t, bb)]

    def regions_at(opening_m):
        k = max(1, int(round(opening_m / 2 / cell_m)))
        closed = ndimage.binary_dilation(barrier, iterations=k) | door_closed
        lab, _ = ndimage.label(~closed)
        dist, (ri, ci) = ndimage.distance_transform_edt(lab == 0, return_indices=True)
        g = lab[ri, ci]
        g[barrier] = 0
        g[dist > k + 1] = 0
        return g

    def text_cells(g):
        out = {}
        for t in room_texts:
            r, c = int((t.y - origin[1]) / cell), int((t.x - origin[0]) / cell)
            if 0 <= r < ny and 0 <= c < nx and g[r, c]:
                out.setdefault(int(g[r, c]), []).append(t)
        return out

    # Multi-scale segmentation: start with the narrowest door closure; a region that still holds room names
    # of two different rooms is under-segmented, so only that region is re-segmented with wider closures.
    scales = [max_opening_m, max_opening_m * 1.4, max_opening_m * 1.85]
    grown = regions_at(scales[0])
    for sc in scales[1:]:
        tc = text_cells(grown)
        bad = [rid for rid, ts in tc.items() if len({_norm(t.text) for t in ts}) > 1 or len(ts) > 1 and _far(ts, f)]
        if not bad:
            break
        finer = regions_at(sc)
        nxt = int(grown.max()) + 1
        for rid in bad:
            m = grown == rid
            sub = finer[m]
            ids = np.unique(sub[sub > 0])
            if len(ids) <= 1:
                continue
            new_lab = np.zeros_like(sub)
            for j in ids:
                new_lab[sub == j] = nxt; nxt += 1
            # cells of the old region not covered at the coarser closure take the nearest new label
            if (new_lab == 0).any():
                tmp = np.zeros(grown.shape, grown.dtype); tmp[m] = new_lab
                dd, (ri, ci) = ndimage.distance_transform_edt(tmp == 0, return_indices=True)
                fill = tmp[ri, ci]
                tmp[m & (tmp == 0)] = fill[m & (tmp == 0)]
                new_lab = tmp[m]
            grown[m] = new_lab
    n = int(grown.max())
    border = set(np.unique(np.concatenate([grown[0], grown[-1], grown[:, 0], grown[:, -1]]))) - {0}
    regions = {}
    sizes = ndimage.sum(np.ones_like(grown), grown, index=np.arange(n + 1)) if n else []
    objs = ndimage.find_objects(grown)
    label_of = {}
    for t in room_texts:
        r, c = int((t.y - origin[1]) / cell), int((t.x - origin[0]) / cell)
        if 0 <= r < ny and 0 <= c < nx and grown[r, c]:
            label_of.setdefault(int(grown[r, c]), []).append(t)
    xmarks = find_x_marks(d, bb, f)
    circ = _rx(cfg["circulation_vocabulary"]); proh = _rx(cfg["prohibited_vocabulary"])
    extv = _rx(cfg.get("exterior_vocabulary", ["(?!x)x"])); resv = _rx(cfg.get("restricted_vocabulary", ["(?!x)x"]))
    shaft = _rx(cfg["shaft_vocabulary"]); src = _rx(cfg["source_room_vocabulary"])
    shaft_max = float(cfg.get("shaft_max_area_m2", 30.0))     # engine 4.0: a shaft label names a small region only
    edt_free = ndimage.distance_transform_edt(grown > 0)
    for i in range(1, n + 1):
        if objs[i - 1] is None:
            continue
        area = float(sizes[i]) * cell_m ** 2
        if area < 0.5:
            continue
        sl = objs[i - 1]
        mask = grown[sl] == i
        rr, cc = np.nonzero(mask)
        cy = origin[1] + (rr.mean() + sl[0].start + 0.5) * cell; cx = origin[0] + (cc.mean() + sl[1].start + 0.5) * cell
        rb = (origin[0] + sl[1].start * cell, origin[1] + sl[0].start * cell, origin[0] + sl[1].stop * cell, origin[1] + sl[0].stop * cell)
        texts = sorted(label_of.get(i, []), key=lambda t: (-t.height, t.x, t.y))
        joined = " | ".join(t.text.replace("\n", " ") for t in texts)
        widths = edt_free[sl][mask]
        half = float(np.percentile(widths, 90)) * cell_m if widths.size else 0
        width = 2 * half
        elongated = False
        if 0 < width <= 4.5 and area >= 20:
            # B1: the span is the long side of the region's minimum-area rectangle, not of its axis-aligned box: a room
            # drawn at an angle has a longer box than its true length, and was read as a corridor
            span = oriented_extents(rr, cc)[0] * cell_m
            elongated = span >= 8 and area / max(span * width, 1e-6) < 4
        notes = []
        dept, word = (None, None)
        for t in texts:
            dept, word = department_of_text(t.text, cfg)
            if dept:
                break
        xm = next((m for m in xmarks if m[0] <= cx <= m[2] and m[1] <= cy <= m[3]), None)
        named = [t for t in texts if not _AREA.match(t.text)]
        fbw, fbh = (bb[2] - bb[0]), (bb[3] - bb[1])
        wraps = (rb[2] - rb[0]) >= 0.85 * fbw and (rb[3] - rb[1]) >= 0.85 * fbh
        if i in border and not texts:
            kind = "outside"
        elif wraps and not dept and all(_TITLE.search(t.text) for t in named):
            kind = "outside"                        # v2.1: paper space between the building and a sheet frame
            notes.append("wraps the whole floor and carries no room name: outside (sheet frame)")
        elif named and not dept and all(extv.search(t.text) for t in named):
            kind = "exterior"                       # roof / terrace / court ...: open to the sky, never routed
            notes.append("exterior space by label (roof/terrace/court vocabulary)")
        elif xm is not None and not dept:
            kind = "shaft"
            notes.append("rectangle drawn with both diagonals (shaft/void convention)")
        elif texts and not dept and (proh.search(joined) or _override_kind(texts) == "prohibited"):
            kind = "prohibited"
        else:
            # engine 4.0 (fix wave, Task 7t F4): a shaft label decides the kind of a region only when the region is no
            # larger than a shaft (config shaft_max_area_m2). A larger region keeps the kind it has without the label,
            # whatever else it carries (a circulation or department text, the corridor shape, other names, or nothing):
            # a riser or duct tag in a corridor, an open-plan floor or a plant area must not close it. The overruled
            # label is always reported to the engineer (plan item P-SHAFTLABEL with the region's place).
            labelled_shaft = bool(texts and shaft.search(joined))
            ctexts = [t for t in texts if not shaft.search(t.text)] if labelled_shaft else texts
            cjoined = " | ".join(t.text.replace("\n", " ") for t in ctexts)
            circ_text = bool(ctexts and (circ.search(cjoined) or _override_kind(ctexts) == "circulation"))
            other_evidence = circ_text or elongated or bool(dept)
            if labelled_shaft and area <= shaft_max:
                kind = "shaft"
                if other_evidence:                  # task M: decided by the rule, but never silently (routing unchanged)
                    why = "circulation text" if circ_text else ("corridor shape" if elongated else "department text")
                    notes.append(f"{SHAFT_KEPT} {', '.join(repr(t.text.replace(chr(10), ' ')) for t in texts)} in a region of "
                                 f"{area:.0f} m2 (shaft_max_area_m2 = {shaft_max:g}) that also has a {why}: kept as a shaft "
                                 "(no pipes); listed for the engineer (plan item P-SHAFTLABEL)")
            elif circ_text or (not dept and not ctexts and (elongated or area >= 100)):
                kind = "circulation"
            elif ctexts and src.search(cjoined) and not dept:
                kind = "source_room"
            elif dept:
                kind = "clinical"
            elif ctexts:
                kind = "non_clinical"
            else:
                kind = "unlabelled"
            if labelled_shaft and kind != "shaft":
                tags = sorted({t.text.replace("\n", " ") for t in texts if shaft.search(t.text)})
                why = ("circulation text" if circ_text else "corridor shape" if elongated else "department text" if dept
                       else "other texts" if ctexts else "size")
                notes.append(f"{SHAFT_OVERRULED} {', '.join(repr(x) for x in tags)} in a region of {area:.0f} m2 "
                             f"(shaft_max_area_m2 = {shaft_max:g}) that is {kind} by its {why}: kept as {kind}; "
                             "listed for the engineer (plan item P-SHAFTLABEL)")
        unread = unrecognised_names(ctexts, cfg) if kind == "non_clinical" else None
        if unread:
            notes.append(f"{NAME_NOT_RECOGNISED} " + ", ".join(repr(x) for x in unread)
                         + " is in no room vocabulary and was not decided by the engineer or the agent: kept as a room; "
                         "its patient positions with a confirmed role stay open for the engineer")
        if len({department_of_text(t.text, cfg)[0] for t in texts} - {None}) > 1:
            notes.append("region carries labels of more than one department: openings may have been closed too little")
        if kind == "circulation" and not (texts and circ.search(joined)):
            notes.append(f"{CIRC_BY_SHAPE} " + ("long and narrow" if elongated else "large unlabelled open area"))
        if kind not in ("outside", "exterior") and not dept and named and resv.search(joined):
            notes.append("restricted space by label (needs engineer permission for pipes)")
        regions[f"R{i}"] = Region(f"R{i}", floor.id, kind, [(t.id, t.text.replace("\n", " ")) for t in texts], dept,
                                  f"room text '{word}'" if dept else "", round(area, 2), rb, (cx, cy),
                                  round(width, 2) if kind == "circulation" else None, notes)
    sp = FloorSpace(floor.id, origin, cell, (ny, nx), barrier, structure, grown, regions, inside, room_texts)
    sp.xmarks = xmarks
    sp.door_lines = door_lines
    return sp


SHAFT_OVERRULED = "shaft label overruled:"     # engine 4.0: note prefix read by shaft_label_items
SHAFT_KEPT = "shaft label kept against other evidence:"   # task M: note prefix read by shaft_label_items
CIRC_BY_SHAPE = "circulation inferred from shape:"          # B1: note prefix read by the demand registry
NAME_NOT_RECOGNISED = "room name not recognised:"           # B1: note prefix read by the demand registry
BEDDED_NOT_CIRCULATION = "holds a patient position:"        # B1: reason / note prefix: shape circulation kept open


def oriented_extents(rr, cc):
    """B1: (length, breadth) in cells of the minimum-area rectangle around the cells at rows ``rr``, columns ``cc``
    (each cell a unit square). Independent of how the drawing is turned, unlike the axis-aligned bounding box.
    Rotating calipers over the edges of the convex hull of the cell corners; the first edge of least area wins (the
    hull's vertex order is fixed by its input, so the result is deterministic)."""
    from scipy.spatial import ConvexHull
    rr = np.asarray(rr, float); cc = np.asarray(cc, float)
    if rr.size == 0:
        return 0.0, 0.0
    # the distinct cell corners in lexicographic order (x, then y): the same array as np.unique(..., axis=0) gives, found
    # on one integer key per corner (5.3: the row-wise unique took most of the reading time on a large floor)
    xs = np.concatenate([cc + dx for dx in (0, 1) for dy in (0, 1)])
    ys = np.concatenate([rr + dy for dx in (0, 1) for dy in (0, 1)])
    if np.array_equal(xs, np.rint(xs)) and np.array_equal(ys, np.rint(ys)):
        x0, y0 = int(xs.min()), int(ys.min())
        xi, yi = xs.astype(np.int64) - x0, ys.astype(np.int64) - y0
        m = int(yi.max()) + 1
        key = np.unique(xi * m + yi)
        pts = np.stack([(key // m + x0).astype(float), (key % m + y0).astype(float)], 1)
    else:
        pts = np.unique(np.stack([xs, ys], 1), axis=0)
    hull = pts[ConvexHull(pts).vertices]               # cell corners always span an area: never degenerate
    best = None
    for i in range(len(hull)):
        e = hull[(i + 1) % len(hull)] - hull[i]
        n = float(np.hypot(*e))
        if n < 1e-12:
            continue
        u = e / n
        a = hull @ u
        b = hull @ np.array([-u[1], u[0]])
        w, h = float(a.max() - a.min()), float(b.max() - b.min())
        if best is None or w * h < best[0] - 1e-9:
            best = (w * h, max(w, h), min(w, h))
    return (best[1], best[2]) if best else (0.0, 0.0)


def unrecognised_names(texts, cfg=None):
    """B1: the names among ``texts`` when none of the texts is read by a vocabulary or decided (engineer or agent):
    a list of the texts that look like names, or None when the region's naming is understood or carries no name
    (codes, numbers and areas only)."""
    cfg = cfg or conventions()
    names = []
    for t in texts:
        txt = t.text.replace("\n", " ")
        if _norm(txt) in LABEL_OVERRIDES or label_class(txt, cfg) != "unknown":
            return None
        if looks_like_name(txt):
            names.append(txt.strip())
    return sorted(set(names)) or None


def note_bedded_shape_circulation(spaces, demands):
    """B1: write on each region read as circulation by its shape alone the positions kept open in it because their
    patient role is confirmed (the demand registry decides that, see demand._make). Notes only: the region keeps its
    kind, so routing is unchanged. Returns the number of regions noted."""
    held = {}
    for x in demands:
        if any(str(r).startswith(BEDDED_NOT_CIRCULATION) for r in x.reasons):
            held.setdefault((x.floor, x.region), []).append(x.id)
    for (fid, rid), ids in sorted(held.items()):
        reg = spaces[fid].regions[rid]
        reg.notes = [n for n in reg.notes if not str(n).startswith(BEDDED_NOT_CIRCULATION)]
        reg.notes.append(f"{BEDDED_NOT_CIRCULATION} {', '.join(sorted(ids))} (confirmed patient role) stand in it: its "
                         "corridor-like shape alone does not settle what it is; it stays circulation for routing and the "
                         "engineer is asked about it as an unnamed room")
    return len(held)


def shaft_label_items(spaces, f=None):
    """engine 4.0: one plan item per region whose shaft label was overruled (see classify): floor, region, label and
    area, for the engineer to confirm that the region is not a shaft. task M: also one per small region kept as a
    shaft although it carries other evidence (a circulation or department text, the corridor shape), so that the
    rule's decision is visible. task M review I3: with the drawing scale ``f`` each item carries its floor and place
    (``where_m``, the region centroid in metres) so it is marked on the output drawing. Sorted by floor and region id."""
    items = []
    for fid in sorted(spaces):
        regs = spaces[fid].regions
        for rid in sorted(regs, key=lambda k: (len(k), k)):
            r = regs[rid]
            c = getattr(r, "centroid", None)
            place = {"floor": fid, "where_m": [round(c[0] * f, 2), round(c[1] * f, 2)]} if f and c is not None else {}
            note = next((n for n in getattr(r, "notes", None) or [] if n.startswith(SHAFT_OVERRULED)), None)
            kept = next((n for n in getattr(r, "notes", None) or [] if n.startswith(SHAFT_KEPT)), None)
            if note:
                items.append({"id": f"P-SHAFTLABEL-{fid}-{rid}", "decision": "region labelled as a shaft but larger than a shaft",
                              "proposal": f"floor {fid}, region {rid}: " + note[len(SHAFT_OVERRULED):].strip()
                                          + ". Pipes may pass through it; if it is a shaft, answer the region as prohibited (no pipes) and run again.", **place})
            elif kept:
                items.append({"id": f"P-SHAFTLABEL-{fid}-{rid}", "decision": "region labelled as a shaft and as another kind: kept as a shaft",
                              "proposal": f"floor {fid}, region {rid}: " + kept[len(SHAFT_KEPT):].strip()
                                          + ". No pipe passes through it; if it is not a shaft, answer the region with its kind and run again.", **place})
    return items


def _override_kind(texts):
    for t in texts:
        v = LABEL_OVERRIDES.get(_norm(t.text))
        if v in ("circulation", "prohibited"):
            return v
    return None


def _norm(s):
    return re.sub(r"\W+", " ", s.upper()).strip()


def _far(ts, f, d_m=4.0):
    """Two identical names more than d_m apart in one region are two rooms (typical of repeated bed rooms)."""
    return any(math.hypot(a.x - b.x, a.y - b.y) * f > d_m for a in ts for b in ts)


def line_of_sight(space: FloorSpace, a, b):
    """True when the straight raster line from a to b crosses no barrier cell (end cells excluded). B1: the walk
    moves one cell at a time, sometimes diagonally; a diagonal step between two barrier cells (the corner pair
    of a wall drawn at an angle, rasterised as a staircase) is a crossing too. Before, the walk slipped through such
    corners, so a label across an oblique wall was seen on a turned drawing and not on the upright one."""
    (r0, c0), (r1, c1) = space.cell_of(*a), space.cell_of(*b)
    n = max(abs(r1 - r0), abs(c1 - c0), 1)
    ny, nx = space.shape
    bar = lambda r, c: 0 <= r < ny and 0 <= c < nx and bool(space.barrier[r, c])
    pr, pc = r0, c0
    for i in range(1, n + 1):
        r = round(r0 + (r1 - r0) * i / n); c = round(c0 + (c1 - c0) * i / n)
        if i < n and bar(r, c):
            return False
        if r != pr and c != pc and bar(pr, c) and bar(r, pc):
            return False
        pr, pc = r, c
    return True


def associate(space: FloorSpace, x, y, f, max_m=8.0):
    """Room association of a point: (region or None, containment, label text or None)."""
    reg = space.region_at(x, y)
    if reg is not None and reg.labels:
        return reg, "verified_region", reg.labels[0][1]
    best = None
    for t in space.room_texts:
        dd = math.hypot(t.x - x, t.y - y) * f
        if dd <= max_m and (best is None or dd < best[0]) and line_of_sight(space, (x, y), (t.x, t.y)):
            best = (dd, t)
    if best is not None:
        return reg, "line_of_sight", best[1].text.replace("\n", " ")
    return reg, "unresolved", None
