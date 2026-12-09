"""من نموذج الشبكة إلى التدفق ومسار فقد الضغط، بقواعد محمد المعتمدة وحدها.

نموذج الشبكة (JSON) يصف ما قُرئ من الرسم وأكّده المهندس: المجموعات (صندوق صمامات، قسم،
عدد الوحدات لكل غاز) وشجرة الأنابيب لكل غاز من المجموعات إلى المصدر. لا يحمل النموذج صيغة
ولا حدًّا ولا اسم قاعدة: هذه كلها من approved_rules.json. صيغة النموذج في رأس reader/apply_review.py وفي AGENTS.md.

    result = solve(model)
    result['totals']['O2'], result['paths']['O2']['total']

القواعد المطبّقة: المجموعة صندوق الصمامات (س9)، n لكل غاز (س10)، الجمع المباشر بين
المجموعات، المسار من أبعد وحدة في المبنى إلى المصدر (س13، س14)، طول الصف = المرسوم + 10%
+ 5 م لكل طابق + النزول عند الوحدة مقرَّبًا للأعلى (س15–س17)، والحدود لكل المشاريع (س19).
"""
from .approved import (approved_flow, approved_project, approved_rule, approved_rules,
                       design_length, is_provisional, minimum_diameter, unit_drop)
from .edition2006 import _count, _quantity
from .pressure import segment_drop, system_of
from .tables import norm_gas

FLOW_GASES = ('O2', 'N2O', 'MA4', 'SA7', 'VAC', 'AGSS', 'CO2')
PRESSURE_GASES = ('O2', 'N2O', 'MA4', 'SA7', 'VAC', 'CO2')        # س12: لا ورقة ضغط لـAGSS
UNIT_TYPES = ('bedhead', 'wall_outlet', 'pendant')


def formula_text(department, gas):
    """The approved formula as Mohammed's sheets print it, e.g. '40 + (n-1)*40/4'."""
    r = approved_rule(department, gas)
    if r['kind'] == 'linear':
        return '%g + (n-1)*%g/%g' % (r['a'], r['step'][0], r['step'][1])
    if r['kind'] == 'per_unit':
        return '%g*n' % r['a']
    return '%g + (n-1)*%g/2 حتى 4 صالات، و/4 لأكثر' % (r['a'], r['step_up_to_4'][0])


def excel_formula(department, gas, n_ref):
    """The same formula as a live Excel expression on the cell that holds n."""
    r = approved_rule(department, gas)
    if r['kind'] == 'linear':
        body = '%g+(%s-1)*%g/%g' % (r['a'], n_ref, r['step'][0], r['step'][1])
    elif r['kind'] == 'per_unit':
        body = '%g*%s' % (r['a'], n_ref)
    else:
        body = '%g+(%s-1)*%g/IF(%s<=4,%g,%g)' % (r['a'], n_ref, r['step_up_to_4'][0], n_ref,
                                                 r['step_up_to_4'][1], r['step_above_4'][1])
    return '=IF(%s=0,0,%s)' % (n_ref, body)


def _tags(count):
    """A, B, ... Z, AA, AB ... for count + 1 points."""
    out = []
    for i in range(count + 1):
        s, k = '', i
        while True:
            s = chr(65 + k % 26) + s
            k = k // 26 - 1
            if k < 0:
                break
        out.append(s)
    return out


def _groups(model, issues):
    groups, seen = [], set()
    for g in model.get('groups', []):
        gid = g['id']
        if gid in seen:
            raise ValueError(f'معرّف مجموعة مكرّر: {gid}')
        seen.add(gid)
        units = {}
        for gas, n in g.get('units', {}).items():
            units[norm_gas(gas)] = _count(f'{gid}.{gas}', n)
        unit_type = g.get('unit_type', 'bedhead')
        if unit_type not in UNIT_TYPES:
            raise ValueError(f'{gid}: نوع وحدة غير معروف {unit_type!r}. المتاح: {UNIT_TYPES}')
        runs = {norm_gas(k): v for k, v in g.get('runs', {}).items()}
        groups.append(dict(g, units=units, unit_type=unit_type, runs=runs))
    return groups


