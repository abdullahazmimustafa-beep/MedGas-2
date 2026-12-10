"""Engine 5.0, item 8: one label per section beside the pipe; no label over a label, a block or a pipe; omitted counted."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from medgas_architect.export import labels as LB           # noqa: E402


def overlap(a, b, eps=1e-9):
    return a[0] < b[2] - eps and b[0] < a[2] - eps and a[1] < b[3] - eps and b[1] < a[3] - eps


def sections(n=6, gap=0.5):
    """Parallel horizontal runs ``gap`` apart, 8 m long, and one vertical run joining them."""
    S = [{"key": f"h{i}", "a": (0.0, i * gap), "b": (8.0, i * gap), "text": "O2 15\nVAC 22", "half_width": 0.05} for i in range(n)]
    S.append({"key": "v", "a": (8.0, 0.0), "b": (8.0, (n - 1) * gap), "text": "O2 22\nVAC 28", "half_width": 0.05})
    return S


def test_text_height_follows_the_drawing_scale():
    assert LB.text_height(1.0, scale=100)["height"] == 0.2            # 2 mm on paper at 1:100, drawing in metres
    assert LB.text_height(0.001, scale=50)["height"] == 100.0         # 2 mm at 1:50, drawing in millimetres
    h = LB.text_height(1.0, room_text_heights=[0.25, 0.25, 0.3])
    assert h["height"] == 0.2 and "room names" in h["basis"]
    assert LB.text_height(1.0)["basis"].startswith("default")
    assert LB.scale_of_texts(["GROUND FLOOR PLAN", "SCALE 1:200"]) == 200 and LB.scale_of_texts(["SC. 1/50"]) == 50
    assert LB.scale_of_texts(["ROOM 1:1"]) is None


def test_no_label_overlaps_a_label_a_block_or_a_pipe_and_omitted_are_counted():
    S = sections()
    blocks = [(2.0, -0.6, 6.0, -0.1)]                                  # a unit just below the lowest run
    res = LB.place_labels(S, blocks, th=0.2, f=1.0)
    boxes = [p["box"] for p in res["placed"]]
    assert len(res["placed"]) + len(res["omitted"]) == len(S)
    assert not [(i, j) for i in range(len(boxes)) for j in range(i + 1, len(boxes)) if overlap(boxes[i], boxes[j])]
    assert not [b for b in boxes for k in blocks if overlap(b, k)]
    pipes = [LB.pipe_box(s) for s in S]
    assert not [b for b in boxes for p in pipes if overlap(b, p)]
    assert len(res["omitted"]) >= 1 and all(o["reason"] for o in res["omitted"])      # runs 0.5 m apart leave no room for all
    assert res["summary"] == {"sections": len(S), "placed": len(res["placed"]), "omitted": len(res["omitted"])}


def test_a_free_run_gets_exactly_one_label_beside_it_not_on_it():
    s = {"key": "a", "a": (0.0, 0.0), "b": (0.0, 10.0), "text": "O2 15", "half_width": 0.15}
    res = LB.place_labels([s], [], th=0.2, f=1.0)
    (p,) = res["placed"]
    assert p["box"][0] >= 0.15 or p["box"][2] <= -0.15                 # beside the vertical run
    assert 0.0 <= (p["box"][1] + p["box"][3]) / 2 <= 10.0 and res["omitted"] == []


def test_placing_is_deterministic_whatever_the_order():
    S = sections()
    a = LB.place_labels(S, [], th=0.2, f=1.0)
    b = LB.place_labels(list(reversed(S)), [], th=0.2, f=1.0)
    assert {p["key"]: p["box"] for p in a["placed"]} == {p["key"]: p["box"] for p in b["placed"]}
