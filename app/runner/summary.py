"""The application's result record of a run folder, read from the files the engine wrote there: the same fields
the engine's own entry point returns for a first run, so every stage shows the same card."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def _json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def result_from_out(out):
    out = Path(out)
    V = (_json(out / "validation.json") or {}).get("summary") or {}
    N = _json(out / "network.json") or {"floors": {}}
    P = _json(out / "plan.json") or {}
    rules = (_json(out / "rules-report.json") or {}).get("results") or []
    count = Counter(x["status"] for x in rules)
    chk = _json(out / "check-items.json")                 # engine 4.0 task M: the run's own invariant check
    if isinstance(chk, dict) and "not_routed" in chk:
        not_routed = chk["not_routed"]
    else:
        not_routed = [{"id": x.get("demand"), "floor": x.get("floor"), "reason": x.get("reason")}
                      for fid in sorted(N["floors"]) for x in N["floors"][fid].get("failures", []) if x.get("demand")]
    chk = chk if isinstance(chk, dict) else {}
    routed, _, marked = str(V.get("connection_rate", "0/0")).partition("/")
    dxf = sorted(out.glob("*-MGA.dxf")); xlsx = sorted(out.glob("*-MGA.xlsx"))
    res = {"status": "done" if dxf and xlsx and V else "error",
           "files": {"dxf": str(dxf[0]) if dxf else None, "xlsx": str(xlsx[0]) if xlsx else None},
           "outlets": {"routed": int(routed or 0), "marked": int(marked or 0), "not_routed": not_routed,
                       "states": chk.get("state_counts")},
           "rules": dict({k: count.get(k, 0) for k in ("PASS", "FAIL", "REVIEW", "UNVERIFIED", "NOT CHECKED", "NOT CHECKABLE")},
                         attention=[{"id": x["id"], "status": x["status"], "statement": x["statement"], "measured": str(x.get("measured"))}
                                    for x in rules if x["status"] in ("FAIL", "REVIEW", "UNVERIFIED")]),
           "for_engineer": [dict({"id": u["id"], "question": u.get("decision"), "note": u.get("proposal")},
                                 **{k: u[k] for k in ("floor", "where_m") if u.get(k) is not None}) for u in P.get("unresolved", [])]
                           + list(chk.get("items") or []),
           "pressure_within_limit": V.get("pressure_within_limit"),
           "agent": {"used": False, "calls": 0, "pending_requests": 0}}
    n_fail = count.get("FAIL", 0)
    n_items = len(not_routed) + len(res["for_engineer"])
    res["message"] = (f"Done with {n_items} items to check: {routed} of {marked} marked outlets routed; {n_fail} engineer rules failed, "
                      f"{count.get('REVIEW', 0) + count.get('UNVERIFIED', 0)} need review; {len(res['for_engineer'])} open items for the engineer."
                      if res["status"] == "done" else "the stage finished without a complete run folder")
    return res
