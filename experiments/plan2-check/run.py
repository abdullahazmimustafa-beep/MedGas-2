"""Plan 2 task 7 (trimmed): real drawings through the app's runner, determinism, regression.

Every stage runs through app/runner/job.py with a spec built the way app/main.js builds it, and the stages follow
app/lib/chain.js (check -> reading questions -> draw -> crossing questions -> draw again). The "lazy engineer" answers
each question card the way the app's questions page would when he presses only the pre-selected choices: a card that
offers "all as suggested" gets it, a card with a suggestion but without that button gets its suggested answer per
subject, and a card without any suggestion is left at its stated default ("not sure"). The merge itself is done by the
app's own code (app/lib/answers.js mergeAnswers / forEngine) through node.

No agent key is used: ANTHROPIC_API_KEY and MEDGAS_AGENT_MODEL are removed from the child environment and every spec
says agent "none". When a file of agent replies saved by an earlier trial is given (--decisions), it is placed as the
reading questions run's own answer cache (<out>/agent-decisions.json, the file the engine's Exchange replays from)
before that run starts; the draws then replay it through the runner's "decisions_from" like the app does.

Every step writes into <work>/<step>/ and is skipped when its out/job-result.json already has a final status, so an
interrupted run resumes where it stopped.

    python run.py install  --repo R --bundles B
    python run.py chain    --repo R --bundles B --drawing D --unit mm|cm|m --work W [--decisions F ...] [--version 4.0]
    python run.py compare  --runs W1 W2 W3 [--json OUT]             determinism of the last draw of each chain
    python run.py regress  --repo R --bundles B --drawing D --unit m --work W [--json OUT]
    python run.py metrics  --work W [--json OUT]                     the metrics of one finished chain
    python run.py all      --repo R --bundles B --work W --drawing NAME:PATH:UNIT[:TRIAL_DIR] ... --repeat NAME
                           --sample PATH:UNIT                         steps 1-3 in one command (resumable)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

FINAL = {"done", "questions", "none", "checked", "stopped"}
STEPS = ("1-check", "2-reading", "3-draw", "4-crossing", "5-draw")
APP_VERSION = "plan2-check"

MERGE_JS = r"""
const AN = require(process.argv[1]);
let buf = '';
process.stdin.on('data', (d) => { buf += d; });
process.stdin.on('end', () => {
  const inp = JSON.parse(buf);
  let a = inp.answers || AN.emptyAnswers();
  const log = [];
  for (const card of inp.cards) {
    const offersAll = (card.answers || []).some((x) => x.value === AN.ALL_AS_SUGGESTED) && !!card.suggestion;
    const sug = (card.suggestion && card.suggestion.answers) || {};
    const offered = new Set((card.answers || []).map((x) => x.value));
    let choice;
    if (offersAll) choice = { action: 'all_as_suggested' };
    else {
      const values = {};
      for (const s of card.subjects || []) if (sug[s.key] !== undefined && offered.has(sug[s.key]) && sug[s.key] !== AN.ALL_AS_SUGGESTED) values[s.key] = sug[s.key];
      choice = Object.keys(values).length ? { action: 'set', values } : { action: 'not_sure' };
    }
    a = AN.mergeAnswers(a, card, choice);
    log.push({ card: card.id, kind: card.kind, action: choice.action, subjects: (card.subjects || []).length,
               suggested: Object.keys(sug).length });
  }
  const errs = AN.validateShape(a);
  process.stdout.write(JSON.stringify({ answers: a, forEngine: AN.forEngine(a), log, errors: errs }));
});
"""


# ---------------------------------------------------------------------------------------------------------------- helpers

def jread(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def jwrite(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def child_env():
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "MEDGAS_AGENT_MODEL")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def bundle_dir(bundles, version):
    return Path(bundles) / "medgas-architect" / version


def finished(step_dir):
    r = jread(Path(step_dir) / "out" / "job-result.json")
    return r if r and r.get("status") in FINAL else None


def run_step(repo, step_dir, spec):
    """One job through the app's runner; skipped when it already finished. Returns the result."""
    step_dir = Path(step_dir)
    done = finished(step_dir)
    if done:
        print(f"  skip {step_dir.name}: {done.get('status')}", flush=True)
        return done
    out = step_dir / "out"
    if out.exists():                                     # an interrupted run: start it again in a clean folder
        import shutil
        shutil.rmtree(out)
    spec = dict(spec, out=str(out))
    jwrite(step_dir / "spec.json", spec)
    seed = spec.pop("_seed_decisions", None)
    if seed:
        out.mkdir(parents=True, exist_ok=True)
        jwrite(out / "agent-decisions.json", seed)
        jwrite(step_dir / "spec.json", spec)
    print(f"  run  {step_dir.name} ({spec['kind']}{' ' + spec['stage'] if spec.get('stage') else ''}) ...", flush=True)
    t0 = time.monotonic()
    with open(step_dir / "engine.log", "w", encoding="utf-8") as log:
        p = subprocess.run([sys.executable, "-B", str(Path(repo) / "app" / "runner" / "job.py"), str(step_dir / "spec.json")],
                           stdout=log, stderr=subprocess.STDOUT, env=child_env())
    secs = time.monotonic() - t0
    res = jread(out / "job-result.json") or {"status": "error", "message": f"no job-result.json (exit {p.returncode})"}
    jwrite(step_dir / "timing.json", {"seconds": round(secs, 1), "exit": p.returncode})
    print(f"       {res.get('status')} in {secs:.0f} s: {str(res.get('message'))[:160]}", flush=True)
    return res


