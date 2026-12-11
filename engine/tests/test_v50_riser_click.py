"""Engine 5.0: the riser placed by the engineer's click on the floor picture (answers file, legend.risers).

A floor with no shaft beside its corridor has no riser candidate; the engineer clicks the floor picture, the app turns
the click into drawing coordinates with the picture's own transform (``questions/<card id>.json``) and writes
``{"kind": "riser", "floor": ..., "point": [x, y], "source": "engineer-click"}``. The engine checks the point (inside the
building, not in a wall, a confirmed-corridor cell within ``riser_click_snap_m``), snaps it to that cell and routes from
it; a refused point is listed with its reason and the card is asked again."""
import json
import math
import os
import sys
import tempfile

import ezdxf
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect.understand.engine import understand, load_state         # noqa: E402
from medgas_architect.plan import proposals as PR                             # noqa: E402
from medgas_architect.legend.recognise import recognise                       # noqa: E402
from medgas_architect import answers as AN                                    # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}, "door_swings": True}
NO_SHAFT = dict(WARD_FLOOR, shaft=False)


def read(floors, unit="m"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors, unit=unit)
    understand(p, os.path.join(d, "u"), unit=unit, project=PROJECT, maps=False)
    S = load_state(os.path.join(d, "u"))
    return truth, S, recognise(ezdxf.readfile(p), S["f"]), d


def settle(S, rec, ans=None, rounds=8):
    ans = dict(ans or {})
    for _ in range(rounds):
        R = PR.propose(S, rec, ans)
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            return R, ans
        ans = more
    raise AssertionError("questions did not settle")


def click(floor_name, xy):
    return {"kind": "riser", "floor": floor_name, "point": [float(xy[0]), float(xy[1])], "source": "engineer-click"}


def riser_cards(R):
    return [c for c in R["cards"] if c["kind"] == "riser"]


def test_a_floor_without_a_riser_candidate_asks_for_a_click():
    truth, S, rec, _ = read([NO_SHAFT])
    R, ans = settle(S, rec)
    cards = riser_cards(R)
    assert len(cards) == 1 and cards[0]["subjects"][0]["candidates"] == 0
    assert cards[0]["pick"] == {"kind": "point", "writes": "risers", "transform": f"questions/{cards[0]['id']}.json",
                                "tolerance_m": 3.0, "shows": "confirmed corridors (filled)"}
    assert [a["value"] for a in cards[0]["answers"]] == ["none"]
    assert R["ready"] is False and all("no riser is settled" in u["not_routed_reason"] for u in R["units"])


def test_a_click_in_the_corridor_makes_the_floor_routable_with_engineer_provenance():
    truth, S, rec, _ = read([NO_SHAFT])
    R, ans = settle(S, rec)
    fl = S["floors"][0]
    T = truth["floors"][0]
    cx, cy = T["corridor_centre"]
    ans = dict(ans, risers={fl.name: click(fl.name, (cx + 3.3, cy))})
    R2, ans2 = settle(S, rec, ans)
    assert not riser_cards(R2)
    r = R2["risers"][fl.id]
    assert r["provenance"] == "engineer" and r["source"] == "engineer-click" and r["accepted"] is True
    x0, y0, x1, y1 = T["corridor"]
    assert x0 <= r["xy"][0] <= x1 and y0 <= r["xy"][1] <= y1
    assert math.dist(r["xy"], (cx + 3.3, cy)) <= S["spaces"][fl.id].cell * 1.5      # in the corridor already: no move
    assert R2["ready"] is True
    grouped = {i for b in R2["valve_boxes"] if b["accepted"] for i in b["units"]}
    assert grouped == {u["id"] for u in R2["units"]} and all("not_routed_reason" not in u for u in R2["units"])
    eq = LM.FLg.equipment(S, R2, LM.library.load())
    assert eq.risers[fl.id]["xy"] == tuple(r["xy"]) and "engineer" in eq.risers[fl.id]["basis"]
    assert not [i for i in R2["items"] if i["code"] == "L-RISER-POINT"]


def test_a_click_in_a_room_beside_the_corridor_is_snapped_to_the_nearest_corridor_cell():
    truth, S, rec, _ = read([NO_SHAFT])
    R, ans = settle(S, rec)
    fl = S["floors"][0]; T = truth["floors"][0]
    x0, y0, x1, y1 = T["corridor"]
    p = (T["corridor_centre"][0] + 1.3, y0 - 0.8)                       # 0.8 m into a room below the corridor wall
    R2, _ = settle(S, rec, dict(ans, risers={fl.name: click(fl.name, p)}))
    r = R2["risers"][fl.id]
    assert y0 <= r["xy"][1] <= y0 + 0.5 and abs(r["xy"][0] - p[0]) <= 0.2
    assert "snapped" in r["basis"]


def test_a_click_in_a_wall_outside_the_building_or_far_from_a_corridor_is_refused_and_asked_again():
    truth, S, rec, _ = read([NO_SHAFT])
    R, ans = settle(S, rec)
    fl = S["floors"][0]; T = truth["floors"][0]
    x0, y0, x1, y1 = T["corridor"]
    cases = {"wall": (x0 + 0.5, y0), "outside": (x1 + 40.0, y1 + 40.0), "far": (T["rooms"][0]["centre"][0], 0.6)}
    for what, p in cases.items():
        R2, _ = settle(S, rec, dict(ans, risers={fl.name: click(fl.name, p)}))
        assert fl.id not in R2["risers"], what
        cards = riser_cards(R2)
        assert len(cards) == 1 and cards[0]["id"] == riser_cards(R)[0]["id"], what      # the same card returns
        rej = cards[0]["subjects"][0]["rejected"]
        assert rej["point"] == [round(p[0], 3), round(p[1], 3)], what
        item = [i for i in R2["items"] if i["code"] == "L-RISER-POINT"]
        assert len(item) == 1 and item[0]["level"] == "fix" and item[0]["reason"] == rej["reason"], what
        assert {"wall": "inside a wall", "outside": "outside the building", "far": "no confirmed corridor within"}[what] in rej["reason"], (what, rej)
        assert R2["ready"] is False


