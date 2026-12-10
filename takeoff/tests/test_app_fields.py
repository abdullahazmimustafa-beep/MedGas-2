"""What the app's layer table reads from a layer question: the layer, its metres of lines, the proposal, the
evidence and the tube diameters a diameter may take as separate fields (the app shows them as columns; it never parses the English text)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import synthetic                          # noqa: E402
from medgas_takeoff import api            # noqa: E402


def test_a_layer_question_carries_the_layer_its_length_proposal_and_evidence(tmp_path):
    dxf = tmp_path / "org.dxf"
    synthetic.build_organised(str(dxf))
    api.run_takeoff(str(dxf), str(tmp_path / "out"), 0.001, log=lambda *a: None)
    qs = json.loads((tmp_path / "out" / "questions.json").read_text(encoding="utf-8"))["questions"]
    q = next(x for x in qs if x["id"] == "layer_gas|MA4_15")
    assert q.get("layer") == {
        "name": "MA4_15", "length_m": 18.0, "proposed": {"gas": "MA4", "diameter_mm": 15}, "confidence": "strong", "other": False,
        "tube_mm": [12, 15, 22, 28, 35, 42, 54, 76, 108],
        "evidence": ["name gives gas MA4 and diameter 15 mm",
                     "6 of 12 line ends at gas symbols (units 6, plant 0, riser marks 0, valve boxes 0)"]}
