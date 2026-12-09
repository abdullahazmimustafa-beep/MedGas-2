"""Final fix wave (plan 2, before the Mac build): final review I1, I2, M4 and the Task 7t faults F1-F4.

Every rule here is general: no hospital name, no fixed coordinate; the values it uses are settings
(config/conventions.json, config/verification.json)."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from synthetic import make_floor  # noqa: E402
from helpers import PROJECT  # noqa: E402


# ---- I1: text that is a zone mark (on the zone layer) is never a room-name candidate --------------------------------
def test_a_text_on_the_zone_layer_is_never_a_room_name():
    from medgas_architect.understand.rooms import is_room_name
    box = (0, 0, 100, 100)
    for layer in ("MG-ZONE", "mg_zones", "MG-ZONE-LABEL"):
        assert not is_room_name(NS(id="T1", text="Z01", layer=layer, x=5, y=5, owner=None), box)
        assert not is_room_name(NS(id="T2", text="WARD 3", layer=layer, x=5, y=5, owner=None), box)
    assert is_room_name(NS(id="T3", text="WARD 3", layer="A-TEXT", x=5, y=5, owner=None), box)


def test_a_zone_mark_in_a_room_gives_the_room_no_label(tmp_path):
    from medgas_architect.understand.engine import understand, load_state
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    msp = doc.modelspace()
    t = next(t for t in msp.query("TEXT") if t.dxf.text == "WARD 1")
    at = t.dxf.insert
    msp.delete_entity(t)
    doc.layers.add("MG-ZONE")
    msp.add_text("Z01", height=0.25, dxfattribs={"layer": "MG-ZONE"}).set_placement((at[0], at[1]))
    doc.saveas(str(p))
    understand(str(p), str(tmp_path / "u"), unit="m", project=PROJECT, maps=False)
    S = load_state(str(tmp_path / "u"))
    sp = next(iter(S["spaces"].values()))
    reg = sp.region_at(at[0], at[1])
    assert reg is not None and not any(txt == "Z01" for _, txt in reg.labels)
    assert not any(x.text == "Z01" for x in sp.room_texts)
