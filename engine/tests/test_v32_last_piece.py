"""v3.2: the last piece to a unit never goes further into the wall than the unit itself. The per-gas drawing
offset is kept sideways, but its part pointing past the unit (into the wall the unit hangs on) is dropped."""
from medgas_architect.export.engineer_style import terminal_gas_points


def test_offset_towards_the_wall_is_dropped_on_the_wall_line():
    # routed end 1 m in front of the wall (wall face at y = 10), unit on the wall 0.5 m to the right
    pts = [(5.0, 9.0), (5.0, 10.0), (5.5, 10.0)]
    out = terminal_gas_points(pts, (-0.3, 0.3))
    assert out[0] == (4.7, 9.3)                 # in the room: full offset
    assert out[1] == (4.7, 10.0)                # on the wall line: sideways part only
    assert out[-1] == (5.5, 10.0)               # the unit's own point
    assert max(p[1] for p in out) <= 10.0


def test_offset_away_from_the_wall_is_kept():
    out = terminal_gas_points([(5.0, 9.0), (5.0, 10.0), (5.5, 10.0)], (0.3, -0.3))
    assert out[1] == (5.3, 9.7)


def test_any_wall_direction():
    # unit on a wall to the left (x = 0): approach comes along -x
    out = terminal_gas_points([(1.0, 3.0), (0.0, 3.0), (0.0, 3.4)], (-0.3, 0.3))
    assert out[1] == (0.0, 3.3) and min(p[0] for p in out) >= 0.0


def test_straight_end_without_approach_is_unchanged():
    assert terminal_gas_points([(1.0, 1.0), (2.0, 2.0)], (0.1, 0.1)) == [(1.1, 1.1), (2.0, 2.0)]


# ---- v3.2: where the bundle does not fit beside a wall, a gas's drawing offset is reduced at that point ----
def _space(blocked_rows, outside_rows=()):
    import numpy as np
    from types import SimpleNamespace as NS
    inside = np.zeros((20, 20), dtype=bool); barrier = np.zeros((20, 20), dtype=bool); labels = np.ones((20, 20), dtype=int)
    for r in blocked_rows:
        barrier[r, :] = True
    for r in outside_rows:
        labels[r, :] = 2
    return NS(origin=(0.0, 0.0), cell=0.1, inside=inside, barrier=barrier, structure=np.zeros((20, 20), dtype=bool), labels=labels,
              regions={"R1": NS(kind="clinical"), "R2": NS(kind="outside")})


def test_offset_never_lands_in_a_region_read_as_outside():
    from medgas_architect.export.engineer_style import fitted_offset
    sp = _space([12], outside_rows=range(13, 20))       # a thin wall, then the outside
    assert fitted_offset(sp, (1.0, 1.08), (-0.3, 0.3)) == (-0.075, 0.075)


def test_full_offset_where_there_is_room():
    from medgas_architect.export.engineer_style import fitted_offset
    assert fitted_offset(_space([]), (1.0, 1.0), (-0.3, 0.3)) == (-0.3, 0.3)


def test_offset_shrinks_until_the_point_is_clear_of_the_wall():
    from medgas_architect.export.engineer_style import fitted_offset
    sp = _space([12, 13])                       # wall cells at y = 1.2 .. 1.4
    assert fitted_offset(sp, (1.0, 1.0), (-0.3, 0.3)) == (-0.15, 0.15)
    assert fitted_offset(sp, (1.0, 1.15), (-0.3, 0.3)) == (0.0, 0.0)
    assert fitted_offset(sp, (1.0, 1.0), (0.3, -0.3)) == (0.3, -0.3)      # the other side of the bundle is free


def test_a_point_that_is_itself_on_a_wall_cell_keeps_the_offset():
    from medgas_architect.export.engineer_style import fitted_offset
    assert fitted_offset(_space([10]), (1.0, 1.05), (-0.3, 0.3)) == (-0.3, 0.3)   # not the offset's doing: left as routed


# ---- v3.2: reducing an offset may never join two pipes of one gas that the network keeps apart ----
def test_reduced_offset_that_would_touch_another_pipe_of_the_gas_is_taken_back():
    from medgas_architect.export.engineer_style import resolve_offsets
    # a backbone along y = 1.0 and a zone branch along y = 1.2, joined only at x = 1.0 (the AVSU end);
    # a wall above makes the branch's far nodes want a smaller offset, which would drop its O2 line onto the backbone's
    edges = [{"pts": [(1.0, 1.0), (3.0, 1.0)], "level": "backbone", "gases": ["O2"]},
             {"pts": [(1.0, 1.0), (1.0, 1.2)], "level": "zone", "gases": ["O2"]},
             {"pts": [(1.0, 1.2), (3.0, 1.2)], "level": "zone", "gases": ["O2"]}]
    want = {(1.0, 1.2): (0.0, 0.1), (3.0, 1.2): (0.0, 0.1)}               # both would land on the backbone's line, y = 1.3
    off = resolve_offsets({"F": edges}, {"O2": (0.0, 0.3)}, fit=lambda fid, p, g: want.get(p, (0.0, 0.3)), tol=0.005)
    assert off[("F", (1.0, 1.2), "O2")] == (0.0, 0.3) and off[("F", (3.0, 1.2), "O2")] == (0.0, 0.3)


def test_reduced_offset_that_touches_nothing_is_kept():
    from medgas_architect.export.engineer_style import resolve_offsets
    edges = [{"pts": [(1.0, 1.0), (3.0, 1.0)], "level": "backbone", "gases": ["O2"]},
             {"pts": [(3.0, 1.0), (3.0, 2.0)], "level": "zone", "gases": ["O2"]}]
    off = resolve_offsets({"F": edges}, {"O2": (-0.3, 0.3)}, fit=lambda fid, p, g: (-0.15, 0.15) if p == (3.0, 2.0) else (-0.3, 0.3), tol=0.005)
    assert off[("F", (3.0, 2.0), "O2")] == (-0.15, 0.15)
