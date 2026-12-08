"""v3.3: the gases of a unit or a valve box are read from the labels inside its block definition first.

The name is the fallback. A number in a terminal's name is its number of outlets, not of gas services. Nothing here
names a drawing: every block is built in the test."""
import ezdxf
import pytest

from medgas_architect.equipment import definition as D
from medgas_architect.equipment import vocab


def _doc(tmp_path, build):
    doc = ezdxf.new("R2013")
    build(doc)
    p = tmp_path / "blocks.dxf"
    doc.saveas(p)
    return p


def _outlet(doc, name, inner_text=None):
    b = doc.blocks.new(name)
    b.add_circle((0, 0), 1)
    if inner_text:
        b.add_text(inner_text)
    return b


@pytest.mark.parametrize("text,gas", [("O2", "O2"), (" Vac ", "VAC"), ("Air", "MA4"), ("MA4", "MA4"), ("Air7", "SA7"), ("SA7", "SA7"),
                                      ("MA7", "SA7"), ("AGS", "AGSS"), ("N2O", "N2O"), ("CO2", "CO2"),
                                      ("Direct light (1x12W LED)", None), ("AVSU with alarm 3 gases", None), ("Air conditioning", None), ("", None)])
def test_only_a_whole_text_is_a_gas_label(text, gas):
    assert D.label_gas(text) == gas


def test_services_come_from_labels_and_the_name_number_is_the_outlet_count(tmp_path):
    def build(doc):
        _outlet(doc, "Oxygen Outlet X", "O2"); _outlet(doc, "Vacuum Outlet X", "Vac")
        b = doc.blocks.new("bhu 6 gases")
        for k in range(2):
            b.add_blockref("Oxygen Outlet X", (k, 0)); b.add_blockref("Vacuum Outlet X", (k, 2))
            b.add_text("O2"); b.add_text("MA4"); b.add_text("Air"); b.add_text("VAC")
        b.add_text("Direct light (1x12W LED)")
    d = D.read_definitions(_doc(tmp_path, build))["bhu 6 gases"]
    assert d.services == ["O2", "MA4", "VAC"]
    assert d.outlets("bhu 6 gases") == {"O2": 2, "MA4": 2, "VAC": 2}


def test_outlet_counts_stay_unknown_when_they_do_not_add_up_to_the_name(tmp_path):
    def build(doc):
        b = doc.blocks.new("unit 5 gases")
        for t in ("O2", "MA4", "VAC", "N2O", "N2O", "AGSS", "AGSS"):
            b.add_text(t)
    d = D.read_definitions(_doc(tmp_path, build))["unit 5 gases"]
    assert d.services == ["O2", "N2O", "MA4", "VAC", "AGSS"]
    assert d.outlets("unit 5 gases") is None          # unknown, never a guess


def test_outlet_symbols_on_gas_layers_count(tmp_path):
    def build(doc):
        _outlet(doc, "generic socket")
        b = doc.blocks.new("Column 6 gases")
        for layer in ("0", "0", "O2", "O2", "MA4", "MA4", "VAC", "VAC"):
            b.add_blockref("generic socket", (0, 0), dxfattribs={"layer": layer})
    d = D.read_definitions(_doc(tmp_path, build))["Column 6 gases"]
    assert d.services == ["O2", "MA4", "VAC"] and d.outlets("Column 6 gases") == {"O2": 2, "MA4": 2, "VAC": 2}


def test_a_wrapper_block_is_read_through(tmp_path):
    def build(doc):
        inner = doc.blocks.new("inner")
        for t in ("O2", "Vac", "N2O", "Air", "Air7", "AGSS"):
            inner.add_text(t)
        doc.blocks.new("Wall outlet 6 gases MA7").add_blockref("inner", (0, 0), dxfattribs={"layer": "O2"})
    d = D.read_definitions(_doc(tmp_path, build))["Wall outlet 6 gases MA7"]
    assert d.services == ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS"]
    assert d.outlets("Wall outlet 6 gases MA7") == {g: 1 for g in d.services}


