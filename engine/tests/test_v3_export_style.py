"""v3.0: drafting in the engineer's style (his label format, layers and colours; line weight by diameter)."""
import ezdxf
from medgas_architect.export.engineer_style import label_text, r16, _gas_layers


def test_label_lines_follow_his_format_and_order():
    assert label_text({"VAC": 22, "O2": 12, "MA4": 12}) == "O2    12 mm\nMA4 12 mm\nVAC  22 mm"
    assert label_text({"AGSS": 15, "SA7": 15.0}) == "MA7 15 mm\nAGS 15 mm"


def test_lineweight_grows_with_diameter_and_unsized_is_thinnest():
    ws = [r16(d) for d in (12, 15, 22, 28, 35, 42, 54, 76, 108)]
    assert ws == sorted(ws) and len(set(ws)) == len(ws) and r16(None) < ws[0]


def test_existing_gas_layer_keeps_its_colour_and_missing_one_gets_his_colour():
    doc = ezdxf.new(); doc.layers.add("o2", color=150)
    gl = _gas_layers(doc, ["O2", "SA7", "VAC"], {})
    assert gl == {"O2": "o2", "SA7": "MA7", "VAC": "VAC"}
    assert doc.layers.get("o2").color == 150 and doc.layers.get("MA7").color == 3 and doc.layers.get("VAC").color == 2
