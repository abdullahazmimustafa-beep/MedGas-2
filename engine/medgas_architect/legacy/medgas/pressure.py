"""Pressure loss per pipe segment - the method of Mohammed's 'Pressure Drop Calculation' workbook,
using the tables of HTM 02-01 Part A, Appendix G, and the workbook's selection rules:

    1. take the table length column the workbook's HLOOKUP takes: the first column L with
       actual length < L + 0.1 m (so 8.05 m still reads the 8 m column, 8.1 m reads 15 m)       (D)
    2. read the table flows of the chosen diameter at that length, one per loss level
    3. take the first (smallest) loss level whose table flow >= actual flow     (L, P)
    4. drop = (actual length / table length) * (actual flow / table flow)^2 * loss level

Results are returned both in the workbook's unit (psi, or mmHg for vacuum) and in kPa.
"""
from .tables import load, GAS_SYSTEM, norm_gas
from .edition2006 import _count, _quantity, scaled_pressure_drop

# Compatibility name for the generic profile. A project must supply its own limits.
ALLOWED_DROP = {}


def system_of(gas_or_system, project=None):
    tables = load('pressure_loss')['tables']
    if gas_or_system in tables:
        return gas_or_system
    gas = norm_gas(gas_or_system)
    # HTM 02-01 Part A (2006), App. G, Tables A2–A5, pp. 167–170,
    # identify physical systems. A gas-to-table override (e.g. CO2) is a project choice.
    configured = project.get('pressure_tables', {}) if project is not None else {}
    system = configured.get(gas, GAS_SYSTEM.get(gas))
    if system not in tables:
        raise KeyError(f'No supported pressure table selected for {gas!r}')
    return system


def _table(system, project=None):
    return load('pressure_loss')['tables'][system_of(system, project)]


def table_length(length_m):
    """Table length column used for an actual length, exactly as the workbook's HLOOKUP picks it:
    thresholds 0, 8.1, 15.1 ... 457.1 m.  [0, 8.1) -> 8, [8.1, 15.1) -> 15, ...; 457.1 m and above is off the table."""
    _quantity('length_m', length_m)
    lengths = load('pressure_loss')['lengths_m']
    # Workbook Data!B10:BA12 (and equivalent rows for A3/A5): the extra
    # 0.1 m is a lookup threshold. HTM App. G, p. 166, §3 uses nearest length.
    for L in lengths:
        if length_m < round(L + 0.1, 1):
            return L
    raise ValueError(f'length {length_m} m is off the table (last column {lengths[-1]} m); split the run')

def _misprint(system_key, d, lvl, L):
    for m in load('pressure_loss').get('known_misprints', []):
        if (m['table'], str(m['diameter_mm']), _lvl(m['level_kPa']), m['length_m']) == (system_key, d, _lvl(lvl), L):
            return m
    return None

def table_flows(system, diameter_mm, length_m, strict_source=True, *, project=None):
    """Table flows [L/min] of one diameter at the table length, one per loss level (None = dash in source).
    The legacy strict_source argument is accepted for compatibility. Both modes retain the printed A5 cell."""
    t = _table(system, project)
    d = str(_count('diameter_mm', diameter_mm, positive=True))
    if d not in t['flows']:
        raise KeyError(f'{t["key"]}: no {diameter_mm} mm tube; available {t["diameters_mm"]}')
    L = table_length(length_m)
    j = load('pressure_loss')['lengths_m'].index(L)
    # HTM Part A (2006), App. G, Tables A2/A3/A4/A5, pp. 167/168/169/170:
    # one OD and reference-length column, with a flow for each printed loss level.
    return [t['flows'][d][_lvl(lvl)][j] for lvl in t['loss_levels']]

def _lvl(x):
    return str(int(x)) if float(x).is_integer() else str(x)