def solve(model):
    """Flows of every group, floor and building totals, and the index path of every gas."""
    rules = approved_rules()
    project = approved_project()
    issues = []
    groups = _groups(model, issues)
    by_id = {g['id']: g for g in groups}
    pipe_level = model.get('pipe_level_m', rules['pressure']['unit_drop']['pipe_level_m'])
    floor_m = rules['pressure']['floor_crossing_m']['value']

    flows, floor_totals, totals = {}, {}, {}
    for g in groups:
        flows[g['id']] = {}
        for gas, n in g['units'].items():
            try:
                q = approved_flow(g['department'], gas, n)
            except KeyError as ex:
                issues.append(f"{g['id']} ({g.get('name', '')}): لا صيغة معتمدة لـ{gas} في القسم {g['department']}. {ex.args[0]}")
                continue
            flows[g['id']][gas] = {'n': n, 'flow': q, 'formula': formula_text(g['department'], gas),
                                  'provisional': is_provisional(g['department'], gas)}
            floor_totals.setdefault(g['floor'], {}).setdefault(gas, 0.0)
            floor_totals[g['floor']][gas] += q
            totals[gas] = totals.get(gas, 0.0) + q

    paths = {}
    networks = {norm_gas(k): v for k, v in model.get('networks', {}).items()}
    for gas in PRESSURE_GASES:
        users = [g for g in groups if flows[g['id']].get(gas, {}).get('n')]
        if not users:
            continue
        net = networks.get(gas)
        if not net:
            issues.append(f'{gas}: لا شبكة لهذا الغاز في النموذج، فلا يُحسب مسار ضغطه.')
            continue
        paths[gas] = _path(gas, net, users, by_id, flows, project, pipe_level, floor_m, issues)
    for gas in networks:
        if gas not in PRESSURE_GASES:
            issues.append(f'{gas}: لا ورقة ضغط لهذا الغاز (جواب محمد س12)، وشبكته في النموذج لم تُستعمل.')
    return {'project': model.get('project', ''), 'rules_version': rules['version'], 'pipe_level_m': pipe_level,
            'groups': groups, 'flows': flows, 'floor_totals': floor_totals, 'totals': totals,
            'paths': paths, 'issues': issues,
            'assumptions': rules.get('working_assumptions', {}).get('items', [])}   # فارغة منذ v1.17: أكّدها محمد


def _path(gas, net, users, by_id, flows, project, pipe_level, floor_m, issues):
    if 'path' in net:
        return _read_path(gas, net, by_id, flows, project, pipe_level, issues)
    source = net['source']
    up = {}
    for e in net['edges']:
        if e['from'] in up:
            raise ValueError(f"{gas}: للعقدة {e['from']} أكثر من أنبوب باتجاه المصدر. الشبكة يجب أن تكون شجرة.")
        _quantity('drawn_m', e['drawn_m'])
        up[e['from']] = e

    def chain(node):
        out, seen = [], set()
        while node != source:
            if node in seen:
                raise ValueError(f'{gas}: حلقة في الشبكة عند {node}.')
            seen.add(node)
            if node not in up:
                return None
            out.append(up[node])
            node = up[node]['to']
        return out

    carried = {}                                   # id(edge) -> groups whose flow passes through it
    chains = {}
    unconnected = []
    for g in users:
        c = chain(g['id'])
        if c is None:
            issues.append(f"{gas}: المجموعة {g['id']} ({g.get('name', '')}) غير موصولة بالمصدر في النموذج، وتدفقها خارج المسار.")
            unconnected.append(g['id'])
            continue
        chains[g['id']] = c
        for e in c:
            carried.setdefault(id(e), []).append(g['id'])
    if not chains:
        return {'rows': [], 'total': None, 'ok': False, 'unit': None, 'allowed': None, 'within_limit': None,
                'index_group': None, 'candidates': [], 'unconnected_groups': unconnected, 'unconnected_flow': 0.0}

    def reach(gid):
        g = by_id[gid]
        inner = sum(_quantity('drawn_m', r['drawn_m']) for r in g['runs'].get(gas, []))
        return inner + sum(e['drawn_m'] + e.get('floors', 0) * floor_m for e in chains[gid])

    candidates = sorted(((round(reach(gid), 2), gid) for gid in chains), reverse=True)
    index = candidates[0][1]                        # س13: أبعد وحدة عن المحطة في المبنى كله
    g = by_id[index]

    stretches = []
    for r in g['runs'].get(gas, []):
        n = _count('n', r['n'], positive=True)
        if n > g['units'][gas]:
            raise ValueError(f"{gas}: المقطع داخل {index} يحمل n={n} وهو أكبر من عدد المجموعة.")
        stretches.append({'to': r.get('to', ''), 'drawn_m': r['drawn_m'], 'floors': 0, 'diameter_mm': r.get('diameter_mm'),
                          'flow': approved_flow(g['department'], gas, n), 'n': n, 'groups': [],
                          'note': r.get('note', ''), 'assumed': bool(r.get('assumed'))})
    for e in chains[index]:
        ids = carried[id(e)]
        stretches.append({'to': e['to'], 'drawn_m': e['drawn_m'], 'floors': _count('floors', e.get('floors', 0)),
                          'diameter_mm': e.get('diameter_mm'), 'flow': sum(flows[i][gas]['flow'] for i in ids),
                          'n': None, 'groups': ids, 'note': e.get('note', ''), 'assumed': bool(e.get('assumed'))})

    return _rows(gas, stretches, g, index, net.get('source_name', source), candidates[:5], by_id, flows, project, pipe_level, issues, unconnected)


