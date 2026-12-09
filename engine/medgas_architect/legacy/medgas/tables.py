"""Loads the transcribed data files once and keeps them in memory."""
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / 'data'


@lru_cache(maxsize=None)
def load(name):
    """Load a named JSON reference such as approved_rules or pressure_loss."""
    with open(DATA / f'{name}.json', encoding='utf-8') as f:
        return json.load(f)


# LAYER records in hospital drawing D1 and block library D2 describe this project.
# Appendix G tables A2/A3/A5 and per-project overrides define the pressure lookup.
# The JSON records the individual source pages, gas aliases and drawing filenames.
_CONVENTIONS = load("drawing_conventions")
GAS_SYSTEM = _CONVENTIONS["pressure_system_by_gas"]
GAS_LAYERS = _CONVENTIONS["gas_layers"]
ALIASES = _CONVENTIONS["aliases"]


def norm_gas(gas):
    g = str(gas).strip().upper()
    return ALIASES.get(g, g)
