"""Engine 5.1: structural grid axes and centre lines are drawing annotation, never walls.

Found on the first real drawing prepared with the legend (2026-12-11): its grid axes (layer "center line", lines running
across the whole plan past the outer walls) were read as walls and cut every corridor into bay-sized regions, so the
confirmed corridors of a floor were 8 to 16 separate pieces and nothing could be routed between them. The rule is
general (layer-name vocabulary of grid / axis / centre lines, several languages); the drawing that showed it is a
regression case, not proof of generality."""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect.understand.engine import understand, load_state      # noqa: E402
from medgas_architect.understand.rooms import layer_role                    # noqa: E402


def gridded(layer):
    f = {k: ([dict(r) for r in v] if isinstance(v, list) else v) for k, v in WARD_FLOOR.items()}
    f["grid_lines"] = [{"x": x, "layer": layer} for x in (6.0, 12.0, 18.0)] + [{"y": 7.2, "layer": layer}]
    return f


@pytest.mark.parametrize("layer", ["center line", "A-AXIS", "CENTRE-LINE", "S-GRID", "محاور"])
def test_grid_axes_do_not_cut_the_corridor(layer):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "g.dxf")
    truth = make_e5(p, [gridded(layer)])
    understand(p, os.path.join(d, "u"), unit="m", project={"door_swings": True}, maps=False)
    st = load_state(os.path.join(d, "u"))
    fid = next(fl.id for fl in st["floors"] if not fl.auxiliary and fl.id in st["spaces"])
    sp = st["spaces"][fid]
    x0, y0, x1, y1 = truth["floors"][0]["corridor"]
    ym = (y0 + y1) / 2
    regions = {getattr(sp.region_at(x, ym), "id", None) for x in (1.0, 9.0, 15.0, 21.0)}
    assert len(regions) == 1 and None not in regions, f"the corridor is cut into {regions} by grid lines on layer {layer!r}"


def test_layer_roles_of_grid_and_centre_lines():
    for name in ("center line", "CENTERLINE", "A-AXIS", "Achse", "AKSLAR", "محور"):
        assert layer_role(name) == "annotation", name
    for name in ("A-WALL", "walls", "DUVAR"):            # walls stay walls
        assert layer_role(name) == "wall", name


def test_grid_words_need_word_boundaries_and_walls_and_structure_win():
    """5.1 review: TAXIS is no axis; a wall or structure layer that also names an axis stays a wall or structure."""
    assert layer_role("TAXIS") == "other"
    assert layer_role("A-WALL-AXIS") == "wall"
    assert layer_role("S-AXIS-COL") == "structure"
    assert layer_role("A-AXIS") == "annotation" and layer_role("center line") == "annotation"
