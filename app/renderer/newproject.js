// "New project" page (design A: control room) with the heartbeat trace; its sound is the app's heart (heart.js).
'use strict';
(function () {
  // ---- heartbeat trace, in the start page's manner: a dim rhythm strip and a bright head that sweeps across it
  const BEAT = [[0, 0], [23, 0], [29, -4], [35, 0], [45, 0], [49, 5], [54, -25], [60, 14], [65, -4], [69, 0], [80, 0], [87, -6], [94, 0], [108, 0]];
  const PEAK = 54 / 108;                           // where the R wave sits in one complex
  function trace(canvas, onPeak) {
    const c = canvas.getContext('2d');
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const period = 60000 / window.MGHeart.BPM, COMPLEX = 150, TAIL = 96;     // css px per beat, length of the bright head
    let raf = 0, timer = 0, stopped = false, w = 0, hh = 0, pts = [], lastPeak = -1, t0 = performance.now();
    function size() {
      const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      w = Math.max(1, Math.round(r.width)); hh = Math.max(1, Math.round(r.height));
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(hh * dpr);
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      const mid = hh * 0.56, k = (hh * 0.36) / 25, n = Math.ceil(w / COMPLEX) + 1;
      pts = [];
      for (let i = 0; i < n; i++) BEAT.forEach(([x, y]) => pts.push([i * COMPLEX + x * COMPLEX / 108, mid + y * k]));
      if (still) paint(null);
    }
    function strip(style, width) { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.lineWidth = width; c.strokeStyle = style; c.stroke(); }
    function paint(head) {
      c.clearRect(0, 0, w, hh);
      c.lineJoin = 'round'; c.lineCap = 'round'; c.shadowBlur = 0;
      strip('#216064', 1.5);
      if (head === null) return;
      c.save();
      c.beginPath(); c.rect(head - TAIL, 0, TAIL, hh); c.clip();
      const fade = c.createLinearGradient(head - TAIL, 0, head, 0);
      fade.addColorStop(0, 'rgba(77,239,215,0)'); fade.addColorStop(0.66, '#40ddc5'); fade.addColorStop(1, '#bcfff0');
      c.shadowBlur = 6; c.shadowColor = '#39e3c9';
      strip(fade, 2.6);
      c.restore();
    }
    function frame(now) {
      if (stopped) return;
      const beats = (now - t0) / period;                                     // beats since the page opened
      const cols = Math.max(1, Math.floor(w / COMPLEX));                      // whole complexes the head sweeps before it wraps
      const head = ((beats % cols) + PEAK) * COMPLEX;
      paint(head);
      const peak = Math.floor(beats);
      if (peak !== lastPeak) { lastPeak = peak; if (peak >= 0) onPeak(); }
      raf = requestAnimationFrame(frame);
    }
    const ro = new ResizeObserver(size); ro.observe(canvas);
    size();
    if (still) timer = setInterval(onPeak, period);
    else raf = requestAnimationFrame(frame);
    return { stop() { stopped = true; cancelAnimationFrame(raf); clearInterval(timer); ro.disconnect(); } };
  }

  const ICON = {
    on: 'M4 9v6h4l5 4V5L8 9H4z M16 8.5a5 5 0 0 1 0 7 M18.5 6a8.5 8.5 0 0 1 0 12',
    low: 'M4 9v6h4l5 4V5L8 9H4z M16 8.5a5 5 0 0 1 0 7',
    off: 'M4 9v6h4l5 4V5L8 9H4z M17 9l5 6 M22 9l-5 6',
  };
  function svgIcon(d) {
    const ns = 'http://www.w3.org/2000/svg';
    const s = document.createElementNS(ns, 'svg');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', '22'); s.setAttribute('height', '22'); s.setAttribute('aria-hidden', 'true');
    s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '1.8'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
    const p = document.createElementNS(ns, 'path'); p.setAttribute('d', d); s.append(p);
    return s;
  }

  // ctx: {h, api, state, go, toast, errText, ERR, architect, defaultBundle, view}
  window.viewNewProject = function (ctx) {
    const { h, api, state, go, toast, errText, ERR } = ctx;
    const R = window.RULES_AR;
    const d = state.draft;
    const def = ctx.defaultBundle();
    const list = window.MGEngines ? window.MGEngines.forNewProject(ctx.architect(), def) : ctx.architect();   // 5.1 replaces 5.0
    const helpers = (n) => state.bundles.filter((b) => b.name === n).pop();

    const canvas = h('canvas', { class: 'np-ecg', 'aria-hidden': 'true' });
    const hb = window.MGHeart;                   // the app's heart sound (heart.js), in step with this pulse line
    const soundBtn = h('button', { class: 'np-sound', 'aria-label': tr('صوت النبض'), title: tr('صوت النبض') });
    const vol = h('input', { type: 'range', min: '0', max: '100', step: '5', value: String(Math.round(hb.pref.volume * 100)), 'aria-label': tr('مستوى صوت النبض'), class: 'np-vol' });
    const paint = () => { soundBtn.replaceChildren(svgIcon(hb.pref.muted || hb.pref.volume === 0 ? ICON.off : (hb.pref.volume < 0.45 ? ICON.low : ICON.on))); soundBtn.setAttribute('aria-pressed', hb.pref.muted ? 'true' : 'false'); };
    soundBtn.addEventListener('click', () => { hb.set({ muted: !hb.pref.muted }); paint(); });
    vol.addEventListener('input', () => { hb.set({ volume: Number(vol.value) / 100, muted: Number(vol.value) === 0 }); paint(); });
    paint();
    let ecg = null;                                 // started once the canvas is on the page (it sizes itself from the layout)
    state.stopAnim = () => { if (ecg) ecg.stop(); };

    const fileName = h('span', { class: 'mono np-file' }, d.drawing ? d.drawing.split(/[\\/]/).pop() : tr('لم يُختر ملف'));
    const title = h('input', { type: 'text', class: 'np-title', value: d.name || '', placeholder: tr('اسم المشروع'), 'aria-label': tr('اسم المشروع') });
    const unitBtns = state.info.units.map((u) => h('button', { class: 'np-unit', 'data-u': u, 'aria-pressed': d.unit === u ? 'true' : 'false', onclick: () => { d.unit = u; unitBtns.forEach((b) => b.setAttribute('aria-pressed', b.dataset.u === u ? 'true' : 'false')); refreshSteps(); } }, u));
    const beds = h('input', { type: 'text', inputmode: 'numeric', dir: 'ltr', value: d.beds || '', placeholder: tr('اختياري'), id: 'npBeds', class: 'np-beds' });
    const bedError = h('span', { id: 'npBedError', class: 'small warnv', role: 'alert', hidden: true }, tr('أدخل عددًا صحيحًا موجبًا للأسرّة، أو اترك الحقل فارغًا.'));
    beds.setAttribute('aria-describedby', 'npBedError');
    beds.addEventListener('input', refreshSteps);
    const bundle = h('select', { 'aria-label': tr('إصدار المحرّك'), dir: 'ltr' }, list.map((b) => h('option', { value: b.version, selected: def && b.version === def.version }, `${b.name} ${b.version}` + (b.experimental ? ' · ' + tr('تجريبي — يعمل على رسمات القوالب الثابتة') : ''))));
    const agent = h('input', { type: 'checkbox', id: 'useAgent', checked: !!state.settings.hasKey });
    const startBtn = h('button', { class: 'primary np-go' }, tr('ابدأ: الفحص والأسئلة ثم الرسم والحساب'));
    const fit = () => { const n = title.value.length; title.style.fontSize = (n > 44 ? 20 : n > 30 ? 26 : n > 20 ? 32 : 38) + 'px'; title.title = title.value; };
    title.addEventListener('input', fit);
    const save = () => Object.assign(d, { name: title.value, beds: beds.value });
    const num = (n) => h('span', { class: 'np-num', 'data-n': String(n) }, String(n));
    const step = (n, cls, ...kids) => h('div', { class: 'np-step ' + (cls || ''), 'data-step': String(n) }, h('div', { class: 'np-rail' }, num(n), n < 2 ? h('i', {}) : null), h('div', { class: 'np-card' }, ...kids));
    // MedGas 2 has no drawing preparation (task Z addendum): the drawing is uploaded as received; the app reads it and asks.
    // The marking rules are reachable only from the start screen, for an engineer who marks a drawing himself (optional).
    const s1 = step(1, '', h('div', { class: 'np-two' }, h('div', {}, h('b', {}, tr('ملف الرسمة')), h('div', {}, fileName), h('div', { class: 'muted np-hint' }, tr('ارفع الرسمة كما وصلتك؛ التطبيق يقرأها ويسألك.'))),
      h('button', { onclick: async () => { const p = await api.pickDxf(); if (p) { d.drawing = p; fileName.textContent = p.split(/[\\/]/).pop(); if (!title.value) title.value = p.split(/[\\/]/).pop().replace(/\.dxf$/i, ''); fit(); refreshSteps(); } } }, d.drawing ? tr('تغيير الملف') : tr('اختر ملف DXF'))));
    const s2 = step(2, '', h('div', { class: 'np-grid2' },
      h('div', {}, h('label', {}, tr('وحدة الرسم '), h('span', { class: 'np-must' }, tr('(إلزامية)'))), h('div', { class: 'np-units' }, unitBtns), h('span', { class: 'muted np-hint' }, tr('وحدة خاطئة تُفسد كل الأطوال وهبوط الضغط'))),
      h('div', {}, h('label', { for: 'npBeds' }, tr('عدد أسرّة المستشفى')), beds, bedError, h('span', { class: 'muted np-hint' }, R.bedsHint))));
    function refreshSteps() {
      bedError.hidden = window.MGInputs.bedCount(beds.value) !== undefined;
      beds.setAttribute('aria-invalid', String(!bedError.hidden));
      const ok = { 1: !!d.drawing, 2: !!d.unit && bedError.hidden };
      [s1, s2].forEach((el, i) => el.classList.toggle('done', !!ok[i + 1]));
      startBtn.disabled = !(ok[1] && ok[2]) || !list.length;
    }
    const stage = (n, kind, name, text, ok, whoKey) => h('div', { class: 'np-stage' + (n === 1 ? ' first' : '') }, h('span', { class: 'np-kind' }, tr('الخطوة {0} · {1}', [n, kind])), h('b', {}, name), h('span', { class: 'muted' }, text),
      h('small', { class: 'who' }, '⚙ ' + window.MGStages.who(whoKey, { agent: !!state.settings.hasKey })),
      ok ? null : h('span', { class: 'badge warn' }, tr('غير منصَّبة: حدّث الكل')));
    // the same steps as the project page, from the one list (stages.js); the questions card and the start button follow
    // the selected engine (main.js tells whether it asks: engines from 4.0)
    const cards = window.MGStages.STATIONS.map((s, i) => stage(i + 1, s.mode, s.name, s.about, !s.helper || !!helpers(s.helper), s.key));
    const qCard = cards[window.MGStages.STATIONS.findIndex((s) => s.key === 'questions')];
    const qAbout = qCard ? Array.from(qCard.children).find((c) => c.tagName === 'SPAN' && c.className === 'muted') : null;
    const qKind = qCard ? Array.from(qCard.children).find((c) => c.tagName === 'SPAN' && c.className === 'np-kind') : null;
    const qN = window.MGStages.STATIONS.findIndex((s) => s.key === 'questions') + 1;
    const asks = () => { const v = bundle.value || (def && def.version); const b = list.find((x) => x.version === v); return !b || (b.asks !== undefined ? !!b.asks : parseInt(b.version, 10) >= 4); };
    const paintEngine = () => {
      startBtn.textContent = asks() ? tr('ابدأ: الفحص والأسئلة ثم الرسم والحساب') : tr('ابدأ: الفحص ثم الرسم والحساب');
      if (qKind) qKind.textContent = tr('الخطوة {0} · {1}', [qN, asks() ? window.MGStages.STATIONS.find((s) => s.key === 'questions').mode : tr('لا تعمل مع هذا المحرّك')]);
      if (qAbout) qAbout.textContent = asks() ? window.MGStages.STATIONS.find((s) => s.key === 'questions').about : tr('لا يسأل المحرّك المختار (قبل 4.0)');
    };
    // engine 5.0 on: the project runs in legend mode (the engineer's standard blocks, corridors only, picture questions)
    const legendOf = () => { const v = bundle.value || (def && def.version); const b = list.find((x) => x.version === v); return !!(b && b.legend); };
    const legendTitle = h('b', {}, tr('وضع الدليل (المحرّك {0})', [bundle.value || (def && def.version) || '']));
    const legendDescription = h('span', {});
    const legendHint = h('div', { class: 'np-wide muted np-legend', hidden: true },
      legendTitle, ' ', legendDescription);
    const paintLegend = () => {
      const v = bundle.value || (def && def.version) || '';
      const [major, minor] = v.split('.').map(Number);
      const single = legendOf() && (major > 5 || (major === 5 && minor >= 2));
      legendHint.hidden = !legendOf();
      legendTitle.textContent = tr('وضع الدليل (المحرّك {0})', [v]);
      legendDescription.textContent = single
        ? tr('يبدأ بالمسارات داخل الممرات. قد يقترح مسارات عبر الغرف أو الجدران أو خطوطًا مباشرة. راجع الافتراضات ومخالفات القواعد قبل اعتماد النتيجة.')
        : tr('يتعرّف على البلوكات القياسية في دليلك أو يقترحها في الغرف، ويمدّ الأنابيب في الممرات فقط ويدخل كل غرفة من بابها، ويسأل بالصور عمّا لا يحسمه. ملفات الإخراج تقول أولًا: مكتمل أو غير مكتمل.');
      if (single && qAbout) qAbout.textContent = tr('جولة واحدة تضمّ حتى 25 سؤالًا. تُسجَّل الإجابات الافتراضية للمراجعة.');
    };
    bundle.addEventListener('change', paintEngine);
    bundle.addEventListener('change', paintLegend);
    const left = h('section', { class: 'np-main' },
      h('div', { class: 'np-head' }, h('span', { class: 'np-eyebrow' }, tr('ملف المشروع')), title,
        h('span', { class: 'muted' }, tr('شبكة الغازات الطبية: مسارات، أقطار، هبوط ضغط، وكميات'))),
      h('div', { class: 'np-pulse' }, canvas),
      h('div', { class: 'np-soundbox' }, soundBtn, vol),
      h('div', { class: 'np-steps' }, s1, s2),
      h('div', { class: 'np-foot' }, startBtn, h('span', { class: 'muted' }, tr('ارفع الرسمة كما وصلتك؛ التطبيق يقرأها ويسألك.'))));
    const right = h('aside', { class: 'np-side' },
      h('span', { class: 'np-eyebrow' }, tr('مسار العمل')),
      // the same steps as the project page, from the one list (stages.js)
      cards,
      h('div', { class: 'np-meta' },
        h('div', {}, h('span', { class: 'muted' }, tr('المحرّك')), bundle),
        legendHint,
        h('div', {}, h('span', { class: 'muted' }, tr('المرجع')), h('span', { class: 'mono' }, 'HTM 02-01')),
        h('div', { class: 'np-wide' }, h('div', { class: 'check' }, agent, h('label', { for: 'useAgent' }, tr('استعمل الـ agent لقراءة أسماء الغرف والرموز غير المقروءة'), state.settings.hasKey ? '' : tr(' (لا يوجد مفتاح محفوظ)')))),
        h('div', { class: 'np-wide muted' }, tr('كل ملف Excel وDXF يُختم باسم التطبيق والحزمة والتاريخ.')),
        state.info.memoryGb < 12 ? h('div', { class: 'np-wide muted' }, tr('ذاكرة هذا الجهاز {0} غيغابايت. مستشفى بنحو ألف مخرج يحتاج 6 إلى 7 غيغابايت.', [state.info.memoryGb])) : null));
    startBtn.addEventListener('click', async () => {
      save();
      const count = window.MGInputs.bedCount(d.beds);
      if (count === undefined) { beds.setAttribute('aria-invalid', 'true'); bedError.hidden = false; beds.focus(); return; }
      if (!list.length) return toast(tr('لا توجد حزمة منصَّبة.'), true);
      if (agent.checked && !state.settings.hasKey) return toast(ERR['no-key'], true);
      startBtn.disabled = true;
      const r = await api.createProject(Object.assign({ name: d.name, drawing: d.drawing, unit: d.unit, beds: count, bundle: { name: 'medgas-architect', version: bundle.value } }, legendOf() ? { mode: 'legend' } : {}));   // the project keeps this engine
      if (!r.ok) { startBtn.disabled = false; return toast(errText(r), true); }
      const j = await api.startJob({ projectId: r.project.id, kind: 'check', bundleName: 'medgas-architect', bundleVersion: bundle.value, chain: true, chainAgent: agent.checked });
      state.draft = {};
      if (!j.ok) { toast(errText(j), true); return go('project', r.project.id); }
      go('run', { projectId: r.project.id, runId: j.runId, kind: 'check' });
    });
    fit();
    refreshSteps();
    paintEngine();
    paintLegend();
    ctx.view.append(h('div', { class: 'np' }, left, right));
    ecg = trace(canvas, () => { if (!hb.isRunning()) hb.beat(); });
  };
})();
