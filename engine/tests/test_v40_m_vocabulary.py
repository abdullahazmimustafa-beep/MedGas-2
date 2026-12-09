"""engine 4.0, task M: shaft and gas-layer words in more languages, as configuration only (config/conventions.json).
Matching ignores case and diacritics; the new words are whole words. Words other services also use (AIR, VIDE, VAKUUM,
DRUCKLUFT) count only in a layer name that also says medical gas, as O2 and VAC already do."""
import pytest

from medgas_architect.equipment import vocab as EV
from medgas_architect.understand import rooms as RM


@pytest.mark.parametrize("text", ["SCHACHT", "Installationsschacht", "GAINE TECHNIQUE", "gaine", "ŞAFT", "şaft", "SAFT",
                                  "cavedio", "DUCTO", "шахта", "ШАХТА", "مجرى", "شافت", "SHAFT", "RISER", "شفت"])
def test_shaft_words_in_other_languages_are_read(text):
    assert RM.label_class(text) == "non_clinical"
    assert RM._rx(RM.conventions()["shaft_vocabulary"]).search(text), text


@pytest.mark.parametrize("text", ["SAFETY STORE", "WAITING", "AGAIN", "SAFTEY", "REGAINED AREA", "BARGAINED", "SCHACHTEL"])
def test_new_shaft_words_do_not_read_other_words(text):
    assert not RM._rx(RM.conventions()["shaft_vocabulary"]).search(text), text


def test_diacritics_are_ignored_in_room_vocabulary():
    assert RM.label_class("KORIDOR") == RM.label_class("KORİDOR") == "circulation"


@pytest.mark.parametrize("layer, gas", [
    ("SAUERSTOFF", "O2"), ("Sauerstoff Leitung", "O2"), ("OXYGÈNE", "O2"), ("oxygene", "O2"),
    ("MEDICAL GAS VAKUUM", "VAC"), ("GAZ MEDICAL VIDE", "VAC"), ("MEDICAL GAS AIR", "MA4"), ("MED GAS DRUCKLUFT", "MA4"),
    ("MEDICAL GAS SURGICAL AIR", "SA7"), ("MEDICAL GAS MA7 AIR", "SA7"), ("MEDICAL GAS MA4 AIR", "MA4"),
    ("MG-AIR", "MA4"), ("+MEDİKAL GAZ VAKUUM", "VAC"), ("GAZ MÉDICAUX VIDE", "VAC"), ("MGPS AIR", "MA4"),
    # unchanged
    ("+MEDİKAL GAZ O2 HATTI", "O2"), ("MEDICAL GAS VACUUM LINE", "VAC"), ("OXYGEN PIPE", "O2"), ("VACUUM", "VAC"), ("O2", "O2"),
    ("MEDICAL AIR", "MA4"), ("SURGICAL AIR", "SA7"),
])
def test_gas_layer_words(layer, gas):
    assert EV.gas_of_layer(layer) == gas


@pytest.mark.parametrize("layer", ["AIR CONDITIONING", "FRESH AIR DUCT", "VIDE", "VAKUUM", "DRUCKLUFT", "AIR", "A-WALL",
                                   "FURNITURE", "MEDICAL GAS O2 VAC", "CO2 FIRE",
                                   # review I1: a plain GAS / GAZ (fuel gas, compressed air) is not a medical-gas name
                                   "NATURAL GAS AIR", "LPG GAS - AIR", "P-GAS-COMPRESSED AIR", "GAS FIRE AIR VENT", "GAZ VIDE",
                                   "GAS DRUCKLUFT", "GAZ VAKUUM"])
def test_words_other_services_use_need_a_medical_gas_name(layer):
    assert EV.gas_of_layer(layer) is None
