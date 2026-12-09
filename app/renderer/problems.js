// The problems of one step, as one list the engineer goes through: every problem with a place on the drawing is a
// picture (MGViewer), every problem without one is written out; never both. Two lists are offered:
//   - before the manual edit (the edit step of the step list): the problems of the run the edit file was made from (draw or complete connections);
//   - after the recalculation: what is left in the recalculated network.
// The same list can be exported as a PDF (pictures and words), made by the main process (problems:pdf).
'use strict';
(function () {
  let C = null;
  const S = () => window.MGStages;
  const gasName = (g) => (g === 'SA7' ? 'MA7' : g);
  const CHIP = { fix: tr('يتطلب تصحيح الرسم'), decide: tr('يحتاج قرارًا هندسيًا'), info: tr('معلومة للمراجعة') };

  // run: the run whose problems are listed; details: run:details of that run (coverage, calc) or null.
  function problemsOf(run, details) {
    const s = S().summary(run, {});
    const r = run.result || {};
    const cov = details && details.coverage;
    const calc = details && details.calc;
    const out = [];
    const V = window.MGViewer;
    const add = (x) => out.push(x);
    // units left out of the drawing
    if (cov && cov.excluded) cov.excluded.forEach((u) => add({ kind: (u.reasons || [])[0] || 'no_zone', id: u.id, floor: u.floor, xy: u.xy, name: u.name, chip: CHIP.fix, group: 'fix' }));
    // outlets not connected
    if (cov && cov.notConnected) cov.notConnected.forEach((u) => add({ kind: 'not_routed', id: u.id, floor: u.floor, xy: u.xy, gases: u.gases, name: u.block, chip: CHIP.fix, group: 'fix' }));
    else if (r.outlets && r.outlets.not_routed) r.outlets.not_routed.forEach((u) => add({ kind: 'not_routed', id: u.id, floor: u.floor, xy: null, chip: CHIP.fix, group: 'fix' }));
    // recalculation: problems found in the engineer's lines, and its notices that have a place
    const q = r.recalc || {};
    (q.blocking || []).forEach((x) => add(Object.assign(V.itemsOf({ code: x.code, item: x })[0] || { kind: x.code, textOnly: true, detail: S().CODE[x.code] ? S().CODE[x.code](x) : x.text },
      { chip: CHIP.fix, group: 'fix', title: S().CODE[x.code] ? S().CODE[x.code](x) : null })));
    (q.notices || []).forEach((x) => { const it = V.itemsOf({ code: x.code, item: x })[0]; if (it) add(Object.assign(it, { chip: CHIP.info, group: 'info', title: S().CODE[x.code] ? S().CODE[x.code](x) : null })); });
    // pressure over the limit: the worst path's outlet, with its pipes
    if (calc) calc.gases.filter((g) => g.pressure && g.worst && g.worst.within === false).forEach((g) => {
      const p = calc.paths.find((x) => x.gas === g.gas && x.terminal === g.worst.terminal) || {};
      add({ kind: 'pressure', id: g.worst.terminal, floor: p.floor || null, xy: null, gases: [g.gas], chip: CHIP.decide, group: 'decide',
        title: tr('فقد الضغط فوق الحد في {0}: {1} {2} والحد {3}', [gasName(g.gas), g.worst.total, g.unit || '', g.limit]),
        text: [tr('أسوأ مسار فوق الحد'), tr('الفقد الكلي من المصدر حتى هذا المخرج ({0} {1}، طول {2} م) يتجاوز حد {3} {1}.', [g.worst.total, g.unit || '', g.worst.length_m, g.limit]),
          tr('راجع أقطار المقاطع على هذا المسار في «الحسابات»، أو قصّر المسار، ثم أعد الحساب.')] });
    });
    // what has no single place: written out
    const rules = r.rules || {};
    (rules.attention || []).forEach((x) => add({ kind: 'rule', textOnly: true, chip: x.status === 'FAIL' ? CHIP.fix : CHIP.decide, group: x.status === 'FAIL' ? 'fix' : 'decide',
      title: (x.status === 'FAIL' ? tr('قاعدة لم تتحقّق: ') : tr('قاعدة للمراجعة: ')) + x.id, detail: x.statement + (x.measured ? ' — ' + x.measured : ''),
      text: [null, x.status === 'FAIL' ? tr('النتيجة تخالف قاعدة كتبتها أنت.') : tr('قاعدة لم يستطع المحرّك التحقق منها بالكامل.'), x.status === 'FAIL' ? tr('راجع القاعدة والقيمة المقاسة، وصحّح الرسم أو القاعدة.') : tr('تحقّق منها بنفسك.')] }));
    // decisions per group of the same kind are one written item each (the zone ids listed), not one per zone
    const KIND_OF = [['P-AVSUGAS-', 'box_gas_gap'], ['P-PENDANTGAS-', 'pendant_gas_no_riser'], ['P-ZONEDEPT-', 'mixed_departments'], ['P-RISER-', 'no_riser'], ['P-ZONEFLOOR-', 'unit_on_other_floor'], ['P-SOURCE', 'source'],
      // fix wave: the run's own per-floor items are one line each kind (their places are markers: MG-CHECK, or MG-CHECK-WALL/-OPEN/-ENVELOPE)
      ['I-STOPPED-', 'nothing_routed'], ['I-POSITIONS-', 'open_positions'], ['I-WALLS-', 'walls_to_authorise'], ['I-ENVELOPE-VERIFY-', 'envelope_unproved'], ['I-ORPHAN-', 'orphan_answer'],
      // engine 4.1 (task Z): units settled by a general rule, one item per floor and rule (markers on MG-CHECK-ASSUMED)
      ['I-ASSUMED-ZONE-', 'zone_assumed'], ['I-ASSUMED-LAYER-', 'layer_assumed'],
      ['I-ASSUMED-XZONE-', 'zone_excluded'], ['I-ASSUMED-XLAYER-', 'layer_excluded'], ['I-ASSUMED-DUP-', 'duplicate_symbols'], ['I-ASSUMED-TAG-', 'service_blocks_not_read'],
      ['I-ASSUMED-PZONE-', 'zone_proposed'], ['I-ASSUMED-PDUP-', 'duplicate_proposed']];
    const groups = new Map();
    (r.for_engineer || []).filter((x) => !/^E-/.test(String(x.id || ''))).forEach((x) => {       // E-* repeat the drawing's own issues
      const id = String(x.id || '');
      const k = KIND_OF.find(([pre]) => id.startsWith(pre));
      const key = k ? k[1] + (x.level === 'fix' ? ':fix' : '') : id;      // a fix-level item never shares a confirm line
      const FIX_CODE = { walls_to_authorise: 'walls_against_policy', envelope_unproved: 'envelope_outside' };   // re-review m1
      const code = k ? (x.level === 'fix' && FIX_CODE[k[1]]) || k[1] : null;
      const g = groups.get(key) || { code, ids: [], first: x };
      g.ids.push(k ? id.slice(k[0].length) || id : id);
      groups.set(key, g);
    });
    groups.forEach((g) => {
      const head = g.code && S().CHECK[g.code] ? S().CHECK[g.code] : (g.first.question || g.first.id);
      const fix = g.first.level === 'fix';                       // task M: invariant items of level "fix" are fixes
      add({ kind: 'decision', textOnly: true, chip: fix ? CHIP.fix : CHIP.decide, group: fix ? 'fix' : 'decide', title: g.ids.length > 1 ? tr('{0} ({1} مجموعة)', [head, g.ids.length]) : head,
        detail: (g.ids.length > 1 ? tr('المجموعات: ') : '') + g.ids.join('، ') + (g.ids.length === 1 && g.first.note ? ' — ' + g.first.note : ''),
        text: [null, tr('المحرّك افترض قيمة لا يحسمها إلا المهندس.'), tr('راجع البند، وصحّح الرسم إن لم يكن الافتراض صحيحًا.')] });
    });
    void s;
    const order = { fix: 0, decide: 1, info: 2 };
    return out.sort((a, b) => order[a.group] - order[b.group]);
  }

  async function open(p, run, phase, runLabel) {
    const x = await C.api.runDetails(p.id, run.id);
    const list = problemsOf(run, x && x.ok ? x.details : null);
    if (!list.length) return C.toast(tr('لا مشاكل في هذه النتيجة.'));
    const kind = S().kindOf(run);
    window.MGViewer.open({ projectId: p.id, runId: run.id, runLabel, source: kind === 'recalc' ? 'recalc' : 'draw', unit: p.unit, phase, title: phase, items: list, index: 0 });
  }

  // The PDF: the main process makes the pictures and the pages; the words come from here, in the interface language.
  async function exportPdf(p, run, phase, runLabel, btn) {
    const x = await C.api.runDetails(p.id, run.id);
    const list = problemsOf(run, x && x.ok ? x.details : null);
    if (!list.length) return C.toast(tr('لا مشاكل في هذه النتيجة.'));
    const T = window.MGViewer.TEXT;
    const items = list.map((it) => {
      const t = it.text || T[it.kind] || [tr('موضع المشكلة'), '', ''];
      return { kind: it.kind, id: it.id || null, floor: it.floor || null, xy: it.xy || null, gases: it.gases || [], textOnly: !!it.textOnly,
        title: it.title || t[0] || it.kind, label: t[0] || tr('موضع المشكلة'), effect: t[1] || '', action: t[2] || '', detail: it.detail || '', chip: it.chip || '', name: it.name || '' };
    });
    const label = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = tr('جارٍ إعداد الملف…'); }
    const r = await C.api.problemsPdf(p.id, run.id, {
      lang: window.MGLang.get(), title: phase, project: p.name, run: runLabel, unit: p.unit, items,
      words: { effect: tr('الأثر'), action: tr('ما الذي تراجعه؟'), floor: tr('الطابق'), id: tr('المعرّف في الرسم'), centre: tr('المركز X, Y'), command: tr('أمر AutoCAD'),
        unverified: tr('تعذّر التحقق من هذه المعاينة — لا تعتمد الموضع قبل مراجعته.'), noPlace: tr('لا يوجد لهذا البند موقع موثوق على المخطط.'), page: tr('صفحة'),
        made: tr('أُعدّ في {0} من تشغيل: {1}', [new Date().toLocaleString(window.MGLang.get() === 'en' ? 'en-GB' : 'ar-IQ'), runLabel]), floorMap: tr('مكان اللقطة في الطابق'),
        count: tr('{0} مشكلة', [items.length]) },
    });
    if (btn) { btn.disabled = false; btn.textContent = label; }
    if (r && r.ok) C.toast(tr('حُفظ ملف PDF: {0}', [r.path]));
    else if (!(r && r.cancelled)) C.toast(tr('تعذّر إعداد ملف PDF.'), true);
  }

  window.MGProblems = { init(ctx) { C = ctx; }, problemsOf, open, exportPdf };
})();