def lazy_answers(repo, answers, cards):
    js = Path(repo) / "app" / "lib" / "answers.js"
    p = subprocess.run(["node", "-e", MERGE_JS, str(js)], input=json.dumps({"answers": answers, "cards": cards}),
                       capture_output=True, text=True, check=True)
    r = json.loads(p.stdout)
    if r["errors"]:
        raise RuntimeError(f"answers file of the wrong shape: {r['errors']}")
    return r


def merge_decisions(files):
    out = {}
    for f in files or []:
        d = jread(f) or {}
        for k, v in d.items():
            if k == "_items":
                for kind, mem in v.items():
                    out.setdefault("_items", {}).setdefault(kind, {}).update(mem)
            else:
                out[k] = v
    return out or None


# ---------------------------------------------------------------------------------------------------------------- chain

def chain(repo, bundles, drawing, unit, work, version="4.0", decisions=None, beds=None):
    """check -> reading -> draw -> crossing -> draw, as app/lib/chain.js runs it on an engine that asks."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    bdir = bundle_dir(bundles, version)
    asks = (bdir / "medgas_architect" / "questions.py").is_file()
    project = {"answers": work / "answers.json", "cache": work / "cache", "geom": work / "geom"}
    base = {"bundle_dir": str(bdir), "helper_dir": None, "drawing": str(drawing), "unit": unit, "beds": beds, "agent": "none",
            "cache_dir": str(project["cache"]), "geom_dir": str(project["geom"]), "app_version": APP_VERSION}
    log = {"drawing": str(drawing), "unit": unit, "bundle": version, "asks": asks, "replay": bool(decisions), "steps": {}, "stop": None}

    def spec(step, kind, **k):
        s = dict(base, kind=kind, run_id=f"{work.name}-{step}", **k)
        if kind in ("draw", "questions") and project["answers"].exists():     # main.js: the run reads a copy without the notes
            copy = work / step / "answers.json"
            jwrite(copy, (jread(project["answers"]) and lazy_answers(repo, jread(project["answers"]), [])["forEngine"]))
            s["answers"] = str(copy)
        else:
            s["answers"] = None
        return s

    def answer(step, res):
        q = jread(work / step / "out" / "questions.json") or {}
        cards = q.get("cards") or []
        r = lazy_answers(repo, jread(project["answers"]), cards)
        jwrite(project["answers"], r["answers"])
        jwrite(work / step / "lazy-choices.json", r["log"])
        return r["log"]

    # 1 check
    r = run_step(repo, work / "1-check", spec("1-check", "check"))
    log["steps"]["1-check"] = r.get("status")
    ch = r.get("check") or {}
    if not (r.get("status") == "checked" and ch.get("ready") and not ch.get("stopped")):
        # chain.js stops here (check_fix). The lazy engineer does not fix the drawing: he presses Draw on the project page
        # ("draw with the exclusion", project.js: a chained draw), which on an engine that asks starts with the reading
        # questions (chain.js drawStart). A check that stopped (the drawing cannot be run) ends the chain.
        log["check_fix"] = True
        if r.get("status") != "checked" or ch.get("stopped"):
            log["stop"] = "check_stopped"
            jwrite(work / "chain.json", log)
            return log
    draw_from = None
    if asks:
        r = run_step(repo, work / "2-reading", dict(spec("2-reading", "questions", stage="reading", from_run=None, decisions_from=None),
                                                    _seed_decisions=decisions))
        log["steps"]["2-reading"] = r.get("status")
        if r.get("status") not in ("questions", "none"):
            log["stop"] = "failed"
            jwrite(work / "chain.json", log)
            return log
        if r.get("status") == "questions" and (r.get("cards") or 0) > 0 and not (work / "2-reading" / "lazy-choices.json").exists():
            answer("2-reading", r)
        draw_from = str(work / "2-reading" / "out")
    r = run_step(repo, work / "3-draw", spec("3-draw", "draw", decisions_from=draw_from))
    log["steps"]["3-draw"] = r.get("status")
    log["last_draw"] = "3-draw"
    if r.get("status") != "done" or not asks:
        log["stop"] = "failed" if r.get("status") != "done" else "end"
        jwrite(work / "chain.json", log)
        return log
    r = run_step(repo, work / "4-crossing", spec("4-crossing", "questions", stage="crossing", from_run=str(work / "3-draw" / "out"),
                                                 decisions_from=None))
    log["steps"]["4-crossing"] = r.get("status")
    if r.get("status") not in ("questions", "none"):
        log["stop"] = "failed"
    elif r.get("status") == "questions" and (r.get("cards") or 0) > 0:
        if not (work / "4-crossing" / "lazy-choices.json").exists():
            answer("4-crossing", r)
        r = run_step(repo, work / "5-draw", spec("5-draw", "draw", decisions_from=str(work / "4-crossing" / "out")))
        log["steps"]["5-draw"] = r.get("status")
        log["last_draw"] = "5-draw"
        log["stop"] = "end" if r.get("status") == "done" else "failed"
    else:
        log["stop"] = "end"                               # nothing to ask about the crossings: the first draw stands
    jwrite(work / "chain.json", log)
    return log


# ---------------------------------------------------------------------------------------------------------------- metrics

def mgcheck_markers(dxf):
    """Markers on layer MG-CHECK in an output DXF (each marker is one circle and one text)."""
    if not dxf or not Path(dxf).is_file():
        return None
    n = 0
    with open(dxf, "r", encoding="utf-8", errors="replace") as f:
        prev = None
        for line in f:
            s = line.strip()
            if prev == "8" and s == "MG-CHECK":
                n += 1
            prev = s
    return n // 2


def item_code(x):
    """The kind of a for_engineer item: its invariant code (I-*), else its id up to the second dash (P-RISER, E-NO_ZONE)."""
    if x.get("code"):
        return str(x["code"])
    return "-".join(str(x.get("id") or "?").split("-")[:2])


def draw_metrics(out):
    out = Path(out)
    res = jread(out / "job-result.json") or {}
    o = res.get("outlets") or {}
    calc = jread(out / "calculation.json") or {}
    iv = jread(out / "independent-verification.json") or {}
    summ = iv.get("summary") or {}
    lengths = {}
    for g, v in sorted((calc.get("gases") or {}).items()):
        rows = v.get("rows") or []
        lengths[g] = {"drawn_m": round(sum(r.get("drawn_m") or 0 for r in rows), 1), "design_m": round(sum(r.get("design_m") or 0 for r in rows), 1),
                      "sections": len(rows)}
    items = res.get("for_engineer") or []
    nr = o.get("not_routed") or []
    return {"status": res.get("status"), "mode": res.get("mode"), "message": res.get("message"),
            "routed": o.get("routed"), "planned": o.get("marked"), "states": o.get("states"),
            "not_routed": len(nr), "not_routed_reasons": dict(Counter(str(x.get("reason")) for x in nr).most_common(8)),
            "items": len(items), "items_by_code": dict(sorted(Counter(item_code(x) for x in items).items())),
            "items_by_level": dict(Counter(str(x.get("level") or "open") for x in items)),
            "markers": mgcheck_markers((res.get("files") or {}).get("dxf")),
            "walls": summ.get("G7_wall_crossing"), "structure": summ.get("G6_structure"),
            "exterior": summ.get("G1_exterior"), "prohibited": summ.get("G5_prohibited_room"),
            "iv_verdict": iv.get("verdict"), "pressure": res.get("pressure_within_limit"),
            "rules": {k: (res.get("rules") or {}).get(k) for k in ("PASS", "FAIL", "REVIEW", "UNVERIFIED")},
            "pipe": lengths, "agent": res.get("agent")}


def questions_metrics(step_dir):
    out = Path(step_dir) / "out"
    res = jread(out / "job-result.json") or {}
    q = jread(out / "questions.json") or {}
    u = jread(out / "understanding.json") or {}
    cards = q.get("cards") or []
    log = (u.get("agent") or {}).get("log") or []
    m = {"status": res.get("status"), "cards": res.get("cards"), "by_kind": (q.get("summary") or {}).get("by_kind"),
         "without_suggestion": (q.get("summary") or {}).get("without_suggestion"),
         "subjects": sum(len(c.get("subjects") or []) for c in cards),
         "positions_asked": sum(len((c.get("default") or {}).get("listed") or []) for c in cards),
         "registry": (u.get("registry_summary") or {}).get("by_status"), "metres_per_unit": u.get("metres_per_unit"),
         "unit_evidence": u.get("unit_evidence"),
         "agent_replayed_requests": sum(1 for x in log if x.get("source") == "cache"),
         "agent_replayed_items": {"families": len((u.get("agent") or {}).get("accepted_family_decisions") or {}),
                                  "room_labels": len((u.get("agent") or {}).get("accepted_room_label_decisions") or {})},
         "agent_pending": (res.get("agent") or {}).get("pending_requests"),
         "answered_again_items": len(res.get("for_engineer") or []) if res.get("for_engineer") is not None else None,
         "answered_again": [item_code(x) for x in res.get("for_engineer") or []]}
    ch = jread(Path(step_dir) / "lazy-choices.json")
    if ch:
        m["lazy"] = dict(Counter(x["action"] for x in ch))
    return m


def metrics(work):
    work = Path(work)
    log = jread(work / "chain.json") or {}
    m = {"chain": log, "time_s": {}}
    for s in STEPS:
        t = jread(work / s / "timing.json")
        if t:
            m["time_s"][s] = t["seconds"]
    c = jread(work / "1-check" / "out" / "job-result.json")
    if c:
        ch = c.get("check") or {}
        m["check"] = {"status": c.get("status"), "mode": ch.get("mode"), "ready": ch.get("ready"), "counts": ch.get("counts"),
                      "items": {i["code"]: i["n"] for i in ch.get("items") or []}, "message": c.get("message")}
    for s in ("2-reading", "4-crossing"):
        if (work / s / "out" / "job-result.json").exists():
            m[s] = questions_metrics(work / s)
    for s in ("3-draw", "5-draw"):
        if (work / s / "out" / "job-result.json").exists():
            m[s] = draw_metrics(work / s / "out")
    return m


# ---------------------------------------------------------------------------------------------------------------- compare

def first_diff(a, b, path="$", tol=0.0):
    """Path of the first difference between two JSON values (None when equal); keys in sorted order."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                return f"{path}.{k} (only in {'second' if k not in a else 'first'})"
            d = first_diff(a[k], b[k], f"{path}.{k}", tol)
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f"{path}[{i}]", tol)
            if d:
                return d
        return None if len(a) == len(b) else f"{path} (length {len(a)} vs {len(b)})"
    if isinstance(a, float) and isinstance(b, (int, float)) or isinstance(b, float) and isinstance(a, (int, float)):
        return None if (a == b or (math.isnan(a) and math.isnan(b)) or abs(a - b) <= tol) else f"{path}: {a!r} vs {b!r}"
    return None if a == b else f"{path}: {str(a)[:80]!r} vs {str(b)[:80]!r}"


