"""medgas - flow and pressure-drop calculation for medical gas pipelines by the approved rules (AGENTS.md).

The numbers are in medgas/data: approved_rules.json (the approved rules) and pressure_loss.json
(HTM 02-01 Part A, 2006, Appendix G tables)."""
__version__ = "1.31"

from .tables import load, GAS_SYSTEM, norm_gas
from .approved import approved_flow, approved_rule, approved_rules, approved_project, design_length, unit_drop, minimum_diameter, departments, is_provisional
from .flow import diversified_flow
from .pressure import segment_drop, path_drop, table_length, table_flows
from . import network
