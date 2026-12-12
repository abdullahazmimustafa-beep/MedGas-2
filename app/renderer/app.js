// Renderer: views of the MedGas desktop shell. Talks to the main process only through window.medgas (preload.js).
'use strict';
(function () {
  const api = window.medgas;
  const view = document.getElementById('view');
  const top = document.getElementById('top');
  const state = { info: null, settings: null, bundles: [], stopAnim: null, running: null, draft: {}, lastUpdate: null };

  // ---------- DOM helpers ----------
  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k === 'html') e.innerHTML = v;                 // only for the application's own static rule text
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else if (k === 'value') e.value = v;
      else if (k === 'style') e.style.cssText = v;            // CSSOM: allowed by the page's style policy
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return e;
  }
  let toastTimer = 0;
  function toast(msg, bad) {
    const t = document.getElementById('toast');
    t.textContent = msg; t.className = 'show' + (bad ? ' err' : '');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ''; }, bad ? 7000 : 3500);
  }
  const fmtTime = (s) => { s = Math.max(0, Math.round(s || 0)); const m = Math.floor(s / 60); return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };
  const fmtDate = (iso) => { try { return new Date(iso).toLocaleString(window.MGLang && window.MGLang.get() === 'en' ? 'en-GB' : 'ar-IQ', { dateStyle: 'medium', timeStyle: 'short' }); } catch (e) { return iso || ''; } };
  const ERR = {
    busy: tr('يوجد تشغيل جارٍ. انتظر انتهاءه أو أوقفه.'), 'no-key': tr('لا يوجد مفتاح API محفوظ. أدخله من الإعدادات أو شغّل بدون agent.'),
    bundle: tr('الحزمة المختارة غير منصَّبة.'), project: tr('المشروع غير موجود.'), unit: tr('اختر وحدة الرسم.'), dxf: tr('اختر ملف DXF موجوداً.'),
    'bad-key': tr('المفتاح غير صالح الشكل. الصقه كاملاً بلا فراغات.'), 'bad-token': tr('الرمز غير صالح الشكل. الصقه كاملاً بلا فراغات.'),
    'no-token': tr('لا يوجد رمز قراءة للمستودع. أدخله من الإعدادات.'), 'token-rejected': tr('GitHub رفض الرمز: منتهٍ أو خاطئ. أنشئ رمزاً جديداً والصقه في الإعدادات.'),
    'no-access': tr('الرمز لا يملك صلاحية قراءة مستودع التحديثات. تأكد أن الرمز يشمل المستودع بصلاحية Contents: Read-only.'),
    'no-helper': tr('حزمة هذه الخطوة غير منصَّبة. اضغط «حدّث الكل» من الإعدادات.'), run: tr('هذا التشغيل لا يصلح نقطة بداية: ملفاته ناقصة.'), kind: tr('خطوة غير معروفة.'),
    'repair-not-for-auto': tr('إكمال الوصل يعمل على رسمة معلَّمة فقط. هذه الرسمة خُطّطت آليًا: صِل المخارج الباقية بيدك في ملف التعديل.'),
    offline: tr('تعذّر الاتصال بـ GitHub. تحقق من الإنترنت.'), feed: tr('ملف التحديثات في المستودع غير صالح.'), server: tr('خطأ من خادم التحديثات.'), 'no-installer': tr('لا يوجد ملف تنصيب منشور لهذا النظام بعد.'),
  };
  const errText = (r) => (ERR[r && r.error] ? ERR[r.error] + (r.detail && ['feed', 'server'].includes(r.error) ? ' (' + r.detail + ')' : '') : (r && r.error) || tr('تعذّر تنفيذ العملية.'));
  async function runUpdateCheck(btn) {
    const label = btn.textContent; btn.disabled = true; btn.textContent = tr('جارٍ التحديث…');
    const r = await api.checkUpdates();
    btn.disabled = false; btn.textContent = label;
    if (!r.ok) { toast(errText(r), true); if (r.error === 'no-token') go('settings'); return null; }
    const done = r.bundles.filter((b) => b.status === 'installed'), bad = r.bundles.filter((b) => b.status === 'failed');
    const parts = [];
    if (done.length) parts.push(tr('نُصِّبت: ') + done.map((b) => `${b.name} ${b.version}`).join(tr('، ')));
    if (bad.length) parts.push(tr('فشل: ') + bad.map((b) => `${b.name} ${b.version} (${b.error})`).join(tr('، ')));
    const need = r.bundles.filter((b) => b.status === 'needs-app');
    if (need.length) parts.push(tr('تحتاج إصدارًا أحدث من التطبيق: ') + need.map((b) => `${b.name} ${b.version}`).join(tr('، ')));
    if (r.app.newer) parts.push(tr('إصدار جديد من التطبيق: {0}', [r.app.latest]));
    toast(parts.length ? parts.join(' · ') : tr('كل شيء محدَّث.'), bad.length > 0);
    state.lastUpdate = r;
    return r;
  }
  const architect = () => state.bundles.filter((b) => b.name === 'medgas-architect');
  function defaultBundle() {
    const list = architect();
    const d = state.settings && state.settings.defaultBundle;
    return window.MGEngines.pickDefault(list, d);    // with none saved: the newest engine the feed does not mark experimental (engines.js)
  }
  async function refresh() {
    [state.info, state.settings, state.bundles] = await Promise.all([api.info(), api.settings(), api.bundles()]);
    window.MGHeart.running(!!state.info.job);          // the heart beats as long as a step runs, and stops with it
    const b = defaultBundle();
    const pill = document.getElementById('jobPill');
    const job = state.info.busy && state.info.job;
    pill.hidden = !job;
    if (job) { pill.textContent = tr('يعمل: ') + (window.MGStages.RUN_NAME[job.kind] || ''); pill.onclick = () => (job.kind === 'takeoff' ? go('takeoffRun', { runId: job.runId }) : go('run', job)); }
    void b;
  }

  // the engine a project's next run uses: the one it was created with (engines.js), else the default
  const engineFor = (p) => window.MGEngines.engineFor(p, architect(), state.settings && state.settings.defaultBundle);
  const ctxReady = () => { const c = { h, api, state, view, go, toast, errText, ERR, launch, fmtDate, fmtTime, defaultBundle, architect, engineFor }; window.MGDetails.init(c); window.MGViewer.init(c); window.MGProblems.init(c); window.MGProject.init(c); window.MGQuestions.init(c); window.MGTakeoff.init(c); window.MGLearned.init(c); };
  // ---------- navigation ----------
  const routes = { start: viewStart, rules: viewRules, new: viewNew, projects: (x) => window.MGProject.viewProjects(x), project: (x) => window.MGProject.viewProject(x), run: (x) => window.MGProject.viewRun(x), questions: (x) => window.MGQuestions.view(x), settings: viewSettings,
    learned: () => window.MGLearned.view(),           // engine 5.0: what the app learned (learned.js)
    // calculation only (outside the five steps): takeoff.js
    takeoff: () => window.MGTakeoff.viewStart(), takeoffRun: (x) => window.MGTakeoff.viewRun(x), takeoffQuestions: (x) => window.MGTakeoff.viewQuestions(x), takeoffResult: (x) => window.MGTakeoff.viewResult(x) };
  const trail = [];                                 // pages visited, for the back button
  let here = null;
  async function go(name, arg, back) {
    if (!back && here && !(here.name === name && JSON.stringify(here.arg) === JSON.stringify(arg))) { trail.push(here); if (trail.length > 30) trail.shift(); }
    here = { name, arg };
    if (state.stopAnim) { state.stopAnim(); state.stopAnim = null; }
    await refresh();
    top.hidden = name === 'start';
    document.getElementById('back').disabled = !trail.length && name === 'start';
    view.className = name === 'start' ? 'start' : '';
    view.replaceChildren();
    document.querySelectorAll('#nav button').forEach((b) => b.setAttribute('aria-current', b.dataset.go === name ? 'page' : 'false'));
    await routes[name](arg);
    view.scrollTop = 0;
  }
  document.getElementById('home').addEventListener('click', () => go('start'));
  const pulseBtn = document.getElementById('pulse');
  const paintPulse = () => {
    pulseBtn.hidden = !window.MGHeart.isRunning();
    const off = window.MGHeart.pref.muted;
    pulseBtn.textContent = off ? '♡' : '♥';
    pulseBtn.classList.toggle('off', off);
    pulseBtn.title = off ? tr('صوت النبض مكتوم: اضغط لتشغيله') : tr('صوت النبض يعني أن التطبيق يعمل الآن: اضغط لكتمه');
    pulseBtn.setAttribute('aria-label', pulseBtn.title);
  };
  pulseBtn.addEventListener('click', () => window.MGHeart.set({ muted: !window.MGHeart.pref.muted }));
  window.MGHeart.onChange(paintPulse);
  paintPulse();
  const backBtn = document.getElementById('back');
  backBtn.title = tr('رجوع'); backBtn.setAttribute('aria-label', tr('رجوع'));
  backBtn.addEventListener('click', () => { const prev = trail.pop(); if (prev) go(prev.name, prev.arg, true); else go('start', undefined, true); });
  document.addEventListener('keydown', (ev) => { if ((ev.metaKey || ev.altKey) && (ev.key === '[' || ev.key === 'ArrowLeft') && !document.querySelector('.pv')) { ev.preventDefault(); backBtn.click(); } });
  document.querySelectorAll('#nav button').forEach((b) => b.addEventListener('click', () => go(b.dataset.go)));

  // ---------- start ----------
  // The artwork carries its own drawn controls. Transparent buttons sit over them so they work; positions are in
  // artwork pixels (1672 x 941).
  const HOT = [[592, 594, 489, 84, tr('بدء مشروع جديد'), () => go('new')], [1052, 24, 146, 46, tr('المشاريع'), () => go('projects')], [868, 24, 146, 46, tr('الإعدادات'), () => go('settings')],
    [53, 30, 56, 33, 'English', () => window.MGLang.set('en'), 'pill'], [109, 30, 56, 33, 'العربية', () => window.MGLang.set('ar'), 'pill']];
  async function viewStart() {
    const img = h('img', { src: 'assets/start.png', alt: tr('شاشة البداية في MedGas 2: غرفة مستشفى بأسلوب المخطط الأزرق وأنابيب الأكسجين والهواء والشفط') });
    const canvas = h('canvas', { width: 1672, height: 941, 'aria-hidden': 'true' });
    const b = defaultBundle();
    const last = (await api.projects())[0] || null;
    const pct = (x, y, w, hh) => `left:${x / 16.72}%;top:${y / 9.41}%;width:${w / 16.72}%;height:${hh / 9.41}%`;
    const art = h('div', { class: 'art' }, img, canvas, HOT.map(([x, y, w, hh, label, fn, k]) => h('button', { class: 'hot' + (k ? ' ' + k : ''), style: pct(x, y, w, hh), 'aria-label': label, title: label, onclick: fn })),
      h('button', { class: 'hot', style: pct(726, 700, 232, 88), 'aria-label': tr('آخر مشروع'), title: last ? last.name : tr('لا توجد مشاريع بعد'), onclick: () => (last ? go('project', last.id) : go('projects')) }));
    view.append(art,
      h('nav', { class: 'bar', 'aria-label': tr('القائمة الرئيسية') },
        h('button', { onclick: () => go('takeoff') }, tr('حساب فقط — رسمة مرسومة الأنابيب')),          // beside the new project: outside the five steps
        h('button', { onclick: () => go('rules') }, tr('للرسومات التي تعلّمها بنفسك (اختياري)')),     // task Z: the only way to the marking rules
        h('button', { onclick: async (ev) => { const r = await runUpdateCheck(ev.currentTarget); if (r) go(r.app.newer ? 'settings' : 'start'); } }, tr('حدّث الكل')),
        h('span', { class: 'chip' }, b ? tr('المحرّك {0} · التطبيق {1}', [b.version, state.info.version]) : tr('لا يوجد محرّك منصَّب'))));
    state.stopAnim = window.startAnimation(canvas, img, last ? last.name : tr('لا توجد مشاريع بعد'));
  }

  // ---------- rules ----------
  function ruleCards(rules) {
    return h('div', { class: 'rulegrid' }, rules.map(([t, what, right, wrong], i) => h('div', { class: 'rule' },
      h('span', { class: 'rule-n' }, String(i + 1)), h('div', {}, h('b', {}, t), h('p', {}, what),
        h('div', { class: 'rule-ex' }, h('span', { class: 'yes' }, '✓ ', right), h('span', { class: 'no' }, '✗ ', wrong))))));
  }
  function stage3Rules() {
    const S = window.RULES_AR.stage3;
    return h('div', { class: 'card s3' }, h('b', { class: 's3-title' }, S.title), h('p', { class: 'muted' }, S.intro),
      h('div', { class: 'swatch' }, h('i', {}), h('span', {}, tr('الخط: الطبقة '), h('span', { class: 'mono' }, 'MG-ROUTE'), tr(' · اللون بنفسجي (Magenta, 6) · العرض 0.50 mm · كلاهما ByLayer'))),
      ruleCards(S.rules), h('p', {}, S.allowed), h('p', { class: 'muted' }, S.after));
  }
  async function viewRules(tab) {
    const R = window.RULES_AR;
    const t = tab === 'stage3' ? 'stage3' : 'before';
    const tabBtn = (key, label) => h('button', { role: 'tab', class: 'tab' + (t === key ? ' on' : ''), 'aria-selected': t === key ? 'true' : 'false', onclick: () => { view.replaceChildren(); viewRules(key); } }, label);
    const before = [
      h('div', { class: 'tplbar' }, h('div', {}, h('b', {}, tr('ملف القطع الجاهزة')), h('span', {}, R.template)),
        h('button', { class: 'primary', onclick: async () => { const x = await api.saveTemplate(); if (x.ok) toast(tr('حُفظ ملف القطع الجاهزة.')); else if (!x.cancelled) toast(tr('تعذّر الحفظ.'), true); } }, tr('نزّل ملف القطع الجاهزة'))),
      h('p', { class: 'sub' }, R.intro),
      ruleCards(R.rules),
      h('div', { class: 'card warnbox' }, h('b', {}, R.consequence)),
      h('details', { class: 'card' }, h('summary', {}, R.detailsTitle), h('ul', { class: 'plain' }, R.details.map((x) => h('li', {}, x)))),
      h('div', { class: 'row' }, h('button', { class: 'primary', onclick: () => go('new') }, tr('مشروع جديد')))];
    view.append(h('div', { class: 'wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, tr('القواعد')), h('div', { class: 'meta' }, h('span', {}, tr('تعليم الرسمة بنفسك (اختياري)، وكيف ترسم في ملف التعديل'))))),
      h('div', { class: 'tabs', role: 'tablist' }, tabBtn('before', tr('تعليم الرسمة (اختياري)')), tabBtn('stage3', tr('الرسم في ملف التعديل'))),
      t === 'before' ? before : [stage3Rules()]));
  }

  // ---------- new project ----------
  function viewNew() {
    view.className = 'np-view';
    window.viewNewProject({ h, api, state, go, toast, errText, ERR, architect, defaultBundle, view });
  }

  // ---------- run ----------
  api.onProgress((p) => { window.MGProject.onProgress(p); window.MGTakeoff.onProgress(p); });
  api.onDone((d) => {
    state.running = null;
    const st = d.result && d.result.status;
    if (d.kind === 'takeoff') {                     // calculation only: its questions, else its result (takeoff.js)
      if (d.cancelled) { toast(tr('أُوقف التشغيل.')); return go('takeoff'); }
      if (st === 'questions') { toast(tr('الحساب ينتظر أجوبتك.')); return go('takeoffQuestions', { runId: d.runId }); }
      toast(st === 'done' ? tr('اكتمل الحساب.') : tr('انتهى الحساب بدون نتيجة كاملة.'), st !== 'done');
      return go('takeoffResult', { runId: d.runId });
    }
    const msg = { done: tr('اكتمل التشغيل.'), checked: tr('اكتمل الفحص.'), questions: tr('الأسئلة جاهزة.'), none: tr('لا أسئلة.'), 'edit-ready': tr('ملف التعديل جاهز.'), nothing: tr('لم تثبت أي وصلة: التشغيل السابق باقٍ كما هو.'), problems: tr('في الرسم مشاكل تمنع الحساب. القائمة في بطاقة التشغيل.') };
    const base = d.cancelled ? tr('أُوقف التشغيل.') : (msg[st] || tr('انتهى التشغيل بدون نتيجة كاملة.'));
    if (d.next) {                                   // the automatic run goes on by itself
      toast(base + ' ' + tr('يبدأ الآن: {0}', [window.MGStages.RUN_NAME[d.next.kind] || '']));
      return go('run', { projectId: d.projectId, runId: d.next.runId, kind: d.next.kind });
    }
    const stop = d.chain && d.chain.stop;
    const CHAIN = { handover: tr('اكتملت الخطوات الآلية. دورك الآن: التعديل اليدوي.'), check_fix: tr('وجد الفحص ما يجب تصحيحه، فتوقف التسلسل الآلي. صحّح ثم أعد الفحص، أو ارسم مع الاستبعاد.'),
      failed: tr('توقف التسلسل الآلي: لم تكتمل هذه الخطوة.'), start_failed: tr('توقف التسلسل الآلي: تعذّر بدء الخطوة التالية.'),
      questions: tr('توقف التسلسل الآلي عند أسئلة لا يجيب عنها إلا أنت. أجب ثم اضغط «تابع».') };
    if (stop === 'questions' && d.chain.runId) { toast(CHAIN.questions); return go('questions', { projectId: d.projectId, runId: d.chain.runId }); }
    toast(stop && CHAIN[stop] ? CHAIN[stop] : base, d.cancelled ? false : (stop ? stop !== 'handover' : !['done', 'edit-ready', 'checked'].includes(st)));
    go('project', d.projectId);
  });
  api.onBundlesChanged(() => { if (top.hidden) go('start'); else refresh(); });


  async function launch(spec) {
    const j = await api.startJob(spec);
    if (!j.ok) { toast(errText(j), true); if (j.error === 'no-key' || j.error === 'no-helper') go('settings'); return; }
    go('run', { projectId: spec.projectId, runId: j.runId, kind: j.kind || spec.kind });   // a draw may start with its reading questions
  }

  // ---------- settings ----------
  async function viewSettings() {
    const s = state.settings;
    const key = h('input', { type: 'password', placeholder: 'sk-ant-…', autocomplete: 'off', spellcheck: 'false' });
    const model = h('select', {}, state.info.models.map((m) => h('option', { value: m, selected: s.model === m }, m)));
    if (!state.info.models.includes(s.model)) model.append(h('option', { value: s.model, selected: true }, s.model));
    const token = h('input', { type: 'password', placeholder: 'github_pat_…', autocomplete: 'off', spellcheck: 'false' });
    const up = state.lastUpdate || null;
    const keyState = h('span', { class: 'badge ' + (s.hasKey ? 'ok' : 'warn') }, s.hasKey ? tr('يوجد مفتاح محفوظ') : tr('لا يوجد مفتاح'));
    const def = defaultBundle();
    const NAMES = { 'medgas-architect': tr('محرّك الرسم والحساب'), 'medgas-repair': tr('إكمال الوصل'), 'medgas-recalc': tr('ملف التعديل وإعادة الحساب') };
    const group = (title, purpose, ...body) => h('section', { class: 'setgroup' }, h('header', {}, h('h2', {}, title), h('p', {}, purpose)), h('div', { class: 'pbody' }, ...body));
    const saveKeyBtn = h('button', { class: 'primary', onclick: async () => {
      const r = await api.setKey(key.value); key.value = '';
      if (!r.ok) return toast(errText(r), true);
      toast(r.stored === 'keychain' ? tr('حُفظ المفتاح في خزنة النظام.') : tr('خزنة النظام غير متاحة: المفتاح يبقى لهذه الجلسة فقط.')); go('settings');
    } }, tr('احفظ المفتاح'));
    const saveTokenBtn = h('button', { class: 'primary', onclick: async () => {
      const r = await api.setToken(token.value); token.value = '';
      if (!r.ok) return toast(errText(r), true);
      toast(r.stored === 'keychain' ? tr('حُفظ الرمز في خزنة النظام.') : tr('خزنة النظام غير متاحة: الرمز يبقى لهذه الجلسة فقط.')); go('settings');
    } }, tr('احفظ الرمز'));
    const engines = architect();
    const engineSel = h('select', { 'aria-label': tr('المحرّك الافتراضي') }, engines.map((b) => h('option', { value: b.version, selected: def && def.version === b.version }, tr('المحرّك {0}', [b.version]) + (b.experimental ? ' · ' + tr('تجريبي — يعمل على رسمات القوالب الثابتة') : ''))));
    const wrap = h('div', { class: 'wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, tr('الإعدادات')), h('div', { class: 'meta' }, h('span', {}, tr('التطبيق {0}', [state.info.version])), h('span', {}, state.info.platform === 'darwin' ? 'macOS' : state.info.platform === 'win32' ? 'Windows' : state.info.platform), h('span', {}, tr('الذاكرة {0} غيغابايت', [state.info.memoryGb]))))),
      group(tr('اللغة'), tr('لغة واجهة التطبيق. ملفات النتائج (Excel وDXF) تبقى بلغتها.'),
        h('div', { class: 'row' }, h('button', { class: window.MGLang.get() === 'ar' ? 'primary' : '', onclick: () => window.MGLang.set('ar') }, 'العربية'),
          h('button', { class: window.MGLang.get() === 'en' ? 'primary' : '', onclick: () => window.MGLang.set('en') }, 'English'))),
      group(tr('الـ agent'), tr('يُستعمل في «الأسئلة» و«الرسم والحساب»، وفي «إكمال الوصل» للرسمة المعلَّمة. المفتاح يُخزَّن مشفّرًا في خزنة النظام ولا يُكتب في أي ملف نتائج أو سجل أو تقرير.'),
        h('div', { class: 'row' }, h('label', {}, tr('مفتاح API')), key, saveKeyBtn, keyState, s.hasKey ? h('button', { class: 'danger', onclick: async () => { await api.clearKey(); toast(tr('حُذف المفتاح.')); go('settings'); } }, tr('احذف المفتاح')) : null),
        h('div', { class: 'row' }, h('label', {}, tr('النموذج')), model, h('button', { onclick: async () => { await api.setSettings({ model: model.value }); toast(tr('حُفظ النموذج.')); } }, tr('احفظ النموذج'))),
        h('div', { class: 'row' }, h('input', { type: 'checkbox', id: 'visualReading', checked: !!s.visualReading, onchange: async (ev) => {
          const on = !!ev.currentTarget.checked; state.settings = Object.assign({}, state.settings, await api.setSettings({ visualReading: on }));
          toast(on ? tr('شُغّلت القراءة البصرية للطوابق.') : tr('أُطفئت القراءة البصرية للطوابق.')); } }),
          h('label', { for: 'visualReading' }, tr('القراءة البصرية للطوابق (تجريبية، مطفأة افتراضيًا)'))),
        h('p', { class: 'muted small' }, tr('عند تشغيلها يرسل «الرسم والحساب» صورة كل طابق وبياناته إلى الـ AI agent قبل صفحة الأسئلة. بطيئة (دقائق لكل طابق) وتستهلك رصيد API كبيرًا. وهي مطفأة، تأتي الأسئلة من قراءة التطبيق نفسه ولا تُرسَل صور الطوابق.')),
        h('div', { class: 'netinfo' }, h('span', { class: 'i', 'aria-hidden': 'true' }, 'i'), h('div', {}, h('b', {}, tr('متى يحتاج التطبيق الإنترنت؟')),
          h('p', {}, tr('ثلاث خطوات فقط تستعمل الـ AI agent عند حفظ مفتاح: «الأسئلة» (تسمية الغرف غير المسمّاة من صورها)، وقراءة الرموز غير المقروءة في «الرسم والحساب»، و«إكمال الوصل» (للرسمة المعلَّمة). تحتاج إنترنت وتستهلك قليلًا من رصيد API. بقية الخطوات تعمل دون إنترنت.'))))),
      group(tr('التحديثات'), tr('زر واحد ينزّل الحزم الجديدة وينصّبها بجانب القديمة بعد مطابقة بصمتها، ويخبرك إن صدر إصدار أحدث من التطبيق.'),
        h('div', { class: 'row' }, h('button', { class: 'primary', onclick: async (ev) => { const r = await runUpdateCheck(ev.currentTarget); if (r) go('settings'); } }, tr('حدّث الكل')),
          up && up.app.newer ? h('span', { class: 'badge warn' }, tr('إصدار التطبيق {0} متاح (الحالي {1})', [up.app.latest, up.app.current])) : (up ? h('span', { class: 'badge ok' }, tr('التطبيق على آخر إصدار')) : null),
          up && up.app.newer && up.app.installer ? h('button', { onclick: async (ev) => {
            const btn = ev.currentTarget; btn.disabled = true; btn.textContent = tr('جارٍ تنزيل ملف التنصيب…');
            const r = await api.downloadAppUpdate(); btn.disabled = false; btn.textContent = tr('نزّل الإصدار الجديد');
            if (!r.ok) return toast(errText(r), true);
            toast(tr('نُزّل ملف التنصيب إلى مجلد التنزيلات') + (r.opened ? tr(' وفُتح.') : '.'));
          } }, tr('نزّل الإصدار الجديد')) : null,
          up && up.app.newer && !up.app.installer ? h('span', { class: 'muted' }, tr('لم يُنشر ملف تنصيب لهذا النظام بعد')) : null),
        up && up.app.newer && up.app.notes ? h('p', { class: 'muted' }, up.app.notes) : null,
        h('details', {}, h('summary', { class: 'linkish' }, tr('مصدر التحديثات')),
          h('div', { class: 'row' }, h('label', {}, tr('المستودع')), h('span', { class: 'mono' }, s.updateRepo)),
          h('div', { class: 'row' }, h('label', {}, tr('رمز القراءة')), token, saveTokenBtn, h('span', { class: 'badge ' + (s.hasToken ? 'ok' : 'warn') }, s.hasToken ? tr('يوجد رمز محفوظ') : tr('لا يوجد رمز')),
            s.hasToken ? h('button', { class: 'danger', onclick: async () => { await api.clearToken(); toast(tr('حُذف الرمز.')); go('settings'); } }, tr('احذف الرمز')) : null),
          h('p', { class: 'muted' }, tr('الرمز للقراءة فقط، ويُحفظ مشفّرًا في خزنة النظام.')))),
      group(tr('الحزم'), tr('كل إصدار يُنصَّب بجانب السابق ولا يستبدله. المحرّك الافتراضي هو ما يُستعمل في الفحص والرسم.'),
        h('div', { class: 'row' }, h('label', {}, tr('المحرّك الافتراضي')), engineSel, h('button', { onclick: async () => { await api.setSettings({ defaultBundle: { name: 'medgas-architect', version: engineSel.value } }); toast(tr('حُفظ المحرّك الافتراضي.')); go('settings'); } }, tr('احفظ'))),
        state.bundles.length ? h('table', {}, h('tr', {}, h('th', {}, tr('الحزمة')), h('th', {}, tr('الإصدار')), h('th', {}, tr('نُصِّبت')), h('th', {}, '')),
          state.bundles.map((b) => {
            const isDef = def && def.name === b.name && def.version === b.version;
            return h('tr', {}, h('td', {}, h('span', { class: 'bname' }, NAMES[b.name] || b.name, h('small', {}, b.name))), h('td', {}, b.version, isDef ? [' ', h('span', { class: 'badge ok' }, tr('الافتراضي'))] : null), h('td', {}, fmtDate(b.installed_at)),
              h('td', {}, h('details', { class: 'menu' }, h('summary', { 'aria-label': tr('خيارات الحزمة') }, '⋯'), h('div', { class: 'mbox' },
                h('button', { onclick: async () => { const r = await api.exportBundle(b.name, b.version); if (r.ok) toast(tr('صُدّرت الحزمة كملف ZIP.')); else if (!r.cancelled) toast(errText(r), true); } }, tr('صدّر ملف ZIP')),
                h('button', { class: 'danger', onclick: async (ev) => {
                  if (ev.currentTarget.dataset.sure !== '1') { ev.currentTarget.dataset.sure = '1'; ev.currentTarget.textContent = tr('تأكيد الحذف'); return; }
                  const r = await api.removeBundle(b.name, b.version); if (!r.ok) return toast(errText(r), true); go('settings');
                } }, tr('احذف')),
                h('span', { class: 'muted mono', title: tr('البصمة') }, (b.sha256 || '').slice(0, 12))))));
          })) : h('p', { class: 'sub' }, tr('لا توجد حزمة منصَّبة.')),
        h('div', { class: 'row' }, h('button', { onclick: async (ev) => {
          const btn = ev.currentTarget; btn.disabled = true; btn.textContent = tr('جارٍ التنصيب والاختبار…');
          const r = await api.installBundle();
          if (r.ok) toast(r.already ? tr('هذه الحزمة منصَّبة مسبقًا.') : tr('نُصِّبت {0} {1}.', [r.bundle.name, r.bundle.version])); else if (!r.cancelled) toast(errText(r), true);
          go('settings');
        } }, tr('ثبّت حزمة من ملف ZIP')), h('span', { class: 'muted' }, tr('لنقل حزمة إلى جهاز آخر: صدّرها من ⋯ ثم ثبّتها هناك.')))));
    view.append(wrap);
  }

  (async () => {
    ctxReady();
    await refresh();
    if (state.info.busy && state.info.job) go(state.info.job.kind === 'takeoff' ? 'takeoffRun' : 'run', state.info.job.kind === 'takeoff' ? { runId: state.info.job.runId } : state.info.job); else go('start');
  })();
})();
