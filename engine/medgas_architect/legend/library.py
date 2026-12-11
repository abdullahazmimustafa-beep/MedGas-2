"""The legend library: legend.json (built by tools/build_legend.py from the engineer's legend drawing) and the room
vocabulary rooms.json. Read-only product data; nothing here belongs to a hospital."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).resolve().parent
GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]


def _plain(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def fold(s):
    return _plain(s).upper()


@lru_cache(maxsize=None)
def rooms_config():
    return json.loads((DIR / "rooms.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _room_rx(key):
    cfg = rooms_config()
    return [(k["id"], re.compile("|".join(f"(?:{_plain(w)})" for w in k["words"]), re.I)) for k in cfg["kinds"]]


def kind_of_text(text, cfg=None):
    """The room kind (rooms.json id) a room text names, or None. Case and accents ignored; first kind in file order."""
    t = fold(re.sub(r"\s+", " ", str(text or "")))
    for kid, rx in _room_rx("x"):
        if rx.search(t):
            return kid
    return None


def department_of_kind(kind):
    return next((k["department"] for k in rooms_config()["kinds"] if k["id"] == kind), None)


def norm_name(name):
    """Block name for the 'normalised name' evidence: exporter ids and suffixes stripped, letters and digits only."""
    from ..understand.extract import family_of
    return re.sub(r"[^A-Z0-9]", "", family_of(str(name or "")).upper())


class Legend:
    def __init__(self, data):
        self.data = data
        self.blocks = data["blocks"]
        self.by_name = {b["name"]: b for b in self.blocks}
        self.by_norm = {}
        for b in self.blocks:
            self.by_norm.setdefault(norm_name(b["name"]), []).append(b)
        # old names of the same blocks, from the legend file itself (tools/build_legend.py find_aliases): exact, then normalised
        self.by_alias, self.by_alias_norm = {}, {}
        for b in self.blocks:
            for a in b.get("aliases") or []:
                self.by_alias.setdefault(a, []).append(b)
                self.by_alias_norm.setdefault(norm_name(a), []).append(b)
        for a, names in (data.get("ambiguous_aliases") or {}).items():
            self.by_alias[a] = [self.by_name[n] for n in names if n in self.by_name]
            self.by_alias_norm.setdefault(norm_name(a), []).extend(self.by_alias[a])
        self.unit_m = data["units"]["metres_per_unit"]
        self.max_primitives = max(sum(b["fingerprint"]["types"].values()) for b in self.blocks)

    def aliased(self, name):
        """The standard blocks an old name stands for ([] when it is no old name): the exact old name, else its
        normalised form; a standard block's own normalised name is never an alias."""
        if name in self.by_alias:
            return list(self.by_alias[name])
        n = norm_name(name)
        if n in self.by_norm:
            return []
        seen, out = set(), []
        for b in self.by_alias_norm.get(n, []):
            if b["name"] not in seen:
                seen.add(b["name"]); out.append(b)
        return out

    def units_for_room_kind(self, kind):
        """Terminal-unit blocks whose description row names the room kind, in legend order."""
        return [b for b in self.blocks if b["role"] == "terminal_unit" and kind in b["room_kinds"]]

    def valve_boxes_for(self, gases):
        """(exact, larger): valve boxes whose gases equal the set, and the smallest boxes that hold all of them."""
        want = set(gases)
        boxes = [b for b in self.blocks if b["role"] == "valve_box" and b["services"]]
        exact = [b for b in boxes if set(b["gases"]) == want]
        larger = sorted((b for b in boxes if set(b["gases"]) > want), key=lambda b: (len(b["gases"]), b["name"]))
        if larger:
            larger = [b for b in larger if len(b["gases"]) == len(larger[0]["gases"])]
        return exact, larger


@lru_cache(maxsize=None)
def load(path=None):
    return Legend(json.loads(Path(path or DIR / "legend.json").read_text(encoding="utf-8")))


def dxf_path():
    return DIR / "legend.dxf"
