// What a project's runs mean for the engineer: which stage each run belongs to, which stage is next, and the ordered
// summary of one run (figures, what needs attention, files, next step). Pure functions: no DOM, so they run in the page
// (window.MGStages) and under `node --test`. Every result field is read defensively: runs written by older versions of
// the app miss some of them.
'use strict';
(function (root) {
  // Interface text: the page's translator when there is one (i18n.js), else the Arabic source text as it is.
  const tr = (s, a) => (root.tr ? root.tr(s, a) : (a ? String(s).replace(/\{(\d+)\}/g, (m, i) => (a[i] === undefined || a[i] === null ? '' : String(a[i]))) : String(s)));
  const trn = (n, forms) => (root.trn ? root.trn(n, forms) : tr(forms[3], [n]));
  // The steps of a project: the one list the project page, the projects list and the new-project screen draw, in the
  // order and with the keys of steps.js (the same list numbers the stamp in the output files). It must equal the stages
  // the automatic run reaches (lib/chain.js), for an unmarked and for a marked drawing (workflow.test.js).
  // Here only what the interface says of each step: mode (how it runs), about (what it does), helper (the bundle it
  // needs besides the engine).
  const STEPS = root.MGSteps || (typeof module !== 'undefined' && module.exports ? require('./steps.js') : []);
  const TEXT = {
    check: { name: tr('فحص الرسمة'), mode: tr('آلية'), about: tr('يقرأ الرسمة كما وصلتك ويعدّ ما فيها. في الرسمة المعلَّمة يتوقف إن وجد ما يجب تصحيحه') },
    questions: { name: tr('الأسئلة'), optional: true, mode: tr('بيدك · عند الحاجة'),     // both rounds: reading (before the draw) and crossing (after it)
      about: tr('يسألك بالصور عمّا لم يحسمه من الرسمة، ثم عن الغرف التي يمرّ بها الأنبوب') },
    draw: { name: tr('الرسم والحساب'), mode: tr('آلية'), about: tr('مسارات، أقطار، هبوط ضغط، DXF وExcel، وبنود للمراجعة') },
    repair: { name: tr('إكمال الوصل'), optional: true, mode: tr('للرسمة المعلَّمة فقط · تحتاج مفتاح API'), about: tr('يوصل ما تثبت صحته فقط'), helper: 'medgas-repair' },
    edit3: { name: tr('التعديل وإعادة الحساب'), mode: tr('بيدك'), about: tr('صحّح بالخط البنفسجي في ملف التعديل، والتطبيق يعيد الحساب'), helper: 'medgas-recalc' },
  };
  const STATIONS = STEPS.map((s) => Object.assign({ key: s.key }, TEXT[s.key]));
  const STATION_OF = {};
  STEPS.forEach((s) => Object.keys(s.kinds).forEach((k) => { STATION_OF[k] = s.key; }));
  // A step the project went past without running it, and why (shown, not hidden).
  const SKIPPED = { auto: tr('لا ينطبق: الرسمة خُطّطت آليًا'), auto_left: tr('لا ينطبق على رسمة خُطّطت آليًا: صِل الباقي بيدك'),
    not_needed: tr('لا يلزم: كل المخارج موصولة'), engine: tr('لم تُطرح: المحرّك قبل 4.0 لا يسأل') };
  const NO_KEY = tr('لم يعمل: لا يوجد مفتاح API');
  const KINDS = ['check', 'questions', 'draw', 'repair', 'edit', 'recalc'];
  const RUN_NAME = { check: tr('فحص الرسمة'), questions: tr('الأسئلة'), draw: tr('الرسم والحساب'), repair: tr('إكمال الوصل'), edit: tr('ملف التعديل'), recalc: tr('إعادة الحساب'), takeoff: tr('حساب فقط'), unknown: tr('تشغيل') };
  const UNKNOWN = tr('؟');
  // Arabic counted nouns (i18n.js trn) when the page has it; else the plain form for 11+ with the number filled in.
  const trn0 = (n, forms) => (root.trn ? root.trn(n, forms) : tr(forms[3], [n]));
  const num = (v) => (v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? null : Number(v));
  const show = (v) => (num(v) === null ? UNKNOWN : String(num(v)));
  const gas = (g) => (g === 'SA7' ? 'MA7' : g);

  function kindOf(run) {
    const k = (run && run.meta && run.meta.kind) || (run && run.result && run.result.stage);
    return KINDS.includes(k) ? k : 'unknown';
  }
  function stationOf(kind) { return STATION_OF[kind] || kind; }
  function failed(run) {
    const r = run && run.result;
    return !r || ['stopped', 'error', 'problems'].includes(r.status) || !!(r.check && r.check.stopped);
  }
  // complete connections (medgas-repair 0.2) repairs runs of a marked drawing only; 3.x runs name no mode (final review C1)
  const repairable = (r) => !(r && r.mode) || r.mode === 'equipment';
  function missing(run) {
    const o = (run && run.result && run.result.outlets) || {};
    return num(o.marked) !== null && num(o.routed) !== null ? num(o.marked) - num(o.routed) : null;
  }

  // runs: newest first, as the main process lists them. A run still in progress (no result, not finished) is ignored here.
  // A run made by an engine that asks no questions (before 4.0): by the engine version the run names, else by its
  // result (engines from 4.0 always name their mode).
  function engineAsks(run) {
    const v = run && run.meta && run.meta.bundle && run.meta.bundle.version;
    if (v && Number.isFinite(parseInt(String(v), 10))) return parseInt(String(v), 10) >= 4;
    return !!(run && run.result && run.result.mode);
  }
  // opts.hasKey: whether an API key is saved (complete connections cannot run without one).
  function stationStates(runs, opts) {
    const out = {};
    for (const s of STATIONS) out[s.key] = { state: 'idle', run: null, figure: '' };
    for (const run of runs || []) {
      const key = stationOf(kindOf(run));
      if (!out[key] || out[key].run) continue;
      if (!run.result && !(run.meta && run.meta.finished)) continue;
      out[key] = { state: failed(run) ? 'failed' : 'done', run, figure: headline(run).text };
    }
    // after a finished draw: complete connections does not apply to a planned drawing (what is left is connected by
    // hand), and is not needed when every outlet is connected; without a key it cannot run. The questions step was not
    // asked when the draw's engine asks nothing (before 4.0), unless a questions run came after that draw.
    const d = out.draw.state === 'done' ? out.draw.run : null;
    const skip = (key, why) => { out[key] = { state: 'skipped', run: null, figure: SKIPPED[why], why }; };
    if (d && !out.repair.run) {
      if (!repairable(d.result || {})) skip('repair', (missing(d) || 0) > 0 ? 'auto_left' : 'auto');
      else if (missing(d) === 0) skip('repair', 'not_needed');
      else if ((missing(d) || 0) > 0 && opts && opts.hasKey === false) out.repair = Object.assign({}, out.repair, { figure: NO_KEY, why: 'no_key' });
    }
    const list = runs || [];
    if (d && !engineAsks(d) && (!out.questions.run || list.indexOf(out.questions.run) > list.indexOf(d))) skip('questions', 'engine');
    // engine 5.0: a legend draw holds its own questions (there is no questions run); the step shows their state
    const lq = legendQuestions(list);
    if (lq && (!out.questions.run || list.indexOf(out.questions.run) > list.indexOf(lq.run))) out.questions = lq;
    return out;
  }
  // The questions of the newest legend draw: waiting (open and not continued), done (answered and continued, or none asked).
  function legendQuestions(list) {
    const isLegend = (r) => kindOf(r) === 'draw' && r.meta && r.meta.legend && r.result && r.result.legend;
    const ld = list.find(isLegend);
    if (!ld) return null;
    const open = num(ld.result.legend.open_questions) || 0;
    const continued = list.some((r) => r.meta && r.meta.legend_from === ld.id);
    if (open > 0 && !continued) return { state: 'waiting', run: ld, figure: trn0(open, ['سؤال واحد', 'سؤالان', '{0} أسئلة', '{0} سؤالًا']) + ' · ' + tr('ينتظر أجوبتك') };
    const asked = open > 0 ? ld : list.find((r) => r.id === ld.meta.legend_from && isLegend(r));
    return asked ? { state: 'done', run: asked, figure: tr('أُجيب') } : { state: 'done', run: ld, figure: tr('لا أسئلة') };
  }
  function currentStation(runs, opts) {
    const st = stationStates(runs);
    const hasKey = !!(opts && opts.hasKey);
    // the newest finished run decides: if it failed, its stage is where the engineer is
    const latest = (runs || []).find((r) => r.result || (r.meta && r.meta.finished));
    if (latest && failed(latest) && st[stationOf(kindOf(latest))]) return stationOf(kindOf(latest));
    if (latest && kindOf(latest) === 'questions' && latest.result.status === 'questions' && num(latest.result.cards) > 0) return 'questions';
    if (st.questions.state === 'waiting') return 'questions';       // engine 5.0: a legend draw waits for its answers
    if (st.edit3.run) return 'edit3';
    if (st.repair.state === 'done') return 'edit3';
    if (st.draw.state === 'done') return hasKey && (missing(st.draw.run) || 0) > 0 && repairable(st.draw.run.result || {}) ? 'repair' : 'edit3';
    if (st.check.state === 'done') return 'draw';
    return 'check';
  }

  // Who does the work of a step or a button. Shares are rough, by the decisions each makes: in a draw the agent only
  // names symbols and rooms Python could not read; in complete connections Python finds and proves every candidate and
  // the agent chooses among proven ones; in the questions it names the kind of unnamed rooms from their pictures (only
  // when a key is saved). Everything else is Python; the manual edit is the engineer's.
  // written the same in both languages (technical names, left to right)
  const WHO = { python: 'Python only', drawAgent: 'Python ≈95% + AI agent ≈5%', repair: 'Python ≈80% + AI agent ≈20%', engineer: 'Engineer + Python', chain: 'Python · AI agent only in questions, draw and complete connections', questionsAgent: 'Python + AI agent (room pictures)' };
  // Steps that call the agent need the internet and use some of the API balance.
  function usesApi(kind, opts) { return kind === 'repair' || ((kind === 'draw' || kind === 'questions' || kind === 'chain') && !!(opts && opts.agent)); }
  function who(kind, opts) {
    if (kind === 'draw') return opts && opts.agent ? WHO.drawAgent : WHO.python;
    if (kind === 'questions') return opts && opts.agent ? WHO.questionsAgent : WHO.python;
    if (kind === 'repair') return WHO.repair;
    if (kind === 'edit3') return WHO.engineer;
    if (kind === 'chain') return opts && opts.agent ? WHO.chain : WHO.python;
    return WHO.python;
  }

  // Time of a run in seconds (from its own start and finish), or null when either is missing.
  function seconds(run) {
    const m = run && run.meta;
    const a = m && Date.parse(m.started), b = m && Date.parse(m.finished);
    return Number.isFinite(a) && Number.isFinite(b) && b >= a ? Math.round((b - a) / 1000) : null;
  }
  // Time under each step: the run the step shows; the edit step adds its newest edit file and newest recalculation.
  function times(runs) {
    const st = stationStates(runs);
    const station = {};
    for (const s of STATIONS) station[s.key] = st[s.key].run ? seconds(st[s.key].run) : null;
    const done = (runs || []).filter((r) => r.result || (r.meta && r.meta.finished));
    const lastEdit = done.find((r) => kindOf(r) === 'edit'), lastRecalc = done.find((r) => kindOf(r) === 'recalc');
    const parts = [lastEdit, lastRecalc].filter(Boolean).map(seconds);
    station.edit3 = parts.length && parts.every((v) => v !== null) ? parts.reduce((a, b) => a + b, 0) : (parts.length ? null : null);
    const known = Object.values(station).filter((v) => v !== null);
    return { station, total: known.length ? known.reduce((a, b) => a + b, 0) : null };
  }
  function duration(sec) {
    if (sec === null || sec === undefined || !Number.isFinite(sec)) return '';
    if (sec < 60) return tr('{0} ث', [sec]);
    const m = Math.round(sec / 60);
    if (m < 60) return tr('{0} د', [m]);
    return tr('{0} س {1} د', [Math.floor(m / 60), m % 60]);
  }

  // The newest finished run of a project: the result a page shows unless the engineer picks another one.
  function latestRun(runs) { return (runs || []).find((r) => r.result || (r.meta && r.meta.finished)) || null; }

  // One status of a project for every place that shows it (start page, projects list, project page): the stations, the
  // running job if it belongs to this project, the newest finished run, and a one-line text.
  function projectStatus(runs, job, projectId, opts) {
    const mine = job && job.projectId === projectId ? job : null;
    const states = stationStates(runs, opts);
    const running = mine ? (KINDS.includes(mine.kind) ? mine.kind : 'unknown') : null;
    if (running && states[stationOf(running)]) states[stationOf(running)] = Object.assign({}, states[stationOf(running)], { state: 'running' });
    const latest = latestRun(runs);
    const text = running ? tr('يعمل الآن: {0}', [RUN_NAME[running]]) : latest ? RUN_NAME[kindOf(latest)] + ': ' + headline(latest).text : tr('لم يُشغَّل بعد');
    return { states, running, latest, current: running ? stationOf(running) : currentStation(runs, opts), text };
  }

  // The one figure shown under a station and in the history.
  function headline(run) {
    const r = run && run.result;
    if (!r) return { text: run && run.meta && run.meta.cancelled ? tr('أُوقف') : tr('بلا نتيجة'), level: 'bad' };
    if (r.legend && (r.status === 'done' || r.status === 'stopped') && kindOf(run) === 'draw') {      // engine 5.0 legend mode
      if (num(r.legend.open_questions) > 0) return { text: tr('ينتظر أجوبتك'), level: 'warn' };
      if (r.status === 'done' && r.legend.status === 'COMPLETE-WITH-ASSUMPTIONS') return { text: tr('مكتمل مع افتراضات'), level: 'warn' };   // engine 5.2
      if (r.status === 'done') return r.legend.status === 'COMPLETE' ? { text: tr('مكتمل'), level: 'ok' } : { text: tr('غير مكتمل'), level: 'bad' };
    }
    if (r.status === 'stopped') return { text: tr('توقّف'), level: 'bad' };
    if (r.status === 'error') return { text: tr('خطأ'), level: 'bad' };
    const k = kindOf(run);
    if (k === 'check' && r.check && r.check.mode === 'legend' && !r.check.stopped) {       // engine 5.0: the questions come next
      const q = num((r.check.counts || {}).questions) || 0;
      return { text: q ? tr('قُرئت · {0} أسئلة في الخطوة التالية', [q]) : tr('قُرئت'), level: 'ok' };
    }
    if (k === 'check') {
      const items = (r.check && r.check.items) || [];
      const fix = items.filter((i) => i.level === 'fix').length;
      if (r.check && r.check.stopped) return { text: tr('لا تُرسم كما هي'), level: 'bad' };
      return fix ? { text: tr('{0} للتصحيح', [fix]), level: 'bad' } : { text: items.length ? tr('جاهزة · {0} للتأكيد', [items.length]) : tr('جاهزة'), level: 'ok' };
    }
    if (k === 'questions') {
      const n = num(r.cards);
      return n ? { text: trn0(n, ['سؤال واحد', 'سؤالان', '{0} أسئلة', '{0} سؤالًا']), level: 'warn' } : { text: tr('لا أسئلة'), level: 'ok' };
    }
    if (k === 'edit') { const t = num(r.edit && r.edit.todo); return { text: t ? tr('{0} مخرج بلا أنبوب', [t]) : tr('ملف التعديل جاهز'), level: t ? 'warn' : 'ok' }; }
    if (k === 'recalc') {
      const q = r.recalc || {};
      if (r.status === 'problems') return { text: tr('{0} مشكلة تمنع الحساب', [((q.blocking || []).length) || UNKNOWN]), level: 'bad' };
      return { text: tr('{0} من {1} لها أنبوب', [show(q.outlets_with_pipe), show(q.outlets)]), level: num(q.outlets_with_pipe) === num(q.outlets) ? 'ok' : 'warn' };
    }
    if (r.status === 'nothing') return { text: tr('لم يتغيّر شيء'), level: 'warn' };
    const o = r.outlets || {};
    const m = missing(run);
    return { text: tr('{0} من {1} موصولة', [show(o.routed), show(o.marked)]), level: m === 0 ? 'ok' : 'warn' };
  }


  // Texts of the drawing check and of the stage-3 findings, in the engineer's words.
  const CHECK = {
    no_zone: tr('وحدات خارج كل مضلّع MG-ZONE: لن تُرسم. أدخلها في مضلّع مجموعتها.'),
    zone_avsu_count: tr('مجموعة ليس فيها صندوق صمامات واحد بالضبط: لن تُرسم.'),
    zone_label_conflict: tr('مضلّع فيه اسمان: لن يُستعمل.'),
    zone_overlap: tr('مضلّعان متداخلان: تأكد أيّ مجموعة يتبعها الصندوق.'),
    unknown_block: tr('بلوك على طبقة غاز باسم غير معروف وخارج كل مضلّع: أُهمل.'),
    outside_floor: tr('وحدة خارج حدود كل الطوابق: لن تُرسم.'),
    not_on_gas_layer: tr('بلوكات باسم يشبه المخارج أو الصناديق على طبقة ليست طبقة غاز: لم تُقرأ. إن كانت مخارج فانقلها إلى طبقة غاز.'),
    terminal_off_gas_layer: tr('مخارج داخل مضلّع MG-ZONE على طبقة ليست طبقة غاز: لن يصلها غاز. انقلها إلى طبقة غاز.'),
    no_riser: tr('طابق بلا دوائر صاعد: لن يُرسم فيه شيء.'),
    unit_on_other_floor: tr('وحدة في طابق غير طابق صندوقها: لن تُرسم.'),
    pendant_gas_no_riser: tr('غاز يحتاجه pendant وليس له دائرة صاعد في الطابق: لن يُرسم ذلك الغاز.'),
    plant_outside_floors: tr('بلوكات المحطة خارج كل الطوابق: لا مصدر.'),
    extra_riser_circles: tr('دوائر صاعد خارج الصف الرئيسي: لن تُستعمل (صاعد ثانٍ؟).'),
    repeated_riser_gas: tr('أكثر من دائرة لنفس الغاز في صف الصاعد: تُستعمل الأولى.'),
    extra_plant_group: tr('أكثر من مجموعة بلوكات محطة: يُعتمد الأكبر مصدرًا.'),
    mixed_departments: tr('مجموعة تجمع أقسامًا مختلفة: يُحسب تدفقها كلها على قسم واحد.'),
    source: tr('موضع المصدر مستنتج: تأكد منه.'),
    assumed_gases: tr('غازات هذه البلوكات غير مكتوبة لا في أسمائها ولا داخلها: التطبيق افترضها. تأكد منها.'),
    gas_name_vs_labels: tr('اسم البلوك يذكر غازات غير المكتوبة داخله: اعتُمد الاسم. تأكد أيهما الصحيح.'),
    box_gas_gap: tr('مجموعة تحتاج غازًا لا يذكره صندوق صماماتها: يُرسم الأنبوب مارًّا بجانب الصندوق. تأكد من طريقة عزله.'),
    nothing_routed: tr('طابق لم يُوصل فيه أي مخرج: السبب مذكور في البند.'),
    open_positions: tr('مواضع بقيت مفتوحة بانتظار قرارك: لم تدخل الرسم ولا الحساب. علامة OPEN على طبقة MG-CHECK-OPEN (رمادية).'),
    walls_to_authorise: tr('اختراقات جدران تحتاج موافقتك: علامة WALL على طبقة MG-CHECK-WALL (رمادية) عند كل اختراق.'),
    envelope_unproved: tr('أنابيب لا يمكن إثبات أنها داخل المبنى: علامة ENVELOPE على طبقة MG-CHECK-ENVELOPE (رمادية).'),
    walls_against_policy: tr('اختراقات جدران تخالف سياسة الاختراق: علامة WALL حمراء على طبقة MG-CHECK. غيّر مسار الأنبوب.'),
    envelope_outside: tr('أنبوب خارج المبنى: علامة ENVELOPE حمراء على طبقة MG-CHECK. أعد رسمه داخل المبنى ثم أعد الحساب.'),
    orphan_answer: tr('إجابة لم تعد تطابق الرسمة فلم تُطبَّق: أجب عن الغرفة مرة أخرى.'),
    // engine 4.1 (task Z): slips settled by a general rule; drawn and calculated, listed for the engineer's decision
    zone_assumed: tr('وحدات خارج مضلّعات MG-ZONE بمسافة قصيرة أُسندت إلى أقرب مجموعة: رُسمت وحُسبت ضمنها. علامة ASSUMED على طبقة MG-CHECK-ASSUMED (رمادية). تأكد من المجموعة.'),
    layer_assumed: tr('وحدات على طبقة ليست طبقة غاز داخل مجموعة، قُرئت بالغازات المكتوبة في البلوك نفسه: رُسمت وحُسبت. علامة ASSUMED على طبقة MG-CHECK-ASSUMED (رمادية). تأكد منها.'),
    zone_excluded: tr('وحدات خارج مضلّعات MG-ZONE استبعدتَها: لا تدخل الرسم ولا الحساب. علامة EXCLUDED على طبقة MG-CHECK-ASSUMED. يمكنك إعادتها.'),
    layer_excluded: tr('وحدات على طبقة ليست طبقة غاز استبعدتَها: لا تدخل الرسم ولا الحساب. علامة EXCLUDED على طبقة MG-CHECK-ASSUMED. يمكنك إعادتها.'),
    zone_proposed: tr('وحدات خارج مضلّعات MG-ZONE قريبة من مجموعة واحدة، لكن الجدران حولها لم تُقرأ: المسافة وحدها ليست دليلًا. لا تدخل الرسم حتى تقبل الاقتراح. علامة PROPOSED على طبقة MG-CHECK-ASSUMED.'),
    duplicate_proposed: tr('رموز وحدات قريبة جدًا من وحدة معلَّمة، لكن الجدران حولها لم تُقرأ فلم يثبت أنها في الغرفة نفسها: لم تُقرأ. اقبل أنها مكررة، أو انقلها إلى طبقة غاز إن كانت وحدة ثانية. علامة PROPOSED.'),
    duplicate_symbols: tr('رموز وحدات مكررة بجانب وحدة معلَّمة في الغرفة نفسها: لم تُقرأ مخرجًا ثانيًا. علامة DUPLICATE على طبقة MG-CHECK-ASSUMED.'),
    service_blocks_not_read: tr('بلوكات تذكر غازات في خصائصها لكنها ليست وحدات مخارج (بطاقات غرف أو جداول؟): لم تُقرأ. علامة NOT READ على طبقة MG-CHECK-ASSUMED. انظر إليها.'),
    other: tr('ملاحظة من المحرّك (نصّه كما هو)'),
    // engine 5.0, legend mode: the check speaks of standard blocks and of the questions to come
    legend_recognised: tr('بلوكات قياسية وُجدت في الرسمة: تبقى في مواضعها.'),
    legend_unknown_block: tr('بلوكات تبدو من الغازات الطبية وليست في الدليل القياسي: ستُسأل عن كل اسم مرة واحدة بالصورة.'),
    legend_look_alike: tr('بلوكات تشبه بلوكًا قياسيًا ولا تطابقه تمامًا (المحتوى أو المقاس): ستُسأل عن كل اسم مرة واحدة بالصورة.'),
    legend_drawn_pipes: tr('في الرسمة أنابيب مرسومة: ستُسأل أولًا ماذا تريد (حساب فقط، أو رسم من جديد، أو توقف).'),
    legend_drawn_valve_boxes: tr('صناديق صمامات مرسومة عُرفت: تبقى في مواضعها، وتُعرض عليك مع الوحدات الأقرب إليها بعد تأكيد الممرات والصاعد.'),
    legend_outside_sheets: tr('عناصر مرسومة خارج إطار لوحة الطابق (تفصيل بجانب اللوحة): ليست جزءًا من أي طابق ولا يُوصل إليها شيء.'),
    legend_floor_part: tr('ما رُسم خارج إطار لوحة الطابق: ستُسأل هل هو جزء من الطابق (المقترح: لا).'),
    legend_frames_removed: tr('إطارات لوحات وجداول عناوين استُبعدت من قراءة الطوابق.'),
  };
  const CODE = {
    NOT_JOINED_TO_RISER: (x) => tr('خطوط لا تتصل بالصاعد{0}. صِلها بالشبكة.', [x.refs && x.refs.length ? tr('، وعليها ') + x.refs.length + tr(' مخرج') : '']),
    NOTHING_AT_RISER: () => tr('لا يوجد خط يبدأ من الصاعد. ارسم الخط الخارج من علامة الصاعد.'),
    LOOP: () => tr('الخطوط تشكّل حلقة مغلقة. اقطع الحلقة: الشبكة شجرة.'),
    NEAR_MISS: (x) => tr('نهاية خط قريبة مما بعدها ولا تلمسه (فجوة {0} م). مدّ الخط حتى يلمس.', [x.gap_m]),
    NOT_THROUGH_OWN_BOX: (x) => tr('المخرج {0} لا يمرّ خطه بصندوق منطقته {1}.', [x.ref || '', x.zone || '']),
    THROUGH_ANOTHER_BOX: (x) => tr('المخرج {0} يمرّ خطه بصندوق منطقة أخرى{1}.', [x.ref || '', x.through ? ' (' + [].concat(x.through).join(tr('، ')) + ')' : '']),
    NOT_A_STRAIGHT_LINE: (x) => tr('عنصر غير مستقيم على MG-ROUTE ({0}). استعمل Line أو Polyline بلا أقواس.', [x.what || '']),
    NOT_THE_EDIT_FILE: () => tr('هذا ليس ملف التعديل الذي أخرجه التطبيق. افتح ملف التعديل نفسه وعدّل فيه.'),
    MARKERS_CHANGED: (x) => tr('علامات مقفلة تغيّرت على {0}: ناقصة {1}، زائدة {2}. لا تحرّك العلامات ولا تحذفها.', [x.layer || '', x.missing || 0, x.not_expected || 0]),
    OUTSIDE_EVERY_FLOOR: (x) => tr('{0} خط خارج إطار كل الطوابق: أُهمل.', [x.pieces || '']),
    GAP_JOINED: (x) => tr('فجوة {0} م أُغلقت تلقائيًا.', [x.gap_m]),
    DEAD_END: () => tr('خط ينتهي عند لا شيء: لا يحمل غازًا وحُذف من النتيجة.'),
    LOOSE_PIECE: (x) => tr('{0} خط منفصل لا يغذي مخرجًا: أُهمل.', [x.pieces || '']),
    OUTLET_WITHOUT_PIPE: (x) => tr('المخرج {0} بلا أنبوب: خارج الحساب.', [x.ref || '']),
    OUTLETS_ON_ONE_POINT: (x) => tr('مخارج على نقطة واحدة: {0}.', [(x.refs || []).join(tr('، '))]),
  };
  const ATT = {
    not_routed: (a) => tr('{0} مخرج لم يُوصَل', [a.count]),
    pressure: (a) => tr('فقد الضغط فوق الحد في {0}', [a.gases.join(tr(' و'))]),
    rules_failed: (a) => tr('{0} من قواعد المهندس لم تتحقّق', [a.count]),
    rules_review: (a) => tr('{0} من القواعد تحتاج مراجعتك', [a.count]),
    for_engineer: (a) => tr('{0} بند لا يحسمه إلا المهندس', [a.count]),
    answered_again: (a) => tr('{0} سؤال أُجيب عنه ويُسأل مجددًا', [a.count]),
    orphan_answers: (a) => tr('{0} إجابة لم تعد تطابق الرسمة فلم تُطبَّق', [a.count]),
    repair_left: (a) => tr('{0} مخرج تُرك لك لتصله بيدك', [a.count]),
    recalc_notices: (a) => tr('{0} ملاحظة من قراءة خطوطك', [a.count]),
    // engine 5.2 (integration 10)
    legend_unpiped: (a) => trn(a.count, ['وحدة واحدة بلا أنبوب', 'وحدتان بلا أنبوب', '{0} وحدات بلا أنبوب', '{0} وحدة بلا أنبوب']),
    legend_violations: (a) => trn(a.count, ['مخالفة واحدة لقاعدة إلزامية (فراغ ممنوع، خارج المبنى، إنشاء، أو مسار مباشر): صحّحها في مرحلة التعديل',
      'مخالفتان لقواعد إلزامية (فراغ ممنوع، خارج المبنى، إنشاء، أو مسار مباشر): صحّحهما في مرحلة التعديل',
      '{0} مخالفات لقواعد إلزامية (فراغ ممنوع، خارج المبنى، إنشاء، أو مسار مباشر): صحّحها في مرحلة التعديل',
      '{0} مخالفة لقواعد إلزامية (فراغ ممنوع، خارج المبنى، إنشاء، أو مسار مباشر): صحّحها في مرحلة التعديل']),
    legend_walls: (a) => trn(a.count, ['اختراق جدار واحد في مسار مفترض', 'اختراقا جدار في مسارات مفترضة', '{0} اختراقات جدران في مسارات مفترضة', '{0} اختراق جدار في مسارات مفترضة']),
  };
  function textOf(a) {
    if (ATT[a.code]) return ATT[a.code](a);
    if (a.item) return CODE[a.code] ? CODE[a.code](a.item) : (a.item.text || a.code);
    return CHECK[a.code] || a.code;
  }

  // task Z: the one decision a group of findings offers (check screen)
  const CHOICE = {
    accept_all: tr('اقبل الاقتراح للكل'),
    restore: tr('أعد إدخالها'),
    exclude_all: tr('استبعدها كلها'),
    look: tr('اعرضها على المخطط'),
  };
  const DECIDED = { accepted: tr('قبلتَ الاقتراح لكل المجموعة.'), acknowledged: tr('سُجّل أنك راجعت المجموعة؛ هذا لا يغيّر النتيجة.'),
    excluded: tr('استبعدتَ المجموعة: لا تدخل الرسم ولا الحساب، وتبقى ظاهرة هنا بعددها. يمكنك إعادتها في أي وقت.'),
    restored: tr('أعدتَ المجموعة: تدخل الرسم في التشغيل التالي.') };
  const ORDER = ['bad', 'warn', 'info'];
  const byLevel = (a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level);
  const CHECK_LEVEL = { fix: 'bad', confirm: 'warn', info: 'info' };

  // Everything one run has to say, in the fixed order of the result panel.
  // engine 5.1: the project's stage cache: what this run reused and what it recomputed after the last answers
  const CACHE_NAME = { reading: 'القراءة', recognition: 'تعرّف البلوكات', visual: 'القراءة البصرية', picture: 'صور الأسئلة', tail: 'الحساب والتصدير والتحقق' };
  function cacheName(n) {
    const m = /^routing:(.+)$/.exec(n);
    return m ? tr('مسارات الطابق {0}', [m[1]]) : (CACHE_NAME[n] ? tr(CACHE_NAME[n]) : n);
  }
  function cacheText(c) {
    if (!c || !c.on) return '';
    const r = (c.reused || []).map(cacheName), d = (c.recomputed || []).map(cacheName);
    return tr('أُعيد استعماله: {0}. أُعيد حسابه: {1}.', [r.length ? r.join(tr('، ')) : tr('لا شيء'), d.length ? d.join(tr('، ')) : tr('لا شيء')]);
  }
  function summary(run, opts) { const s = withText(summary0(run, opts)); s.cache = cacheText(run && run.result && run.result.stage_cache); return s; }
  function summary0(run, opts) {
    const hasKey = !!(opts && opts.hasKey);
    const r = (run && run.result) || {};
    const k = kindOf(run);
    const hl = headline(run);
    const s = { kind: k, title: tr('نتيجة ') + RUN_NAME[k], badge: hl, figures: [], attention: [], files: [], next: null, rules: null, stopped: null };
    if (!run || !run.result) { s.stopped = { reason: 'none' }; return s; }
    // engine 5.0 legend mode: COMPLETE / INCOMPLETE first, with the completeness items; open legend questions come next
    if (k === 'draw' && r.legend) s.legend = legendOf(r.legend);
    const legendNext = () => (s.legend && s.legend.openQuestions > 0
      ? { text: opts && opts.continued ? tr('بدأ رسمٌ من أسئلة الدليل هذه.') : tr('أجب عن أسئلة الدليل ({0})، ثم اضغط «تابع» في صفحة الأسئلة.', [s.legend.openQuestions]),
        hint: tr('لا يُوصل ما يعتمد على سؤال بلا جواب؛ لا شيء يُخترع.'), primary: { label: tr('افتح أسئلة الدليل'), action: 'questions' } } : null);
    if (r.status === 'stopped' || r.status === 'error') {
      s.stopped = { reason: r.status, message: r.message || '' };
      if (legendNext()) { s.next = legendNext(); return s; }
      s.next = { text: r.status === 'error' ? tr('أرسل تقرير المشكلة للمطوّر، ثم أعد التشغيل.') : tr('صحّح الرسمة كما في السبب، ثم أعد التشغيل.'),
        primary: { label: k === 'check' || k === 'questions' ? tr('أعد الفحص') : tr('أعد التشغيل'), action: k === 'unknown' ? 'draw' : k === 'questions' ? 'check' : k } };
      return s;
    }
    if (k === 'check' && (r.check || {}).mode === 'auto-planned') {
      // nothing is marked on the drawing: the check is the reading only; zones, valve boxes and risers do not apply
      const n = (r.check || {}).counts || {};
      s.figures = [
        { value: show(n.units), of: null, label: tr('موضع مقروء'), level: '' },
        { value: tr('غير معلَّمة'), of: null, label: tr('يخطّطها التطبيق بنفسه'), level: '' },
      ];
      s.next = { text: tr('قُرئت الرسمة. الخطوة التالية: الأسئلة إن وُجدت، ثم الرسم والحساب.'), primary: { label: tr('ارسم'), action: 'draw' }, secondary: { label: tr('أعد الفحص'), action: 'check' } };
      return s;
    }
    if (k === 'check' && (r.check || {}).mode === 'legend') {
      // engine 5.0: standard blocks by kind and count, and what will be asked; no groups, polygons or "ignored" blocks
      const c = r.check || {}, n = c.counts || {};
      s.figures = [
        { value: show(n.standard_blocks), of: null, label: tr('بلوك قياسي معروف'), level: '' },
        { value: show(n.units), of: null, label: tr('وحدة مخارج مرسومة'), level: '' },
        { value: show(n.valve_boxes), of: null, label: tr('صندوق صمامات مرسوم'), level: '' },
        { value: show(n.questions), of: null, label: tr('سؤال بالصورة في الخطوة التالية'), level: num(n.questions) ? 'warn' : 'ok' },
      ];
      s.attention = (c.items || []).map((i) => ({ level: CHECK_LEVEL[i.level] || 'info', code: i.code, count: i.n, where: i.where || [], legendBlocks: i.legend_blocks || null,
        names: i.names || null, group: i.level === 'info' || !(i.where || []).some((w) => Array.isArray(w.xy)) ? null : { count: i.n, proposal: null, choices: ['look'] } })).sort(byLevel);
      if (c.stopped) s.stopped = { reason: 'stopped', message: c.stopped };
      s.next = { text: tr('قُرئت الرسمة. الخطوة التالية: أسئلة الدليل بالصور، ثم الرسم والحساب. لا شيء يُهمل: ما لم يُعرف يُسأل عنه.'),
        primary: { label: tr('ارسم'), action: 'draw' }, secondary: { label: tr('أعد الفحص'), action: 'check' } };
      return s;
    }
    if (k === 'check') {
      const c = r.check || {}, n = c.counts || {};
      s.figures = [
        num(n.units_in_groups) !== null ? { value: show(n.units_in_groups), of: show(n.units), label: tr('وحدة تدخل الرسم من المقروءة'), level: num(n.units_in_groups) < num(n.units) ? 'warn' : 'ok' }
          : { value: show(n.units), of: null, label: tr('وحدة مقروءة'), level: '' },
        { value: show(n.groups_usable), of: show(n.groups), label: tr('مجموعة صالحة للرسم'), level: num(n.groups_usable) !== null && num(n.groups_usable) < num(n.groups) ? 'bad' : '' },
        { value: show(n.floors_with_riser), of: null, label: tr('طابق فيه صاعد'), level: num(n.floors_with_riser) === 0 ? 'bad' : '' },
        { value: n.source_found === undefined ? UNKNOWN : (n.source_found ? tr('موجود') : tr('غير موجود')), of: null, label: tr('المصدر'), level: n.source_found === false ? 'warn' : '' },
      ];
      // task Z: each item is one group of elements with one cause, its count and ONE decision (group.choices)
      s.attention = (c.items || []).map((i) => ({ level: CHECK_LEVEL[i.level] || 'warn', code: i.code, count: i.n, where: i.where || [], blocks: i.blocks || null,
        group: i.group || { count: i.n, proposal: i.level === 'fix' ? null : 'default', choices: i.level === 'fix' ? ['look'] : ['accept_all', 'look'] } })).sort(byLevel);
      if (c.stopped) s.stopped = { reason: 'stopped', message: c.stopped };
      const ready = !!c.ready && !c.stopped;
      const left = num(n.units) !== null && num(n.units_in_groups) !== null ? num(n.units) - num(n.units_in_groups) : null;
      const anyway = !left ? tr('ارسم رغم ذلك') : left === 1 ? tr('ارسم مع استبعاد وحدة واحدة') : left === 2 ? tr('ارسم مع استبعاد وحدتين')
        : left <= 10 ? tr('ارسم مع استبعاد {0} وحدات', [left]) : tr('ارسم مع استبعاد {0} وحدة', [left]);
      s.next = ready
        ? { text: tr('الرسمة جاهزة. الخطوة التالية: الأسئلة إن وُجدت، ثم الرسم والحساب.'), primary: { label: tr('ارسم'), action: 'draw' }, secondary: { label: tr('أعد الفحص'), action: 'check' } }
        : { text: tr('صحّح ما في القائمة الحمراء في ملفك الأصلي واحفظه، ثم أعد الفحص.'), hint: tr('التطبيق يقرأ ملفك من جديد إن تغيّر.'), primary: { label: tr('أعد الفحص'), action: 'check' }, secondary: { label: anyway, action: 'draw' } };
      return s;
    }
    if (k === 'questions') {
      const sm = r.summary || {};
      const n = num(r.cards);
      const crossing = (r.stage || (run.meta && run.meta.stage)) === 'crossing';
      s.title = crossing ? tr('أسئلة المرور بعد الرسم الأول') : tr('أسئلة قراءة الرسمة');
      s.figures = [
        { value: show(n), of: null, label: tr('سؤال'), level: n ? 'warn' : 'ok' },
        { value: show(sm.without_suggestion), of: null, label: tr('بلا اقتراح من الوكيل'), level: '' },
      ];
      // task M (I-ANSWERS): a card asked again although it was answered: the answer did not take effect
      const again = (r.for_engineer || []).filter((x) => x.code !== 'I-ORPHAN');
      if (again.length) s.attention.push({ level: 'warn', code: 'answered_again', count: again.length, list: again });
      // final review I2: saved answers that no longer match the drawing (not applied; the room is asked again)
      const orphans = (r.for_engineer || []).filter((x) => x.code === 'I-ORPHAN');
      if (orphans.length) s.attention.push({ level: 'warn', code: 'orphan_answers', count: orphans.length, list: orphans });
      // opts.continued: a draw has already started from this run's answers (the engineer pressed Continue)
      s.next = n && opts && opts.continued
        ? { text: tr('بدأ رسمٌ من هذه الأسئلة.'), hint: tr('لتغيير جواب: افتح الأسئلة، عدّله، ثم اضغط «تابع» مرة أخرى.'), primary: { label: tr('افتح الأسئلة'), action: 'questions' } }
        : n
        ? { text: tr('أجب عن الأسئلة، ثم اضغط «تابع» في صفحة الأسئلة.'), hint: tr('ما لا تجيب عنه يبقى على افتراضه.'), primary: { label: tr('افتح الأسئلة'), action: 'questions' } }
        : { text: tr('لا شيء يُسأل عنه: كل ما في الرسمة حُسم منها.') };
      return s;
    }
    if (k === 'edit') {
      const e = r.edit || {};
      s.figures = [
        { value: show(e.outlets), of: null, label: tr('مخرج'), level: '' },
        { value: show(e.route_lines), of: null, label: tr('خط مسار على MG-ROUTE'), level: '' },
        { value: show(e.todo), of: null, label: tr('مخرج بلا أنبوب (دائرة حمراء)'), level: num(e.todo) ? 'warn' : 'ok' },
      ];
      s.files = r.files && r.files.edit ? [{ kind: 'edit', path: r.files.edit }] : [];
      s.attention = legendAttention(((r.legend_attention || {}).items) || []);
      s.next = { text: tr('افتح ملف التعديل في AutoCAD، ارسم وفق الشروط الأربعة، احفظ، ثم ارجع هنا.'), primary: { label: tr('أعد الحساب على ملف التعديل بعد حفظه'), action: 'recalc' }, secondary: { label: tr('أعد الحساب من ملف آخر…'), action: 'recalc-other' } };
      return s;
    }
    if (k === 'recalc' && r.status === 'problems') {
      const q = r.recalc || {};
      s.figures = [
        { value: show(q.outlets_with_pipe), of: show(q.outlets), label: tr('مخرج له أنبوب'), level: '' },
        { value: show(q.connected_by_the_engineer), of: null, label: tr('وصلتَها بيدك'), level: '' },
        { value: show(q.disconnected_by_the_engineer), of: null, label: tr('فصلتَها بيدك'), level: '' },
        { value: String((q.blocking || []).length), of: null, label: tr('مشكلة تمنع الحساب'), level: 'bad' },
      ];
      s.attention = (q.blocking || []).map((x) => ({ level: 'bad', code: x.code, item: x, count: 1 }));
      s.files = [q.edited ? { kind: 'edit', path: q.edited } : null, q.report ? { kind: 'report', path: q.report } : null].filter(Boolean);
      s.next = { text: tr('صحّح هذه المواضع في ملف التعديل واحفظه، ثم أعد الحساب.'), primary: { label: tr('أعد الحساب على ملف التعديل بعد حفظه'), action: 'recalc-again' } };
      return s;
    }
    // draw, repair, recalc done: the figures of a computed network
    const o = r.outlets || {}, rules = r.rules || {}, press = r.pressure_within_limit || {};
    const over = Object.entries(press).filter(([, ok]) => ok === false).map(([g]) => gas(g));
    const m = missing(run);
    s.rules = { met: num(rules.PASS) || 0, failed: num(rules.FAIL) || 0, review: (num(rules.REVIEW) || 0) + (num(rules.UNVERIFIED) || 0) };
    const q = r.recalc || null;
    s.figures = [
      q ? { value: show(q.outlets_with_pipe), of: show(q.outlets), label: tr('مخرج له أنبوب'), level: num(q.outlets_with_pipe) === num(q.outlets) ? 'ok' : 'warn' }
        : { value: show(o.routed), of: show(o.marked), label: tr('مخرج موصول'), level: m === 0 ? 'ok' : 'warn' },
      { value: num(rules.FAIL) === null ? UNKNOWN : String(num(rules.FAIL)), of: null, label: tr('قاعدة لم تتحقّق'), level: num(rules.FAIL) ? 'bad' : 'ok' },
      { value: Object.keys(press).length ? (over.length ? over.join(' ') : tr('ضمن الحد')) : UNKNOWN, of: null, label: over.length ? tr('فقد ضغط فوق الحد') : tr('فقد الضغط'), level: over.length ? 'bad' : (Object.keys(press).length ? 'ok' : '') },
      { value: String((r.for_engineer || []).length), of: null, label: tr('بند ينتظر قرارك'), level: (r.for_engineer || []).length ? 'warn' : '' },
    ];
    if (k === 'repair' && r.repair) {
      s.figures.splice(1, 0, { value: show(r.repair.connected), of: null, label: tr('وصلة أُضيفت وثبتت'), level: 'ok' });
      s.figures.length = 4;
    }
    // task M: the run's own count of what is left to check (outlets not routed + items for the engineer)
    const nItems = (o.not_routed || []).length + (r.for_engineer || []).length;
    s.done = { count: nItems, text: nItems ? tr('انتهى التشغيل، وبقي {0} بند للمراجعة.', [nItems]) : tr('انتهى التشغيل، ولا بند للمراجعة.') };
    const att = [];
    if (m) att.push({ level: 'bad', code: 'not_routed', count: m, list: o.not_routed || [] });
    if (over.length) att.push({ level: 'bad', code: 'pressure', count: over.length, gases: over });
    const failedRules = (rules.attention || []).filter((x) => x.status === 'FAIL');
    if (num(rules.FAIL)) att.push({ level: 'bad', code: 'rules_failed', count: num(rules.FAIL), list: failedRules });
    if ((r.for_engineer || []).length) att.push({ level: 'warn', code: 'for_engineer', count: r.for_engineer.length, list: r.for_engineer });
    if (s.rules.review) att.push({ level: 'warn', code: 'rules_review', count: s.rules.review, list: (rules.attention || []).filter((x) => x.status !== 'FAIL') });
    if (k === 'repair' && r.repair && num(r.repair.to_engineer)) att.push({ level: 'warn', code: 'repair_left', count: num(r.repair.to_engineer) });
    if (q && (q.notices || []).length) att.push({ level: 'warn', code: 'recalc_notices', count: q.notices.length, list: q.notices });
    if (k === 'draw' && r.legend) att.push(...legendAttention(r.legend.items));
    s.attention = att.sort(byLevel);
    const f = r.files || {};
    s.files = [f.dxf ? { kind: 'dxf', path: f.dxf } : null, f.xlsx ? { kind: 'xlsx', path: f.xlsx } : null,
      r.repair && r.repair.report ? { kind: 'report', path: r.repair.report } : null, q && q.report ? { kind: 'report', path: q.report } : null].filter(Boolean);
    if (r.status === 'nothing') {
      s.next = { text: tr('لم تثبت أي وصلة جديدة، فبقي التشغيل السابق كما هو. أكمل بيدك.'), primary: { label: tr('عدّل بيدك'), action: 'edit' } };
    } else if (k === 'draw' && hasKey && (m || 0) > 0 && repairable(r)) {   // final review C1: marked runs only
      s.next = { text: tr('الخطوة التالية: أكمل وصل {0} مخرج بالـ agent، أو عدّل بيدك مباشرة.', [m]), hint: tr('إكمال الوصل يحاول وصلها آليًا ويترك لك ما لم يستطعه.'),
        primary: { label: tr('أكمل الوصل'), action: 'repair' }, secondary: { label: tr('عدّل بيدك'), action: 'edit' } };
    } else if (k === 'recalc') {
      s.next = { text: tr('اكتمل الحساب على خطوطك. لتغيير شيء: عدّل الملف نفسه وأعد الحساب.'), primary: { label: tr('افتح ملف التعديل'), action: 'open-edit' }, secondary: { label: tr('أعد الحساب على ملف التعديل بعد حفظه'), action: 'recalc-again' } };
    } else if (legendNext()) {
      s.next = legendNext();
    } else {
      s.next = { text: m ? tr('الخطوة التالية: صِل المخارج الباقية ({0}) أو غيّر أي مسار بيدك في ملف التعديل.', [m]) : tr('الخطوة التالية: راجع المسارات، وغيّر ما تريد بيدك في ملف التعديل.'),
        hint: hasKey || k !== 'draw' || !m || !repairable(r) ? '' : tr('إكمال الوصل الآلي يحتاج مفتاح API في الإعدادات.'), primary: { label: tr('عدّل بيدك'), action: 'edit' } };
    }
    return s;
  }
  // engine 5.2 (integration 10): the units without a pipe, the broken rules and the wall crossings of assumed routes, each a
  // card of "needs your attention" with its places (shown on the drawing); the same on the draw's result and the edit stage
  function legendAttention(items) {
    const ar = !(root.MGLang && root.MGLang.get && root.MGLang.get() === 'en');
    const row = (i) => ({ code: i.code, floor: i.floor || '', id: i.unit || '', xy: Array.isArray(i.xy) ? i.xy : null, gases: i.missing || [],
      text: i.unit ? [i.unit, i.room].filter(Boolean).join(' · ') : (ar && i.message_ar ? i.message_ar : (i.message || '')) });
    const pick = (f) => (items || []).filter(f).map(row);
    const out = [];
    const unp = pick((i) => i.code === 'C-UNIT' && i.level === 'fix');
    const vio = pick((i) => /^(V-|L-RULE-BROKEN)/.test(String(i.code || '')));
    const wal = pick((i) => i.code === 'L-WALL-CROSSING');
    if (unp.length) out.push({ level: 'bad', code: 'legend_unpiped', count: unp.length, list: unp });
    if (vio.length) out.push({ level: 'bad', code: 'legend_violations', count: vio.length, list: vio });
    if (wal.length) out.push({ level: 'warn', code: 'legend_walls', count: wal.length, list: wal });
    return out;
  }
  function withText(s) { s.attention.forEach((x) => { x.text = textOf(x); }); return s; }

  // ---------- engine 5.0: the completeness of a legend run ----------
  // The engine's "nothing is routed yet" reason (English, with what is still open) is shown in the page language.
  const NOT_ROUTED = /^INCOMPLETE: nothing is routed yet\./;
  const WHY = [[/^(.+): corridors not confirmed$/, '{0}: الممرات لم تُؤكَّد'], [/^(.+): no corridor could be proposed$/, '{0}: تعذّر اقتراح ممر'],
    [/^capacity of (.+) not given$/, 'سعة {0} لم تُعطَ'], [/^(.+): the engineer gave no riser$/, '{0}: لم تحدّد موضع الصاعد'], [/^(.+): riser not settled$/, '{0}: الصاعد لم يُحسم'],
    [/^(.+): valve boxes not confirmed$/, '{0}: صناديق الصمامات لم تُؤكَّد'], [/^some accepted units have no accepted valve box$/, 'بعض الوحدات المقبولة بلا صندوق صمامات مقبول'],
    [/^no room of this drawing reads as a room kind of the legend/, 'لا غرفة في هذه الرسمة تُقرأ نوعًا من غرف الدليل: لم تُقترح وحدات'],
    [/^the drawing already has pipes: decide what to do with them$/, 'في الرسمة أنابيب مرسومة: قرّر ماذا تريد بها'],
    // engine 5.2: the one page of questions
    [/^one round of (\d+) question\(s\) \(of (\d+) candidates; the rest take the engine's default, ASSUMED\)$/, 'جولة أسئلة واحدة: {0} سؤالًا من {1}؛ الباقي يأخذ اقتراح التطبيق (مفترض)']];
  // the engineer's own choice for a drawing that already has pipes (engine plan/proposals.py, drawn pipes)
  const STOPPED_BY_CHOICE = [[/already has pipes and you chose to calculate them as drawn/, 'في الرسمة أنابيب مرسومة واخترتَ حسابها كما هي: لا يُرسم شيء هنا. افتح الرسمة بزر «حساب فقط» في الصفحة الرئيسية.'],
    [/already has pipes and you chose to stop/, 'في الرسمة أنابيب مرسومة واخترتَ التوقف: لم يُرسم شيء.']];
  function whyText(w) { for (const [re, t] of WHY) { const m = re.exec(String(w)); if (m) return tr(t, m.slice(1)); } return String(w); }
  // integ8 item 5: the engine's headline and reasons (English) in the engineer's language; an unknown form stays as written
  const causeOf = (r) => { const Q = root.MGQuestions || (typeof module !== 'undefined' && module.exports ? require('./questions.js') : null); return Q && Q.causeText ? Q.causeText(r) : String(r || ''); };
  function headlineAr(h) {
    let m = /^COMPLETE: every service of all (\d+) units is connected$/.exec(h);
    if (m) return tr('كل غازات الوحدات الـ{0} موصولة', [m[1]]);       // the status word is shown beside it (integration 9)
    m = /^COMPLETE-WITH-ASSUMPTIONS: every service of all (\d+) units is connected; some answers and routes are assumed/.exec(h);
    if (m) return tr('كل غازات الوحدات الـ{0} موصولة؛ بعض الأجوبة والمسارات مفترضة (راجعها في مرحلة التعديل)', [m[1]]);   // engine 5.2
    m = /^INCOMPLETE: (.*)$/.exec(h);
    if (!m) return null;
    const parts = m[1].split('; ').map((x) => {
      let k;
      if ((k = /^(\d+) of (\d+) units miss a service$/.exec(x))) return tr('{0} من {1} وحدة ينقصها غاز', [k[1], k[2]]);
      if ((k = /^(\d+) of (\d+) units left to the edit stage by the engineer$/.exec(x))) return tr('{0} من {1} وحدة تركتَها لمرحلة التعديل', [k[1], k[2]]);
      if ((k = /^(\d+) other item\(s\) to fix$/.exec(x))) return tr('{0} بندًا آخر للتصحيح', [k[1]]);
      if (/^every unit has a pipe$/.test(x)) return tr('كل وحدة لها أنبوب');
      if ((k = /^(\d+) rule violation\(s\) to fix at the edit stage$/.exec(x))) return tr('{0} مخالفة لقواعد إلزامية للتصحيح في مرحلة التعديل', [k[1]]);
      if ((k = /^(\d+) question\(s\) not answered$/.exec(x))) return tr('{0} سؤالًا بلا جواب', [k[1]]);
      if (/^no unit was placed$/.test(x)) return tr('لم توضع أي وحدة');
      return null;
    });
    return parts.every((x) => x) ? parts.join(tr('؛ ')) : null;
  }
  function legendHeadline(L) {
    const h = String(L.headline || '');
    for (const [re, t] of STOPPED_BY_CHOICE) if (re.test(h)) return tr(t);
    const ar = headlineAr(h);
    if (ar) return ar;
    if (!NOT_ROUTED.test(h)) return h;
    const m = /Open: (.*?)\. Answer /.exec(h);            // runs written before the engine listed them apart
    const open = Array.isArray(L.open) && L.open.length ? L.open : m ? m[1].split('; ') : [];
    return open.length ? tr('لم يُوصل شيء بعد. ما زال مفتوحًا: {0}. أجب عن أسئلة الدليل ثم اضغط «تابع».', [open.map(whyText).join(tr('؛ '))])
      : tr('لم يُوصل شيء بعد. أجب عن أسئلة الدليل ثم اضغط «تابع».');
  }
  // engine 5.2 (integration 10): items of a one-round run carry their Arabic text (message_ar, engine config/texts-ar.json)
  const arabic = () => !(root.MGLang && root.MGLang.get && root.MGLang.get() === 'en');
  function legendOf(L) {
    const items = (L.items || []).map((i) => ({ what: i.unit ? [i.unit, i.block].filter(Boolean).join(' · ') : String(i.code || ''), floor: i.floor || '', room: i.room || '',
      missing: Array.isArray(i.missing) ? i.missing.slice() : [], reason: i.reason ? causeOf(i.reason) : (arabic() && i.message_ar ? i.message_ar : (i.message || '')), level: i.level || 'fix',
      code: i.code || '', where: Array.isArray(i.where_m) ? i.where_m.slice() : null }));
    const vr = L.visual_reading || null;
    const visual = vr && vr.status === 'not run' ? (/no API key|no engineering provider/i.test(String(vr.reason || '')) ? tr('القراءة البصرية لم تُشغَّل: لا مفتاح API.') : tr('القراءة البصرية لم تُشغَّل.'))
      : vr && vr.status === 'run' ? (L.one_round ? tr('اقتراحات القراءة البصرية معلّمة للمراجعة. راجع الافتراضات المستخدمة في النتيجة.') : tr('شُغّلت القراءة البصرية: اقتراحاتها معلَّمة في الأسئلة ولا يُستعمل منها شيء بلا جوابك.')) : '';
    // engine 5.2: the units by route level (strict rules, through rooms, through a wall, direct line, no pipe) and the one round
    const rl = L.route_levels && typeof L.route_levels === 'object' ? L.route_levels : null;
    const routes = rl ? Object.assign({}, ...['strict', 'room', 'wall', 'direct', 'none', 'no gas'].map((k) => ({ [k]: num(rl[k]) || 0 })), { crossings: num(L.wall_crossings) || 0 }) : null;
    const o1 = L.one_round && typeof L.one_round === 'object' ? L.one_round : null;
    const or = o1 ? { asked: num(o1.asked) || 0, answered: num(o1.answered), skipped: num(o1.skipped), notAsked: num(o1.not_asked), assumed: num(o1.assumed) || 0 } : null;
    const vi = L.violations && typeof L.violations === 'object' ? { validRoutes: L.violations.valid_routes || null, byKind: L.violations.by_kind || {} } : null;
    return { status: ['COMPLETE', 'COMPLETE-WITH-ASSUMPTIONS'].includes(L.status) ? L.status : 'INCOMPLETE', headline: legendHeadline(L), items, visual, openQuestions: num(L.open_questions) || 0,
      learned: Array.isArray(L.learned) ? L.learned.length : 0, recommended: !!L.recommended_answers, routes, oneRound: or, violations: vi };
  }
  const LEGEND_SHOWN = 60;
  const VIOL = { 'prohibited space': tr('فراغ ممنوع'), 'outside the building': tr('خارج المبنى'), structure: tr('إنشاء') };
  function legendBlock(h, L) {
    const ok = L.status === 'COMPLETE';
    const assumed = L.status === 'COMPLETE-WITH-ASSUMPTIONS';
    const shown = L.items.slice(0, LEGEND_SHOWN);
    const R = L.routes;
    return h('div', { class: 'pbody legendbox' },
      h('div', { class: 'lg-status ' + (ok ? 'ok' : assumed ? 'warn' : 'bad') }, h('b', {}, ok ? tr('مكتمل') : assumed ? tr('مكتمل مع افتراضات') : tr('غير مكتمل')), ' ', h('span', { class: 'muted', dir: /[؀-ۿ]/.test(L.headline) ? null : 'ltr' }, L.headline)),
      R ? h('p', { class: 'small lg-routes' }, tr('الوحدات حسب المسار: ضمن القواعد: {0} · عبر الغرف: {1} · عبر جدار: {2} · خط مباشر: {3} · بلا أنبوب: {4}', [R.strict, R.room, R.wall, R.direct, R.none])
        + (R['no gas'] ? ' · ' + tr('بلا غاز: {0}', [R['no gas']]) : '') + ' · ' + tr('اختراقات جدران: {0}', [R.crossings])) : null,
      L.violations ? h('p', { class: 'small lg-valid' + (Object.keys(L.violations.byKind).length ? ' bad' : '') },
        (L.violations.validRoutes ? tr('مسارات صالحة: {0}', [String(L.violations.validRoutes).replace(' of ', tr(' من '))]) : tr('المسارات لم تُتحقَّق'))
        + ' · ' + (Object.keys(L.violations.byKind).length ? tr('مخالفات القواعد: ') + Object.entries(L.violations.byKind).map(([k, v]) => (VIOL[k] || k) + ': ' + v).join(' · ') : tr('لا مخالفة لقاعدة'))) : null,
      R ? h('p', { class: 'muted small' }, tr('المسارات خارج القواعد مفترضة ومرسومة على طبقات MG-ASSUMED-ROOM و MG-ASSUMED-WALL و MG-ASSUMED-DIRECT: حرّكها بالخط البنفسجي في مرحلة التعديل.')) : null,
      L.oneRound ? h('p', { class: 'muted small' }, L.oneRound.answered !== null
        ? tr('جولة أسئلة واحدة: في الصفحة {0}، أجبتَ عن {1}، وأُخذ اقتراح التطبيق في {2}؛ و{3} لم تُسأل (مفترضة). القائمة في ورقة Assumptions في ملف Excel.', [L.oneRound.asked, L.oneRound.answered, L.oneRound.skipped, L.oneRound.notAsked])
        : tr('جولة أسئلة واحدة: سُئلتَ {0}؛ {1} أخرى أُخذ فيها اقتراح التطبيق (مفترض)، والقائمة في ورقة Assumptions في ملف Excel.', [L.oneRound.asked, L.oneRound.assumed])) : null,
      L.recommended ? h('p', { class: 'warnv small' }, tr('هذا التشغيل بأجوبة «كما اقتُرح» للاختبار، لا بأجوبتك.')) : null,
      L.visual ? h('p', { class: 'muted small' }, L.visual) : null,
      L.openQuestions ? h('p', { class: 'small' }, tr('أسئلة الدليل بلا جواب: {0}. ما يعتمد عليها لم يُوصل.', [L.openQuestions])) : null,
      L.learned ? h('p', { class: 'muted small' }, tr('أجوبة من «ما تعلّمه التطبيق» استُعملت هنا: {0} (معلَّمة «متعلَّم» في المخرجات).', [L.learned])) : null,
      shown.length ? h('table', { class: 'lr-table lg-items' },
        h('thead', {}, h('tr', {}, [tr('الوحدة أو البند'), tr('الطابق'), tr('الغازات الناقصة'), tr('السبب')].map((t) => h('th', {}, t)))),
        h('tbody', {}, shown.map((i) => h('tr', { class: i.level === 'fix' ? 'bad' : '' },
          h('td', { dir: 'ltr' }, i.what, i.room ? h('small', { class: 'muted' }, ' · ' + i.room) : null), h('td', { dir: 'ltr' }, i.floor),
          h('td', { dir: 'ltr', class: 'mono' }, i.missing.join(' ')), h('td', { dir: 'auto' }, i.reason))))) : null,
      L.items.length > shown.length ? h('p', { class: 'muted small' }, tr('و{0} بندًا آخر في ورقة Completeness في ملف Excel.', [L.items.length - shown.length])) : null,
      h('p', { class: 'muted small' }, tr('أحجام الأنابيب مكتوبة على طبقة MG-LABEL في ملف DXF: أطفئ الطبقة أو أشعلها في AutoCAD. ما لم يتّسع له مكان بلا تداخل موجود في ملف Excel.')));
  }

  const LEGEND_ROLE = { terminal_unit: tr('وحدة مخارج'), valve_box: tr('صندوق صمامات'), line_valve: tr('صمام خط'), plant: tr('محطة'), shaft_mark: tr('علامة صاعد'), panel: tr('لوحة') };
  const LEGEND_EVIDENCE = { name: tr('بالاسم نفسه'), 'normalised name': tr('بالاسم بعد توحيد كتابته'), 'alias name': tr('باسم قديم للبلوك نفسه'),
    'alias name (content close to the legend\'s)': tr('باسم قديم، والرسم قريب من القياسي'), fingerprint: tr('بالشكل والمحتوى'), engineer: tr('بجوابك') };
  const api = { legendAttention, cacheText, LEGEND_ROLE, LEGEND_EVIDENCE, legendOf, legendBlock, STATIONS, SKIPPED, NO_KEY, RUN_NAME, UNKNOWN, CHECK, CODE, CHOICE, DECIDED, textOf, kindOf, stationOf, engineAsks, stationStates, currentStation, headline, summary, latestRun, projectStatus, times, duration, seconds, who, usesApi };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGStages = api;
})(typeof window !== 'undefined' ? window : globalThis);
