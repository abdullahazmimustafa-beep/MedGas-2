"""Calculations tied to the May 2006 publication. Inputs use m, mm, L/min and kPa."""
import math
from numbers import Real

from .tables import load


def scaled_pressure_drop(length_m, reference_length_m, flow_l_min, reference_flow_l_min, reference_loss):
    """Scale a table loss to one pipe segment at the same diameter.

    Both lengths are in metres and both flows in L/min on the same basis.
    Reference length and flow must be positive. The returned drop is in the
    unit of reference_loss (kPa, psi or mmHg). The caller selects the table
    coordinates and validates the inputs for its particular calculation.
    """
    # HTM 02-01 Part A (2006), Appendix G, p. 166, §2, equation (2).
    return (length_m / reference_length_m) * (flow_l_min / reference_flow_l_min) ** 2 * reference_loss


def _quantity(name, value, *, positive=False):
    if (isinstance(value, bool) or not isinstance(value, Real) or
            not math.isfinite(value) or value < 0 or (positive and value == 0)):
        raise ValueError(f'{name}: expected a finite {"positive" if positive else "non-negative"} number')
    return value


def _count(name, value, *, positive=False):
    _quantity(name, value, positive=positive)
    if int(value) != value:
        raise ValueError(f'{name}: expected a whole number')
    return int(value)


def equivalent_length(material, diameter_mm, straight_length_m, fittings):
    """Measured run including vertical legs, plus fittings on this path at this OD.
    fittings maps ball_valve, tee_through, tee_branch or elbow_90 to counts.
    """
    # HTM 02-01 Part A (2006), App. G, p. 171, Tables A6 (copper)
    # and A7 (ABS vacuum): fitting equivalents are specific to material and OD.
    table = {'copper': 'A6', 'ABS_vacuum': 'A7'}[material]
    rows = load('supplement_2006')[table]['equivalent_length_by_fitting_and_diameter_mm']
    diameter = str(_count('diameter_mm', diameter_mm, positive=True))
    straight = _quantity('straight_length_m', straight_length_m)
    added = []
    for fitting, count in fittings.items():
        count = _count(fitting, count)
        if count:
            if fitting not in rows or diameter not in rows[fitting]:
                raise ValueError(f'No {table} coefficient for {fitting} at {diameter} mm')
            added.append(count * rows[fitting][diameter])
    # App. G, p. 171, §§11–13: add equivalent fitting lengths to the
    # measured run. The alternative allowance mentioned in §13 is not added here.
    return math.fsum([straight, *added])


def appendix_g_drop(table, diameter_mm, length_m, flow_l_min, *,
                    reference_length_m=None, reference_loss_kpa=None):
    """Equation (2), using the nearest tabulated length and flow by default.
    Supply explicit reference coordinates to reproduce examples with specified cells.
    A tie requires explicit selection. A2/A3/A4/A5 are physical tables, not gas aliases.
    """
    # App. G, Tables A2 to A5, printed pp. 167–170 respectively:
    # 400, 700, 1100 kPa supply and vacuum. Each cell is tied to its tube OD.
    vintage = load('pressure_loss')
    if table == 'A4':
        a4 = load('supplement_2006')['A4']
        data = a4['rows_by_od_mm_then_loss_kpa']
    else:
        system = {'A2': '400kPa', 'A3': '700kPa', 'A5': 'vacuum'}[table]
        data = vintage['tables'][system]['flows']
    diameter = str(_count('diameter_mm', diameter_mm, positive=True))
    if diameter not in data:
        raise ValueError(f'{diameter} mm is outside {table}')
    length = _quantity('length_m', length_m, positive=True)
    flow = _quantity('flow_l_min', flow_l_min, positive=True)
    lengths = vintage['lengths_m']
    if length > lengths[-1]:
        raise ValueError('Length beyond the last tabulated column; an engineering basis is required')
    # App. G, p. 166, Eq. (2) and Table A1, §§2–6: use the closest
    # tabulated length, then closest tabulated flow within that column.
    # Explicit reference selection on ties is library policy.
    def nearest(values, target, field):
        distance = min(abs(value - target) for value in values)
        hits = [value for value in values if math.isclose(abs(value-target), distance, rel_tol=1e-13, abs_tol=1e-12)]
        if len(hits) != 1:
            raise ValueError(f'Equidistant references; specify {field}')
        return hits[0]
    if reference_length_m is None:
        reference_length_m = nearest(lengths, length, 'reference_length_m')
    if reference_length_m not in lengths:
        raise ValueError('The reference length must be a printed column')
    index = lengths.index(reference_length_m)
    cells = {float(level): row[index] for level, row in data[diameter].items() if row[index] is not None}
    if not cells:
        raise ValueError('No numeric reference at this diameter and length')
    if reference_loss_kpa is None:
        reference_flow = nearest(cells.values(), flow, 'reference_loss_kpa')
        reference_loss_kpa = next(level for level, q in cells.items() if q == reference_flow)
    if reference_loss_kpa not in cells:
        raise ValueError('Reference level or numeric cell unavailable')
    reference_flow = cells[reference_loss_kpa]
    warnings = []
    if table == 'A5' and diameter == '108':
        # Source audit, App. G, Table A5, p. 170: no replacement value is assumed.
        if reference_length_m == 274:
            warnings.append('Review the column containing the disputed 1919 L/min cell.')
        if reference_length_m in (427, 457):
            warnings.append('Printed A5 value; the training workbook lookup cache is unavailable here.')
    return {'table': table, 'reference_length_m': reference_length_m, 'reference_loss_kpa': reference_loss_kpa,
            'reference_flow_L_min': reference_flow,
            'drop_kpa': scaled_pressure_drop(length, reference_length_m, flow, reference_flow, reference_loss_kpa),
            'warnings': warnings}