def _read_path(gas, net, by_id, flows, project, pipe_level, issues):
    """The index path as the drawing reader wrote it: rows from the farthest unit to the source,
    each with the groups it carries whole and, at most, one group carried in part (n units)."""
    index = net['index_group']
    g = by_id[index]
    stretches = []
    for r in net['path']:
        ids = [i for i in r.get('whole', []) if i in by_id and gas in flows[i]]
        flow = sum(flows[i][gas]['flow'] for i in ids)
        part, n = r.get('partial'), None
        if part and part['group'] in by_id and gas in flows[part['group']]:
            pg = by_id[part['group']]
            n = min(_count('n', part['n'], positive=True), pg['units'][gas])
            flow += approved_flow(pg['department'], gas, n)
        stretches.append({'to': r.get('to', ''), 'drawn_m': _quantity('drawn_m', r['drawn_m']), 'floors': _count('floors', r.get('floors', 0)),
                          'diameter_mm': r.get('diameter_mm'), 'flow': flow, 'n': n, 'partial_group': part['group'] if n else None,
                          'groups': ids, 'note': r.get('note', ''), 'assumed': bool(r.get('assumed')), 'size_read_assumed': bool(r.get('size_assumed')),
                          'size_proposed': bool(r.get('size_proposed'))})
    stretches = [x for x in stretches if x['flow'] > 0]
    missing = []
    if stretches:
        carried = set(stretches[-1]['groups']) | ({stretches[-1]['partial_group']} - {None})
        missing = [i for i, f in flows.items() if gas in f and f[gas]['flow'] > 0 and i not in carried]
        if missing:
            lost = sum(flows[i][gas]['flow'] for i in missing)
            issues.append(f"{gas}: الصف الأخير عند المصدر لا يحمل {lost:g} لتر/دقيقة من المجموعات {', '.join(missing)}: غير موصولة في النموذج.")
    reach = net.get('reach_m', sum(x['drawn_m'] for x in stretches))
    return _rows(gas, stretches, g, index, net.get('source_name', net.get('source', '')), [(reach, index)], by_id, flows, project, pipe_level, issues, missing)


def _choose_sizes(gas, system, items, allowed, project, issues):
    """س18: للصفوف التي لا قطر مكتوب لها في الرسم، أصغر أقطار متدرّجة تُبقي مجموع فقد المسار تحت الحد.
    الأقطار المقروءة من الرسم ثابتة. يبدأ كل صف مجهول بأصغر قطر يغطّي تدفقه ولا يقل عما قبله باتجاه الوحدة،
    ثم يُكبَّر في كل خطوة الصف الذي يعطي أكبر نقص في الفقد، حتى ينزل المجموع تحت الحد."""
    from .pressure import _table
    dias = sorted(_table(system, project)['diameters_mm'])

    def drop(d, it):
        r = segment_drop(system, d, it['length'], it['flow'], project=project)
        return r['drop'] if r['ok'] else None

    low = minimum_diameter(gas)
    for it in items:
        if it['free']:
            it['d'] = next((c for c in dias if c >= low and drop(c, it) is not None), dias[-1])
        low = max(low, it['d'])
    free = [i for i, it in enumerate(items) if it['free']]
    if not free:
        return
    while True:
        drops = [drop(it['d'], it) for it in items]
        if None in drops or sum(drops) <= allowed:
            return
        best = None
        for i in free:
            bigger = next((c for c in dias if c > items[i]['d']), None)
            if bigger is None:
                continue
            change = {j: max(items[j]['d'], bigger) for j in free if j >= i}      # ما بعده باتجاه المصدر لا يكون أضيق منه
            new = {j: drop(d, items[j]) for j, d in change.items()}
            if None in new.values():
                continue
            gain = sum(drops[j] - new[j] for j in change)
            if gain > 1e-12 and (best is None or gain > best[0]):
                best = (gain, change)
        if best is None:
            issues.append(f"{gas}: الأقطار المقروءة من الرسم تُبقي فقد المسار فوق الحد {allowed:g} حتى بأكبر قطر للمقاطع غير المكتوبة.")
            return
        for j, d in best[1].items():
            items[j]['d'] = d


