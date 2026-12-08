// The engine's notes (English, written for the audit sheet) read back for the engineer: plain Arabic, with names,
// gases, layers and ids kept as written and isolated left to right inside the Arabic sentence. Only notes whose form is
// known are rewritten; anything else is shown as the engine wrote it. Runs in the page and under node (tests).
'use strict';
(function (root) {
  const LRI = '⁦', PDI = '⁩';
  const L = (s) => LRI + s + PDI;                                   // a left-to-right piece inside a right-to-left sentence
  const gas = (g) => String(g).trim().replace(/\bSA7\b/g, 'MA7');
  const gases = (s) => String(s).split(/\s*,\s*/).map(gas).join(', ');
  const DEPT = { ward: 'جناح', theatre: 'عمليات', treatment: 'علاج', nicu: 'حضانة NICU', icu: 'عناية مركزة', ldr: 'ولادة', recovery: 'إفاقة', emergency: 'طوارئ', critical: 'عناية حرجة', plant: 'محطة' };
  const dep = (d) => DEPT[String(d).toLowerCase()] || d;

  const FORMS = [
    ['departments', /^departments \{(.*)\}: flows use '([^']+)' for the whole group/i, (m) => ({
      departments: [...m[1].matchAll(/'([^']+)':\s*(\d+)/g)].map((x) => [x[1], Number(x[2])]), used: m[2] })],
    ['box_gas', /^the units of the group need (.+?), but valve box '(.+?)' lists only (.+?): the pipe is drawn past the box/i, (m) => ({ need: m[1], box: m[2], lists: m[3] })],
    ['pendant', /^rule (\S+) \(.*\) gives ([A-Z0-9, ]+), but no riser of that gas is marked on this floor/i, (m) => ({ rule: m[1], gases: m[2] })],
    ['extra_circles', /^(\d+) riser circles outside the main row on this floor/i, (m) => ({ n: Number(m[1]) })],
    ['repeated_circle', /^more than one riser circle for (\S+) in the row/i, (m) => ({ gas: m[1] })],
    ['plant_group', /^another group of plant items/i, () => ({})],
    ['non_gas_layer', /^terminal symbol on a non-gas layer/i, () => ({})],
    ['unknown_block', /^block on a gas layer with an unknown name/i, () => ({})],
    ['no_zone', /^terminal outside every MG-ZONE group/i, () => ({})],
    ['outside_floor', /^terminal outside every floor/i, () => ({})],
    ['overlap', /^terminal inside several groups/i, () => ({})],
    ['measured', /^(\d+) FAIL, (\d+) UNVERIFIED of (\d+)$/i, (m) => ({ fail: Number(m[1]), unverified: Number(m[2]), of: Number(m[3]) })],
    ['rule_cover', /^(\d+) of (\d+) units with (\S+) outside the rule; (\d+) placed by unit type or in rooms without a readable name$/i, (m) => ({ out: Number(m[1]), of: Number(m[2]), gas: m[3], typed: Number(m[4]) })],
    ['beds_estimate', /hospital size is an ESTIMATE \((\d+) marked units outside theatres\)/i, (m) => ({ units: Number(m[1]) })],
  ];

  function read(note) {
    const s = String(note || '').trim();
    for (const [kind, re, f] of FORMS) {
      const m = re.exec(s);
      if (m) return Object.assign({ kind, raw: s }, f(m));
    }
    return { kind: 'raw', raw: s };
  }

  function text(r, lang) {
    if (!r || !r.raw) return '';
    if (lang === 'en') {
      if (r.kind === 'departments') return `Departments: ${r.departments.map(([d, n]) => d + ' ' + n).join(', ')}. Flows of the whole group as “${r.used}”.`;
      return r.raw;
    }
    switch (r.kind) {
      case 'departments': return `الأقسام: ${r.departments.map(([d, n]) => dep(d) + ' ' + n).join('، ')}. حُسب تدفق المجموعة كلها كأنها «${dep(r.used)}».`;
      case 'box_gas': return `وحدات المجموعة تحتاج ${L(gases(r.need))}، وصندوق الصمامات ${L(r.box)} لا يذكر إلا ${L(gases(r.lists))}. رُسم الأنبوب مارًّا بجانب الصندوق؛ تأكد من طريقة عزل هذا الغاز.`;
      case 'pendant': return `حسب القاعدة ${L(r.rule)} تحتاج غرفة العمليات ${L(gases(r.gases))}، ولا صاعد لهذا الغاز في هذا الطابق، فلم تُرسم. حدّد الصاعد، أو اكتب تخصص غرفة العمليات.`;
      case 'extra_circles': return `${r.n} ${r.n >= 3 && r.n <= 10 ? 'دوائر' : 'دائرة'} صاعد خارج الصف الرئيسي في هذا الطابق لم تُستعمل (صاعد ثانٍ؟).`;
      case 'repeated_circle': return `أكثر من دائرة صاعد لغاز ${L(gas(r.gas))} في الصف: استُعملت الأولى.`;
      case 'plant_group': return 'مجموعة أخرى من معدّات المحطة: أُخذ المصدر عند المجموعة الأكبر. تأكد من ذلك.';
      case 'non_gas_layer': return 'رمز مخرج على طبقة ليست طبقة غاز.';
      case 'unknown_block': return 'بلوك على طبقة غاز باسم غير معروف وخارج كل مجموعة: لم يُستعمل.';
      case 'no_zone': return `وحدة خارج كل مجموعات ${L('MG-ZONE')}: لم تُرسم.`;
      case 'outside_floor': return 'وحدة خارج كل الطوابق.';
      case 'overlap': return `وحدة داخل أكثر من مجموعة ${L('MG-ZONE')}.`;
      case 'measured': return r.unverified ? `لم تتحقّق في ${r.fail}، ولم يُتحقّق منها في ${r.unverified}، من ${r.of}.` : `لم تتحقّق في ${r.fail} من ${r.of}.`;
      case 'rule_cover': return `${r.out} من ${r.of} وحدة فيها ${L(gas(r.gas))} خارج القاعدة؛ ${r.typed} منها حُدّدت من نوع الوحدة أو في غرف بلا اسم مقروء.`;
      case 'beds_estimate': return `حجم المستشفى تقدير (${r.units} وحدة خارج العمليات): أدخل عدد الأسرّة في المشروع.`;
      default: return L(r.raw);
    }
  }

  // One call for the page: the note in the interface language.
  const say = (note) => text(read(note), root && root.MGLang ? root.MGLang.get() : 'ar');
  // Short titles the engine gives a decision or an unrouted outlet (fixed phrases in its source).
  const TITLES = {
    'department of zone': 'قسم المنطقة',
    'floor alignment': 'محاذاة الطوابق',
    'gas of a theatre pendant without a riser': 'غاز لعمود عمليات بلا صاعد',
    'group gas not listed by its valve box': 'غاز لا يذكره صندوق الصمامات',
    'group mixes departments': 'مجموعة تجمع أكثر من قسم',
    'riser on the plant floor': 'الصاعد في طابق المحطة',
    'riser on this floor': 'الصاعد في هذا الطابق',
    'riser shaft': 'موضع الصاعد',
    'source location': 'موضع المصدر',
    'terminal on another floor than its avsu': 'مخرج في طابق غير طابق صندوقه',
    "connection point lies on another zone's pipe run": 'نقطة الوصل على خط منطقة أخرى',
    'connection point not reachable (in structure or outside)': 'نقطة الوصل لا تُبلغ: داخل الإنشاءات أو خارج المبنى',
    'no passable route (blocked by structure, envelope or prohibited spaces)': 'لا مسار ممكن: تسدّه الإنشاءات أو حدود المبنى أو غرف ممنوعة',
    "the only free connection side lies across a space the engineer's rules close": 'الجهة الوحيدة الحرة للوصل تمر بغرفة تمنعها قواعدك',
    'no riser planned for this floor': 'لا صاعد مخطط لهذا الطابق',
    'riser point not on a passable cell': 'نقطة الصاعد في موضع لا يمر منه أنبوب',
    'avsu point not passable': 'نقطة الصندوق في موضع لا يمر منه أنبوب',
    'no free cell for the avsu': 'لا موضع حر للصندوق',
    'no passable cell near the source': 'لا موضع حر قرب المصدر',
  };
  function title(t) { const k = String(t == null ? '' : t).trim(); return TITLES[k.toLowerCase()] || k; }

  // A mixed-departments note as the cells of a table row (Arabic); null for any other note.
  function deptRow(note) {
    const r = read(note);
    if (r.kind !== 'departments') return null;
    return { departments: r.departments.map(([d, n]) => dep(d) + ' ' + n).join('، '), assumed: `حُسب تدفق المجموعة كلها كأنها «${dep(r.used)}»` };
  }
  const api = { read, text, say, dep, title, deptRow };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.MGEngText = api;
})(typeof window !== 'undefined' ? window : null);