def test_a_block_without_labels_has_no_services(tmp_path):
    d = D.read_definitions(_doc(tmp_path, lambda doc: doc.blocks.new("pen1").add_line((0, 0), (1, 1))))
    assert d["pen1"].services == []


def test_non_ascii_block_name_is_found(tmp_path):
    def build(doc):
        b = doc.blocks.new("hb1-doğum")
        for t in ("O2", "MA4", "VAC"):
            b.add_text(t)
    assert D.read_definitions(_doc(tmp_path, build))["hb1-doğum"].services == ["O2", "MA4", "VAC"]


# ---- how a unit's gases are decided
L = lambda *g: D.Definition({x: 1 for x in g})


def test_labels_beat_the_number_in_the_name():
    assert vocab.terminal_gases("bhu 6 gases", L("O2", "MA4", "VAC")) == (["O2", "MA4", "VAC"], "block labels")
    assert vocab.terminal_gases("Bridge 3 gases", L("O2", "MA4", "VAC")) == (["O2", "MA4", "VAC"], "block labels")


def test_gases_written_in_the_name_stay_and_a_difference_is_flagged():
    g, basis = vocab.terminal_gases("BHU O2 VAC", L("O2", "MA4", "VAC"))
    assert g == ["O2", "VAC"] and basis.startswith("name") and "CONFLICT" in basis


def test_without_labels_the_name_reading_is_unchanged():
    for name in ("BHU 3 GASES O2 MA4 VAC", "WALL OUTLET 2 GASES", "PENDANT", "6 GAS MODULE", "unknown thing"):
        assert vocab.terminal_gases(name, None) == vocab.terminal_gases(name) == vocab.terminal_gases(name, D.Definition({}))


def test_misspelt_plural_still_gives_the_count():
    assert vocab.COUNT.search("BHU 5 GASESS").group(1) == "5" and vocab.COUNT.search("AVSU 5 GASES2").group(1) == "5"


def test_valve_box_gases_come_from_its_labels():
    assert vocab.avsu_gases("AVSU 5-6 GASES", L("O2", "N2O", "MA4", "SA7", "VAC", "CO2")) == (["O2", "N2O", "MA4", "SA7", "VAC", "CO2"], "block labels")
    assert vocab.avsu_gases("AVSU 1 GASES", L("O2")) == (["O2"], "block labels")
    assert vocab.avsu_gases("AVSU 4 GASES", None) == vocab.avsu_gases("AVSU 4 GASES")


def test_a_labelled_block_with_an_unknown_name_is_a_unit():
    assert vocab.role_of_block("hb1-x", L("O2", "MA4", "VAC")) == "terminal"
    assert vocab.role_of_block("hb1-x", None) == "unknown" == vocab.role_of_block("hb1-x", D.Definition({}))
    assert vocab.role_of_block("MANIFOLD 25", L("O2")) == "plant"            # a known role is never overridden