def _rows(gas, stretches, g, index, source_name, candidates, by_id, flows, project, pipe_level, issues, unconnected=()):
    system = system_of(gas, project)
    tags = _tags(len(stretches))
    allowed = project['path_loss_limits'][norm_gas(gas)]['value']
    items = []
    for i, s in enumerate(stretches):
        length = design_length(s['drawn_m'], floors_crossed=s['floors']) if i else \
            design_length(s['drawn_m'], floors_crossed=s['floors'], unit=g['unit_type'], pipe_level_m=pipe_level)
        # size_proposed: a size already calculated for the whole pipe tree (closed loop, Q18 on every path).
        # It is kept as given, and still shown as a proposal, not as a size read from the drawing.
        proposed = bool(s.get('size_proposed')) and s['diameter_mm'] is not None
        free = (s['diameter_mm'] is None or bool(s.get('size_read_assumed'))) and not proposed
        items.append({'length': length, 'flow': s['flow'], 'free': free, 'd': s['diameter_mm'], 'proposed': proposed})
    _choose_sizes(gas, system, items, allowed, project, issues)
    rows, ok = [], True
    for i, s in enumerate(stretches):
        drop_m = unit_drop(g['unit_type'], pipe_level) if i == 0 else 0.0
        length, d, size_assumed = items[i]['length'], items[i]['d'], items[i]['free'] or items[i]['proposed']
        notes = [s['note']] if s['note'] else []
        if size_assumed:
            notes.append('القطر غير مكتوب عند هذا المقطع في الرسم؛ اقتُرح أصغر قطر متدرّج يُبقي فقد المسار تحت الحد (س18). يُراجَع')
        res = segment_drop(system, d, length, s['flow'], project=project)
        if not res['ok']:
            ok = False
            notes.append(f'التدفق أعلى من أعلى مستوى في الجدول للقطر {d} مم؛ يُراجَع القطر')
            issues.append(f"{gas} {tags[i]}-{tags[i + 1]}: القطر {d} مم لا يغطّي {s['flow']:g} لتر/دقيقة عند {length:g} م.")
        rows.append({'tag': f'{tags[i]}-{tags[i + 1]}', 'to': s['to'], 'drawn_m': s['drawn_m'], 'floors': s['floors'],
                     'drop_m': drop_m, 'length_m': length, 'flow': s['flow'], 'n': s['n'], 'groups': s['groups'],
                     'partial_department': by_id[s['partial_group']]['department'] if s.get('partial_group') else (g['department'] if s['n'] is not None else None),
                     'diameter_mm': d, 'size_assumed': size_assumed, 'assumed': s['assumed'],
                     'table_length_m': res['table_length_m'], 'table_flow': res['table_flow_used'],
                     'level': res['level'], 'drop': res['drop'], 'ok': res['ok'], 'notes': notes})
    limit = project['path_loss_limits'][norm_gas(gas)]
    total = sum(r['drop'] for r in rows) if ok else None
    unconnected = list(unconnected)
    return {'system': system, 'unit': limit['unit'], 'allowed': limit['value'], 'rows': rows, 'ok': ok,
            'unconnected_groups': unconnected, 'unconnected_flow': sum(flows[i][gas]['flow'] for i in unconnected),
            'total': total, 'within_limit': None if total is None else total <= limit['value'],
            'length_m': sum(r['length_m'] for r in rows), 'index_group': index,
            'index_name': g.get('name', ''), 'unit_type': g['unit_type'], 'source': source_name,
            'candidates': candidates}