def all_diffs(a, b, path="$", acc=None, limit=200):
    acc = [] if acc is None else acc
    if len(acc) >= limit:
        return acc
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                acc.append(f"{path}.{k} (only in {'second' if k not in a else 'first'})")
            else:
                all_diffs(a[k], b[k], f"{path}.{k}", acc, limit)
    elif isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            all_diffs(x, y, f"{path}[{i}]", acc, limit)
        if len(a) != len(b):
            acc.append(f"{path} (length {len(a)} vs {len(b)})")
    elif a != b:
        acc.append(f"{path}: {str(a)[:80]!r} vs {str(b)[:80]!r}")
    return acc


def norm_paths(obj, roots):
    s = json.dumps(obj, ensure_ascii=False)
    for r in roots:
        s = s.replace(json.dumps(str(r))[1:-1], "<RUN>")
    return json.loads(s)


STAMP_RUN_FIELDS = {"run_id", "date_utc"}


def workbook(path, roots):
    """{sheet: {cell: value}} with data_only values, plus formulas as text (cells without a cached value). The run's own
    folder is replaced by <RUN>; the stamp's run_id and date_utc rows are returned apart."""
    import openpyxl
    vals = openpyxl.load_workbook(path, data_only=True, read_only=True)
    forms = openpyxl.load_workbook(path, read_only=True)
    out, stamp = {}, {}
    for ws in vals.worksheets:
        cells = {}
        fws = forms[ws.title]
        for row, frow in zip(ws.iter_rows(), fws.iter_rows()):
            for c, fc in zip(row, frow):
                v = c.value
                if v is None and isinstance(fc.value, str) and fc.value.startswith("="):
                    v = "FORMULA " + fc.value
                if v is None:
                    continue
                if isinstance(v, str):
                    for r in roots:
                        v = v.replace(str(r), "<RUN>")
                cells[c.coordinate] = v if isinstance(v, (int, float, str, bool)) else str(v)
        if ws.title == "MedGas Info":
            keys = {k: c for k, c in cells.items() if k.startswith("A")}
            for k, name in keys.items():
                if name in STAMP_RUN_FIELDS:
                    stamp[name] = cells.pop("B" + k[1:], None)
        out[ws.title] = cells
    return out, stamp