def four_bed_subbranch_flow(gas):
    """Source examples for one four-bed sub-branch. Neither is an all-ward multiplier."""
    # HTM Part A (2006), §4.15, p. 25 (O2) and §4.65, p. 33 (VAC):
    # the cited examples refer to the sub-branch serving four beds.
    key = {'O2': 'oxygen_ward', 'VAC': 'vacuum_ward'}[gas]
    return load('supplement_2006')[key]['four_bed_subbranch_L_min']


def oxygen_department_flow(ward_flows, *, markedly_unequal):
    """§4.16, largest ward plus half the remainder. §4.17 requires separate assessment."""
    # HTM Part A (2006), §4.17, p. 25: a markedly larger ward requires
    # representative averaging. Requiring an explicit assessment is library policy.
    if markedly_unequal is not False:
        raise ValueError('Assess representative averaged ward flows under §4.17 before calculation')
    values = [_quantity('ward_flow_L_min', q, positive=True) for q in ward_flows]
    if len(values) < 2:
        raise ValueError('The multi-ward rule requires two or more ward units')
    # HTM Part A (2006), §4.16, p. 25: largest actual ward load plus half the
    # other actual loads. Table 13 (p. 26) uses a representative Qw and a count;
    # this form retains the separate inputs and the original summation order.
    return (math.fsum(values) + max(values)) / 2


def agss_suite_plant_flow(suites, profile):
    """Operating-suite contribution alone, §§4.75 and 10.15–10.16. Equipment profile required."""
    config = load('supplement_2006')['agss']
    n = _count('suites', suites, positive=True)
    # HTM Part A (2006), §4.75, p. 35 and §10.15, p. 93:
    # count the potentially simultaneous operating-suite terminals for plant sizing.
    outlets = n * config['simultaneous_terminals_per_operating_suite_for_plant']
    # §10.16 and its performance table, p. 93: take the maximum L/min
    # for the selected receiving/transfer system at its specified resistance.
    unit_flow = config['profiles'][profile]['maximum_flow_L_min']
    return {'simultaneous_outlets': outlets, 'unit_flow_L_min': unit_flow, 'flow_L_min': outlets * unit_flow}


def oxygen_operational_stock(annual_volume, planned_growth_per_day, natural_growth_per_day, delivery_days):
    """§§6.153–6.155. All volumes on the same physical basis; growth increments are volumes/day."""
    # HTM Part A (2006), §§6.153–6.155, p. 59: annual consumption / 365;
    # add planned and natural daily growth, then multiply by delivery period.
    divisor = load('supplement_2006')['oxygen_stock']['annual_to_daily_divisor']
    current = _quantity('annual_volume', annual_volume, positive=True) / divisor
    daily = current + _quantity('planned_growth_per_day', planned_growth_per_day) + _quantity(
        'natural_growth_per_day', natural_growth_per_day)
    return {'current_volume_per_day': current, 'predicted_volume_per_day': daily,
            'operational_volume': daily * _quantity('delivery_days', delivery_days, positive=True)}


def primary_cylinder_banks(gas, daily_consumption_L, usable_L_per_cylinder):
    """Usual two-day primary bank under §§5.2–5.3, subject to project risk assessment.
    Apply to a primary compressed-gas manifold only. The spare count is additional stock.
    """
    # Scope of this helper: primary compressed-gas manifolds. HTM Part A (2006),
    # §5.4 and Table 22, p. 36, distinguish nominal from usable cylinder volume.
    if gas not in {'O2', 'N2O', 'N2O_O2', 'MA4', 'SA7'}:
        raise ValueError('Primary-bank example is not defined for this service')
    rules = load('supplement_2006')['cylinders']
    daily = _quantity('daily_consumption_L', daily_consumption_L, positive=True)
    capacity = _quantity('usable_L_per_cylinder', usable_L_per_cylinder, positive=True)
    # §§5.2–5.3, p. 36: two connected banks, usually two days per bank and
    # one spare bank change (two for the mixture). Round up to whole cylinders.
    count = math.ceil(daily * rules['usual_days_per_bank'] / capacity)
    spares = rules['local_spare_bank_changes_N2O_O2' if gas == 'N2O_O2' else 'local_spare_bank_changes']
    return {'per_bank': count, 'connected': rules['banks_primary'] * count, 'additional_spares': spares * count}
