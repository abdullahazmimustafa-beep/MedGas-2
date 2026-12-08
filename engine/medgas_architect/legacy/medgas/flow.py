"""حساب التدفق التصميمي والمنوّع وفق HTM 02-01 Part A، طبعة 2006، الفصل 4.

يختار الغاز والقسم صفًا من medgas/data/flow_rules.json. أرقام الصفحات مطبوعة:
O2 جدول 13 ص26، وN2O جدول 15 ص28، وخليط N2O/O2 جدول 16 ص29.
MA4 جدول 18 ص31، وSA7 جدول 20 ص32، وVAC جدول 21 ص34.
لـHe/O2 يرد تدفق المخرج في جدول 12 ص23، والتنويع في حاشية 3 لجدول 18
ص31 والفقرة 4.73 ص33.
لـAGSS جدول غير مرقّم بعد الفقرة 4.75 ص35. يحمل كل صف معاملاته الخاصة.
"""
from .tables import load, norm_gas
from .edition2006 import _count

def _rows(gas):
    """طبّع اسم الخدمة قبل قراءة جدولها؛ MA7 مثلاً هو SA7 في هذه الرسومات."""
    g = norm_gas(gas)
    gases = load('flow_rules')['gases']
    if g not in gases:
        raise KeyError(f'no flow rules for gas {gas!r}; available: {sorted(gases)}')
    return g, gases[g]

def list_rules(gas):
    """[(key, label)] for one gas."""
    return [(r['key'], r['label']) for r in _rows(gas)[1]['rows']]

def _rule(gas, key):
    g, t = _rows(gas)
    for r in t['rows']:
        if r['key'] == key:
            return g, t, r
    raise KeyError(f'{g}: no rule {key!r}; available: {[r["key"] for r in t["rows"]]}')

def design_flow(gas, key, V=None):
    """اقرأ عمود تدفق المخرج الواحد (لتر/دقيقة)؛ يعيد الصف الفارغ None.

    قيمة V في صفوف AGSS تتبع أداء نظام الاستخلاص عند مقاومة محددة
    (HTM 02-01 Part A، 2006، §4.75 ص35 و§10.16 ص93). القيمة الافتراضية
    في ملف القواعد تعيد اختيار المصنّف عند غياب اختيار آخر.
    """
    g, t, r = _rule(gas, key)
    d = r['design_flow']
    if d == 'V':
        if V is not None and V not in t['V_options_L_min']:
            raise ValueError('Select an AGSS flow from the equipment performance profile')
        return V if V is not None else t['V_default']
    return d

def diversified_flow(gas, key, n=1, nW=1, V=None):
    """احسب حمل المجموعة Q باللتر/دقيقة باستخدام صف الغاز والوظيفة السريرية.

    يحدّد مفتاح جداول 13–21 ص27 والملاحظة ص22 وحدة العد. يمثّل n مواضع
    السرير أو العلاج أو الغرف، بحسب الصف؛ وللعمليات يمرر المستدعي عدد
    الصالات nT أو الأجنحة الجراحية nS. صف VAC للأجنحة المتعددة يطبع n؛
    يجب تحديد نطاق المجموعة قبل تمرير العدد، خصوصًا عند استرجاع مصنّف محمد.
    أمّا nW فيطبّق على صف ward_block للأوكسجين والهواء الطبي.
    """
    g, table, row = _rule(gas, key)
    rule = row['rule']
    kind = rule['kind']
    n = _count('n', n)
    nW = _count('nW', nW, positive=True)
    if g == 'AGSS' and V is not None and V not in table['V_options_L_min']:
        raise ValueError('Select an AGSS flow from the equipment performance profile')
    # صف «لا حمل إضافيًا» يخص مجموع الشبكة؛ قد يظل للمخرج تدفق تصميم مفرد.
    if kind == 'no_additional' or n == 0:
        return 0.0
    vn = rule.get('valid_n')
    # جدول SA7 رقم 20 ص32 يترك أربع صالات بالضبط خارج صفَّيه؛ حدود الصف في JSON.
    if vn and not (vn.get('min', 0) <= n <= vn.get('max', float('inf'))):
        raise ValueError(f'{g} rule {key!r} is printed only for n in {vn}; n={n} is outside it (see flow_rules.json notes)')
    if kind == 'constant':
        return float(rule['a'])
    if kind == 'linear':
        # a حمل الموضع الأول، وstep الزيادة لكل موضع تالٍ من صف الخدمة نفسه.
        num, den = rule['step']
        return rule['a'] + (n - 1) * num / den
    if kind == 'per_unit':
        return rule['a'] * n * rule['factor']
    if kind == 'linear_V':
        # جدول §4.75 ص35 ينوّع حمل القسم. حساب محطة AGSS للجناح يتبع §10.15 ص93.
        v = V if V is not None else table['V_default']
        num, den = rule['step']
        return v + (n - 1) * v * num / den
    if kind == 'ward_block':
        # جدول 13 ص26 وجدول 18 ص31 يستعملان حملاً تمثيليًا واحدًا Qw وعدد الأجنحة.
        # عند توافر أحمال O2 الفردية تُراجع §§4.16–4.17 ص25 في oxygen_department_flow.
        qw = diversified_flow(g, rule['base'], n, V=V)
        additional_ward_fraction = table['ward_block']['additional_ward_fraction']
        return qw * (1 + (nW - 1) * additional_ward_fraction)
    if kind == 'alias':
        return diversified_flow(g, rule['base'], n, nW=nW, V=V)
    raise ValueError(f'unknown rule kind {kind!r}')