def compare(runs, as_json=None):
    rep = {"runs": [str(r) for r in runs], "files": {}}
    last = []
    for w in runs:
        log = jread(Path(w) / "chain.json") or {}
        last.append(Path(w) / (log.get("last_draw") or "3-draw") / "out")
    rep["last_draw"] = [str(x) for x in last]
    roots = [str(x) for x in last]
    for name in ("network.json", "calculation.json"):
        base = norm_paths(jread(last[0] / name), roots)
        rep["files"][name] = []
        for i, o in enumerate(last[1:], 2):
            other = norm_paths(jread(o / name), roots)
            rep["files"][name].append({"run": i, "first_diff": first_diff(base, other), "n_diffs": len(all_diffs(base, other))})
    xl = [next(iter(sorted(o.glob("*-MGA.xlsx"))), None) for o in last]
    wb0, st0 = workbook(xl[0], roots)
    rep["files"]["workbook"] = []
    rep["stamp_run_fields"] = [st0]
    for i, x in enumerate(xl[1:], 2):
        wbi, sti = workbook(x, roots)
        rep["stamp_run_fields"].append(sti)
        rep["files"]["workbook"].append({"run": i, "first_diff": first_diff(wb0, wbi), "n_diffs": len(all_diffs(wb0, wbi)),
                                         "cells": sum(len(v) for v in wb0.values())})
    # the questions each run asked and the answers it used
    for s, name in (("2-reading", "questions.json"), ("4-crossing", "questions.json")):
        docs = [norm_paths(jread(Path(w) / s / "out" / name), roots) for w in runs]
        rep["files"][f"{s}/{name}"] = [{"run": i, "first_diff": first_diff(docs[0], d)} for i, d in enumerate(docs[1:], 2)]
    ans = [jread(Path(w) / "answers.json") for w in runs]
    rep["files"]["answers.json"] = [{"run": i, "first_diff": first_diff(ans[0], a)} for i, a in enumerate(ans[1:], 2)]
    rep["identical"] = all(x["first_diff"] is None for v in rep["files"].values() for x in v)
    if as_json:
        jwrite(as_json, rep)
    return rep