def segment_drop(system, diameter_mm, length_m, flow, strict_source=True, *, project=None):
    """Pressure drop of one segment.  Returns a dict; ok=False means the flow exceeds the highest table level ('NA' in the workbook)."""
    _quantity('flow', flow)
    t = _table(system, project)
    Lt = table_length(length_m)
    flows = table_flows(system, diameter_mm, length_m, strict_source, project=project)
    res = {'system': t['key'], 'diameter_mm': int(diameter_mm), 'length_m': length_m, 'flow': flow,
           'table_length_m': Lt, 'table_flows': flows, 'ok': False,
           'table_flow_used': None, 'level': None, 'level_kPa': None, 'drop': None, 'drop_kPa': None,
           'unit': t['loss_levels_alt']['unit'], 'warnings': []}
    if t['key'] == 'vacuum' and diameter_mm == 108:
        # Data audit: HTM Part A (2006), Table A5, p. 170, OD 108 mm.
        # Preserve the printed cells; warnings record discrepancies with the project cache.
        if Lt == 274:
            res['warnings'].append('A5 column includes 1919 L/min, a disputed printed cell.')
        if Lt in (427, 457):
            res['warnings'].append('Numeric A5 entry; workbook cache has NA at these coordinates.')
    for q, lvl_alt, lvl_kpa in zip(flows, t['loss_levels_alt']['values'], t['loss_levels']):
        # Workbook (O2-4 BAR!J8:P8; VAC!K5:S5): choose the lowest
        # tabulated loss that covers the flow. HTM App. G, p. 166, §3 uses nearest flow.
        if q is not None and flow <= q:
            # Apply Eq. (2) with each table's paired nominal loss levels.
            # The workbook psi/mmHg figures are not exact conversions of the kPa labels.
            res.update(ok=True, table_flow_used=q, level=lvl_alt, level_kPa=lvl_kpa,
                       drop=scaled_pressure_drop(length_m, Lt, flow, q, lvl_alt),
                       drop_kPa=scaled_pressure_drop(length_m, Lt, flow, q, lvl_kpa))
            m = _misprint(t['key'], str(int(diameter_mm)), lvl_kpa, Lt)
            if m:
                res['warnings'].append(f"Printed flow {m['printed']} L/min retained; its design applicability needs review.")
            return res
    return res

def path_drop(system, segments, strict_source=True, *, project=None):
    """segments: iterable of (diameter_mm, length_m, flow).  Sums the drop from source to one terminal."""
    rows = [segment_drop(system, d, L, q, strict_source, project=project) for d, L, q in segments]
    if not rows or not any(r['length_m'] > 0 for r in rows):
        raise ValueError('No positive-length path was supplied')
    ok = all(r['ok'] for r in rows)
    sysk = system_of(system, project)
    limits = project.get('path_loss_limits', {}) if project is not None else {}
    allowed_value = None
    # Gas limits are project choices, never properties of a shared lookup table.
    if system not in load('pressure_loss')['tables']:
        limit = limits.get(norm_gas(system), {})
        if limit.get('value') is not None:
            if limit.get('unit') != rows[0]['unit']:
                raise ValueError('Path limit unit must match the pressure table output unit')
            allowed_value = _quantity('path loss limit', limit['value'], positive=True)
    # Series pressure differences add along this source-to-terminal path,
    # as in workbook O2-4 BAR!Q35. The review/limit policy is project-specific.
    total = sum(r['drop'] for r in rows) if ok else None
    needs_review = allowed_value is None or any(r['warnings'] for r in rows) or not any(
        r['flow'] > 0 and r['length_m'] > 0 for r in rows)
    return {'system': sysk, 'segments': rows, 'ok': ok, 'total': total, 'unit': rows[0]['unit'],
            'total_kPa': sum(r['drop_kPa'] for r in rows) if ok else None,
            'allowed': allowed_value, 'needs_review': needs_review,
            'within_limit': None if needs_review or not ok else total <= allowed_value}

def smallest_diameter(system, length_m, flow, max_drop=None, strict_source=True, *, project=None):
    """Smallest tube whose segment drop is defined (and <= max_drop, in the workbook unit, if given).
    A helper for the future sizing step - Mohammed's own selection rule still has to be confirmed."""
    # HTM App. G, p. 166, §§5–6 demonstrates trying the next size when
    # loss is too high. Scanning all candidates against max_drop is this helper's policy.
    for d in _table(system, project)['diameters_mm']:
        r = segment_drop(system, d, length_m, flow, strict_source, project=project)
        if r['ok'] and (max_drop is None or r['drop'] <= max_drop):
            return d, r
    return None, None


def equivalent_length(diameter_mm, ball_valve=0, tee_through=0, tee_branch=0, elbow_90=0):
    """Extra length [m] that the given numbers of copper fittings add to a run (HTM Table A6).
    The workbook does not use this; it is here for when Mohammed wants fittings counted."""
    t = load('pressure_loss')['equivalent_lengths_m']
    if int(diameter_mm) not in t['diameters_mm']:
        raise KeyError(f'Table A6 has no {diameter_mm} mm column; available {t["diameters_mm"]}')
    j = t['diameters_mm'].index(int(diameter_mm))
    # HTM Part A (2006), App. G, p. 171, §§11–14 and Table A6:
    # sum copper fitting counts × same-diameter straight-pipe equivalents in metres.
    return (ball_valve * t['ball_valve'][j] + tee_through * t['tee_through'][j]
            + tee_branch * t['tee_branch'][j] + elbow_90 * t['elbow_90'][j])
