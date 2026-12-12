// Project pages: the stage pipe, one ordered result panel, the run history, the projects list and the running view.
// Everything a run says is decided in stages.js; this file only lays it out. Context (DOM helper, bridge, navigation)
// comes from app.js through MGProject.init.
'use strict';
(function () {
  const S = window.MGStages;
  let C = null;                                   // context from app.js
  const SEEN3 = 'medgas.seen3';
  const seen3 = () => { try { return localStorage.getItem(SEEN3) === '1'; } catch (e) { return false; } };
  const markSeen3 = () => { try { localStorage.setItem(SEEN3, '1'); } catch (e) { /* storage unavailable: show the conditions again next time */ } };

  // ---------- small parts ----------
  // who does the work, small, under a step or a button (one colour in the whole app)
  const whoTag = (kind, opts) => C.h('small', { class: 'who' }, '⚙ ' + S.who(kind, opts));
  const withWho = (btn) => btn;                                // buttons stay clean: the panel's corner says who works
  const whoFoot = (kind, opts) => C.h('div', { class: 'whofoot' }, whoTag(kind, opts));
  const ACTION_WHO = { check: 'check', draw: 'draw', repair: 'repair', edit: 'edit', recalc: 'recalc', 'recalc-other': 'recalc', 'recalc-again': 'recalc', 'recalc-pick': 'recalc', 'recalc-again-pick': 'recalc' };
  const LEVEL_CLASS = { ok: 'ok', warn: 'warn', bad: 'bad', '': '' };
  const fileLabel = { dxf: 'DXF', xlsx: 'XLSX', edit: 'DXF', report: tr('تقرير') };
  const fileHint = { dxf: tr('الرسمة مع الأنابيب'), xlsx: tr('الحساب والكميات'), edit: tr('ملف التعديل'), report: tr('التقرير') };
  const base = (p) => String(p || '').split(/[\\/]/).pop();
  const when = (meta) => {
    if (!meta || !meta.started) return '';
    const a = new Date(meta.started), b = meta.finished && !Number.isNaN(Date.parse(meta.finished)) ? new Date(meta.finished) : null;
    const mins = b ? Math.max(1, Math.round((b - a) / 60000)) : null;
    return C.fmtDate(meta.started) + (mins ? tr(' · {0} دقيقة', [mins]) : '');
  };
  const engineOf = (meta) => [meta && meta.bundle ? tr('المحرّك {0}', [meta.bundle.version]) : '', meta && meta.helper ? `${meta.helper.name.replace('medgas-', '')} ${meta.helper.version}` : ''].filter(Boolean).join(' · ');

  // The pipe. states: from MGStages.stationStates; current: station key; opts.mini for the projects list;
  // opts.running: station key of a job in progress; opts.onPick(key) makes stations clickable.
  function pipe(states, current, opts) {
    const h = C.h, o = opts || {};
    const idx = (k) => S.STATIONS.findIndex((s) => s.key === k);
    let reach = -1;
    S.STATIONS.forEach((s, i) => { if (states[s.key].state === 'done') reach = i; });
    const wrap = h('div', { class: 'pipe' + (o.mini ? ' mini' : ''), style: `--n:${S.STATIONS.length};--reach:${reach < 0 ? 0 : reach / (S.STATIONS.length - 1)}` },
      h('div', { class: 'pipe-line', 'aria-hidden': 'true' }, h('i', {})));
    S.STATIONS.forEach((s, i) => {
      const st = states[s.key];
      const cls = ['station', st.state, s.key === current ? 'current' : '', s.optional ? 'optional' : '', o.running === s.key ? 'running' : '', o.selected === s.key ? 'selected' : ''].filter(Boolean).join(' ');
      const mark = st.state === 'done' ? '✓' : st.state === 'failed' ? '!' : st.state === 'running' ? '●' : st.state === 'skipped' ? '–' : st.state === 'waiting' ? '?' : String(i + 1);
      const label = `${s.name}: ${st.state === 'running' ? tr('يعمل الآن') : st.state === 'done' ? tr('منجزة') : st.state === 'failed' ? tr('آخر تشغيل لم يكتمل') : st.state === 'skipped' ? st.figure : st.state === 'waiting' ? tr('ينتظر أجوبتك') : st.figure ? tr('لم تبدأ') + ' · ' + st.figure : tr('لم تبدأ')}${s.key === current ? tr('، الخطوة الحالية') : ''}`;
      const node = h(o.onPick && st.run ? 'button' : 'div', { class: cls, 'aria-label': label, title: o.mini ? label : null, onclick: o.onPick && st.run ? () => o.onPick(s.key) : null },
        h('span', { class: 'valve' }, mark),
        o.mini ? null : h('span', { class: 'nm' }, s.name),
        o.mini ? null : whoTag(s.key, { agent: s.key === 'draw' || s.key === 'questions' ? (st.run ? !!(st.run.meta && st.run.meta.agent) : !!C.state.settings.hasKey) : false }),
        o.mini || !o.times || o.times.station[s.key] === null || o.times.station[s.key] === undefined ? null : h('span', { class: 'tm', title: tr('وقت هذه الخطوة') }, '⏱ ' + S.duration(o.times.station[s.key])),
        o.mini ? null : h('span', { class: 'fig' }, o.running === s.key || st.state === 'running' ? '' : (st.run || st.figure ? st.figure : [s.optional ? tr('عند الحاجة') : '', s.key === current ? tr('الخطوة التالية') : tr('لم يبدأ')].filter(Boolean).join(' · '))));
      wrap.append(node);
      void idx;
    });
    if (!o.mini && o.times && o.times.total !== null) return h('div', { class: 'pipe-wrap' }, wrap, h('div', { class: 'pipe-total' }, o.running ? tr('الوقت الكلي حتى الآن: ') : tr('الوقت الكلي للخطوات: '), h('b', {}, S.duration(o.times.total))));
    return wrap;
  }

  function figureBox(f) {
    const h = C.h;
    return h('div', { class: 'fbox ' + (LEVEL_CLASS[f.level] || '') }, h('div', { class: 'v' }, f.value, f.of ? h('small', {}, ' / ' + f.of) : null), h('div', { class: 'l' }, f.label));
  }

  // The places of one attention item, shown when the engineer opens it.
  const xy = (p) => (Array.isArray(p) ? `${Number(p[0]).toFixed(1)} , ${Number(p[1]).toFixed(1)}` : '');
  function detailRows(a) {
    const h = C.h;
    if (a.blocks) return h('table', { class: 'mini-t' }, h('tr', {}, h('th', {}, tr('البلوك')), h('th', {}, tr('الوحدات')), h('th', {}, tr('الغازات التي سيرسمها التطبيق'))),
      a.blocks.map((b) => h('tr', {}, h('td', { class: 'mono' }, b.name), h('td', {}, String(b.units)), h('td', { class: 'mono' }, (b.gases || []).map((g) => (g === 'SA7' ? 'MA7' : g)).join(', ')))));
    if (a.legendBlocks) {               // engine 5.0 check: the standard blocks found, by kind, count and how each was recognised
      const pairs = (o) => Object.entries(o || {}).map(([k, v]) => `${k} ×${v}`).join(' · ');
      return h('table', { class: 'mini-t notes' }, h('tr', {}, [tr('البلوك القياسي'), tr('النوع'), tr('العدد'), tr('كيف عُرف'), tr('الطوابق')].map((t) => h('th', {}, t))),
        a.legendBlocks.map((b) => h('tr', {}, h('td', { class: 'mono', dir: 'ltr' }, b.name), h('td', {}, S.LEGEND_ROLE[b.role] || b.role), h('td', {}, String(b.count)),
          h('td', { class: 'note' }, Object.entries(b.evidence || {}).map(([k, v]) => `${S.LEGEND_EVIDENCE[k] || k} ×${v}`).join(' · '),
            Object.keys(b.drawn_as || {}).some((k) => k !== b.name) ? h('small', { class: 'muted', dir: 'ltr' }, ' · ' + pairs(b.drawn_as)) : null),
          h('td', { class: 'note', dir: 'ltr' }, pairs(b.floors)))));
    }
    if (a.names) {                      // engine 5.0 check: block names that will be asked about, one question each
      return h('table', { class: 'mini-t notes' }, h('tr', {}, [tr('اسم البلوك في الرسمة'), tr('العدد'), tr('المرشّحون من الدليل'), tr('الطوابق')].map((t) => h('th', {}, t))),
        a.names.map((b) => h('tr', {}, h('td', { class: 'mono', dir: 'ltr' }, b.name), h('td', {}, String(b.count)),
          h('td', { class: 'note', dir: 'ltr' }, (b.candidates || []).join(' · ') || tr('كل بلوكات الدليل')),
          h('td', { class: 'note', dir: 'ltr' }, Object.entries(b.floors || {}).map(([k, v]) => `${k} ×${v}`).join(' · ')))));
    }
    if (a.item) return h('table', { class: 'mini-t' }, h('tr', {}, h('th', {}, tr('الطابق')), h('th', {}, 'X , Y')), h('tr', {}, h('td', {}, a.item.floor || ''), h('td', { class: 'mono' }, xy(a.item.xy))));
    const rows = [];
    const E = window.MGEngText, more = (n) => (n > 50 ? h('tr', {}, h('td', { colspan: 4, class: 'muted' }, tr('و{0} أخرى في Excel (ورقة Audit)', [n - 50]))) : null);
    const idCell = (v) => h('td', { class: 'mono', dir: 'ltr' }, v === null || v === undefined ? '' : String(v));   // ids stay as written, left to right
    if (a.list) {
      // groups that mix departments: one clear table (group, departments with counts, what the app assumed)
      const depts = [], rest = [];
      a.list.forEach((x) => { const d = E.deptRow(x.note || x.measured || ''); if (d) depts.push([x, d]); else rest.push(x); });
      const deptTable = depts.length ? h('table', { class: 'mini-t notes' }, h('tr', {}, h('th', {}, tr('المجموعة')), h('th', {}, tr('الأقسام فيها (العدد)')), h('th', {}, tr('ما افترضه التطبيق'))),
        depts.slice(0, 50).map(([x, d]) => h('tr', {}, idCell(x.id || x.ref || ''), h('td', { class: 'note' }, d.departments), h('td', { class: 'note' }, d.assumed))), more(depts.length)) : null;
      if (!rest.length) return deptTable;
      rest.slice(0, 50).forEach((x) => rows.push([x.floor || '', x.id || x.ref || '', (x.reason || x.question || x.decision ? E.title(x.reason || x.question || x.decision) : x.statement) || (S.CODE[x.code] ? S.CODE[x.code](x) : x.text || ''), x.measured ? E.say(x.measured) : x.note ? E.say(x.note) : xy(x.xy)]));
      const restTable = h('table', { class: 'mini-t notes' }, h('tr', {}, h('th', {}, tr('الطابق')), h('th', {}, tr('المعرّف أو الاسم')), h('th', {}, tr('البند')), h('th', {}, tr('ما وجده التطبيق'))),
        rows.map((r) => h('tr', {}, h('td', {}, String(r[0])), idCell(r[1]), h('td', { class: 'note' }, String(r[2] || '')), h('td', { class: 'note' }, String(r[3] || '')))), more(rest.length));
      return deptTable ? h('div', {}, deptTable, restTable) : restTable;
    }
    const withNote = (a.where || []).some((w) => w.detail);
    const withXy = (a.where || []).some((w) => Array.isArray(w.xy));
    (a.where || []).slice(0, 50).forEach((w) => rows.push([w.floor || '', w.name || '', withXy ? xy(w.xy) : null, withNote ? E.say(w.detail) : null]));
    if (!rows.length) return null;
    const head = [tr('الطابق'), tr('المعرّف أو الاسم'), withXy ? 'X , Y' : null, withNote ? tr('ما وجده التطبيق') : null];
    return h('table', { class: 'mini-t notes' }, h('tr', {}, head.filter((x) => x !== null).map((t) => h('th', {}, t))),
      rows.map((r) => h('tr', {}, r.map((c, i) => (c === null ? null : i === 1 || i === 2 ? idCell(c) : h('td', { class: 'note' }, c))).filter(Boolean))));
  }

  // Groups the engineer acts on: correct the drawing, decide, or just review.
  const GROUP = { legend_unpiped: 'fix', legend_violations: 'fix', legend_walls: 'decide', not_routed: 'fix', excluded: 'fix', rules_failed: 'fix', repair_left: 'fix', pressure: 'decide', for_engineer: 'decide', answered_again: 'decide', orphan_answers: 'decide', rules_review: 'decide', recalc_notices: 'info' };
  const GROUP_NAME = { fix: tr('يتطلب تصحيح الرسم'), decide: tr('يحتاج قرارًا هندسيًا'), info: tr('معلومة للمراجعة') };
  const GROUP_ICON = { fix: '✗', decide: '?', info: 'i' };
  const groupOf = (a) => GROUP[a.code] || (a.level === 'bad' ? 'fix' : a.level === 'warn' ? 'decide' : 'info');
  // What it does to the result, and what the engineer does about it.
  const EFFECT = {
    not_routed: [tr('لا أنبوب يصل هذه المخارج: ليس لها فقد ضغط، وتدفقها لا يدخل في الأقطار.'), tr('صِلها بيدك في ملف التعديل (أو بإكمال الوصل في الرسمة المعلَّمة).')],
    excluded: [tr('هذه الوحدات لم تدخل الرسم ولا الحساب.'), tr('أدخل كل وحدة في مضلّع مجموعتها في ملفك الأصلي، ثم أعد الفحص والرسم.')],
    rules_failed: [tr('النتيجة تخالف قاعدة كتبتها أنت.'), tr('راجع القاعدة والقيمة المقاسة، وصحّح الرسم أو القاعدة.')],
    repair_left: [tr('لم يجد إكمال الوصل وصلة مثبتة لهذه المخارج.'), tr('صِلها بيدك في ملف التعديل.')],
    pressure: [tr('أسوأ مسار في هذا الغاز يتجاوز حد فقد الضغط.'), tr('افتح «الحسابات» وراجع المسار والمقاطع ذات الفقد الأكبر.')],
    for_engineer: [tr('المحرّك افترض قيمة لا يحسمها إلا المهندس.'), tr('راجع كل بند، وصحّح الرسم إن لم يكن الافتراض صحيحًا.')],
    rules_review: [tr('قاعدة لم يستطع المحرّك التحقق منها بالكامل.'), tr('تحقّق منها بنفسك.')],
    answered_again: [tr('إجابتك عن هذا البند لم تُطبَّق، فعاد السؤال. ربما تغيّرت الغرفة في الرسمة منذ أجبت.'), tr('أجب عنه مرة أخرى، أو راجع الرسمة.')],
    orphan_answers: [tr('الغرفة التي أجبت عنها تغيّرت في الرسمة (مكانها أو اسمها)، فلم تُطبَّق إجابتك عليها.'), tr('أجب عن الغرفة مرة أخرى في صفحة الأسئلة.')],
    recalc_notices: [tr('ملاحظات من قراءة خطوطك لم تمنع الحساب.'), tr('راجعها؛ لا يلزم إجراء إن كانت متوقعة.')],
  };
  // engine 5.0 check: nothing is assumed and nothing is left out; what is not known is asked in the next step
  const LEGEND_EFFECT = { warn: [tr('لا يُستعمل شيء من هذه البلوكات ولا يُهمل قبل جوابك.'), tr('أجب عن سؤالها بالصورة في الخطوة التالية.')] };
  const CHECK_EFFECT = { fix: [tr('ما لم يُصحَّح يبقى خارج الرسم.'), tr('صحّح في ملفك الأصلي ثم أعد الفحص.')], confirm: [tr('التطبيق سيكمل بافتراض.'), tr('تأكد من الافتراض قبل الرسم.')] };

  function attentionList(list, vctx) {
    const h = C.h;
    if (!list.length) return h('p', { class: 'calm' }, tr('لا شيء يحتاج انتباهك في هذه النتيجة.'));
    const box = h('div', { class: 'att-list' });
    const groups = ['fix', 'decide', 'info'].map((g) => [g, list.filter((a) => groupOf(a) === g)]).filter(([, l]) => l.length);
    for (const [g, items] of groups) {
      box.append(h('div', { class: 'att-group ' + g }, h('span', { class: 'gi', 'aria-hidden': 'true' }, GROUP_ICON[g]), GROUP_NAME[g]));
      for (const a of items) {
        const more = a.table || detailRows(a);
        const eff = EFFECT[a.code] || (/^legend_/.test(a.code || '') ? LEGEND_EFFECT[a.level] || null : a.checkLevel ? CHECK_EFFECT[a.checkLevel] : null);
        const affected = a.count ? trn(a.count, ['عنصر واحد متأثر', 'عنصران متأثران', '{0} عناصر متأثرة', '{0} عنصرًا متأثرًا']) : '';
        const label = h('span', { class: 'open' }, tr('عرض التفاصيل'));
        const items = vctx ? window.MGViewer.itemsOf(a) : [];
        const showOn = (i) => window.MGViewer.open(Object.assign({}, vctx, { title: a.text, code: a.code, items, index: i || 0 }));
        const mapBtn = items.length ? h('button', { class: 'onmap', onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); showOn(0); } }, h('span', { class: 'pin', 'aria-hidden': 'true' }), tr('وضّح المشكلة على المخطط'), items.length > 1 ? ' (' + items.length + ')' : '') : null;
        const calcBtn = a.code === 'pressure' ? h('button', { class: 'onmap', onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); const c = document.getElementById('calc'); if (c) { c.showTab('gases'); c.scrollIntoView({ behavior: 'smooth' }); } } }, tr('وضّح الحساب')) : null;
        if (a.units && a.tableOf) a.table = a.tableOf((i) => showOn(i));
        const decision = a.group && vctx && vctx.project ? decisionRow(a, vctx, showOn, items.length) : null;
        const row = h('details', { class: 'att ' + a.level, id: 'att-' + a.code },
          h('summary', {}, h('span', { class: 'dot', 'aria-hidden': 'true' }), h('span', { class: 't' }, a.text), h('span', { class: 'n' }, affected), mapBtn || calcBtn, label),
          h('div', { class: 'att-more' },
            eff ? h('dl', { class: 'eff' }, h('dt', {}, tr('الأثر')), h('dd', {}, eff[0]), h('dt', {}, tr('المطلوب')), h('dd', {}, eff[1])) : null,
            decision,
            h('div', { class: 'code' }, h('span', { class: 'mono', dir: 'ltr' }, a.code), window.MGDetails.copyBtn(a.code, tr('نسخ الرمز'))),
            more));
        row.addEventListener('toggle', () => { label.textContent = row.open ? tr('إخفاء التفاصيل') : tr('عرض التفاصيل'); });
        box.append(row);
      }
    }
    return box;
  }
  // Task Z: ONE decision for the whole group (accept the proposal for all / exclude all / look at them); a group the app
  // can propose nothing for has its single action (look at them, then fix the drawing).
  // An excluded group (review I-3) stays on the check screen with its count and a "restore" action.
  const RULED = { zone_assumed: 'nearest_zone', layer_assumed: 'non_gas_layer', zone_excluded: 'nearest_zone', layer_excluded: 'non_gas_layer' };
  function decisionRow(a, vctx, showOn, nPlaces) {
    const h = C.h, p = vctx.project;
    const PROP = { zone_proposed: 'nearest_zone', duplicate_proposed: 'duplicate_symbol' };     // review r2: proposals
    const stateOf = () => {
      if (PROP[a.code]) return (p.proposals_accepted || []).includes(PROP[a.code]) ? 'accepted' : null;
      const rule = RULED[a.code];
      if (rule && (p.assumptions_off || []).includes(rule)) return 'excluded';
      if (rule && /_excluded$/.test(a.code)) return 'restored';
      if ((p.check_accepted || []).includes(a.code)) return rule ? 'accepted' : 'acknowledged';     // review M-2
      return null;
    };
    const note = h('span', { class: 'muted small' });
    const box = h('div', { class: 'decide-row' }, h('b', {}, a.group.choices.length > 1 ? tr('قرار واحد لكل المجموعة ({0}):', [a.group.count]) : tr('الإجراء ({0}):', [a.group.count])));
    const paint = () => { const st = stateOf(); note.textContent = st ? S.DECIDED[st] : ''; box.querySelectorAll('button[data-c]').forEach((b) => b.classList.toggle('on', ((st === 'accepted' || st === 'acknowledged') && b.dataset.c === 'accept_all') || (st === 'excluded' && b.dataset.c === 'exclude_all') || (st === 'restored' && b.dataset.c === 'restore'))); };
    for (const c of a.group.choices) {
      if (c === 'look' && !nPlaces) continue;
      box.append(h('button', { class: 'chip-btn', 'data-c': c, onclick: async (ev) => {
        ev.preventDefault();
        if (c === 'look') return showOn(0);
        const r = await C.api.checkDecide(p.id, a.code, c);
        if (r && r.ok) { Object.assign(p, { assumptions_off: r.project.assumptions_off, check_accepted: r.project.check_accepted, proposals_accepted: r.project.proposals_accepted }); paint(); }
        else C.toast(tr('تعذّر حفظ القرار.'));
      } }, S.CHOICE[c]));
    }
    box.append(note);
    paint();
    return box;
  }
  // Opens one attention item and brings it into view (from a figure or the coverage line).
  function openAttention(code) {
    const d = document.getElementById('att-' + code);
    if (!d) return false;
    d.open = true; d.scrollIntoView({ behavior: 'smooth', block: 'center' }); d.querySelector('summary').focus();
    return true;
  }

  const OPEN_LABEL = { dxf: tr('فتح المخطط في CAD'), xlsx: tr('فتح الحسابات في Excel'), edit: tr('فتح ملف التعديل'), report: tr('فتح التقرير') };
  const SAVE_LABEL = { dxf: tr('حفظ نسخة DXF'), xlsx: tr('تصدير نسخة Excel'), edit: tr('حفظ نسخة'), report: tr('حفظ نسخة') };
  function filesBlock(files, hint) {
    const h = C.h, api = C.api;
    if (!files.length) return null;
    return h('div', { class: 'files strip' }, h('div', { class: 'files-hd' }, h('h3', {}, tr('ملفات هذا التشغيل')), h('button', { class: 'linkish', onclick: () => api.revealFile(files[0].path) }, tr('اعرض مجلد التشغيل'))),
      h('div', { class: 'files-row' }, files.map((f) => {
        const saved = h('div', { class: 'saved', hidden: true });
        return h('div', { class: 'file' }, h('span', { class: 'ext ' + f.kind }, fileLabel[f.kind] || ''), h('span', { class: 'fn', title: f.path }, h('b', {}, fileHint[f.kind] || ''), h('span', { class: 'mono' }, base(f.path))),
          h('div', { class: 'fbtns' }, h('button', { onclick: () => api.openFile(f.path) }, OPEN_LABEL[f.kind] || tr('افتح')),
            h('button', { class: 'quiet', onclick: () => saveCopy(f.path, hint, saved) }, SAVE_LABEL[f.kind] || tr('احفظ نسخة'))), saved);
      })));
  }
  async function saveCopy(path, hint, place) {
    const h = C.h;
    const x = await C.api.saveCopy(path, hint);
    if (x.ok) {
      if (place) { place.hidden = false; place.replaceChildren(h('span', {}, tr('حُفظت في: ')), h('span', { class: 'mono', dir: 'ltr' }, x.path), h('button', { class: 'linkish', onclick: () => C.api.revealSaved(x.path) }, C.state.info.platform === 'darwin' ? tr('إظهار في Finder') : tr('إظهار في المجلد'))); } else C.toast(tr('حُفظت نسخة.'));
    } else if (!x.cancelled) C.toast(tr('تعذّر الحفظ.'), true);
  }

  // Stop reasons of the engine in the engineer's words; the engine's own sentence stays under it.
  function stopText(msg) {
    const m = String(msg || '');
    if (/No riser is marked/i.test(m)) return tr('لا توجد علامة صاعد في أي طابق فيه مجموعات، فلا يمكن رسم شيء. ارسم الصاعد في كل طابق يخدمه: دائرة صغيرة لكل غاز (نصف قطر 15 سم أو أقل) على طبقة ذلك الغاز، في صف واحد.');
    if (/No AVSU group can be routed/i.test(m)) return tr('الرسمة معلَّمة، لكن لا توجد مجموعة صمامات صالحة للرسم. الرسمة المعلَّمة تحتاج: بلوكات مخارج وصناديق AVSU على طبقات غاز، ومضلّعًا مغلقًا لكل مجموعة على الطبقة MG-ZONE.');
    if (/engineer rule book/i.test(m)) return tr('في كتاب قواعد المهندس قاعدة لا يمكن تطبيقها كما كُتبت. صحّحها أو اجعل حالتها draft.');
    if (/unit must be one of/i.test(m)) return tr('وحدة الرسم غير محدّدة.');
    if (/existing \.dxf file/i.test(m)) return tr('ملف الإدخال يجب أن يكون DXF موجودًا.');
    if (/nothing is routed yet/i.test(m)) return tr('لم يُوصل شيء بعد: أسئلة الدليل بلا جواب. أجب عنها ثم اضغط «تابع».');
    // engine 5.1: the causes of a routing stop, floor by floor, in the engineer's language (the engine's text stays below)
    const causes = window.MGQuestions && window.MGQuestions.stopCauses ? window.MGQuestions.stopCauses(m) : '';
    if (causes) return causes;
    if (/no demand is confirmed/i.test(m)) return tr('لم يُقرأ أي مخرج مؤكَّد من الرسمة.');
    return tr('توقّف التشغيل قبل أن يكتمل.');
  }
  function stopBlock(s) {
    const h = C.h;
    if (!s.stopped) return null;
    if (s.stopped.reason === 'none') return h('div', { class: 'stopbox' }, h('b', {}, tr('هذا التشغيل لم يترك نتيجة.')), h('p', {}, tr('ربما أُغلق التطبيق أثناءه. أعد التشغيل، وإن تكرّر أرسل تقرير المشكلة.')));
    const err = s.stopped.reason === 'error';
    return h('div', { class: 'stopbox' + (err ? ' err' : '') }, h('b', {}, err ? tr('حدث خطأ أثناء التشغيل.') : stopText(s.stopped.message)),
      err ? h('p', {}, tr('هذا ليس خطأ في رسمتك غالبًا. أرسل تقرير المشكلة للمطوّر.')) : null,
      s.stopped.message ? h('details', {}, h('summary', {}, err ? tr('نص الخطأ') : tr('نص المحرّك')), h('pre', {}, s.stopped.message)) : null);
  }

  function stage3Conditions(open) {
    const h = C.h, R = window.RULES_AR.stage3;
    const body = h('div', { class: 's3' }, h('p', { class: 'muted' }, R.intro),
      h('div', { class: 'line-spec' }, h('i', { class: 'swatch' }), tr('الطبقة '), h('code', {}, 'MG-ROUTE'), tr(' · بنفسجي (Magenta, 6) · العرض 0.50 mm · كلاهما ByLayer')),
      h('ol', { class: 's3-list' }, R.rules.map(([t, d, ok, bad]) => h('li', {}, h('b', {}, t), h('span', {}, d), h('span', { class: 'eg' }, h('span', { class: 'tag ok' }, '✓ ' + ok), h('span', { class: 'tag bad' }, '✗ ' + bad))))),
      h('p', { class: 'muted' }, R.allowed), h('p', { class: 'muted' }, R.after));
    return h('details', { class: 'cond', open: open ? true : null }, h('summary', {}, tr('الشروط الأربعة للرسم في ملف التعديل')), body);
  }

  // ---------- actions ----------
  function act(p, run, action) {
    const meta = run.meta || {}, r = run.result || {};
    const bundle = C.engineFor(p);
    switch (action) {
      case 'check': return C.launch({ projectId: p.id, kind: 'check', bundleName: 'medgas-architect', bundleVersion: (meta.bundle && meta.bundle.version) || (bundle && bundle.version), chain: true });
      case 'draw': return C.launch({ projectId: p.id, kind: 'draw', bundleName: 'medgas-architect', bundleVersion: bundle && bundle.version, useAgent: !!C.state.settings.hasKey, chain: true });
      case 'recalc-again-pick': return C.api.pickDxf().then((f) => (f ? C.launch({ projectId: p.id, kind: 'recalc', fromRunId: meta.from, editedPath: f }) : null));
      case 'recalc-pick': return C.api.pickDxf().then((f) => (f ? C.launch({ projectId: p.id, kind: 'recalc', editRunId: run.id, editedPath: f }) : null));
      case 'repair': return C.launch({ projectId: p.id, kind: 'repair', fromRunId: run.id });
      case 'edit': return C.launch({ projectId: p.id, kind: 'edit', fromRunId: run.id });
      case 'recalc': return C.launch({ projectId: p.id, kind: 'recalc', editRunId: run.id });
      case 'recalc-other': return C.api.pickDxf().then((f) => (f ? C.launch({ projectId: p.id, kind: 'recalc', editRunId: run.id, editedPath: f }) : null));
      case 'recalc-again': return C.launch({ projectId: p.id, kind: 'recalc', fromRunId: meta.from, editedPath: (r.recalc || {}).edited });
      case 'questions': return C.go('questions', { projectId: p.id, runId: run.id });
      case 'open-edit': return (r.recalc && r.recalc.edited) ? C.api.openFile(r.recalc.edited) : null;
      default: return null;
    }
  }

  // The rerun row of the panel header: engine version and, for a draw, the agent switch.
  function rerunRow(p, run, kind) {
    const h = C.h;
    const list = C.architect();
    const def = C.engineFor(p);
    const sel = h('select', { 'aria-label': tr('إصدار المحرّك') }, list.map((b) => h('option', { value: b.version, selected: def && b.version === def.version }, tr('المحرّك {0}', [b.version]) + (b.experimental ? ' · ' + tr('تجريبي — يعمل على رسمات القوالب الثابتة') : ''))));
    const agent = h('input', { type: 'checkbox', id: 'rr-agent', checked: !!C.state.settings.hasKey, disabled: !C.state.settings.hasKey });
    const row = h('div', { class: 'rerun', hidden: true },
      sel, kind === 'draw' ? h('label', { class: 'switch' }, agent, tr(' مع الـ agent')) : null,
      h('button', { class: 'primary', disabled: C.state.info.busy, onclick: () => C.launch({ projectId: p.id, kind, bundleName: 'medgas-architect', bundleVersion: sel.value, useAgent: kind === 'draw' && agent.checked, chain: true, chainAgent: agent.checked }) }, kind === 'check' ? tr('افحص') : tr('ارسم')),
      h('button', { class: 'quiet', onclick: () => { row.hidden = true; } }, tr('إلغاء')));
    return row;
  }

  const COMPUTED = ['draw', 'repair', 'recalc'];
  function panel(p, run, latest, onLatest) {
    const h = C.h;
    const s = S.summary(run, { hasKey: !!C.state.settings.hasKey, continued: (p.runs || []).some((x) => x.meta && (x.meta.decisions_from === run.id || x.meta.legend_from === run.id)) });
    const kind = s.kind;
    const meta = run.meta || {};
    const busy = C.state.info.busy;
    const canRerun = kind === 'check' || kind === 'draw';
    const rr = canRerun ? rerunRow(p, run, kind) : null;
    const report = async () => { const x = await C.api.createReport(p.id, run.id); if (x.ok) C.toast(tr('أُنشئ تقرير المشكلة. أرسله للمطوّر.')); else if (!x.cancelled) C.toast(C.errText(x), true); };
    const runLabel = [S.RUN_NAME[kind], when(meta), engineOf(meta)].filter(Boolean).join(' · ');
    const hint = { project: p.name, kind: kind === 'unknown' ? 'run' : kind, started: meta.started, runId: run.id };
    const older = latest && latest.id !== run.id;
    const box = h('section', { class: 'panel', 'aria-label': s.title },
      h('header', { class: 'phd' }, h('div', { class: 'ttl' }, h('h2', {}, s.title), h('span', { class: 'badge ' + s.badge.level }, s.badge.text),
        h('div', { class: 'runlabel' }, tr('هذه النتيجة من: '), h('b', {}, runLabel))),
        h('span', { class: 'sp' }), canRerun ? h('button', { class: 'quiet', disabled: busy, onclick: () => { rr.hidden = !rr.hidden; } }, kind === 'check' ? tr('أعد الفحص بإعدادات أخرى') : tr('أعد الرسم بإعدادات أخرى')) : null),
      older ? h('div', { class: 'olderbar' }, h('span', {}, tr('تعرض نتيجة سابقة. الملفات والحسابات هنا من هذا التشغيل.')), h('button', { onclick: onLatest }, tr('العودة إلى أحدث نتيجة'))) : null,
      rr);
    if (s.legend) box.append(S.legendBlock(h, s.legend));
    const stop = stopBlock(s);
    if (stop) box.append(h('div', { class: 'pbody' }, stop));
    else if (s.done) box.append(h('p', { class: 'pbody runmsg' }, s.done.text));     // task M: "done with N items to check"
    if (s.cache) box.append(h('div', { class: 'pbody small muted cachebar' }, h('span', {}, s.cache), ' ',
      h('button', { class: 'linkish', disabled: busy, onclick: async () => {
        const x = await C.api.clearStageCache(p.id);
        if (x && x.ok) { C.toast(tr('مُسحت النتائج المحفوظة: التشغيل التالي يعيد حساب كل شيء.')); act(p, run, 'draw'); } else C.toast(tr('تعذّر مسح النتائج المحفوظة.'), true);
      } }, tr('أعد حساب كل شيء'))));
    const computed = COMPUTED.includes(kind) && !stop && run.result && run.result.status !== 'problems';
    const cover = computed ? h('div', { class: 'cover-slot' }) : null;
    if (cover) box.append(cover);
    // figures open what they count
    const FIG_TARGET = [['not_routed', 'calc:gases'], ['rules_failed'], ['pressure', 'calc:gases'], ['for_engineer']];
    if (s.figures.length) {
      box.append(h('div', { class: 'figs', style: `--n:${s.figures.length}` }, s.figures.map((f, i) => {
        const fb = figureBox(f);
        const targets = computed && kind !== 'repair' ? FIG_TARGET[i] : null;
        if (!targets) return fb;
        return h('button', { class: 'figbtn', onclick: () => { for (const t of targets) { if (t.startsWith('calc:')) { const c = document.getElementById('calc'); if (c) { c.showTab(t.slice(5)); c.scrollIntoView({ behavior: 'smooth' }); return; } } else if (openAttention(t)) return; } } }, fb);
      })));
    }
    const attention = s.attention.map((a) => Object.assign({}, a, a.code && s.kind === 'check' ? { checkLevel: a.level === 'bad' ? 'fix' : 'confirm' } : {}));
    const files = filesBlock(s.files, hint);
    const vctx = { projectId: p.id, runId: run.id, runLabel, source: kind === 'check' ? 'input' : kind === 'recalc' ? 'recalc' : 'draw', unit: p.unit, project: kind === 'check' ? p : null };
    const attCol = h('div', { class: 'att-col' }, h('h3', {}, tr('ما يحتاج انتباهك')), attentionList(attention, vctx));
    if (files) box.append(files);
    if (attention.length || (!stop && s.figures.length) || computed) box.append(h('div', { class: 'body one' }, attCol));
    if (computed) {
      const calcSlot = h('div', { class: 'calc-slot' }, h('p', { class: 'muted pbody' }, tr('جارٍ قراءة الحسابات…')));
      box.append(calcSlot);
      C.api.runDetails(p.id, run.id).then((x) => {
        const d = x && x.ok ? x.details : null;
        const cov = d && d.coverage;
        if (cov) {
          cover.replaceChildren(window.MGDetails.coverageLine(cov, (k) => openAttention(k)));
          // the units left out, and the not-connected outlets with their place, as cards of their own
          const extra = [];
          if (cov.excludedCount) extra.push({ level: 'bad', code: 'excluded', count: cov.excludedCount, text: trn(cov.excludedCount, ['وحدة مقروءة واحدة لم تدخل الرسم', 'وحدتان مقروءتان لم تدخلا الرسم', '{0} وحدات مقروءة لم تدخل الرسم', '{0} وحدة مقروءة لم تدخل الرسم']),
            units: cov.excluded, tableOf: (onShow) => h('div', {}, cov.listComplete ? null : h('p', { class: 'warnv small' }, tr('القائمة لا تفسّر كل الفرق: {0} من {1}. الباقي في ورقة Audit.', [cov.excluded.length, cov.excludedCount])), window.MGDetails.unitTable(cov.excluded, p.unit, 'excluded', onShow)) });
          const all = extra.concat(attention.map((a) => (a.code === 'not_routed' && cov.notConnected.length ? Object.assign({}, a, { units: cov.notConnected, tableOf: (onShow) => window.MGDetails.unitTable(cov.notConnected, p.unit, 'not_routed', onShow) }) : a)));
          attCol.replaceChildren(h('h3', {}, tr('ما يحتاج انتباهك')), attentionList(all, vctx));
        } else cover.remove();
        const xlsx = s.files.find((f) => f.kind === 'xlsx');
        calcSlot.replaceChildren(window.MGDetails.calcSection(d && d.calc, { runLabel: tr('من تشغيل: {0}', [runLabel]), unit: p.unit, xlsx: !!xlsx, saveXlsx: () => saveCopy(xlsx.path, hint, null) }));
      });
    }
    if (kind === 'edit' && !stop) box.append(handover(p, run, runLabel));
    if (kind === 'recalc' && !stop) box.append(leftAfterRecalc(p, run, runLabel));
    if (kind === 'edit' && !stop) {
      const first = !seen3();
      const tick = h('input', { type: 'checkbox', id: 'tick3', checked: !first });
      box.append(h('div', { class: 'pbody' }, stage3Conditions(first),
        first ? h('label', { class: 'tick' }, tick, ' ' + window.RULES_AR.stage3.checklist) : null));
      if (first) tick.addEventListener('change', () => { box.querySelectorAll('.next button').forEach((b) => { b.disabled = !tick.checked || busy; }); if (tick.checked) markSeen3(); });
    }
    if (s.next && kind !== 'edit') {
      const needTick = kind === 'edit' && !seen3();
      const mk = (a, cls) => (a ? (ACTION_WHO[a.action] ? withWho(h('button', { class: cls, disabled: busy || needTick, onclick: () => act(p, run, a.action) }, a.label), ACTION_WHO[a.action], { agent: !!C.state.settings.hasKey })
        : h('button', { class: cls, disabled: busy || needTick, onclick: () => act(p, run, a.action) }, a.label)) : null);
      box.append(h('div', { class: 'next' }, h('div', { class: 'q' }, h('b', {}, s.next.text), s.next.hint ? h('span', {}, s.next.hint) : null),
        mk(s.next.secondary, ''), mk(s.next.primary, 'primary')));
    }
    box.append(whoFoot(kind === 'edit' || kind === 'recalc' ? 'edit3' : kind, { agent: !!meta.agent }));
    const r = run.result || {};
    const stamp = (r.stamp && r.stamp.written) || null;
    box.append(h('details', { class: 'more' }, h('summary', {}, tr('تفاصيل التشغيل')),
      h('div', { class: 'pbody' }, h('dl', { class: 'kv' },
        h('dt', {}, tr('الإصدار')), h('dd', {}, engineOf(meta) || tr('؟')),
        h('dt', {}, tr('بدأ')), h('dd', {}, C.fmtDate(meta.started)),
        meta.from ? h('dt', {}, tr('بدأ من')) : null, meta.from ? h('dd', {}, tr('تشغيل ') + C.fmtDate(((p.runs.find((x) => x.id === meta.from) || {}).meta || {}).started)) : null,
        s.rules ? h('dt', {}, tr('قواعد المهندس')) : null, s.rules ? h('dd', {}, tr('تحقّقت {0} · لم تتحقّق {1} · للمراجعة {2}', [s.rules.met, s.rules.failed, s.rules.review])) : null,
        kind === 'draw' || kind === 'repair' ? h('dt', {}, tr('الـ agent')) : null,
        kind === 'draw' || kind === 'repair' ? h('dd', {}, meta.agent ? tr('استُعمل ({0})', [meta.model || '']) + (r.repair && r.repair.model_calls !== undefined ? tr(' · {0} طلبًا', [r.repair.model_calls]) : '') : tr('لم يُستعمل')) : null,
        stamp ? h('dt', {}, tr('الختم في الملفات')) : null, stamp ? h('dd', {}, `Excel ${stamp.xlsx === 'ok' ? '✓' : '✗'} · DXF ${stamp.dxf === 'ok' ? '✓' : '✗'}`) : null,
        h('dt', {}, tr('المعرّف')), h('dd', { class: 'mono' }, run.id)),
        h('button', { onclick: report }, tr('أرسل تقرير المشكلة')))));
    return box;
  }

  // The edit step begins (its number comes from the step list): the automatic steps are done; the engineer reviews the problems, edits, and brings his file back.
  function handover(p, run, runLabel) {
    const h = C.h;
    const src = p.runs.find((x) => x.id === (run.meta || {}).from) || null;
    const srcLabel = src ? [S.RUN_NAME[S.kindOf(src)], C.fmtDate(src.meta && src.meta.started)].join(' · ') : runLabel;
    const step = S.STATIONS.findIndex((s) => s.key === 'edit3') + 1;      // its number in the step list
    const phase = tr('مشاكل قبل التعديل اليدوي (الخطوة {0})', [step]);
    const pdfBtn = h('button', { onclick: (ev) => window.MGProblems.exportPdf(p, src, phase, srcLabel, ev.currentTarget) }, tr('تصدير مشاكل التعديل اليدوي (PDF)'));
    const busy = C.state.info.busy;
    return h('div', { class: 'handover' },
      h('div', { class: 'ho-head' }, h('span', { class: 'ho-step' }, String(step)), h('div', {}, h('b', {}, (run.meta || {}).chain ? tr('اكتملت الخطوات الآلية. دورك الآن: التعديل اليدوي.') : tr('الخطوة {0}: التعديل اليدوي.', [step])),
        h('span', { class: 'muted' }, tr('راجع البنود أولًا (في ملف DXF الناتج من الرسم: علامات MG-CHECK الحمراء تحتاج إجراءً، والرمادية للمراجعة)، ثم صحّح في ملف التعديل: خطوطك الجديدة بالبنفسجي، والمسارات الحالية بلون آخر.')))),
      src ? h('div', { class: 'ho-row' }, withWho(h('button', { class: 'primary', onclick: () => window.MGProblems.open(p, src, phase, srcLabel) }, h('span', { class: 'pin', 'aria-hidden': 'true' }), tr('اعرض مشاكل التعديل اليدوي بالصور')), 'preview'), withWho(pdfBtn, 'preview'),
        h('span', { class: 'muted small' }, tr('من نتيجة: {0}', [srcLabel]))) : null,
      h('div', { class: 'ho-drop' }, h('div', {}, h('b', {}, tr('أدخل الملف المعدّل')), h('span', { class: 'muted small' }, tr('بعد أن تحفظ تعديلاتك: اختر الملف هنا ليُعاد الحساب على خطوطك.'))),
        withWho(h('button', { class: 'primary', disabled: busy, onclick: () => act(p, run, 'recalc-pick') }, tr('اختر الملف المعدّل…')), 'recalc'),
        withWho(h('button', { disabled: busy, onclick: () => act(p, run, 'recalc') }, tr('أعد الحساب على ملف التعديل بعد حفظه')), 'recalc')));
  }
  function leftAfterRecalc(p, run, runLabel) {
    const h = C.h;
    const phase = tr('المشاكل المتبقية بعد إعادة الحساب');
    return h('div', { class: 'handover after' },
      h('div', { class: 'ho-row' }, withWho(h('button', { class: 'primary', onclick: () => window.MGProblems.open(p, run, phase, runLabel) }, h('span', { class: 'pin', 'aria-hidden': 'true' }), tr('اعرض المشاكل المتبقية بالصور')), 'preview'),
        withWho(h('button', { onclick: (ev) => window.MGProblems.exportPdf(p, run, phase, runLabel, ev.currentTarget) }, tr('تصدير المشاكل المتبقية (PDF)')), 'preview'),
        withWho(h('button', { disabled: C.state.info.busy, onclick: () => act(p, run, 'recalc-again-pick') }, tr('أدخل ملفًا معدّلًا من جديد…')), 'recalc')));
  }

  function history(p, shownId, onPick) {
    const h = C.h;
    const runs = p.runs.filter((r) => r.result || (r.meta && r.meta.finished));
    if (runs.length < 2) return null;
    return h('section', { class: 'hist', 'aria-label': tr('سجل التشغيلات') }, h('h3', {}, tr('سجل التشغيلات')),
      runs.map((run) => {
        const k = S.kindOf(run), hl = S.headline(run);
        const cur = run.id === shownId;
        return h('button', { class: 'hrow' + (cur ? ' cur' : ''), 'aria-current': cur ? 'true' : null, onclick: () => onPick(run.id) },
          h('span', { class: 'k' }, S.RUN_NAME[k]), h('span', { class: 'w' }, [C.fmtDate(run.meta && run.meta.started), engineOf(run.meta)].filter(Boolean).join(' · ')),
          h('span', { class: 'badge ' + hl.level }, hl.text), h('span', { class: 'r' }, cur ? tr('المعروضة الآن') : tr('اعرض')));
      }));
  }

  // ---------- pages ----------
  async function viewProject(id) {
    const h = C.h;
    const p = await C.api.project(id);
    if (!p) { C.toast(C.ERR.project, true); return C.go('projects'); }
    const runs = p.runs;
    const done = runs.filter((r) => r.result || (r.meta && r.meta.finished));
    const st = S.projectStatus(runs, C.state.info.job, p.id, { hasKey: !!C.state.settings.hasKey });
    const job = st.running ? C.state.info.job : null;
    let pick = st.latest ? st.latest.id : null;                 // the newest result each time the page opens
    const wrap = h('div', { class: 'wrap' });
    const draw = () => {
      const run = done.find((r) => r.id === pick);
      const station = run ? S.stationOf(S.kindOf(run)) : null;
      wrap.replaceChildren(...[
        h('header', { class: 'ph' }, h('div', {}, h('h1', {}, p.name),
          h('div', { class: 'meta' }, h('span', {}, tr('الرسمة '), h('span', { class: 'mono' }, base(p.original))), h('span', {}, tr('الوحدة '), h('span', { class: 'mono' }, p.unit)),
            h('span', {}, p.beds ? tr('{0} سريرًا', [p.beds]) : tr('عدد الأسرّة لم يُدخل')), C.engineFor(p) ? h('span', {}, tr('التشغيل القادم بالمحرّك {0}', [C.engineFor(p).version])) : null))),
        pipe(st.states, st.current, { times: S.times(runs), selected: station, running: job ? S.stationOf(job.kind) : null, onPick: (key) => { if (st.states[key].run) { pick = st.states[key].run.id; draw(); } } }),
        job ? h('div', { class: 'runningbar' }, h('span', { class: 'pulse', 'aria-hidden': 'true' }), S.RUN_NAME[job.kind] || '',
          run ? null : h('span', { class: 'muted' }, tr(' · ستظهر النتيجة عند اكتمال هذا التشغيل')),
          h('button', { onclick: () => C.go('run', { projectId: p.id, runId: job.runId, kind: job.kind }) }, tr('اعرض التقدّم'))) : null,
        run ? panel(p, run, st.latest, () => { pick = st.latest.id; draw(); }) : (job ? null : emptyPanel(p)),
        run ? history(p, run.id, (rid) => { pick = rid; draw(); window.scrollTo(0, 0); }) : null].filter(Boolean));
    };
    draw();
    C.view.append(wrap);
  }
  function emptyPanel(p) {
    const h = C.h;
    const b = C.engineFor(p);
    return h('section', { class: 'panel' }, h('header', { class: 'phd' }, h('h2', {}, tr('لم يُشغَّل شيء بعد'))),
      h('div', { class: 'next' }, h('div', { class: 'q' }, h('b', {}, tr('ابدأ بفحص الرسمة: هو الخطوة الأولى دائمًا.')), h('span', {}, tr('ثم يكمل وحده: الأسئلة إن وُجدت، فالرسم والحساب، فملف التعديل. يتوقف حيث يلزم قرارك.'))),
        withWho(h('button', { class: 'primary', disabled: C.state.info.busy || !b, onclick: () => C.launch({ projectId: p.id, kind: 'check', bundleName: 'medgas-architect', bundleVersion: b && b.version, chain: true }) }, tr('ابدأ: افحص الرسمة')), 'chain', { agent: !!C.state.settings.hasKey })));
  }

  async function viewProjects() {
    const h = C.h;
    const list = await C.api.projects();
    const wrap = h('div', { class: 'wrap' }, h('header', { class: 'ph' }, h('div', {}, h('h1', {}, tr('المشاريع'))), h('span', { class: 'sp' }), h('button', { class: 'primary', onclick: () => C.go('new') }, tr('مشروع جديد'))));
    if (!list.length) {
      wrap.append(h('section', { class: 'panel empty' }, h('h2', {}, tr('لا توجد مشاريع بعد')), h('p', {}, tr('المشروع رسمة DXF واحدة مع وحدتها وعدد أسرّتها. كل تشغيل عليها يُحفظ في المشروع.')), h('button', { class: 'primary', onclick: () => C.go('new') }, tr('مشروع جديد'))));
      return C.view.append(wrap);
    }
    const full = await Promise.all(list.map((p) => C.api.project(p.id).catch(() => null)));
    const items = list.map((p, i) => ({ p, full: full[i] || Object.assign({ runs: [] }, p) }))
      .map((x) => Object.assign(x, { last: (x.full.runs[0] && x.full.runs[0].meta && x.full.runs[0].meta.started) || x.p.created }))
      .sort((a, b) => String(b.last).localeCompare(String(a.last)));
    wrap.append(h('div', { class: 'plist' }, items.map(({ p, full: f, last }) => {
      const runs = f.runs || [];
      const st = S.projectStatus(runs, C.state.info.job, p.id, { hasKey: !!C.state.settings.hasKey });
      const latest = st.latest;
      const hl = latest ? S.headline(latest) : null;
      return h('button', { class: 'pcard', onclick: () => C.go('project', p.id) },
        h('span', { class: 'pc-top' }, h('b', {}, p.name), h('span', { class: 'w' }, tr('آخر نشاط ') + C.fmtDate(last))),
        h('span', { class: 'pc-meta' }, h('span', {}, tr('الرسمة '), h('span', { class: 'mono' }, base(p.original))), h('span', {}, tr('الوحدة '), h('span', { class: 'mono' }, p.unit)), h('span', {}, p.beds ? tr('{0} سريرًا', [p.beds]) : tr('بلا عدد أسرّة'))),
        h('span', { class: 'pc-bottom' }, pipe(st.states, st.current, { mini: true, running: st.running ? S.stationOf(st.running) : null }),
          h('span', { class: 'pc-state' }, st.running ? h('span', { class: 'badge run' }, st.text) : latest ? [S.RUN_NAME[S.kindOf(latest)] + ': ', h('span', { class: 'badge ' + hl.level }, hl.text)] : tr('لم يُشغَّل بعد'))));
    })));
    C.view.append(wrap);
  }

  // Running view: the same pipe with the running station pulsing, the clock, the engine step, and cancel.
  const STEPS = [['read', tr('قراءة الرسمة')], ['plan', tr('التخطيط')], ['route', tr('رسم المسارات')], ['export', tr('الحساب والتصدير')], ['verify', tr('التدقيق')]];
  const RUN_HINT = {
    check: tr('يقرأ الرسمة ويعدّ ما فيها، ولا يرسم شيئًا. من ثوانٍ إلى دقيقتين.'),
    questions: tr('يقرأ ما لم يُحسم من الرسمة ويجهّز صور الأسئلة. من ثوانٍ إلى دقائق.'),
    draw: tr('نحو 5 دقائق لكل مئة مخرج، ونحو ساعة لألف مخرج. يمكنك ترك التطبيق مفتوحًا والعودة لاحقًا.'),
    repair: tr('يبحث عن وصلات مثبتة للمخارج غير الموصولة ثم يعيد الحساب والتدقيق. قد يستغرق أكثر من ساعة في مستشفى كبير.'),
    edit: tr('يكتب ملف DXF فيه المسارات خطًّا واحدًا على الطبقة MG-ROUTE. دقائق قليلة.'),
    recalc: tr('يقرأ خطوطك ويفحصها، ثم يرسم الأنابيب عليها ويحسب الأقطار والضغط. مساراتك لا تتغيّر.'),
  };
  async function viewRun(arg) {
    const h = C.h;
    C.state.running = arg;
    const p = await C.api.project(arg.projectId).catch(() => null);
    const runs = p ? p.runs : [];
    const k = RUN_HINT[arg.kind] ? arg.kind : 'draw';
    const wrap = h('div', { class: 'wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, p ? p.name : ''), h('div', { class: 'meta' }, h('span', {}, S.RUN_NAME[k])))),
      pipe(S.stationStates(runs), S.stationOf(k), { running: S.stationOf(k) }),
      h('section', { class: 'panel' }, h('header', { class: 'phd' }, h('h2', {}, S.RUN_NAME[k]), h('span', { class: 'when' }, RUN_HINT[k])),
        h('div', { class: 'pbody runbody' }, h('div', { class: 'clock', id: 'clock' }, '00:00:00'),
          k === 'draw' ? h('ol', { class: 'steps', id: 'stages' }, STEPS.map(([key, t]) => h('li', { 'data-k': key }, t))) : h('div', { class: 'progress' }, h('i', {})),
          k === 'draw' ? h('p', { class: 'muted' }, tr('الخطوة تُعرف من الملفات التي كتبها المحرّك، وليست نسبة إنجاز.')) : null),
        h('div', { class: 'next' }, h('div', { class: 'q' }, h('span', {}, tr('إيقاف التشغيل لا يحذف التشغيلات السابقة.'))), h('button', { class: 'danger', onclick: async () => { await C.api.cancelJob(); } }, tr('أوقف التشغيل'))),
        whoFoot(k, { agent: k === 'draw' && !!C.state.settings.hasKey })));
    C.view.append(wrap);
  }
  function onProgress(pr) {
    const clock = document.getElementById('clock');
    if (!clock || !C.state.running || C.state.running.runId !== pr.runId) return;
    clock.textContent = C.fmtTime(pr.seconds);
    const i = STEPS.findIndex(([key]) => key === pr.stage);
    document.querySelectorAll('#stages li').forEach((s, n) => { s.className = n < i ? 'past' : (n === i ? 'on' : ''); });
  }

  window.MGProject = { init(ctx) { C = ctx; }, viewProject, viewProjects, viewRun, onProgress, pipe, stopText, handover };
})();