# ---------------------------------------------------------------------------------------------------------------- regression

def regress(repo, bundles, drawing, unit, work, as_json=None):
    work = Path(work)
    old = chain(repo, bundles, drawing, unit, work / "v3.3", version="3.3")
    new = chain(repo, bundles, drawing, unit, work / "v4.0", version="4.0")
    o = work / "v3.3" / (old.get("last_draw") or "3-draw") / "out"
    n = work / "v4.0" / (new.get("last_draw") or "3-draw") / "out"
    roots = [str(o), str(n)]
    a, b = norm_paths(jread(o / "calculation.json"), roots), norm_paths(jread(n / "calculation.json"), roots)
    rq = jread(work / "v4.0" / "2-reading" / "out" / "questions.json") or {}
    rep = {"v3.3": str(o), "v4.0": str(n), "calc_first_diff": first_diff(a, b), "calc_diffs": all_diffs(a, b),
           "reading_cards": (rq.get("summary") or {}), "crossing": (jread(work / "v4.0" / "4-crossing" / "out" / "questions.json") or {}).get("summary"),
           "v3.3_metrics": draw_metrics(o), "v4.0_metrics": draw_metrics(n)}
    # the same comparison with the explanatory text of the method left out (a 4.0 text change is not a result change)
    a2, b2 = dict(a), dict(b)
    a2.pop("method", None), b2.pop("method", None)
    rep["calc_first_diff_without_method_text"] = first_diff(a2, b2)
    if as_json:
        jwrite(as_json, rep)
    return rep


