"""قواعد محمد ربيع المعتمدة لكل المشاريع (أجوبة الأسئلة الـ19، 22 تشرين الثاني 2026).

البيانات في medgas/data/approved_rules.json. هذا هو ملف الصيغ الواحد المعتمد:
القسم والغاز يحددان الصيغة، ولا يُختار ملف صيغ لكل مشروع.

    approved_flow('ward', 'VAC', 16)      -> 190.0
    approved_flow('theatre', 'MA7', 2)    -> 525.0
    design_length(15.2)                   -> 16.72
    approved_project()                    -> حدود الفقد وجدول CO2 بصيغة project=

الصيغ المطبوعة في HTM 02-01 تبقى في flow.py كما هي في المصدر. ما هنا اختيار محمد
بينها، مع ما لا يطبعه HTM (CO2، وأربع صالات بالضبط للهواء الجراحي).
"""
import math

from .edition2006 import _count, _quantity
from .tables import load, norm_gas


def approved_rules():
    return load('approved_rules')


def departments():
    """[(key, Arabic label)] of the departments that have approved formulas."""
    return [(k, v['label_ar']) for k, v in approved_rules()['flow'].items()]


def approved_rule(department, gas):
    """The stored rule of one department and gas, with its status and the question it answers."""
    flow = approved_rules()['flow']
    if department not in flow:
        raise KeyError(f'no approved formulas for department {department!r}; available: {sorted(flow)}')
    g = norm_gas(gas)
    rule = flow[department].get(g)
    if not isinstance(rule, dict):
        gases = sorted(k for k, v in flow[department].items() if isinstance(v, dict))
        raise KeyError(f'{department}: no approved formula for {g}; available: {gases}')
    return rule


def approved_flow(department, gas, n):
    """Diversified flow of one group in L/min.

    n follows the counting answers: the units the gas reaches behind one valve box;
    for theatres the number of theatres the gas enters; for LDR one unit per room.
    """
    rule = approved_rule(department, gas)
    n = _count('n', n)
    if n == 0:
        return 0.0
    kind = rule['kind']
    if kind == 'linear':
        num, den = rule['step']
        return rule['a'] + (n - 1) * num / den
    if kind == 'per_unit':
        return float(rule['a'] * n)
    if kind == 'ma7':
        # HTM Table 20 prints "fewer than 4" and "more than 4". Exactly four takes the
        # first row by Mohammed's answer to question 7.
        num, den = rule['step_up_to_4'] if n <= 4 else rule['step_above_4']
        return rule['a'] + (n - 1) * num / den
    raise ValueError(f'unknown approved rule kind {kind!r}')


def is_provisional(department, gas):
    """True when the answer behind this formula still carries a conflict to confirm."""
    return approved_rule(department, gas).get('status') == 'provisional'


def approved_project():
    """Limits and the CO2 table in the shape path_drop(project=...) expects."""
    rules = approved_rules()
    limits = {gas: {'value': v['value'], 'unit': v['unit'], 'status': 'confirmed',
                    'source': 'Mohammed, answers to the 19 questions, 2026-11-22, question 19'}
              for gas, v in rules['path_loss_limits'].items() if isinstance(v, dict)}
    return {'path_loss_limits': limits, 'pressure_tables': dict(rules['pressure_tables'])}


def unit_drop(unit, pipe_level_m=None):
    """Vertical drop in metres from the pipes above the ceiling to the terminal unit.

    unit: 'bedhead' (outlet centre 1.5 m above the floor), 'wall_outlet' (0.9 m) or
    'pendant' (the pipes stop above the pendant, nothing is added).
    pipe_level_m is the height of the pipes above the floor. When it is not given the
    level Mohammed confirmed is used (4.0 m).
    """
    spec = approved_rules()['pressure']['unit_drop']
    if unit == 'pendant':
        return 0.0
    heights = spec['outlet_centre_height_m']
    if unit not in heights:
        raise KeyError(f'unknown unit type {unit!r}; available: {sorted(heights) + ["pendant"]}')
    if pipe_level_m is None:
        pipe_level_m = spec['pipe_level_m']
    level = _quantity('pipe_level_m', pipe_level_m, positive=True)
    if level < heights[unit]:
        raise ValueError('pipe_level_m is below the outlet centre')
    return level - heights[unit]


def design_length(drawn_m, *, floors_crossed=0, unit=None, pipe_level_m=None, round_up=True):
    """Length of a pressure-table row in metres: the drawn length plus 10 %, plus 5 m for
    each floor crossed, plus the drop at the terminal unit when the row ends at one,
    rounded up to a whole metre.

    The 10 % applies to the drawn length only. Mohammed confirmed rounding up and the
    4.0 m pipe level on 2026-11-22 (approved_rules.json, confirmed_follow_up).
    """
    p = approved_rules()['pressure']
    length = _quantity('drawn_m', drawn_m) * p['length_factor']['value']
    length += _count('floors_crossed', floors_crossed) * p['floor_crossing_m']['value']
    if unit is not None:
        length += unit_drop(unit, pipe_level_m)
    # 10 × 1.1 is 11.000000000000002 in binary; settle it before rounding up.
    return float(math.ceil(round(length, 6))) if round_up else length


def minimum_diameter(gas):
    """Smallest tube Mohammed uses for a gas, in mm."""
    return approved_rules()['sizing']['minimum_od_mm'][norm_gas(gas)]