def test_the_click_answer_is_read_from_the_answers_file_and_a_wrong_shape_is_refused(tmp_path):
    truth, S, rec, _ = read([NO_SHAFT])
    fl = S["floors"][0]
    p = tmp_path / "answers.json"
    p.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"risers": {fl.name: click(fl.name, (3.0, 7.2))}}}))
    project = AN.to_project(AN.load_answers(p), {})
    assert project["legend_answers"]["risers"][fl.name]["source"] == "engineer-click"
    p.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"risers": {fl.name: {"kind": "riser", "floor": fl.name, "point": [3.0], "source": "engineer-click"}}}}))
    try:
        AN.load_answers(p)
    except AN.AnswersError:
        pass
    else:
        raise AssertionError("a point with one coordinate was accepted")


def test_click_answers_are_deterministic():
    truth, S, rec, _ = read([NO_SHAFT])
    R, ans = settle(S, rec)
    fl = S["floors"][0]; T = truth["floors"][0]
    a = dict(ans, risers={fl.name: click(fl.name, (T["corridor_centre"][0] + 1.3, T["corridor"][1] - 0.8))})
    one, two = PR.propose(S, rec, a), PR.propose(S, rec, a)
    dump = lambda R: json.dumps({"r": R["risers"], "c": R["cards"], "b": R["valve_boxes"], "i": R["items"]}, sort_keys=True, default=str)
    assert dump(one) == dump(two)


def test_the_picture_writes_its_world_to_pixel_transform_beside_the_png(tmp_path):
    truth, S, rec, _ = read([NO_SHAFT], unit="mm")
    R, ans = settle(S, rec)
    card = json.loads(json.dumps(riser_cards(R)[0]))
    x0, y0, x1, y1 = card["picture"]["bbox"]
    target = (x0 + 0.37 * (x1 - x0), y0 + 0.61 * (y1 - y0))
    card["picture"]["marks"] = [[target[0], target[1], ""]]
    png = tmp_path / "c.png"
    LM.picture(card, S, png)
    T = json.loads((tmp_path / "c.json").read_text())
    assert T["format"] == "medgas-picture-transform/1.0" and T["flip_y"] is True and T["unit"] == "drawing"
    assert abs(T["metres_per_unit"] - 0.001) < 1e-12
    import matplotlib.image as mpimg
    img = mpimg.imread(str(png))
    assert [T["width_px"], T["height_px"]] == [img.shape[1], img.shape[0]]
    red = (img[..., 0] > 0.8) & (img[..., 1] < 0.3) & (img[..., 2] < 0.3)
    rr, cc = np.nonzero(red)
    px, py = cc.mean() + 0.5, rr.mean() + 0.5                          # the marker's centre, pixels from the top left
    wx = T["origin"][0] + px * T["scale"][0]
    wy = T["origin"][1] - py * T["scale"][1]
    assert math.dist((wx, wy), target) <= 2 * max(T["scale"])           # within two pixels


def test_the_riser_picture_fills_the_confirmed_corridors_and_states_the_tolerance(tmp_path):
    truth, S, rec, _ = read([NO_SHAFT], unit="mm")
    R, ans = settle(S, rec)
    fl = S["floors"][0]
    card = riser_cards(R)[0]
    conf = sorted({a["region"] for a in PR.recommended(R["cards"], ans).get("corridors") or [] if a.get("corridor") and a.get("floor") == fl.id},
                  key=lambda r: int(r[1:]))
    assert conf and card["picture"]["regions"] == conf                 # the floor's confirmed corridors are drawn
    assert card["pick"]["tolerance_m"] == PR.SETTINGS["riser_click_snap_m"] == 3.0
    png = tmp_path / "r.png"
    LM.picture(json.loads(json.dumps(card)), S, png)
    T = json.loads((tmp_path / "r.json").read_text())
    import matplotlib.image as mpimg
    from scipy import ndimage
    from medgas_architect.understand import corridors as CO
    img = mpimg.imread(str(png))
    sp = S["spaces"][fl.id]
    mask = CO.corridor_mask(sp, conf)
    dist = ndimage.distance_transform_edt(mask)
    r, c = np.unravel_index(int(np.argmax(dist)), dist.shape)          # the corridor cell farthest from its edge
    wx, wy = sp.origin[0] + (c + 0.5) * sp.cell, sp.origin[1] + (r + 0.5) * sp.cell
    px = (wx - T["origin"][0]) / T["scale"][0]; py = (T["origin"][1] - wy) / T["scale"][1]
    bx, by = T["origin"][0] + px * T["scale"][0], T["origin"][1] - py * T["scale"][1]
    assert math.hypot((bx - wx) / T["scale"][0], (by - wy) / T["scale"][1]) <= 1.0
    rgb = img[int(py), int(px), :3]
    assert rgb[2] > rgb[0] + 0.15 and rgb.min() > 0.5                   # filled light blue, not white or line work