# ---------------------------------------------------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("install"); p.add_argument("--repo", required=True); p.add_argument("--bundles", required=True)
    p = sub.add_parser("chain")
    for a in ("--repo", "--bundles", "--drawing", "--work"):
        p.add_argument(a, required=True)
    p.add_argument("--unit", required=True, choices=("mm", "cm", "m")); p.add_argument("--version", default="4.0")
    p.add_argument("--decisions", nargs="*"); p.add_argument("--beds", type=int)
    p = sub.add_parser("compare"); p.add_argument("--runs", nargs="+", required=True); p.add_argument("--json")
    p = sub.add_parser("regress")
    for a in ("--repo", "--bundles", "--drawing", "--work"):
        p.add_argument(a, required=True)
    p.add_argument("--unit", required=True, choices=("mm", "cm", "m")); p.add_argument("--json")
    p = sub.add_parser("metrics"); p.add_argument("--work", required=True); p.add_argument("--json")
    p = sub.add_parser("all", help="steps 1-3: every drawing once, the determinism drawing three times, the regression")
    p.add_argument("--repo", required=True); p.add_argument("--bundles", required=True); p.add_argument("--work", required=True)
    p.add_argument("--drawing", action="append", required=True, metavar="NAME:PATH:UNIT[:DECISIONS_DIR]",
                   help="a drawing of step 1; DECISIONS_DIR holds live/ and route/agent-decisions.json of an earlier trial")
    p.add_argument("--repeat", required=True, help="NAME of the drawing repeated three times (step 2)")
    p.add_argument("--sample", required=True, metavar="PATH:UNIT", help="the marked sample of the regression (step 3)")
    a = ap.parse_args(argv)
    if a.cmd == "install":
        for v in ("3.3", "4.0"):
            if not bundle_dir(a.bundles, v).is_dir():
                subprocess.run([sys.executable, str(Path(a.repo) / "app" / "runner" / "bundle.py"), "install",
                                str(Path(a.repo) / "bundles" / f"medgas-architect-v{v}.zip"), a.bundles], check=True)
        return 0
    if a.cmd == "chain":
        log = chain(a.repo, a.bundles, Path(a.drawing).resolve(), a.unit, a.work, a.version, merge_decisions(a.decisions), a.beds)
        jwrite(Path(a.work) / "metrics.json", metrics(a.work))
        print(json.dumps(log, indent=1))
        return 0
    if a.cmd == "compare":
        print(json.dumps(compare([Path(x) for x in a.runs], a.json), indent=1, ensure_ascii=False))
        return 0
    if a.cmd == "regress":
        r = regress(a.repo, a.bundles, Path(a.drawing).resolve(), a.unit, a.work, a.json)
        print(json.dumps({k: r[k] for k in ("calc_first_diff", "calc_first_diff_without_method_text", "reading_cards", "crossing")}, indent=1))
        return 0
    if a.cmd == "all":
        if not bundle_dir(a.bundles, "4.0").is_dir() or not bundle_dir(a.bundles, "3.3").is_dir():
            main(["install", "--repo", a.repo, "--bundles", a.bundles])
        work = Path(a.work)
        summary = {"drawings": {}}
        for d in a.drawing:
            name, path, unit, *dec = d.split(":")
            files = [str(Path(dec[0]) / s / "agent-decisions.json") for s in ("live", "route") if dec and (Path(dec[0]) / s / "agent-decisions.json").is_file()]
            runs = [work / name / f"run{i}" for i in (1, 2, 3)] if name == a.repeat else [work / name]
            for w in runs:
                chain(a.repo, a.bundles, Path(path).resolve(), unit, w, "4.0", merge_decisions(files))
                jwrite(w / "metrics.json", metrics(w))
            summary["drawings"][name] = {"unit": unit, "replayed_from": files, "metrics": str(runs[0] / "metrics.json")}
            if name == a.repeat:
                summary["determinism"] = compare(runs, work / name / "compare.json")["identical"]
        path, unit = a.sample.rsplit(":", 1)
        r = regress(a.repo, a.bundles, Path(path).resolve(), unit, work / "sample", work / "sample" / "regress.json")
        summary["regression_calc_first_diff_without_method_text"] = r["calc_first_diff_without_method_text"]
        summary["regression_reading_cards"] = r["reading_cards"]
        jwrite(work / "summary.json", summary)
        print(json.dumps(summary, indent=1, ensure_ascii=False))
        return 0
    if a.cmd == "metrics":
        m = metrics(a.work)
        if a.json:
            jwrite(a.json, m)
        print(json.dumps(m, indent=1, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    sys.exit(main())
