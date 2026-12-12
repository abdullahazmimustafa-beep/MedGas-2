// "Calculation only — drawing already piped" (kind "takeoff", outside the five steps of a project): choose the DXF and
// its unit, run, answer what the takeoff could not settle (the layer table first, then the picture questions), run again
// with the answers until nothing blocks or the engineer finishes with what is calculated, and read the result. Every
// figure on these pages comes from the run's takeoff.json through the main process (lib/takeoffRun.js); the pages
// never read or write a path themselves. The pure parts are exported for `node --test`; the pages are window.MGTakeoff.
'use strict';
(function (root) {
  const tr = (s, a) => (root.tr ? root.tr(s, a) : (a ? String(s).replace(/\{(\d+)\}/g, (m, i) => (a[i] === undefined || a[i] === null ? '' : String(a[i]))) : String(s)));
  const trn = (n, forms) => (root.trn ? root.trn(n, forms) : tr(forms[3], [n]));
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const UNKNOWN = 'unknown';

  // ---------- texts ----------
  const KIND_TITLE = {
    layer_gas: tr('أي غاز وأي قطر على هذه الطبقة؟'), colour_conflict: tr('لون الخط يخالف طبقته: أي غاز هو؟'), gas_conflict: tr('نص القطر يذكر غازًا غير غاز الأنبوب'),
    diameter_conflict: tr('القطر المكتوب يخالف قطر الطبقة'), ambiguous_label: tr('نص قطر لا يُعرف أنبوبه'), text_conflict: tr('نصّا قطر مختلفان على مقطع واحد'), attach: tr('وحدة بجانب نهاية أنبوب: هل هي موصولة به؟'),
    source: tr('من أين يبدأ هذا الغاز؟'), source_choice: tr('أي محطة هي مصدر هذا الغاز؟'), symbol: tr('ما هذا الرمز؟'), department: tr('أي قسم هذا؟'),
    dead_end: tr('أنابيب تنتهي بلا وحدة'), size_differs: tr('القطر المرسوم يخالف المحسوب (معلومة)'),
  };
  const OPTION = {
    ignore: tr('تجاهلها في الحساب'), remove: tr('احذفها من الحساب'), layer: tr('كما تقول الطبقة'), text: tr('كما يقول النص'), nearest: tr('لأقرب أنبوب'),
    attach: tr('موصولة'), not_attached: tr('غير موصولة'), terminal: tr('مخرج'), plant: tr('محطة'), box: tr('صندوق صمامات'), line_valve: tr('صمام خط'),
    bed: tr('سرير'), not_in_drawing: tr('المصدر ليس في هذه الرسمة'), not_gas: tr('ليست طبقة غاز'), keep_written: tr('أبقِ المرسوم'), use_computed: tr('استعمل المحسوب'), computed: tr('استعمل المحسوب'),
  };
  const VERDICT = { 'within limit': tr('ضمن الحد'), 'over limit': tr('يتجاوز الحد'), 'not judged': tr('لم يُحكم'), 'flow only': tr('جريان فقط') };
  const UNIT_TYPE = { bedhead: tr('وحدة رأس السرير'), wall_outlet: tr('مخرج جداري'), pendant: tr('وحدة سقفية (pendant)') };
  // the words of an option; the same value reads differently by the kind of question (a symbol is not a "layer")
  // what a source flow figure is when it is not the flow at a source in the drawing (takeoff.json source_flow_basis)
  const FLOW_BASIS = { 'building total (no source in the drawing)': tr('مجموع المبنى (المصدر ليس في الرسمة)') };
  const OPTION_BY_KIND = { symbol: { not_gas: tr('ليس وحدة غاز طبي') } };
  const optionText = (q, value) => (typeof value === 'string' ? ((OPTION_BY_KIND[q.kind] || {})[value] || OPTION[value]) : undefined);
  const SOURCE = { saved: tr('محفوظ'), earlier: tr('جوابك السابق'), proposal: tr('مقترح'), undecided: tr('لم يُحدَّد'), earlier_not_gas: tr('جوابك السابق: ليست طبقة غاز') };
  const CONFIDENCE = { strong: tr('قوي: الاسم يذكر الغاز'), medium: tr('متوسط: اللون والأنابيب الموصولة'), weak: tr('ضعيف: اللون وحده'), none: tr('لا دليل على غاز') };

  // ---------- pure parts ----------
  const layerQuestions = (qs) => (qs || []).filter((q) => q.kind === 'layer_gas');
  const otherQuestions = (qs) => (qs || []).filter((q) => q.kind !== 'layer_gas');
  const gasesOf = (q) => (q.options || []).filter((o) => o && typeof o === 'object').map((o) => o.gas);

  // one row per layer question: what the table shows selected (this run's saved answer, else the engineer's earlier
  // answer for a layer of that name, else the takeoff's proposal) and where it came from
  function layerRows(questions, doc, memory) {
    const saved = (doc && doc.answers) || {};
    const mem = (memory && memory.layers) || {};
    return layerQuestions(questions).map((q) => {
      const L = q.layer || {};
      const name = L.name || (q.targets || [])[0];
      const confidence = L.confidence || 'none';
      // strong (the name tells the gas) and medium (colour and continued pipes agree) are shown selected as proposed;
      // a weak proposal (colour alone) or none is "not decided" until the engineer chooses
      let value = (confidence === 'strong' || confidence === 'medium') && q.recommended !== undefined ? q.recommended : null;
      let source = value === null ? 'undecided' : 'proposal';
      const before = earlierAnswer(mem[name], L, confidence);
      let earlier;
      if (saved[q.id]) { value = saved[q.id].value; source = 'saved'; }
      // an earlier "not a gas layer" on a layer whose NAME says a gas: shown beside the proposal, never selected for him
      else if (before === 'not_gas' && confidence === 'strong') { earlier = before; source = 'earlier_not_gas'; }
      else if (before !== undefined) { value = before; earlier = before; source = 'earlier'; }
      return { earlier, other: !!L.other, qid: q.id, layer: name, length_m: L.length_m === undefined ? null : L.length_m, evidence: (L.evidence || []).slice(),
        proposed: L.proposed === undefined ? null : L.proposed, confidence, value, source, gases: gasesOf(q), tubes: (L.tube_mm || []).slice() };
    });
  }
  // The earlier answer that may be proposed for a layer (lib/takeoffRun.earlier, the same rule): a name that carries a gas
  // word takes its earlier answer; a name without one takes only an earlier "not a gas layer", and only for the same proposal.
  function earlierAnswer(m, L, confidence) {
    if (!m || m.value === undefined) return undefined;
    if (confidence === 'strong') return m.name_gas === false ? undefined : m.value;
    return m.value === 'not_gas' && m.proposal === JSON.stringify([L.proposed ? L.proposed.gas : null, L.proposed ? L.proposed.diameter_mm : null, confidence]) ? m.value : undefined;
  }
  // "confirm all": the strong rows as shown, and every row the engineer chose himself; the rest are counted, not confirmed
  function confirmAll(rows, edits) {
    const has = (r) => !!edits && Object.prototype.hasOwnProperty.call(edits, r.qid) && edits[r.qid] !== null;
    const take = rows.filter((r) => has(r) || (r.confidence === 'strong' && r.value !== null && r.source !== 'saved' && r.source !== 'earlier_not_gas' && !r.other));
    const taken = new Set(take.map((r) => r.qid));
    return { items: layerItems(take, edits), remaining: rows.filter((r) => !taken.has(r.qid) && r.source !== 'saved' && !r.other).length };
  }
  // the answers the rows give, with the engineer's edits {qid: value} over what each row shows
  const layerItems = (rows, edits) => rows.map((r) => ({ qid: r.qid, value: edits && Object.prototype.hasOwnProperty.call(edits, r.qid) ? edits[r.qid] : r.value }));

  // a question's options as buttons; an option with numbered places on the picture is labelled with its numbers
  // ``place``: the place shown; a question answered place by place labels its options from that place only. A number
  // or a label repeated over places is given once (never "1, 1, 1 … nearest pipe, nearest pipe").
  function optionButtons(q, place) {
    const pls = q.per_place && place !== undefined && (q.places || [])[place] ? [q.places[place]] : (q.places || []);
    const cands = pls.flatMap((p) => (p.marks && p.marks.candidates) || []);
    const once = (xs) => Array.from(new Set(xs));
    return (q.options || []).map((o) => {
      const tags = cands.filter((c) => c.option !== null && c.option !== undefined && same(c.option, o));
      const label = tags.length ? once(tags.map((c) => c.tag)).join(', ') + ' · ' + once(tags.map((c) => c.label).filter(Boolean)).join(', ') : String(o);
      return { value: o, label, recommended: q.recommended !== null && q.recommended !== undefined && same(q.recommended, o) };
    });
  }
  // what the questions page shows: at most CAP questions; the others are counted ("n more after you answer these")
  const CAP = 25;
  function onScreen(doc) {
    const isOther = (q) => q.kind === 'layer_gas' && !!(q.layer && q.layer.other);
    const top = ((doc && doc.questions) || []).filter((q) => !isOther(q)), rest = ((doc && doc.items_to_check_questions) || []).filter((q) => !isOther(q));
    // layers with only the colour of a gas: not questions, listed collapsed under the layer table
    const others = ((doc && doc.questions) || []).concat((doc && doc.items_to_check_questions) || []).filter(isOther);
    return { shown: top.slice(0, CAP), more: rest.length + Math.max(0, top.length - CAP), others };
  }
  // the questions that still block (a gas, units or a verdict) and have no saved answer in this run's answers file
  // answered: a saved answer; for dead ends answered place by place, every place now asked is a declared unit or the
  // rest is ignored or removed
  function settled(q, saved) {
    if (!saved) return false;
    const v = saved.value;
    if (v && typeof v === 'object' && v.per_place) return (q.places || []).every((p) => p.target === undefined || Object.prototype.hasOwnProperty.call(v.per_place, p.target));
    if (q.kind !== 'dead_end' || !v || typeof v !== 'object') return true;
    return !!v.rest || deadPlaces(q).every((p) => (v.units || []).includes(p.key));
  }
  // an answer for one place of a question that may differ per place: the places answered before are kept
  function placeValue(q, target, option, before) {
    const kept = before && typeof before === 'object' && before.per_place ? before.per_place : {};
    const per = Object.assign({}, kept, { [target]: option });
    const out = {};
    for (const k of Object.keys(per).sort()) out[k] = per[k];
    return { per_place: out };
  }
  // The same count as the result screen and the workbook (the run's own blocking questions): an answer the run was
  // already given with that value (questions.json "answers_seen") settles nothing here; only one given since the run does.
  const canon = (v) => JSON.stringify(v, (k, x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.keys(x).sort().reduce((o, key) => { o[key] = x[key]; return o; }, {}) : x));
  const givenSince = (q, saved, seen) => !!saved && !(seen && Object.prototype.hasOwnProperty.call(seen, q.id) && canon(seen[q.id]) === canon(saved.value));
  const openBlocking = (qs, doc, seen) => (qs || []).filter((q) => {
    const saved = ((doc && doc.answers) || {})[q.id];
    return q.blocks && q.blocks.level !== 'none' && !(givenSince(q, saved, seen) && settled(q, saved));
  }).length;
  // the numbered places of a dead-end question (each may be declared a unit without a symbol)
  const deadPlaces = (q) => (q.places || []).flatMap((p) => ((p.marks && p.marks.candidates) || []).filter((c) => c.key).map((c) => ({ tag: c.tag, key: c.key, label: c.label })));
  // the answer "these places are units without a symbol": the ticked places (with those declared before), the unit type
  // and what happens to the rest (null = still asked). No place or no type: no answer.
  function declareValue(q, ticked, unitType, rest, before) {
    const types = (q.declare_units && q.declare_units.unit_types) || [];
    if (!ticked || !ticked.length || !types.includes(unitType)) return null;
    const kept = before && typeof before === 'object' && Array.isArray(before.units) ? before.units : [];
    return { units: Array.from(new Set(kept.concat(ticked))).sort(), unit_type: unitType, rest: rest || null };
  }
  const unitText = (u) => (typeof u === 'number' ? u + ' m' : String(u === undefined || u === null ? '' : u));
  const fmt = (x) => (x === null || x === undefined ? '—' : x === UNKNOWN ? tr('غير معروف') : String(x));

  // ---------- the pages ----------
  let C = null;
  // Children are flattened to any depth and null/undefined/false dropped HERE, before the page's helper sees them: the
  // browser turns anything that is not a node into text ("null", "[object HTMLSpanElement]").
  const clean = (kids) => kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false);
  const h = (tag, attrs, ...kids) => C.h(tag, attrs, ...clean(kids));
  const put = (el, ...kids) => el.replaceChildren(...clean(kids).map((k) => (k.nodeType ? k : root.document.createTextNode(String(k)))));
  // numbers with their units and the drawing's own words stay left-to-right inside Arabic text ("0.0821 / 3 psi", "15 mm")
  const lr = (text) => h('span', { dir: 'ltr' }, text);
  const header = (title, sub) => h('header', { class: 'ph' }, h('div', {}, h('h1', {}, title), sub ? h('div', { class: 'meta' }, sub) : null));
  const toastErr = (r) => C.toast(tr('تعذّر التنفيذ: {0}', [(r && (r.detail || r.error)) || '']), true);
  const setOff = (b, off) => { if (off) b.setAttribute('disabled', ''); else b.removeAttribute('disabled'); };

  // 1. choose the drawing, its unit (always asked) and run
  async function viewStart() {
    const d = { drawing: null, unit: null };
    const fileName = h('span', { class: 'mono np-file' }, tr('لم يُختر ملف'));
    const run = h('button', { class: 'primary', disabled: true }, tr('احسب'));
    const beds = h('input', { id: 'tkBeds', type: 'text', dir: 'ltr', inputmode: 'numeric', placeholder: tr('اختياري'), 'aria-describedby': 'tkBedError' });
    const bedError = h('span', { id: 'tkBedError', class: 'small warnv', role: 'alert', hidden: true }, tr('أدخل عددًا صحيحًا موجبًا للأسرّة، أو اترك الحقل فارغًا.'));
    const paint = () => {
      bedError.hidden = root.MGInputs.bedCount(beds.value) !== undefined;
      beds.setAttribute('aria-invalid', String(!bedError.hidden));
      setOff(run, !(d.drawing && d.unit && bedError.hidden) || (C.state.info && C.state.info.busy));
    };
    beds.addEventListener('input', paint);
    // "other": metres per drawing unit as a number (a drawing in decimetres is 0.1); only here, not in the five steps
    const other = h('input', { type: 'number', min: '0', step: 'any', placeholder: '0.1', hidden: true, 'aria-label': tr('أمتار لكل وحدة رسم'), dir: 'ltr' });
    const otherHint = h('span', { class: 'muted np-hint', hidden: true }, tr('أمتار لكل وحدة رسم (مثلًا 0.1 لرسمة بالديسيمتر)'));
    const readOther = () => { const v = Number(other.value); d.unit = other.value !== '' && Number.isFinite(v) && v > 0 && v <= 1000 ? v : null; paint(); };
    other.addEventListener('input', readOther);
    const pick = (u) => {
      units.forEach((b) => b.setAttribute('aria-pressed', b.dataset.u === u ? 'true' : 'false'));
      other.hidden = otherHint.hidden = u !== 'other';
      if (u === 'other') readOther(); else { d.unit = u; paint(); }
    };
    const units = ((C.state.info && C.state.info.units) || ['mm', 'cm', 'm']).concat('other').map((u) => h('button', { class: 'np-unit', 'data-u': u, 'aria-pressed': 'false', onclick: () => pick(u) }, u === 'other' ? tr('أخرى') : u));
    run.addEventListener('click', async () => {
      const count = root.MGInputs.bedCount(beds.value);
      if (count === undefined) { paint(); beds.focus(); return; }
      setOff(run, true);
      const j = await C.api.startJob({ kind: 'takeoff', drawingPath: d.drawing, unit: d.unit, ...(count === null ? {} : { beds: count }) });
      if (!j || !j.ok) { paint(); return C.toast(C.errText(j), true); }
      C.go('takeoffRun', { runId: j.runId });
    });
    // the finished runs, to reopen (their files stay in the app's folder)
    const got = C.api.takeoffList ? await C.api.takeoffList() : null;
    const runs = (got && got.ok && got.runs) || [];
    const past = runs.length ? h('section', { class: 'panel' }, h('div', { class: 'pbody' }, h('h2', {}, tr('حسابات سابقة')),
      h('table', { class: 'calc-t' }, h('tr', {}, [tr('الرسمة'), tr('وحدة الرسم'), tr('النتيجة'), tr('التاريخ'), ''].map((t) => h('th', {}, t))),
        runs.map((x) => h('tr', {}, h('td', { class: 'mono', dir: 'ltr' }, x.drawing), h('td', { dir: 'ltr' }, x.unit), h('td', { dir: 'ltr' }, x.result), h('td', {}, C.fmtDate(x.started)),
          h('td', {}, h('button', { onclick: () => C.go('takeoffResult', { runId: x.id }) }, tr('افتح')))))))) : null;
    C.view.append(h('div', { class: 'wrap' },
      header(tr('حساب فقط — رسمة مرسومة الأنابيب'), h('span', {}, tr('خارج خطوات المشروع الخمس: لا يرسم شيئًا، يقرأ الأنابيب المرسومة ويحسب الجريان وهبوط الضغط.'))),
      h('section', { class: 'panel' }, h('div', { class: 'pbody' },
        h('div', { class: 'row' }, h('label', {}, tr('ملف الرسمة')), fileName,
          h('button', { onclick: async () => { const p = await C.api.pickDxf(); if (p) { d.drawing = p; fileName.textContent = p.split(/[\\/]/).pop(); paint(); } } }, tr('اختر ملف DXF'))),
        h('div', { class: 'row' }, h('label', {}, tr('وحدة الرسم '), h('span', { class: 'np-must' }, tr('(إلزامية)'))), h('div', { class: 'np-units' }, units), other, otherHint,
          h('span', { class: 'muted np-hint' }, tr('وحدة خاطئة تُفسد كل الأطوال وهبوط الضغط'))),
        h('div', { class: 'row' }, h('label', { for: 'tkBeds' }, tr('عدد أسرّة المستشفى')), beds, bedError,
          h('span', { class: 'muted np-hint' }, tr('يؤثر في تحديد أقطار الخطوط الرئيسية. إذا تركته فارغًا يقدّره المحرّك.'))),
        h('p', { class: 'muted' }, tr('تُحفظ النتائج في مجلد التطبيق؛ لا يُكتب شيء بجانب الرسمة.'))),
      h('div', { class: 'next' }, run)),
      past));
    paint();
  }

  // 2. while it runs
  async function viewRun(arg) {
    const runId = arg && arg.runId;
    C.view.append(h('div', { class: 'wrap' }, header(tr('حساب فقط'), h('span', { class: 'mono' }, runId || '')),
      h('section', { class: 'panel' }, h('div', { class: 'pbody' }, h('p', {}, tr('يقرأ الرسمة ويحسب… قد يستغرق دقائق في رسمة كبيرة.')),
        h('p', { class: 'mono', id: 'tk-clock' }, '00:00:00'),
        h('button', { class: 'danger', onclick: async () => { await C.api.cancelJob(); } }, tr('أوقف'))))));
  }
  function onProgress(p) {
    const el = root.document && root.document.getElementById && root.document.getElementById('tk-clock');
    if (el && p && p.kind === 'takeoff') el.textContent = C.fmtTime(p.seconds);
  }

  async function load(runId) {
    const r = await C.api.takeoffGet(runId);
    if (!r || !r.ok) { C.toast(tr('تعذّر فتح نتيجة الحساب: {0}', [(r && r.error) || '']), true); C.go('takeoff'); return null; }
    return r;
  }

  // 3. the questions: the layer table first, then the picture questions one at a time
  async function viewQuestions(arg) {
    const runId = arg && arg.runId;
    const r = await load(runId);
    if (!r) return;
    // at most CAP questions at a time (the takeoff's own order: what blocks most first); the rest wait in "Items to check"
    const { shown: qs, more: moreN, others: otherLayers } = onScreen(r.questions);
    const more = [];
    const all = qs;
    // every question the run asks (shown and beyond the cap): the count of what still blocks is over all of them
    const asked = ((r.questions && r.questions.questions) || []).concat((r.questions && r.questions.items_to_check_questions) || []);
    const seen = (r.questions && r.questions.answers_seen) || {};
    let doc = r.answers;
    const edits = {};
    const top = h('div', { class: 'qs-sum' });
    const paintTop = () => put(top, ...[
      h('span', { class: 'chip' }, trn(all.length, ['سؤال واحد', 'سؤالان', '{0} أسئلة', '{0} سؤالًا'])),
      h('span', { class: 'chip' + (openBlocking(asked, doc, seen) ? ' warn' : ' ok') }, tr('تمنع الحكم بلا جواب: {0}', [openBlocking(asked, doc, seen)])),
      moreN ? h('span', { class: 'chip' }, trn(moreN, ['سؤال آخر بعد أن تجيب عن هذه', 'سؤالان آخران بعد أن تجيب عن هذه', '{0} أسئلة أخرى بعد أن تجيب عن هذه', '{0} سؤالًا آخر بعد أن تجيب عن هذه']), ' · ', tr('في «بنود للتحقق»')) : null].filter(Boolean));

    async function save(items) {
      const res = await C.api.takeoffAnswer(runId, items);
      if (!res || !res.ok) { if (res && res.error === 'stale-takeoff') C.toast(C.errText(res), true); else toastErr(res); return false; }
      doc = res.doc; paintTop(); paintLayers(); paintOthers();
      C.toast(trn(items.length, ['حُفظ جواب واحد.', 'حُفظ جوابان.', 'حُفظت {0} أجوبة.', 'حُفظ {0} جوابًا.']));
      return true;
    }

    // the layer table
    const layerBox = h('section', { class: 'panel' });
    function paintLayers() {
      const rows = layerRows(qs.concat(more), doc, r.memory);
      const otherRows = layerRows(otherLayers, doc, r.memory);
      if (!rows.length && !otherRows.length) { layerBox.hidden = true; return; }
      const cur = (row) => (Object.prototype.hasOwnProperty.call(edits, row.qid) ? edits[row.qid] : row.value);
      const rowEl = (row) => {
        const v = cur(row);
        const gas = h('select', { 'aria-label': tr('غاز الطبقة {0}', [row.layer]), onchange: (ev) => {
          const g = ev.currentTarget.value; const old = cur(row);
          edits[row.qid] = g === 'not_gas' ? 'not_gas' : { gas: g, diameter_mm: old && typeof old === 'object' ? old.diameter_mm : (row.proposed && row.proposed.gas === g ? row.proposed.diameter_mm : null) };
          if (g === '') delete edits[row.qid]; paintLayers();
        } }, v === null ? h('option', { value: '', selected: true }, tr('— لم يُحدَّد —')) : null,
        row.gases.map((g) => h('option', { value: g, selected: !!v && v.gas === g }, g)), h('option', { value: 'not_gas', selected: v === 'not_gas' }, tr('ليست طبقة غاز')));
        const dia = h('select', { dir: 'ltr', 'aria-label': tr('قطر الطبقة {0}', [row.layer]), disabled: v === 'not_gas' || v === null, onchange: (ev) => {
          const old = cur(row); edits[row.qid] = { gas: old.gas, diameter_mm: ev.currentTarget.value === '' ? null : Number(ev.currentTarget.value) }; paintLayers();
        } }, h('option', { value: '', selected: !(v && v.diameter_mm) }, tr('— بلا قطر —')), row.tubes.map((mm) => h('option', { value: String(mm), selected: v && v.diameter_mm === mm }, mm + ' mm')));
        return h('tr', {}, h('td', { class: 'mono', dir: 'ltr' }, row.layer), h('td', { class: 'num' }, fmt(row.length_m)),
          h('td', {}, gas), h('td', {}, dia),
          h('td', {}, h('span', { class: 'badge' + (row.confidence === 'strong' ? ' ok' : ' warn') }, CONFIDENCE[row.confidence] || row.confidence),
            row.confidence !== 'strong' && row.proposed && row.proposed.gas ? h('small', { class: 'muted', dir: 'ltr' }, ' ' + row.proposed.gas + '?') : null),
          h('td', { class: 'muted', dir: 'ltr' }, row.evidence.join('; ')),
          h('td', {}, h('span', { class: 'badge' + (row.source === 'saved' ? ' ok' : row.source === 'earlier' || row.source === 'earlier_not_gas' ? ' warn' : '') }, SOURCE[row.source])),
          h('td', {}, h('button', { disabled: v === null, onclick: () => save(layerItems([row], edits)) }, tr('اعتمد'))));
      };
      const body = rows.map(rowEl);
      const heads = () => h('tr', {}, [tr('الطبقة'), tr('الطول (م)'), tr('الغاز'), tr('القطر'), tr('قوة الاقتراح'), tr('الدليل'), tr('المصدر'), ''].map((t) => h('th', {}, t)));
      // layers that have only the colour of a gas: not used, not asked, kept closed; the engineer may still name one
      const otherBox = otherRows.length ? h('details', { class: 'card' }, h('summary', {}, tr('طبقات أخرى (غير مستعملة): {0}', [otherRows.length])),
        h('p', { class: 'muted small' }, tr('لها لون غاز فقط: لا تقف عند وحدة ولا تكمل أنبوب غاز، فلا تدخل الحساب ولا تمنع النتيجة. إن كانت إحداها أنابيب فاختر غازها واعتمدها.')),
        h('div', { class: 'tablewrap' }, h('table', { class: 'calc-t' }, heads(), otherRows.map(rowEl)))) : null;
      layerBox.hidden = false;
      put(layerBox, h('header', {}, h('h2', {}, tr('جدول الطبقات')),
        h('p', { class: 'muted' }, tr('كل طبقة أنابيب: الغاز والقطر المقترحان ودليلهما وقوة الاقتراح. عدّل ما يلزم ثم اعتمد. الطبقة التي لا تُعتمد لا تدخل الحساب.'))),
      h('div', { class: 'tablewrap' }, h('table', { class: 'calc-t' },
        heads(), body)),
      h('div', { class: 'row' }, h('button', { class: 'primary', onclick: async () => {
        const all = confirmAll(rows.concat(otherRows), edits);
        if (all.items.length && !(await save(all.items))) return;
        if (all.remaining) C.toast(trn(all.remaining, ['بقيت طبقة واحدة تحتاج اختيارك.', 'بقيت طبقتان تحتاجان اختيارك.', 'بقيت {0} طبقات تحتاج اختيارك.', 'بقيت {0} طبقة تحتاج اختيارك.']));
      } }, tr('اعتمد الكل (الاقتراحات القوية وما اخترته)')),
      h('span', { class: 'muted' }, tr('الاقتراح الضعيف لا يُعتمد إلا باختيارك.'))),
      otherBox);
    }

    // the picture questions
    const others = otherQuestions(all);
    const state = { idx: 0, images: new Map(), place: {} };
    const list = h('nav', { class: 'qs-list', 'aria-label': tr('الأسئلة') });
    const stage = h('div', { class: 'qs-stage' });
    const side = h('div', { class: 'qs-side' });
    const answered = (q) => { const sv = ((doc && doc.answers) || {})[q.id]; return givenSince(q, sv, seen) && settled(q, sv); };
    const ticks = {};                                // dead ends: question id -> {place key: true}, and the chosen unit type
    const unitType = {};
    // The options as buttons. A question whose answer may differ per place (per_place) has them twice: for the place
    // shown, and "the same for all places".
    function answerButtons(q, saved) {
      const sv = saved ? saved.value : undefined;
      const pl = (q.places || [])[placeOf(q)] || {};
      const perPlace = !!q.per_place && pl.target !== undefined && (q.places || []).length > 1;
      const mine = sv && typeof sv === 'object' && sv.per_place ? sv.per_place[pl.target] : undefined;
      const row = (scope) => h('div', { class: 'qs-answers' }, optionButtons(q, placeOf(q)).map((o) => {
        const on = scope === 'place' ? (mine !== undefined ? same(mine, o.value) : (sv !== undefined && same(sv, o.value))) : (sv !== undefined && same(sv, o.value));
        return h('button', {
          class: ['qs-ans', on ? 'on' : '', !saved && o.recommended ? 'pre' : ''].filter(Boolean).join(' '), 'data-scope': scope, 'data-value': typeof o.value === 'string' ? o.value : JSON.stringify(o.value),
          'aria-pressed': on ? 'true' : 'false',
          onclick: () => save([{ qid: q.id, value: scope === 'place' ? placeValue(q, pl.target, o.value, sv) : o.value }]),
          style: 'white-space:normal;height:auto;overflow-wrap:anywhere;text-align:start',       // a long option wraps inside its button
        }, optionText(q, o.value) ? [optionText(q, o.value), o.label !== String(o.value) ? [' ', lr('(' + o.label + ')')] : null] : lr(o.label),
        o.recommended ? h('span', { class: 'qs-sug' }, tr('المقترح')) : null);
      }));
      if (!perPlace) return row('all');
      return [h('b', { class: 'small' }, tr('لهذا الموضع ({0} من {1})', [placeOf(q) + 1, q.places.length])), row('place'),
        h('b', { class: 'small' }, tr('الجواب نفسه لكل المواضع')), row('all')];
    }
    const placeOf = (q) => Math.max(0, Math.min((state.place[q.id] || 0), (q.places || []).length - 1));
    function paintOthers() {
      if (!others.length) return;
      put(list, ...others.map((q, k) => h('button', { class: 'qs-li ' + (answered(q) ? 'answered' : 'open') + (k === state.idx ? ' on' : ''), onclick: () => show(k) },
        h('span', { class: 'n' }, String(k + 1)), h('span', { class: 'st' }), h('span', { class: 'tt' }, KIND_TITLE[q.kind] || q.kind),
        h('span', { class: 'fl' }, ((q.places || [])[0] || {}).floor || ''))));
      const q = others[state.idx];
      const saved = ((doc && doc.answers) || {})[q.id];
      put(side, 
        h('div', { class: 'qs-head' }, h('span', { class: 'qs-kind' }, q.gas || ''), h('h2', {}, KIND_TITLE[q.kind] || q.kind),
          h('span', { class: 'badge ' + (answered(q) ? 'ok' : 'warn') }, answered(q) ? tr('أُجيب') : saved ? tr('أُجيب جزئيًا') : tr('بلا جواب'))),
        h('p', { class: 'muted small', dir: 'ltr' }, q.text || ''),
        q.blocks && q.blocks.level !== 'none' ? h('p', { class: 'small' }, tr('إن لم تجب: '), lr(q.blocks.text || '')) : h('p', { class: 'muted small' }, tr('معلومة: لا تمنع الحكم.')),
        answerButtons(q, saved),
        declareBox(q, saved),
        h('div', { class: 'row qs-nav' },
          h('button', { disabled: state.idx === 0, onclick: () => show(state.idx - 1) }, tr('السابق')),
          h('span', { class: 'muted small' }, tr('{0} من {1}', [state.idx + 1, others.length])),
          h('button', { disabled: state.idx >= others.length - 1, onclick: () => show(state.idx + 1) }, tr('التالي'))));
    }
    // dead ends only: tick the numbered places that are units without a symbol, say the unit type once, confirm.
    // Nothing is ticked and no type is chosen by the page: a pipe end becomes a unit only by the engineer's own answer.
    function declareBox(q, saved) {
      const places = deadPlaces(q);
      const types = (q.declare_units && q.declare_units.unit_types) || [];
      if (q.kind !== 'dead_end' || !places.length || !types.length) return null;
      const mine = ticks[q.id] = ticks[q.id] || {};
      const before = saved && saved.value && typeof saved.value === 'object' ? saved.value : null;
      const chosen = () => places.filter((p) => mine[p.key]).map((p) => p.key);
      const go = h('button', { disabled: true, onclick: () => { const v = declareValue(q, chosen(), unitType[q.id], before && before.rest, before); if (v) save([{ qid: q.id, value: v }]); } }, tr('هذه وحدات بلا رمز'));
      const paint = () => setOff(go, !declareValue(q, chosen(), unitType[q.id], null, before));
      const sel = h('select', { 'aria-label': tr('نوع الوحدة'), onchange: (ev) => { unitType[q.id] = ev.currentTarget.value; paint(); } },
        h('option', { value: '', selected: !unitType[q.id] }, tr('— نوع الوحدة —')), types.map((t) => h('option', { value: t, selected: unitType[q.id] === t }, UNIT_TYPE[t] || t)));
      const rows = places.map((p) => {
        const done = !!before && (before.units || []).includes(p.key);
        const box = h('input', { type: 'checkbox', id: 'du-' + p.key, checked: !!mine[p.key], disabled: done, onchange: (ev) => { mine[p.key] = !!ev.currentTarget.checked; paint(); } });
        return h('label', { class: 'check', for: 'du-' + p.key }, box, ' ', lr(p.tag + ' · ' + p.label), done ? [' ', h('span', { class: 'badge ok' }, tr('وحدة بإعلانك'))] : null);
      });
      const all = h('button', { class: 'quiet', onclick: () => { places.forEach((p) => { mine[p.key] = true; }); paintOthers(); } }, tr('كل المواضع'));
      const box = h('div', { class: 'qs-declare' }, h('b', {}, tr('أو: مواضع منها وحدات بلا رمز')),
        h('p', { class: 'muted small' }, tr('علّم المواضع المرقّمة التي هي وحدات فعلًا، واختر نوع الوحدة (يتوقف عليه طول التصميم). تُحسب وحدات «بإعلان المهندس».')),
        rows, h('div', { class: 'row' }, all, sel, go));
      paint();
      return box;
    }
    let token = 0;
    async function picture(rel) {
      if (!rel) return null;
      if (state.images.has(rel)) return state.images.get(rel);
      const x = await C.api.takeoffImage(runId, rel);
      const src = x && x.ok ? x.src : null;
      state.images.set(rel, src);
      return src;
    }
    async function show(k) {
      if (!others.length) return;
      state.idx = Math.max(0, Math.min(k, others.length - 1));
      paintOthers();
      const my = ++token;
      const q = others[state.idx];
      const n = (q.places || []).length;
      const pi = placeOf(q);
      const place = (q.places || [])[pi] || {};
      put(stage, h('p', { class: 'muted pv-wait' }, tr('جارٍ تحميل الصورة…')));
      const [pic, thumb] = await Promise.all([picture(place.picture), picture(place.thumbnail)]);
      if (my !== token) return;
      const turn = (d) => { state.place[q.id] = pi + d; show(state.idx); };
      put(stage, ...[
        // every place of the question in turn, each with its own picture and numbered tags
        n > 1 ? h('div', { class: 'row' }, h('button', { disabled: pi === 0, onclick: () => turn(-1) }, tr('الموضع السابق')),
          h('span', { class: 'muted small' }, tr('الموضع {0} من {1}', [pi + 1, n])),
          h('button', { disabled: pi >= n - 1, onclick: () => turn(1) }, tr('الموضع التالي'))) : null,
        pic ? h('div', { class: 'qs-pic' }, h('img', { src: pic, alt: tr('صورة السؤال: المنطقة مكبّرة'), style: 'position:static;width:100%;height:100%;object-fit:contain' }))
          : h('div', { class: 'pv-none' }, h('b', {}, tr('لا صورة لهذا السؤال.')), place.picture_note ? h('p', { class: 'muted small', dir: 'ltr' }, place.picture_note) : null),
        h('p', { class: 'muted small pv-cap', dir: 'auto' }, place.title || ''),
        thumb ? h('img', { src: thumb, alt: tr('الطابق كله'), style: 'max-width:220px;max-height:140px;align-self:flex-start;border:1px solid var(--line)' }) : null].filter(Boolean));
    }

    const foot = h('div', { class: 'next qs-foot' },
      h('div', { class: 'q' }, h('b', {}, tr('أعد الحساب بأجوبتك، أو أنهِ بما حُسب.')), h('span', {}, tr('ما لم تُجب عنه يبقى مذكورًا في النتيجة ولا يدخل الحكم.'))),
      h('button', { class: 'primary', onclick: async (ev) => {
        const b = ev.currentTarget; setOff(b, true);
        const j = await C.api.takeoffRerun(runId);
        if (!j || !j.ok) { setOff(b, false); return C.toast(C.errText(j), true); }
        C.go('takeoffRun', { runId: j.runId });
      } }, tr('أعد الحساب بأجوبتي')),
      h('button', { onclick: () => C.go('takeoffResult', { runId }) }, tr('أنهِ بما حُسب')));

    C.view.className = 'qs-view';
    C.view.append(h('div', { class: 'wrap qs-wrap' },
      header(tr('أسئلة الحساب فقط'), [h('span', { class: 'mono', dir: 'ltr' }, String(r.meta.drawing || '').split(/[\\/]/).pop()), h('span', {}, tr('الوحدة'), ' ', lr(unitText(r.meta.unit)))]),
      h('p', { class: 'sub' }, tr('هذه ما لم يحسمه الحساب من الرسمة وحدها. كل جواب يُحفظ في مجلد هذا التشغيل.')),
      top, layerBox,
      others.length ? h('div', { class: 'qs' }, list, h('section', { class: 'qs-main' }, stage, side)) : null,
      foot));
    paintTop(); paintLayers();
    if (others.length) show(0);
  }

  // 4. the result: every figure from takeoff.json (main.js reads it through lib/takeoffRun.resultView)
  async function viewResult(arg) {
    const runId = arg && arg.runId;
    const r = await load(runId);
    if (!r) return;
    const v = r.view || {};
    const ok = v.result === 'COMPLETE';
    const pressure = v.summary && v.summary.pressure_verdict;
    const over = v.summary && v.summary.paths_over_limit;
    const exceeds = pressure === 'over limit' || over > 0 || (v.gases || []).some((g) => g.verdict === 'over limit');
    const count = v.beds && v.beds.value != null ? v.beds.value : r.meta && r.meta.beds;
    const estimated = v.beds && /^ESTIMATE/i.test(v.beds.basis || '');
    const rows = (v.gases || []).map((g) => h('tr', {},
      h('td', { class: 'mono' }, g.gas), h('td', { class: 'num' }, typeof g.sourceFlowAtLeast === 'number'
        ? [tr('على الأقل {0}', [g.sourceFlowAtLeast]), ' ', h('small', { class: 'muted' }, '(' + trn(g.sourceFlowUnknownGroups, ['مجموعة واحدة بلا معادلة', 'مجموعتان بلا معادلة', '{0} مجموعات بلا معادلة', '{0} مجموعة بلا معادلة']) + ')')]
        : fmt(g.sourceFlow), g.sourceFlowPartial === true ? ' ' + tr('(جزئي)') : '',
        g.sourceFlowBasis ? h('small', { class: 'muted' }, ' (' + (FLOW_BASIS[g.sourceFlowBasis] || g.sourceFlowBasis) + ')') : null),
      h('td', { class: 'num' }, g.limit === null ? tr('جريان فقط') : g.drop === 'not judged'
        ? [tr('لم يُحكم'), typeof g.limit === 'number' ? [' · ', tr('الحد'), ' ', lr(fmt(g.limit) + ' ' + fmt(g.unit))] : null, g.estimate !== null && g.estimate !== undefined ? h('small', { class: 'muted' }, ' (' + tr('تقدير {0} بالأقطار المحسوبة', [g.estimate]) + ')') : null]
        : lr(fmt(g.drop) + ' / ' + fmt(g.limit) + ' ' + fmt(g.unit))),
      h('td', {}, h('span', { class: 'badge ' + (g.verdict === 'within limit' ? 'ok' : 'warn') }, VERDICT[g.verdict] || g.verdict),
        g.pathsOverLimit > 0 ? h('small', { class: 'warnv' }, ' · ', tr('عدد المسارات المتجاوزة للحدّ {0}', [g.pathsOverLimit])) : null),
      h('td', { class: 'muted', dir: 'ltr' }, (g.notJudgedBecause || []).join('; '))));
    C.view.append(h('div', { class: 'wrap' },
      header(tr('نتيجة الحساب فقط'), [h('span', { class: 'mono', dir: 'ltr' }, String((r.meta && r.meta.drawing) || '').split(/[\\/]/).pop()), h('span', {}, tr('الوحدة'), ' ', lr(unitText(r.meta && r.meta.unit)))]),
      v.ok ? [
        h('section', { class: 'panel' }, h('div', { class: 'pbody' },
          h('h2', { class: ok && !exceeds && pressure !== 'not judged' ? 'ok' : 'warn', dir: 'ltr' }, v.result),
          exceeds ? h('p', { class: 'warnv', role: 'alert' }, tr('تجاوز هبوط الضغط الحد المسموح. راجع المسارات في ملف الحساب.'),
            typeof over === 'number' ? ' ' + tr('عدد المسارات المتجاوزة للحدّ {0}', [over]) : '') : null,
          pressure && !exceeds ? h('p', { class: 'small' }, tr('حكم الضغط الإجمالي {0}', [VERDICT[pressure] || pressure])) : null,
          count != null ? h('p', { class: 'small' }, estimated ? tr('عدد الأسرّة المقدّر {0}', [count]) : tr('عدد الأسرّة المدخل {0}', [count])) : null,
          h('p', {}, ok && pressure === 'not judged' ? tr('اكتمل الحساب مع بقاء مسارات لم يُحكم على ضغطها.') : ok ? tr('حُسب كل ما في الرسمة وحُكم عليه.') : tr('لم يكتمل: بعض الأنابيب أو الوحدات لم تدخل الحساب أو الحكم. التفاصيل في ورقة «Items to check».')),
          h('table', { class: 'calc-t' }, h('tr', {}, [tr('الغاز'), tr('جريان المصدر (L/min)'), tr('هبوط مسار المؤشر / الحد'), tr('الحكم'), tr('لماذا لم يُحكم')].map((t) => h('th', {}, t))), rows),
          h('div', { class: 'row' },
            h('span', { class: 'chip' }, tr('بنود للتحقق: {0}', [v.itemsToCheck])),
            v.blocking ? h('span', { class: 'chip warn' }, tr('أسئلة تمنع الحكم: {0}', [v.blocking])) : null,
            v.answersNotApplied ? h('span', { class: 'chip warn' }, tr('أجوبة لم تُطبَّق: {0}', [v.answersNotApplied])) : null)),
        h('div', { class: 'next' },
          h('button', { class: 'primary', onclick: async () => { const x = await C.api.takeoffOpen(runId, 'xlsx'); if (!x || !x.ok) toastErr(x); } }, tr('افتح ملف Excel')),
          h('button', { onclick: async () => { const x = await C.api.takeoffOpen(runId, 'folder'); if (!x || !x.ok) toastErr(x); } }, tr('أظهر المجلد')),
          v.questions ? h('button', { onclick: () => C.go('takeoffQuestions', { runId }) }, tr('عُد إلى الأسئلة')) : null,
          h('button', { onclick: () => C.go('takeoff') }, tr('حساب رسمة أخرى'))))]
        : h('section', { class: 'panel empty' }, h('h2', {}, tr('لم يُحسب')), h('p', { dir: 'ltr' }, (r.result && r.result.message) || v.reason || v.status || ''),
          // a unit stop: the units whose plan sizes would pass, one click each (the same drawing, run again)
          (v.unitChoices || []).length ? h('div', { class: 'row' }, h('span', {}, tr('وحدات تجتاز فحص المقاس: ')), v.unitChoices.map((u) => h('button', { class: 'np-unit', 'data-unit': String(u.unit), onclick: async (ev) => {
            const b = ev.currentTarget; setOff(b, true);
            const j = await C.api.takeoffRerun(runId, { unit: u.unit });
            if (!j || !j.ok) { setOff(b, false); return C.toast(C.errText(j), true); }
            C.go('takeoffRun', { runId: j.runId });
          } }, u.label))) : null,
          h('button', { onclick: () => C.go('takeoff') }, tr('حساب رسمة أخرى')))));
  }

  const api = { KIND_TITLE, OPTION, layerRows, layerItems, confirmAll, onScreen, CAP, deadPlaces, declareValue, settled, givenSince, placeValue, optionButtons, openBlocking, layerQuestions, otherQuestions };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGTakeoff = Object.assign(api, { init(ctx) { C = ctx; }, viewStart, viewRun, viewQuestions, viewResult, onProgress });
})(typeof window !== 'undefined' ? window : globalThis);
