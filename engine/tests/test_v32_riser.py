"""v3.2: every gas ends on the riser circle the engineer drew for it, not on the routing cell near the shaft."""
import math

from medgas_architect.equipment.read import pick_riser
from medgas_architect.export.engineer_style import riser_tails


def test_pick_riser_keeps_each_gas_circle():
    circles = [(10.0, 5.0, 0.07, "O2"), (10.6, 5.0, 0.07, "MA4"), (11.2, 5.0, 0.07, "VAC")]
    r = pick_riser(circles, link=1.0)
    assert r["by_gas"] == {"O2": (10.0, 5.0), "MA4": (10.6, 5.0), "VAC": (11.2, 5.0)}
    assert r["xy"] == (10.6, 5.0)


def test_two_circles_of_one_gas_are_reported_not_chosen_silently():
    r = pick_riser([(0.0, 0.0, 0.07, "O2"), (0.5, 0.0, 0.07, "O2")], link=1.0)
    assert r["by_gas"]["O2"] == (0.0, 0.0)
    assert r["repeated_gases"] == ["O2"]


def test_tail_runs_from_the_gas_line_at_the_routing_cell_to_the_drawn_circle():
    riser = {"xy": (8.0, 5.0), "by_gas": {"O2": (10.0, 5.0), "VAC": (11.2, 5.0)}}
    offsets = {"O2": (-0.1, 0.1), "VAC": (0.1, -0.1), "CO2": (0.2, -0.2)}
    tails = riser_tails(riser, offsets, ["O2", "VAC", "CO2"])
    assert tails["O2"] == ((7.9, 5.1), (10.0, 5.0))
    assert tails["VAC"] == ((8.1, 4.9), (11.2, 5.0))
    assert "CO2" not in tails                         # no circle drawn for this gas: nothing is invented


def test_no_tail_when_the_routing_cell_is_the_circle():
    assert riser_tails({"xy": (1.0, 1.0), "by_gas": {"O2": (1.0, 1.0)}}, {"O2": (0.0, 0.0)}, ["O2"]) == {}


# ---- v3.2: a column or pendant with ward gases only, in a room that names another department, follows the room ----
def _room(text):
    import numpy as np
    from types import SimpleNamespace as NS
    return NS(origin=(0.0, 0.0), cell=1.0, labels=np.ones((3, 3), dtype=int), regions={"R1": NS(labels=[(None, text)])})


def test_column_with_ward_gases_in_a_named_icu_is_critical_care():
    from types import SimpleNamespace as NS
    from medgas_architect.plan.from_equipment import department_of
    dep, basis = department_of(NS(name="CEILING COLUMN 3 GASES O2 MA4 VAC", xy=(1.5, 1.5), gases=["O2", "MA4", "VAC"]), _room("ICU"))
    assert dep == "critical" and "room text" in basis and "COLUMN" in basis


def test_column_with_a_theatre_gas_stays_theatre_and_shows_the_conflict():
    from types import SimpleNamespace as NS
    from medgas_architect.plan.from_equipment import department_of
    dep, basis = department_of(NS(name="COLUMN 6 GASES", xy=(1.5, 1.5), gases=["O2", "N2O", "MA4", "SA7", "VAC", "AGSS"]), _room("ICU"))
    assert dep == "theatre" and "CONFLICT" in basis


def test_unit_whose_gases_are_not_known_keeps_the_v31_reading():
    from types import SimpleNamespace as NS
    from medgas_architect.plan.from_equipment import department_of
    assert department_of(NS(name="PENDANT", xy=(1.5, 1.5)), _room("ICU"))[0] == "theatre"
