"""Entry point of the takeoff: read, calculate, ask, and write the outputs to a new folder.

    python -m medgas_takeoff.run DRAWING.dxf OUT_DIR UNIT_M [ANSWERS.json]

``run_takeoff(drawing, out_dir, unit, answers_file=None, log=print) -> dict`` with status
  * "stopped": nothing calculated (wrong unit, no pipes, output folder beside the drawing ...), with the reason;
  * "questions": calculated as far as the answers allow; questions block part of the result;
  * "done": no blocking question (information may remain).
Writes ``<drawing stem> - calculation.xlsx``, ``takeoff.json``, ``questions.json`` and ``pictures/`` in OUT_DIR. The
drawing is opened read-only; nothing is ever written beside it or into it. Same drawing, unit, answers and versions
give byte-identical takeoff.json, questions.json and pictures.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from . import VERSION
from . import answers as A
from . import config as C


MAX_PASSES = 12          # reading passes that apply answers; each pass applies answers to questions the previous pass asked


def _canon(x):
    if isinstance(x, float):
        return round(x, 12)
    if isinstance(x, dict):
        return {str(k): _canon(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_canon(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted((_canon(v) for v in x), key=repr)
    return x


def _dump(path, obj):
    Path(path).write_text(json.dumps(_canon(obj), sort_keys=True, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def run_takeoff(drawing, out_dir, unit, answers_file=None, log=print, learned=None, hospital_beds=None):
    from .api import use_engine
    use_engine()
    drawing, out = Path(drawing), Path(out_dir)
    if not drawing.is_file():
        return {"status": "stopped", "reason": "drawing not found: %s" % drawing}
    if out.resolve() == drawing.parent.resolve():
        return {"status": "stopped", "reason": "the output folder may not be the drawing's folder (nothing is written beside the input)"}
    sha = hashlib.sha256(drawing.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    import medgas_architect
    from medgas_architect.rules.book import DEFAULT_PATH
    rules_path = Path(DEFAULT_PATH)
    meta = {"drawing": drawing.name, "sha256": sha, "unit_m": float(unit), "bundle_version": VERSION,
            "engine_version": getattr(medgas_architect, "__version__", "unknown"),
            "rule_book": "%s (sha256 %s)" % (rules_path.name, hashlib.sha256(rules_path.read_bytes()).hexdigest()[:12]) if rules_path.exists() else "none",
            "answers_file": Path(answers_file).name if answers_file else None, "learned": Path(learned).name if learned else None}
    if hospital_beds is not None:
        if isinstance(hospital_beds, bool) or not isinstance(hospital_beds, int) or hospital_beds < 1:
            reason = "hospital_beds must be a positive integer or omitted"
            _dump(out / "takeoff.json", dict(meta, format="medgas-takeoff-result/1", status="stopped", reason=reason))
            return {"status": "stopped", "reason": reason}
    try:
        doc = A.load(answers_file)
    except (ValueError, OSError) as exc:
        reason = "invalid answers file: " + str(exc)
        _dump(out / "takeoff.json", dict(meta, format="medgas-takeoff-result/1", status="stopped", reason=reason))
        return {"status": "stopped", "reason": reason}
    given_all = doc.get("answers", {})
    from . import calc as CALC, excel_out, pictures, questions as Q, reader
    from .reader import dump as D
    log("reading %s" % drawing.name)
    dumped = D.dump(str(drawing))
    # an answer is applied only when this run asks its question and offers its value; answering some questions makes
    # others appear (the layer table first), so the run is repeated until no further answer applies (at most MAX_PASSES)
    accepted, refused = {}, {}
    for step in range(MAX_PASSES + 1):
        given = A.apply({"answers": accepted})
        if hospital_beds is not None:
            given["hospital_beds"] = hospital_beds
        try:
            model = reader.read(str(drawing), unit, answers=given, learned=learned, dumped=dumped)
        except (reader.UnitSanityError, reader.NoPipesError, ValueError) as ex:
            res = {"status": "stopped", "reason": "%s: %s" % (type(ex).__name__, ex)}
            if isinstance(ex, reader.UnitSanityError):
                res["units_that_pass"] = list(getattr(ex, "units_that_pass", []))
            _dump(out / "takeoff.json", dict(meta, format="medgas-takeoff-result/1", status="stopped",
                                             **{k: v for k, v in res.items() if k != "status"}))
            return res
        nets = reader.pipes.networks(model, given)
        calc = CALC.calculate(model, nets, given)
        top, rest = Q.build(model, nets, calc)
        asked = {q["id"]: q for q in top + rest}
        # Resolve structural choices before accepting replies tied to particular rows or pipe ends.
        # A later run can legitimately ask a narrower question, but an earlier reply cannot
        # authorize new targets. Preserve the original scope of a partial answer.
        new = {}
        for qid, ans in sorted(given_all.items()):
            if qid in accepted or qid not in asked:
                continue
            q = asked[qid]
            why = A.check_answer(q, ans, doc.get("sha256"), sha)
            if why:
                refused[qid] = why
                continue
            new[qid] = ans
        if not new or step == MAX_PASSES:
            break
        priority = min(A.priority(asked[qid]["kind"]) for qid in new)
        for qid, ans in new.items():
            q = asked[qid]
            if A.priority(q["kind"]) == priority:
                accepted[qid] = A.bind(q, ans)
                refused.pop(qid, None)
    log("questions: %d (+%d beyond the cap)" % (len(top), len(rest)))
    pictures.render(dumped, model, top, str(out))
    unapplied = [{"id": qid, "value": ans.get("value"), "reason": refused.get(qid) or "this run does not ask the question (it no longer exists, or it was never asked of this drawing)"}
                 for qid, ans in sorted(given_all.items()) if qid not in accepted]
    blocking = Q.blocking(top + rest)
    status = "questions" if blocking else "done"
    meta.update(status=status, answers_applied=len(accepted), answers_not_applied=len(unapplied), answers_not_applied_list=unapplied)
    # the two counts the app shows are the workbook's own: the questions that still block (shown and beyond the cap)
    # and the rows of the "Items to check" sheet
    if blocking:
        calc["status"] = calc["summary"]["status"] = "INCOMPLETE"
    calc["summary"]["questions_open"] = len(blocking)
    calc["summary"]["items_to_check_rows"] = len(excel_out.item_rows(model, calc, rest, meta))
    _dump(out / "questions.json", {"format": "medgas-takeoff-questions/1", "drawing": drawing.name, "sha256": sha,
                                   "questions": top, "items_to_check_questions": rest,
                                   # the answers this run was given (applied or not): an answer the run has seen settles
                                   # nothing on the questions page, so that page counts what the result counts
                                   "answers_seen": {qid: ans.get("value") for qid, ans in sorted(given_all.items())}})
    pub = reader.public(model)
    keep = ("scale", "scale_report", "sheets", "layers", "layer_questions", "gases", "groups", "unassigned_units", "symbol_accounting",
            "unknown_symbols", "conflicts", "blocked_gases", "issues", "group_review", "repairs", "repair_max_gap_m", "attachments", "near_ends", "loaded_via", "other_layers", "declared_units")
    _dump(out / "takeoff.json", {"format": "medgas-takeoff-result/1", "meta": meta, "status": status, "answers": doc.get("answers", {}),
                                 "answers_not_applied": unapplied, "calc": calc, "model": {k: pub.get(k) for k in keep}, "networks": nets})
    xlsx = out / ("%s - calculation.xlsx" % drawing.stem)
    excel_out.export(str(xlsx), model, nets, calc, top, rest, meta)
    log("%s: %s, %s" % (drawing.name, status, calc["status"]))
    return {"status": status, "result": calc["status"], "summary": calc["summary"], "questions": len(top), "beyond_cap": len(rest),
            "answers_not_applied": len(unapplied), "files": sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) not in (3, 4):
        raise SystemExit(__doc__)
    res = run_takeoff(argv[0], argv[1], float(argv[2]), argv[3] if len(argv) == 4 else None)
    print(json.dumps({k: v for k, v in res.items() if k != "files"}, indent=1))
    return 0 if res["status"] != "stopped" else 1


if __name__ == "__main__":
    raise SystemExit(main())