# ---- the equipment reader uses the definitions
def _read(tmp_path, build, blocks, ring=None):
    """A drawing with the given block definitions; ``blocks``: [(name, layer, xy)] inserted in the model space."""
    from types import SimpleNamespace as NS
    from medgas_architect.equipment.read import read_equipment
    doc = ezdxf.new("R2013")
    build(doc)
    ms = doc.modelspace()
    for name, layer, xy in blocks:
        ms.add_blockref(name, xy, dxfattribs={"layer": layer})
    if ring:
        ms.add_lwpolyline(ring, close=True, dxfattribs={"layer": "MG-ZONE"})
        ms.add_text("Z1", dxfattribs={"layer": "MG-ZONE"}).set_placement((ring[0][0] + 0.5, ring[0][1] + 0.5))
    p = tmp_path / "d.dxf"; doc.saveas(p)
    drawing = NS(blocks=[NS(depth=0, name=n, layer=l, handle=f"H{i}", id=f"H{i}", bbox=(x - .5, y - .5, x + .5, y + .5), obb=None)
                         for i, (n, l, (x, y)) in enumerate(blocks)])
    floors = [NS(id="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    return read_equipment(p, drawing, floors, f=1.0)


def _labelled(name, *labels):
    def build(doc):
        b = doc.blocks.new(name)
        b.add_line((0, 0), (1, 0))
        for t in labels:
            b.add_text(t)
    return build


def test_reader_gives_a_unit_the_gases_of_its_labels(tmp_path):
    eq = _read(tmp_path, _labelled("bhu 6 gases", "O2", "O2", "MA4", "MA4", "VAC", "VAC"), [("bhu 6 gases", "MG-TERMINALS", (5, 5))])
    (t,) = eq.terminals
    assert t.gases == ["O2", "MA4", "VAC"] and t.gas_basis == "block labels" and t.outlets == {"O2": 2, "MA4": 2, "VAC": 2}


def test_reader_counts_a_labelled_block_with_an_unknown_name_even_outside_a_group(tmp_path):
    eq = _read(tmp_path, _labelled("hb1-x", "O2", "MA4", "VAC"), [("hb1-x", "MG-TERMINALS", (5, 5))])
    assert [t.name for t in eq.terminals] == ["hb1-x"]
    assert not [i for i in eq.issues if i["kind"] == "unknown_equipment"]
    assert [i["kind"] for i in eq.issues if i["id"] == eq.terminals[0].id] == ["no_zone"]      # reported, like any unit outside a group


def test_reader_reports_a_name_that_contradicts_the_labels(tmp_path):
    eq = _read(tmp_path, _labelled("BHU O2 VAC", "O2", "MA4", "VAC"), [("BHU O2 VAC", "MG-TERMINALS", (5, 5))])
    (i,) = [i for i in eq.issues if i["kind"] == "gas_name_vs_labels"]
    assert eq.terminals[0].gases == ["O2", "VAC"] and "MA4" in i["detail"]


def test_reader_gives_a_valve_box_the_gases_it_lists(tmp_path):
    eq = _read(tmp_path, _labelled("AVSU 5-6 GASES", "AVSU with alarm 6 gases", "O2", "N2O", "MA4", "SA7", "VAC", "CO2"),
               [("AVSU 5-6 GASES", "MG-AVSU", (5, 5))])
    assert eq.avsus[0].gases == ["O2", "N2O", "MA4", "SA7", "VAC", "CO2"] and eq.avsus[0].gas_basis == "block labels"


def test_a_group_gas_the_valve_box_does_not_list_is_shown_not_hidden():
    from medgas_architect.plan.from_equipment import gases_not_in_box
    assert gases_not_in_box(["O2", "N2O", "MA4", "VAC", "AGSS"], ["O2", "N2O", "MA4", "VAC", "CO2"], "block labels") == ["AGSS"]
    assert gases_not_in_box(["O2", "VAC"], ["O2", "MA4", "VAC"], "block labels") == []
    # a count read from the name is an assumption: it proves nothing about the box
    assert gases_not_in_box(["O2", "AGSS"], ["O2", "VAC"], "count:2") == []
    assert gases_not_in_box(["O2"], None, "unknown") == []


@pytest.mark.parametrize("name", ["LV 28 mm", "LV 108 MM", "LINE BALL VALVE 15 MM", "BALL VALVE 22"])
def test_a_sized_line_valve_is_never_a_terminal_even_with_a_gas_label_inside(name):
    assert vocab.role_of_block(name, L("MA4")) == "line_valve"


@pytest.mark.parametrize("name", ["LVL 2 BHU", "BHU 3 GASES", "LV ROOM OUTLET"])
def test_names_that_only_look_like_a_line_valve_keep_their_role(name):
    assert vocab.role_of_block(name, None) == "terminal"


def test_groups_without_any_riser_mark_stop_the_run_with_the_reason():
    from medgas_architect.plan.from_equipment import nothing_routable
    from medgas_architect.equipment.read import Equipment
    eq = Equipment()                                        # no riser on any floor
    plan = {"zones": [{"id": "Z1", "floor": "F1"}, {"id": "Z2", "floor": "F2"}]}
    why = nothing_routable(plan, eq)
    assert why and "riser" in why.lower() and "2" in why
    eq.risers["F2"] = {"xy": (0, 0)}
    assert nothing_routable(plan, eq) is None               # one floor can be routed: the run goes on and reports the other
