// Result details of one computed run: the coverage line (units read / in the drawing / connected), the units left out,
// and the calculations (flow by zone, loss per section, total loss per path). The data comes from the run's own output
// files through the bridge (run:details); every value is the engine's. Unknown stays unknown, zero stays 0.
'use strict';
(function () {
  let C = null;
  const PAGE = 100;
  const gasName = (g) => (g === 'SA7' ? 'MA7' : g);
  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  const fmt = (v, digits) => (isNum(v) ? (digits === undefined ? String(v) : String(Number(v.toFixed(digits)))) : '');
  const STATE = {
    not_calculated: tr('غير محسوب'),
    na: tr('لا ينطبق'),
    out_of_table: tr('خارج جدول الضغط'),
    missing: tr('بيانات ناقصة'),
  };
  const REASON = {
    no_zone: tr('خارج كل مضلّعات MG-ZONE'),
    zone_overlap: tr('داخل أكثر من مضلّع MG-ZONE'),
    outside_floor: tr('خارج حدود كل الطوابق'),
  };
  const DEPT = { ward: tr('جناح'), theatre: tr('عمليات'), treatment: tr('علاج'), ldr: tr('ولادة'), LDR: tr('ولادة'), icu: tr('عناية مركزة'), ICU: tr('عناية مركزة'), recovery: tr('إفاقة'), critical: tr('عناية حرجة'), emergency: tr('طوارئ'), plant: tr('محطة') };
  const LEVEL = { terminal: tr('وصلة مخرج'), room: tr('داخل الغرفة'), zone: tr('داخل المنطقة'), backbone: tr('خط رئيسي'), riser: tr('صاعد') };
  const dept = (d) => (d ? (DEPT[d] ? DEPT[d] + ' (' + d + ')' : d) : '');
  const xyText = (xy) => (Array.isArray(xy) ? `${Number(xy[0]).toFixed(1)}, ${Number(xy[1]).toFixed(1)}` : '');

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); C.toast(tr('نُسخ.')); } catch (e) {
      const t = document.createElement('textarea'); t.value = text; document.body.append(t); t.select();
      try { document.execCommand('copy'); C.toast(tr('نُسخ.')); } catch (e2) { C.toast(tr('تعذّر النسخ.'), true); }
      t.remove();
    }
  }
  const copyBtn = (text, label) => C.h('button', { class: 'cp', title: label || tr('نسخ'), 'aria-label': (label || tr('نسخ')) + ' ' + text, onclick: (e) => { e.stopPropagation(); copy(text); } }, label || tr('نسخ'));
  const ltr = (text, cls) => C.h('span', { class: 'mono ltr' + (cls ? ' ' + cls : ''), dir: 'ltr' }, text);

  // ---------- coverage ----------
  // The sentence at the top of a computed result, and the two lists it points to.
  function coverageLine(cov, onOpen) {
    const h = C.h;
    if (!cov) return null;
    const n = (v) => (isNum(v) ? String(v) : tr('؟'));
    const sentence = cov.excludedCount === null
      ? tr('دخلت {0} وحدة في الرسم، ووُصلت منها {1}.', [n(cov.inDrawing), n(cov.connected)])
      : tr('من أصل {0} وحدة مقروءة، دخلت {1} في الرسم، ووُصلت منها {2}.', [n(cov.read), n(cov.inDrawing), n(cov.connected)]);
    const notConn = isNum(cov.inDrawing) && isNum(cov.connected) ? cov.inDrawing - cov.connected : null;
    return h('div', { class: 'cover' }, h('p', {}, sentence, cov.connectedBasis === 'with_pipe' ? h('span', { class: 'muted' }, tr(' (الموصولة هنا: المخارج التي لها أنبوب في ملفك)')) : null),
      h('div', { class: 'cover-acts' },
        cov.excludedCount ? h('button', { class: 'chip-btn warn', onclick: () => onOpen('excluded') }, tr('راجع الوحدات المستبعدة ({0})', [cov.excludedCount])) : null,
        notConn ? h('button', { class: 'chip-btn bad', onclick: () => onOpen('not_routed') }, tr('راجع غير الموصولة ({0})', [notConn])) : null,
        !cov.excludedCount && notConn === 0 ? h('span', { class: 'calm' }, tr('كل الوحدات المقروءة دخلت الرسم ووُصلت.')) : null));
  }

  // Table of units (left out, or not connected) with where they are and why.
  function unitTable(list, unit, kind, onShow) {
    const h = C.h;
    if (!list || !list.length) return null;
    const note = kind === 'excluded' ? tr('لم يُحسب لهذه الوحدات تدفق ولا فقد ضغط: هي خارج الرسم.') : tr('لم يُحسب لهذه المخارج فقد ضغط: لا أنبوب يصلها. تدفقها غير داخل في الأقطار.');
    return h('div', {}, h('p', { class: 'muted small' }, note),
      h('table', { class: 'mini-t units' },
        h('tr', {}, h('th', {}, tr('الطابق')), kind === 'excluded' ? null : h('th', {}, tr('المنطقة')), h('th', {}, tr('المعرّف')), h('th', {}, tr('البلوك')),
          kind === 'excluded' ? null : h('th', {}, tr('الغازات')), h('th', {}, tr('X, Y ({0})', [unit || '?'])), h('th', {}, tr('السبب')), h('th', {}, '')),
        list.slice(0, 200).map((u) => h('tr', {},
          h('td', {}, u.floor || tr('بلا طابق')), kind === 'excluded' ? null : h('td', {}, ltr(u.zone || '')), h('td', {}, ltr(u.id)), h('td', {}, ltr(u.name || u.block || '')),
          kind === 'excluded' ? null : h('td', {}, ltr((u.gases || []).map(gasName).join(' '))), h('td', {}, ltr(xyText(u.xy), 'nw')),
          h('td', {}, kind === 'excluded' ? (u.reasons || []).map((r) => REASON[r] || r).join(tr('، ')) : (u.reason || '')),
          h('td', { class: 'acts' }, onShow ? h('button', { class: 'cp onmap-s', onclick: () => onShow(list.indexOf(u)) }, tr('على المخطط')) : null, u.xy ? copyBtn(xyText(u.xy), tr('نسخ الإحداثيات')) : null, copyBtn(u.id, tr('نسخ المعرّف'))))),
        list.length > 200 ? h('tr', {}, h('td', { colspan: 8, class: 'muted' }, tr('و{0} أخرى في Excel (ورقة Audit)', [list.length - 200]))) : null));
  }

  // ---------- calculations ----------
  function valueCell(v, unit, state, digits) {
    const h = C.h;
    if (state && state !== 'ok' && !(state === 'out_of_table' && isNum(v))) return h('td', { class: 'st' }, STATE[state] || state);
    if (!isNum(v)) return h('td', { class: 'st' }, STATE.missing);
    return h('td', { class: 'num' }, ltr(fmt(v, digits) + (unit ? ' ' + unit : '')), state === 'out_of_table' ? h('span', { class: 'st small' }, ' · ' + STATE.out_of_table) : null);
  }

  function gasSummary(calc) {
    const h = C.h;
    return h('div', {}, h('table', { class: 'calc-t' },
      h('tr', {}, h('th', {}, tr('الغاز')), h('th', {}, tr('مسارات محسوبة')), h('th', {}, tr('مخارج خارج الحساب')), h('th', {}, tr('الفقد الكلي لأسوأ مسار')), h('th', {}, tr('الحد')), h('th', {}, tr('الحكم'))),
      calc.gases.map((g) => {
        const w = g.worst;
        const verdict = !g.pressure ? h('span', { class: 'st' }, tr('لا ينطبق (يُحسب التدفق فقط)')) : !w || w.within === null ? h('span', { class: 'st' }, STATE.not_calculated)
          : h('span', { class: 'badge ' + (w.within ? 'ok' : 'bad') }, w.within ? tr('✓ ضمن الحد') : tr('✗ فوق الحد'));
        return h('tr', {}, h('td', {}, ltr(gasName(g.gas))), h('td', { class: 'num' }, String(g.paths)), h('td', { class: 'num' + (g.unconnected ? ' warnv' : '') }, String(g.unconnected)),
          g.pressure ? valueCell(w && w.total, g.unit, w ? 'ok' : 'not_calculated') : h('td', { class: 'st' }, STATE.na),
          h('td', { class: 'num' }, g.pressure && isNum(g.limit) ? ltr(g.limit + ' ' + (g.unit || '')) : '—'), h('td', {}, verdict,
            w && g.pressure ? h('span', { class: 'muted small' }, tr(' حتى المخرج '), ltr(w.terminal), tr(' · {0} م · {1} مقطعًا', [fmt(w.length_m), w.sections])) : null));
      })),
    h('p', { class: 'muted small' }, tr('الحكم على الفقد الكلي من المصدر حتى المخرج لكل مسار، ويُقارن بالحد. فقد مقطع منفرد لا يُقارن بهذا الحد. المخارج خارج الحساب لا يشملها الحكم.')));
  }

  // A filtered, paged table. rows: array; cols: [{t, cell(row), key?}]; filter(row, f) -> bool
  function pagedTable(rows, cols, filter, f, onRow) {
    const h = C.h;
    const list = rows.filter((r) => filter(r, f));
    let shown = Math.min(PAGE, list.length);
    const body = h('tbody', {});
    const more = h('button', { class: 'linkish' });
    const fill = () => {
      body.replaceChildren(...list.slice(0, shown).map((r) => {
        const tr0 = h('tr', { class: onRow ? 'click' : '', tabindex: onRow ? '0' : null }, cols.map((c) => c.cell(r)));
        if (onRow) {
          const open = () => { const nx = tr0.nextSibling; if (nx && nx.classList && nx.classList.contains('rowmore')) { nx.remove(); tr0.classList.remove('open'); return; } tr0.classList.add('open'); tr0.after(h('tr', { class: 'rowmore' }, h('td', { colspan: cols.length }, onRow(r)))); };
          tr0.addEventListener('click', open); tr0.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
        }
        return tr0;
      }));
      more.textContent = tr('اعرض {0} أخرى', [Math.min(PAGE, list.length - shown)]);
      more.hidden = shown >= list.length;
    };
    more.addEventListener('click', () => { shown = Math.min(list.length, shown + PAGE); fill(); });
    fill();
    return h('div', { class: 'tablewrap' }, h('div', { class: 'muted small count' }, tr('{0} صفًا', [list.length])),
      h('div', { class: 'tscroll' }, h('table', { class: 'calc-t' }, h('thead', {}, h('tr', {}, cols.map((c) => h('th', {}, c.t)))), body)), more);
  }

  function calcSection(calc, ctx) {
    const h = C.h;
    const box = h('section', { class: 'calc', id: 'calc' });
    const head = h('header', { class: 'calc-hd' }, h('h3', {}, tr('الحسابات')), h('span', { class: 'muted small' }, ctx.runLabel), h('span', { class: 'sp' }),
      ctx.xlsx ? h('button', { onclick: () => ctx.saveXlsx() }, tr('تصدير نسخة Excel لهذا التشغيل')) : null);
    box.append(head);
    if (!calc) { box.append(h('p', { class: 'muted' }, tr('لا توجد بيانات حساب لهذا التشغيل.'))); return box; }
    const floors = [...new Set(calc.sections.map((s) => s.floor).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'en', { numeric: true }));
    const gases = calc.gases.map((g) => g.gas);
    const f = { gas: '', floor: '', q: '' };
    const gasSel = h('select', { 'aria-label': tr('الغاز') }, h('option', { value: '' }, tr('كل الغازات')), gases.map((g) => h('option', { value: g }, gasName(g))));
    const floorSel = h('select', { 'aria-label': tr('الطابق') }, h('option', { value: '' }, tr('كل الطوابق')), floors.map((x) => h('option', { value: x }, x)));
    const q = h('input', { type: 'search', placeholder: tr('ابحث بمعرّف المقطع أو المخرج أو المنطقة'), 'aria-label': tr('بحث'), dir: 'ltr' });
    const filters = h('div', { class: 'calc-f' }, gasSel, floorSel, q);
    const tabs = [['gases', tr('ملخص الغازات')], ['zones', tr('التدفق حسب المنطقة')], ['sections', tr('فقد ضغط كل مقطع')], ['paths', tr('الفقد الكلي لكل مسار')]];
    let tab = ctx.tab || 'gases';
    const tabBar = h('div', { class: 'tabs small', role: 'tablist' });
    const pane = h('div', { class: 'calc-pane' });
    const has = (t, s) => !s || String(t || '').toLowerCase().includes(s);
    const draw = () => {
      tabBar.replaceChildren(...tabs.map(([k, t]) => h('button', { class: 'tab' + (k === tab ? ' on' : ''), role: 'tab', 'aria-selected': k === tab ? 'true' : 'false', onclick: () => { tab = k; draw(); } }, t)));
      filters.hidden = tab === 'gases';
      const s = f.q.trim().toLowerCase();
      if (tab === 'gases') pane.replaceChildren(gasSummary(calc));
      else if (tab === 'zones') {
        pane.replaceChildren(pagedTable(calc.zones, [
          { t: tr('الطابق'), cell: (r) => h('td', {}, r.floor || '') }, { t: tr('المنطقة (AVSU)'), cell: (r) => h('td', {}, ltr(r.zone)) },
          { t: tr('الغاز'), cell: (r) => h('td', {}, ltr(gasName(r.gas))) }, { t: tr('القسم'), cell: (r) => h('td', {}, dept(r.department)) },
          { t: tr('وحدات في الحساب'), cell: (r) => h('td', { class: 'num' }, isNum(r.n) ? String(r.n) : STATE.missing) },
          { t: tr('التدفق التصميمي'), cell: (r) => valueCell(r.flow, 'L/min', 'ok') }],
        (r, x) => (!x.gas || r.gas === x.gas) && (!x.floor || r.floor === x.floor) && (has(r.zone, s) || has(r.section, s)), f),
        h('p', { class: 'muted small' }, tr('تدفق المنطقة = تدفق المقطع الذي يغذّيها وحدها (أكبر تدفق بين مقاطعها). القيم من المحرّك كما هي.')));
      } else if (tab === 'sections') {
        pane.replaceChildren(pagedTable(calc.sections, [
          { t: tr('المقطع'), cell: (r) => h('td', {}, ltr(r.id)) }, { t: tr('الغاز'), cell: (r) => h('td', {}, ltr(gasName(r.gas))) },
          { t: tr('الطابق'), cell: (r) => h('td', {}, r.floor || '') }, { t: tr('القطر'), cell: (r) => valueCell(r.d, 'mm', 'ok') },
          { t: tr('التدفق'), cell: (r) => valueCell(r.flow, 'L/min', 'ok') }, { t: tr('الطول التصميمي'), cell: (r) => valueCell(r.design_m, 'm', 'ok') },
          { t: tr('فقد هذا المقطع'), cell: (r) => valueCell(r.drop, r.unit, r.state) }],
        (r, x) => (!x.gas || r.gas === x.gas) && (!x.floor || r.floor === x.floor) && (has(r.id, s) || r.zones.some((z) => has(z, s))), f,
        (r) => h('dl', { class: 'kv small' }, h('dt', {}, tr('من')), h('dd', {}, ltr(xyText(r.from))), h('dt', {}, tr('إلى')), h('dd', {}, ltr(xyText(r.to))),
          h('dt', {}, tr('المستوى')), h('dd', {}, LEVEL[r.level] || r.level || ''), h('dt', {}, tr('المناطق')), h('dd', {}, ltr(r.zones.join(' '))),
          h('dt', {}, tr('أساس التدفق')), h('dd', {}, ltr(r.basis || '')), h('dt', {}, ''), h('dd', {}, copyBtn(r.id, tr('نسخ المعرّف')), ' ', r.from ? copyBtn(xyText(r.from), tr('نسخ إحداثيات البداية')) : null))),
        h('p', { class: 'muted small' }, tr('فقد المقطع وحده؛ الحكم على الحد يكون بالفقد الكلي للمسار. الإحداثيات بوحدة الرسم ({0}).', [ctx.unit || '?'])));
      } else {
        pane.replaceChildren(pagedTable(calc.paths, [
          { t: tr('المخرج'), cell: (r) => h('td', {}, ltr(r.terminal)) }, { t: tr('الغاز'), cell: (r) => h('td', {}, ltr(gasName(r.gas))) },
          { t: tr('الطابق'), cell: (r) => h('td', {}, r.floor || '') }, { t: tr('المنطقة'), cell: (r) => h('td', {}, ltr(r.zone || '')) },
          { t: tr('طول المسار'), cell: (r) => valueCell(r.length_m, 'm', 'ok') }, { t: tr('الفقد الكلي للمسار'), cell: (r) => valueCell(r.total, r.unit, 'ok') },
          { t: tr('الحد'), cell: (r) => h('td', { class: 'num' }, isNum(r.limit) ? ltr(r.limit + ' ' + (r.unit || '')) : '—') },
          { t: '', cell: (r) => h('td', {}, r.within === null ? '' : h('span', { class: 'badge ' + (r.within ? 'ok' : 'bad') }, r.within ? '✓' : '✗')) }],
        (r, x) => (!x.gas || r.gas === x.gas) && (!x.floor || r.floor === x.floor) && (has(r.terminal, s) || has(r.zone, s)), f,
        (r) => h('div', { class: 'small' }, h('span', { class: 'muted' }, tr('مقاطع هذا المسار: ')), ltr(r.sections.join('  ·  ')))));
      }
    };
    gasSel.addEventListener('change', () => { f.gas = gasSel.value; draw(); });
    floorSel.addEventListener('change', () => { f.floor = floorSel.value; draw(); });
    q.addEventListener('input', () => { f.q = q.value; draw(); });
    box.append(tabBar, filters, pane);
    draw();
    box.showTab = (k) => { tab = k; draw(); };
    return box;
  }

  window.MGDetails = { init(ctx) { C = ctx; }, coverageLine, unitTable, calcSection, copyBtn, REASON };
})();
