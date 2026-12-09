"""v3.2: the zone layer's accepted spellings are settings, not one name in the code."""
import pytest

from medgas_architect.equipment.read import zone_layer_tests


@pytest.mark.parametrize("name,ring,label", [("MG-ZONE", True, True), ("mg-zones", True, True), ("MG_ZONE", True, True),
                                             ("MG-ZONE-ID", False, True), ("MG-ZONES-LABEL", False, True),
                                             ("MG-ZONE-OLD", False, False), ("A-ZONE", False, False), ("MG-AVSU", False, False)])
def test_spellings(name, ring, label):
    is_ring, is_label = zone_layer_tests()
    assert (is_ring(name), is_label(name)) == (ring, label)


def test_explicit_layer_keeps_the_single_name():
    is_ring, is_label = zone_layer_tests("ZONES-X")
    assert is_ring("zones-x") and is_label("ZONES-X") and not is_ring("MG-ZONE")
