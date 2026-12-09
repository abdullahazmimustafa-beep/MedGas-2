"""Reader of the takeoff bundle: a drawing with its gas pipes drawn in full -> units, valve boxes, per-gas networks.

    model = reader.read("drawing.dxf", unit_m=0.001)      # units, boxes, groups, issues (never writes the drawing)
    nets = reader.pipes.networks(model)                    # per gas: nodes, edges, source, risers, labels, review
"""
from . import dump, geom, gread, groups, layers, net, pipes  # noqa: F401
from .gread import NoPipesError, UnitSanityError  # noqa: F401


def read(dxf_path, unit_m, answers=None, confirm_unit=False, learned=None, dumped=None):
    """Read one drawing. ``unit_m``: metres per drawing unit, chosen by the engineer (always given, never guessed).
    ``answers``: the engineer's confirmations (layers, conflicts, symbols, sources ...); unconfirmed layers are not
    calculated. ``learned``: path or data of the learned-symbols file (default: the bundle's, empty).
    Raises UnitSanityError when the unit makes the plan sheets smaller or larger than a building."""
    from .. import config as C
    answers = answers or {}
    vocab = C.vocabulary(learned, answers.get("symbols"))
    dumped = dumped or dump.dump(str(dxf_path))
    model = gread.read(dumped, unit_m, confirm_unit=confirm_unit, answers=answers, vocab=vocab)
    model["loaded_via"] = dumped["loaded_via"]
    model["_mleaders"] = dumped["mleaders"]
    model["_texts"] = [e for e in dumped["ents"] if e["t"] in ("TEXT", "MTEXT") and e.get("s") and any(ch.isdigit() for ch in e["s"])]
    drafted = groups.draft(model, dumped["ents"], vocab, answers)
    model["groups"] = drafted["groups"]
    model["unassigned_units"] = drafted["unassigned_units"]
    model["group_review"] = drafted["review"]
    model["symbol_accounting"] = gread.account_symbols(model)
    return model


def propose_layers(dxf_path, unit_m, learned=None, dumped=None):
    """The layer table to confirm: {layer: proposal with gas, diameter_mm, evidence, confidence, candidate}."""
    return read(dxf_path, unit_m, answers={}, learned=learned, dumped=dumped)["layers"]


def public(model):
    """The model without its in-memory working data (keys starting with an underscore, sheet segment indexes)."""
    out = {k: v for k, v in model.items() if not k.startswith("_")}
    out["sheets"] = [{k: v for k, v in sh.items() if k != "seg_idx"} for sh in model["sheets"]]
    return out
