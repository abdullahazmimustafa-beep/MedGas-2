"""Stage cache of a project (engine 5.1, owner's requirement of 2026-12-11 22:13): keep what a round of answers did not
change, recompute only what it can affect. Correctness first: a stage is reused only when every input it reads is
identical.

    sc = StageCache(cache_dir, drawing, project)        # None-safe: StageCache.off() when there is no cache folder
    key = sc.key("routing", floor=..., inputs...)        # sha256 of the canonical inputs, with engine version and drawing
    hit = sc.get("routing", key)                         # the stored payload, or None
    sc.put("routing", key, payload)

Where: ``<cache_dir>/stages/<stage>/<key>.pkl`` (the project's cache folder, never the bundle). Every key holds the
engine version (VERSION file and this module's FORMAT) and the drawing's sha256, so nothing is reused across engine
versions or a changed drawing. Keys are made from a canonical serialisation (``stable``): dicts sorted, floats by
``repr``, numpy arrays by dtype, shape and bytes, dataclasses by their fields, sets sorted. A payload that cannot be read
is a miss. ``report()`` says which stages were reused and which recomputed, in the run's order.

Stages and what they read (the rest of the answers cannot change them):
  reading      the drawing, the unit, the project settings of the reading (frames, floor parts, region, symbol and
               label answers, door swings, drawn pipes), the agent's decision cache (room names)
  recognition  the drawing only (legend recognition of every block)
  visual       the reading, the provider and its reply cache (understand/visual.py)
  picture      one card picture: the card, the floor's current raster (after confirmed polygons and doors)
  routing/<F>  one floor: the reading's key, the answers of every floor-independent part (blocks, rooms, capacity, places,
               frames, floor parts, drawn pipes), and the floor's own planned zones, riser, source, demands, raster,
               corridor masks, the gases of the whole run and the routing preferences
  tail         calculation, export, validation, independent verification: the whole plan and network, the rule book
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import pickle
import tempfile
from pathlib import Path

import numpy as np

FORMAT = "medgas-stage-cache/1"
GLOBAL_ANSWERS = ("legend_blocks", "room_blocks", "unit_capacity", "unit_places", "frames", "floor_parts", "drawn_pipes")
# what the reading itself reads from the project (understand/engine.py); the legend answers are read later
READING_KEYS = ("unit", "door_swings", "drawn_pipes_out", "frame_answers", "floor_part_answers", "room_label_departments",
                "region_overrides", "family_decisions", "max_opening_m", "programme", "hospital_beds", "label")


def stable(obj):
    """A canonical, deterministic form of ``obj`` for hashing."""
    if isinstance(obj, dict):
        return {"__d": [[stable(k), stable(v)] for k, v in sorted(obj.items(), key=lambda kv: repr(kv[0]))]}
    if isinstance(obj, (list, tuple)):
        return [stable(x) for x in obj]
    if isinstance(obj, (set, frozenset)):
        return {"__s": sorted(repr(stable(x)) for x in obj)}
    if isinstance(obj, np.ndarray):
        a = np.ascontiguousarray(obj)
        return {"__a": [str(a.dtype), list(a.shape), hashlib.sha256(a.tobytes()).hexdigest()]}
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return {"__f": repr(float(obj))}
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {"__c": type(obj).__name__, "f": stable({f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)})}
    if isinstance(obj, (str, int, bool)) or obj is None:
        return obj
    if hasattr(obj, "__dict__"):
        return {"__o": type(obj).__name__, "f": stable(vars(obj))}
    return repr(obj)


def digest(obj):
    return hashlib.sha256(json.dumps(stable(obj), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


_IDENTITY = None


def engine_identity():
    """The engine's VERSION and a digest of its own code and settings (including the prompt and legend assets): a stored
    stage is never reused by another engine, not even a rebuilt one of the same version number."""
    global _IDENTITY
    if _IDENTITY is None:
        pkg = Path(__file__).resolve().parent
        h = hashlib.sha256()
        for p in sorted(pkg.rglob("*")):
            if p.is_file() and p.suffix in (".py", ".json", ".md", ".dxf") and "__pycache__" not in p.parts:
                h.update(p.relative_to(pkg).as_posix().encode()); h.update(p.read_bytes())
        ver = (pkg.parent / "VERSION").read_text().strip() if (pkg.parent / "VERSION").exists() else "?"
        _IDENTITY = f"{ver}+{h.hexdigest()[:16]}"
    return _IDENTITY


def space_digest(sp):
    """The raster of one floor as the routing reads it (labels, walls, structure, inside, region kinds and labels)."""
    return digest({"labels": sp.labels, "barrier": sp.barrier, "structure": sp.structure, "inside": sp.inside,
                   "origin": sp.origin, "cell": sp.cell,
                   "regions": {k: [r.kind, r.labels, r.department, r.area_m2, r.centroid, r.bbox, r.notes] for k, r in sp.regions.items()}})


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_pickle(path, value):
    """Replace a completed cache entry atomically, even if another run is writing the same key."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as fh:
        tmp = Path(fh.name)
        try:
            pickle.dump(value, fh, protocol=pickle.HIGHEST_PROTOCOL)
            fh.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class StageCache:
    def __init__(self, cache_dir, drawing, engine_version):
        self.root = Path(cache_dir) / "stages" if cache_dir else None
        self.drawing_sha = file_sha(drawing) if (cache_dir and drawing) else None
        self.engine = engine_version
        self.log = []

    @classmethod
    def off(cls):
        return cls(None, None, None)

    @property
    def on(self):
        return self.root is not None

    def key(self, stage_name, /, **inputs):
        return digest({"format": FORMAT, "engine": self.engine, "drawing": self.drawing_sha, "stage": stage_name, "inputs": inputs})

    def _path(self, stage, key):
        return self.root / stage.replace("/", "_") / f"{key}.pkl"

    def get(self, stage, key):
        if not self.on:
            self.log.append((stage, "recomputed"))
            return None
        p = self._path(stage, key)
        if p.exists():
            try:
                with open(p, "rb") as fh:
                    got = pickle.load(fh)
                self.log.append((stage, "reused"))
                return got
            except Exception:                         # noqa: BLE001 - an unreadable entry is a miss, never an error
                pass
        self.log.append((stage, "recomputed"))
        return None

    def put(self, stage, key, payload):
        if not self.on:
            return
        write_pickle(self._path(stage, key), payload)

    def report(self):
        """{"reused": [stage], "recomputed": [stage]} (a stage asked several times, e.g. pictures, is counted)."""
        out = {"reused": [], "recomputed": [], "counts": {}}
        for stage, how in self.log:
            name = stage if stage.startswith("routing") else stage.split(":")[0]
            c = out["counts"].setdefault(name, {"reused": 0, "recomputed": 0})
            c[how] += 1
        for name, c in out["counts"].items():
            if c["recomputed"] == 0:
                out["reused"].append(name)
            else:
                out["recomputed"].append(name)
        out["on"] = self.on
        return out


def read_files(folder, names):
    folder = Path(folder)
    return {n: (folder / n).read_bytes() for n in names if (folder / n).exists()}


def write_files(folder, files):
    folder = Path(folder)
    for n, b in files.items():
        p = folder / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
