"""Engine 5.0, milestone A: run the legend mode on a pipe-free drawing, without answers and with recommended answers,
and print one report block (regression runs; outputs stay outside the repository).

    python tools/run_real_e5.py NAME DRAWING.dxf UNIT OUT_DIR CACHE_DIR
"""
import json
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(name, path, unit, out, cache):
    from medgas_architect.understand.engine import understand, load_state
    from medgas_architect import legend_mode as LM
    from medgas_architect.plan import proposals as PR
    from medgas_architect.pipeline import run
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    L = [f"== {name} ({Path(path).name}, unit {unit}) =="]
    project = {"door_swings": True}
    t = time.time()
    model = understand(path, out, unit=unit, project=project, cache_dir=cache, maps=False)
    state = load_state(out)
    t_und = time.time() - t
    fr = model["frames"]
    v = Counter(r["verdict"] for r in fr["rectangles"])
    floors = [fl for fl in state["floors"] if not fl.auxiliary]
    L.append(f"understand: {t_und:.0f} s; floors read: {len(floors)} ({', '.join(fl.name for fl in floors)[:200]})")
    L.append(f"frames: {v.get('frame', 0)} removed ({fr['removed_segments']} segments), {v.get('uncertain', 0)} uncertain (asked); "
             f"far-off entities ignored: {fr['far_off']['ignored']}")
    t = time.time()
    rec = LM._recognise(path, state["f"])
    (out / "no-answers").mkdir(exist_ok=True)
    st0 = LM.run_stage(path, out / "no-answers", state, model, project, recognised=rec)
    t_stage = time.time() - t
    s0 = st0["stage"]
    L.append(f"legend blocks already drawn: {s0['recognised']['recognised']} of {s0['recognised']['inserts']} small inserts "
             f"({s0['recognised']['by_evidence']}); look-alike questions: {s0['recognised']['questions']}")
    cor = s0["corridors"]
    n_c = sum(len(c["proposed"]) for c in cor.values()); n_p = sum(len(c["possible"]) for c in cor.values())
    area = sum(c["area_m2"] for c in cor.values())
    acc = Counter()
    for c in cor.values():
        acc.update(c["access"])
    L.append(f"NO ANSWERS ({t_stage:.0f} s incl. recognition): stops at the questions, nothing routed. "
             f"corridors proposed: {n_c} regions, {area:.0f} m2 (+{n_p} possible); openings found: {sum(c['openings'] for c in cor.values())}")
    L.append(f"  regions by access (against the proposed corridors): {dict(sorted(acc.items()))}")
    L.append(f"  rooms whose text reads as a legend room kind: {s0['rooms_with_a_legend_kind']}; "
             f"by kind: {dict(sorted(Counter(r['room_kind'] for r in st0['R']['rooms']).items()))}")
    L.append(f"  questions: {s0['questions']['cards']} {s0['questions']['by_kind']} (without a suggestion: {s0['questions']['without_suggestion']})")
    L.append(f"  items: {dict(Counter(i['code'] for i in s0['items']))}")
    # recommended answers: every card as the engine suggests (a test harness, not the engineer)
    t = time.time()
    ans = {}
    rule = LM._pendant_rule(project)
    for _ in range(8):
        R = PR.propose(state, rec, ans, frames=model.get("frames"), pendant_rule=rule)
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            break
        ans = more
    ans["_recommended"] = True
    (out / "recommended-answers.json").write_text(json.dumps({"format": "medgas-answers/1.0", "legend": ans}, indent=1, default=str))
    L.append(f"RECOMMENDED ANSWERS (settled in {time.time() - t:.0f} s): blocks proposed by kind: "
             f"{dict(sorted(Counter(u['block'] for u in R['proposed_units']).items()))}")
    L.append(f"  units accepted: {len(R['units'])} ({dict(Counter('assumed place' if u['assumed'] else u['basis'] for u in R['units']))}); "
             f"rooms by access now: {dict(sorted(Counter(a['state'] for an in R['analysis'].values() for a in an['access'].values()).items()))}")
    L.append(f"  valve boxes: {sum(1 for b in R['valve_boxes'] if b['accepted'])} accepted of {len(R['valve_boxes'])}; risers: {len(R['risers'])} floor(s); "
             f"questions still open: {dict(Counter(c['kind'] for c in R['cards']))}; items: {dict(Counter(i['code'] for i in R['items']))}")
    t = time.time()
    try:
        r = run(path, out, unit=unit, project=dict(project, legend_answers=ans, question_pictures=False), maps=False, resume_from="plan", legend=True, cache_dir=cache)
    except Exception as ex:
        L.append(f"  ROUTED RUN FAILED after {time.time() - t:.0f} s: {type(ex).__name__}: {ex}")
        (out / "error.txt").write_text(traceback.format_exc())
        print("\n".join(L)); return
    t_run = time.time() - t
    if r.get("stopped"):
        L.append(f"  routed run ({t_run:.0f} s): {r['stopped']['reason'][:400]}")
    else:
        comp = r["legend"]["completeness"]
        why = Counter(i["reason"][:110] for i in comp["items"] if i.get("code") == "C-UNIT")
        L.append(f"  routed run ({t_run:.0f} s): {r['legend']['headline']}")
        L.append(f"  units routed: {comp['complete']} of {comp['units']}; unreachable or incomplete: {comp['units'] - comp['complete']}")
        for k, n in why.most_common(8):
            L.append(f"    {n} x {k}")
        ex = r["legend"]["export"] or {}
        L.append(f"  labels: {ex.get('labels')}; height: {(ex.get('label_height') or {}).get('basis')}")
        L.append(f"  independent check: {r['independent']['verdict']}; wall crossings {r['independent']['summary'].get('G7_wall_crossing')}; "
                 f"run items: {dict(Counter(i.get('code') for i in r['check']['items']))}")
    L.append(f"total: {t_und + t_stage + t_run:.0f} s")
    print("\n".join(L))


if __name__ == "__main__":
    main(*sys.argv[1:6])
