// The questions page: the picture cards of one questions run (reading before the draw, crossing after the first draw),
// one card at a time like the problems page: the list of cards on the side, the enlarged picture (the whole floor small
// in its top-left corner, drawn into the picture by the engine), and the card's answers. Every choice is saved at once
// in the project's answers file by the main process (answers:save); the page never writes or reads a path itself.
// The agent's suggestion is pre-selected and labelled, but a card counts as answered only once the engineer confirms.
// The pure parts (card state, rows, counts) are exported for `node --test`; the page itself is window.MGQuestions.
'use strict';
(function (root) {
  const tr = (s, a) => (root.tr ? root.tr(s, a) : (a ? String(s).replace(/\{(\d+)\}/g, (m, i) => (a[i] === undefined || a[i] === null ? '' : String(a[i]))) : String(s)));
  const trn = (n, forms) => (root.trn ? root.trn(n, forms) : tr(forms[3], [n]));
  const ALL = 'all_as_suggested';

  // ---------- texts ----------
  const KIND_TITLE = {
    symbol_role: tr('ما هذا الرمز؟'),
    room_kind_label: tr('أي نوع من الغرف يعني هذا الاسم؟'),
    room_kind_unnamed: tr('ما نوع كل غرفة مرقّمة؟'),
    crossing: tr('هل يجوز أن يمرّ الأنبوب في هذه الغرف؟'),
  };
  const KIND_SHORT = { symbol_role: tr('رمز'), room_kind_label: tr('اسم غرفة'), room_kind_unnamed: tr('غرف بلا اسم'), crossing: tr('مرور الأنبوب') };
  const ANSWER = {
    patient_bed: tr('سرير مريض'), operating_table: tr('طاولة عمليات'), infant_cot_or_incubator: tr('سرير رضيع أو حاضنة'), delivery_bed: tr('سرير ولادة'),
    examination_couch: tr('سرير فحص'), headwall_unit: tr('وحدة رأس السرير'), ceiling_pendant: tr('وحدة سقفية (pendant)'), terminal_outlet: tr('مخرج جداري'),
    avsu: tr('صندوق صمامات (AVSU)'), source_plant: tr('محطة غاز'), furniture: tr('أثاث'), not_a_medical_gas_element: tr('ليس عنصر غاز طبي'),
    ward: tr('ردهة'), treatment: tr('علاج'), radiology: tr('أشعة'), critical: tr('عناية مركزة'), recovery: tr('إفاقة'), newborn: tr('حديثو الولادة'),
    nicu: tr('عناية الخدّج (NICU)'), ldr: tr('مخاض وولادة'), emergency: tr('طوارئ'), theatre: tr('صالة عمليات'), corridor: tr('ممر'),
    prohibited: tr('يُمنع دخول الأنابيب'), non_clinical: tr('ليس موضع مريض هنا'), exterior: tr('خارج المبنى'),
    pass: tr('يمرّ'), 'no pass': tr('لا يمرّ'),
  };
  const DEFAULT = {
    keep: tr('إن لم تجب: يبقى المحرّك على قراءته ويذكر المواضع.'),
    unknown: tr('إن لم تجب: يبقى غير محسوم ويُذكر في القائمة.'),
    pass: tr('إن لم تجب: يبقى المسار كما رُسم وتُذكر الغرفة.'),
  };
  const STATE_NAME = { open: tr('بلا جواب'), partial: tr('أُجيب جزئيًا'), answered: tr('أُجيب'), not_sure: tr('لست متأكدًا') };
  const answerText = (a) => ANSWER[a.value] || a.text || a.value;

  // ---------- pure parts ----------
  const choices = (card) => (card.answers || []).filter((a) => a.value !== ALL);
  // engine 5.0: a legend card with the engine's proposal may be accepted as proposed (e.g. "confirm the floor's corridors")
  const offersAll = (card) => ((card.answers || []).some((a) => a.value === ALL) || card.stage === 'legend') && !!(card.suggestion && card.suggestion.answers && Object.keys(card.suggestion.answers).length);
  const suggested = (card, key) => (card.suggestion && card.suggestion.answers ? card.suggestion.answers[key] : undefined);
  // Each subject: the saved answer, the suggestion, and what the page shows selected (saved, else the suggestion).
  function subjectRows(card, choice) {
    const saved = (choice && choice.values) || {};
    return (card.subjects || []).map((s) => {
      const sv = saved[s.key] === undefined ? null : saved[s.key];
      const sg = suggested(card, s.key);
      return { key: s.key, subject: s, saved: sv, suggested: sg === undefined ? null : sg, selected: sv !== null ? sv : (sg === undefined ? null : sg) };
    });
  }
  function cardState(card, choice) {
    const c = choice || {};
    if (c.notSure) return 'not_sure';
    const n = (card.subjects || []).filter((s) => c.values && c.values[s.key] !== undefined).length;
    return n === 0 ? 'open' : n < (card.subjects || []).length ? 'partial' : 'answered';
  }
  function counts(cards, choiceMap) {
    const out = { cards: cards.length, answered: 0, open: 0, notSure: 0 };
    for (const c of cards) {
      const st = cardState(c, (choiceMap || {})[c.id]);
      if (st === 'answered') out.answered++; else if (st === 'not_sure') out.notSure++; else out.open++;
    }
    return out;
  }

  // ---------- the page ----------
  let C = null;
  async function view(arg) {
    const h = C.h, api = C.api;
    const { projectId, runId } = arg || {};
    const [p, q] = await Promise.all([api.project(projectId).catch(() => null), api.questions(projectId, runId)]);
    if (!p || !q || !q.ok) { C.toast(tr('تعذّر فتح الأسئلة: هذا التشغيل لا يحمل ملف أسئلة.'), true); return C.go('project', projectId); }
    const cards = q.questions.cards || [];
    const crossing = q.stage === 'crossing';
    const state = { idx: 0, choices: q.choices || {}, images: new Map() };
    const first = cards.findIndex((c) => cardState(c, state.choices[c.id]) === 'open');
    state.idx = first >= 0 ? first : 0;

    const top = h('div', { class: 'qs-sum' });
    const list = h('nav', { class: 'qs-list', 'aria-label': tr('الأسئلة') });
    const stage = h('div', { class: 'qs-stage' });
    const side = h('div', { class: 'qs-side' });
    const foot = h('div', { class: 'next qs-foot' });
    const sm = q.questions.summary || {};

    const paintTop = () => {
      const n = counts(cards, state.choices);
      top.replaceChildren(...[
        h('span', { class: 'chip' }, trn(n.cards, ['سؤال واحد', 'سؤالان', '{0} أسئلة', '{0} سؤالًا'])),
        h('span', { class: 'chip ok' }, tr('أُجيب: {0}', [n.answered])),
        h('span', { class: 'chip' + (n.open ? ' warn' : '') }, tr('بلا جواب: {0}', [n.open])),
        n.notSure ? h('span', { class: 'chip' }, tr('لست متأكدًا: {0}', [n.notSure])) : null,
        sm.without_suggestion !== undefined ? h('span', { class: 'chip' }, tr('بلا اقتراح من الوكيل: {0}', [sm.without_suggestion])) : null].filter(Boolean));
      foot.replaceChildren(h('div', { class: 'q' }, h('b', {}, n.open || n.notSure ? tr('ما لم تُجب عنه ({0}) يبقى على افتراضه.', [n.open + n.notSure]) : tr('أُجيب عن كل الأسئلة.')),
        h('span', {}, q.continued ? tr('بدأ الرسم من هذه الأسئلة من قبل. «تابع» يرسم مرة أخرى بأجوبتك الحالية.') : crossing ? tr('«تابع» يعيد الرسم بأجوبتك، ثم يكمل وحده حتى ملف التعديل.') : tr('«تابع» يرسم ويحسب بأجوبتك.'))),
        h('button', { class: 'primary', disabled: C.state.info.busy, onclick: cont }, tr('تابع')));
    };
    const paintList = () => {
      list.replaceChildren(...cards.map((c, k) => {
        const st = cardState(c, state.choices[c.id]);
        return h('button', { class: 'qs-li ' + st + (k === state.idx ? ' on' : ''), 'aria-current': k === state.idx ? 'true' : null, onclick: () => show(k), title: STATE_NAME[st] },
          h('span', { class: 'n' }, String(k + 1)), h('span', { class: 'st', 'aria-label': STATE_NAME[st] }), h('span', { class: 'tt' }, KIND_SHORT[c.kind] || c.kind),
          h('span', { class: 'fl' }, c.floor || (c.picture && c.picture.floor) || ''));
      }));
      const on = list.querySelector('.qs-li.on'); if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest' });
    };

    async function save(card, choice) {
      const r = await api.saveAnswer(projectId, runId, card.id, choice);
      if (!r || !r.ok) { C.toast(tr('تعذّر حفظ الجواب: {0}', [(r && r.error) || '']), true); return false; }
      state.choices[card.id] = r.choice;
      paintTop(); paintList(); paintSide(card);
      return true;
    }
    async function cont(ev) {
      const b = ev.currentTarget; b.disabled = true;
      const r = await api.continueQuestions(projectId, runId);
      if (!r || !r.ok) { b.disabled = false; return C.toast(C.errText(r), true); }
      C.go('run', { projectId, runId: r.runId, kind: 'draw' });
    }

    function subjectTitle(card, s) {
      if (card.kind === 'symbol_role') return [h('span', { class: 'mono', dir: 'ltr' }, s.family || s.key), h('small', { class: 'muted' }, ' · ' + trn(s.positions || 0, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا']))];
      if (card.kind === 'room_kind_label') return [h('span', { dir: 'auto' }, '«' + (s.label || s.key) + '»'), h('small', { class: 'muted' }, ' · ' + trn(s.positions || 0, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا']))];
      return [h('b', { class: 'mono', dir: 'ltr' }, s.region || s.key), s.label ? h('span', { class: 'muted', dir: 'auto' }, ' «' + s.label + '»') : null];
    }
    const sugTag = () => h('span', { class: 'qs-sug' }, tr('اقتراح الوكيل'));
    const reasonOf = (card, key) => (card.suggestion && card.suggestion.reasons && card.suggestion.reasons[key]) || '';

    function paintSide(card) {
      const choice = state.choices[card.id] || { values: {}, notSure: false, note: '' };
      const rows = subjectRows(card, choice);
      const opts = choices(card);
      const one = rows.length === 1;
      const body = [];
      if (one) {
        const r = rows[0];
        body.push(h('div', { class: 'qs-subj' }, subjectTitle(card, r.subject)));
        body.push(h('div', { class: 'qs-answers' }, opts.map((a) => h('button', {
          class: ['qs-ans', r.saved === a.value ? 'on' : '', r.saved === null && r.suggested === a.value ? 'pre' : ''].filter(Boolean).join(' '),
          'aria-pressed': r.saved === a.value ? 'true' : 'false', onclick: () => save(card, { action: 'set', values: { [r.key]: a.value } }),
        }, answerText(a), r.suggested === a.value ? sugTag() : null))));
        if (reasonOf(card, r.key)) body.push(h('p', { class: 'muted small qs-why', dir: 'auto' }, tr('سبب الوكيل: '), reasonOf(card, r.key)));
      } else {
        body.push(h('div', { class: 'qs-rows', role: 'table' }, h('div', { class: 'qs-row hd', role: 'row' }, h('span', { role: 'columnheader' }, card.kind === 'crossing' ? tr('الغرفة') : tr('الغرفة في الصورة')), h('span', { role: 'columnheader' }, tr('الجواب'))),
          rows.map((r) => {
            let ctl;
            if (opts.length <= 3) {
              ctl = h('div', { class: 'qs-seg' }, opts.map((a) => h('button', {
                class: ['qs-ans', 'sm', r.saved === a.value ? 'on' : '', r.saved === null && r.suggested === a.value ? 'pre' : ''].filter(Boolean).join(' '),
                'aria-pressed': r.saved === a.value ? 'true' : 'false', onclick: () => save(card, { action: 'set', values: { [r.key]: a.value } }),
              }, answerText(a))));
            } else {
              ctl = h('select', { class: r.saved === null && r.suggested !== null ? 'pre' : '', 'aria-label': tr('جواب الغرفة {0}', [r.subject.region || r.key]),
                // "not answered" takes the saved answer back, so the file and the screen agree
                onchange: (ev) => save(card, ev.currentTarget.value ? { action: 'set', values: { [r.key]: ev.currentTarget.value } } : { action: 'clear', keys: [r.key] }) },
              h('option', { value: '', selected: r.selected === null }, tr('— بلا جواب —')),
              opts.map((a) => h('option', { value: a.value, selected: r.selected === a.value }, answerText(a) + (r.suggested === a.value ? ' · ' + tr('اقتراح الوكيل') : ''))));
            }
            const why = reasonOf(card, r.key);
            return h('div', { class: 'qs-row' + (r.saved !== null ? ' saved' : ''), role: 'row' },
              h('span', { class: 'qs-who', role: 'cell' }, subjectTitle(card, r.subject)),
              h('span', { class: 'qs-ctl', role: 'cell' }, ctl, r.saved !== null ? [h('span', { class: 'qs-ok', 'aria-label': tr('محفوظ') }, '✓'),
                h('button', { class: 'quiet qs-unsure', title: tr('لست متأكدًا من هذه الغرفة: يُمسح جوابها وتبقى على افتراضها'), 'aria-label': tr('لست متأكدًا من الغرفة {0}', [r.subject.region || r.key]),
                  onclick: () => save(card, { action: 'not_sure', keys: [r.key] }) }, '؟')] : null),
              r.saved === null && r.suggested !== null ? h('span', { class: 'qs-sug qs-rowsug' }, tr('اقتراح الوكيل') + ': ' + answerText({ value: r.suggested })) : null,
              why ? h('span', { class: 'qs-why muted small', dir: 'auto', title: why }, tr('سبب الوكيل: '), why.slice(0, 160)) : null);
          })));
      }
      const pending = rows.filter((r) => r.saved === null && r.suggested !== null).length;
      if (pending) body.push(h('p', { class: 'muted small' }, tr('الاقتراحات المعلّمة لم تُعتمد بعد: اعتمدها أو اختر غيرها.')));
      const note = h('textarea', { rows: 3, placeholder: tr('ملاحظة على هذا السؤال (تُحفظ مع الأجوبة)'), 'aria-label': tr('ملاحظة') });
      note.value = choice.note || '';
      note.addEventListener('change', () => save(card, { action: 'note', text: note.value }));
      const st = cardState(card, choice);
      side.replaceChildren(
        h('div', { class: 'qs-head' }, h('span', { class: 'qs-kind' }, KIND_SHORT[card.kind] || card.kind), h('h2', {}, KIND_TITLE[card.kind] || card.kind),
          h('span', { class: 'badge ' + (st === 'answered' ? 'ok' : st === 'open' ? 'warn' : '') }, STATE_NAME[st])),
        ...body,
        h('div', { class: 'row qs-acts' },
          offersAll(card) ? h('button', { class: 'primary', onclick: () => save(card, { action: 'all_as_suggested' }) }, tr('اعتمد الكل كما اقترح الوكيل')) : null,
          unsureButton(card, rows)),
        h('p', { class: 'muted small qs-def' }, DEFAULT[card.default && card.default.answer] || ''),
        h('label', { class: 'qs-note' }, h('span', {}, tr('ملاحظة')), note),
        h('div', { class: 'row qs-nav' },
          h('button', { disabled: state.idx === 0, onclick: () => show(state.idx - 1) }, tr('السابق')),
          h('span', { class: 'muted small' }, tr('{0} من {1}', [state.idx + 1, cards.length])),
          h('button', { disabled: state.idx >= cards.length - 1, onclick: () => show(state.idx + 1) }, tr('التالي'))));
    }

    // "not sure" for the whole card: straight away when nothing is saved on it; otherwise a second click confirms that its
    // saved answers are taken back (on a room card one room is cleared with its own ؟ button).
    function unsureButton(card, rows) {
      const st = cardState(card, state.choices[card.id]);
      const saved = rows.filter((r) => r.saved !== null).length;
      const label = saved ? (rows.length > 1 ? tr('لست متأكدًا من البطاقة كلها') : tr('لست متأكدًا')) : tr('لست متأكدًا');
      return h('button', { class: st === 'not_sure' ? 'on' : '', 'aria-pressed': st === 'not_sure' ? 'true' : 'false', onclick: (ev) => {
        const b = ev.currentTarget;
        if (!saved) return save(card, { action: 'not_sure' });
        if (b.dataset.sure !== '1') { b.dataset.sure = '1'; b.classList.add('danger'); b.textContent = trn(saved, ['تأكيد: امسح الجواب المحفوظ', 'تأكيد: امسح الجوابين المحفوظين', 'تأكيد: امسح {0} أجوبة محفوظة', 'تأكيد: امسح {0} جوابًا محفوظًا']); return null; }
        return save(card, { action: 'not_sure', confirm: true });
      } }, label);
    }

    // The picture: fitted at first; the wheel zooms where the pointer is, dragging pans, the buttons zoom, fit or show
    // the picture at its own size. «ملء الشاشة» opens the same picture over the whole window.
    function zoomer(box, src, alt) {
      const img = h('img', { src, alt, draggable: 'false' });
      let k = 1, x = 0, y = 0, fitK = 1, drag = null;
      const apply = () => { img.style.transform = `translate(${x}px, ${y}px) scale(${k})`; };
      const fit = () => {
        const w = img.naturalWidth || 1, hh = img.naturalHeight || 1, bw = box.clientWidth || 1, bh = box.clientHeight || 1;
        fitK = Math.min(bw / w, bh / hh); k = fitK; x = (bw - w * k) / 2; y = (bh - hh * k) / 2; apply();
      };
      const zoomAt = (f, cx, cy) => { const nk = Math.min(fitK * 16, Math.max(fitK * 0.5, k * f)); x = cx - (cx - x) * (nk / k); y = cy - (cy - y) * (nk / k); k = nk; apply(); };
      const centre = () => [box.clientWidth / 2, box.clientHeight / 2];
      box.addEventListener('wheel', (ev) => { ev.preventDefault(); const r = box.getBoundingClientRect(); zoomAt(ev.deltaY > 0 ? 1 / 1.2 : 1.2, ev.clientX - r.left, ev.clientY - r.top); }, { passive: false });
      box.addEventListener('pointerdown', (ev) => { if (ev.target.closest('button')) return; drag = { x: ev.clientX, y: ev.clientY, x0: x, y0: y }; box.setPointerCapture(ev.pointerId); box.classList.add('grab'); });
      box.addEventListener('pointermove', (ev) => { if (!drag) return; x = drag.x0 + ev.clientX - drag.x; y = drag.y0 + ev.clientY - drag.y; apply(); });
      const end = () => { drag = null; box.classList.remove('grab'); };
      box.addEventListener('pointerup', end); box.addEventListener('pointercancel', end);
      img.addEventListener('load', fit);
      if ('ResizeObserver' in root) new root.ResizeObserver(() => { if (Math.abs(k - fitK) < 1e-9) fit(); }).observe(box);
      box.append(img);
      return { in: () => zoomAt(1.4, ...centre()), out: () => zoomAt(1 / 1.4, ...centre()), fit,
        actual: () => { const [cx, cy] = centre(); zoomAt(1 / k, cx, cy); } };
    }
    const tools = (z, extra) => h('div', { class: 'pv-tools qs-tools' }, h('button', { onclick: z.in, 'aria-label': tr('تكبير') }, '+'), h('button', { onclick: z.out, 'aria-label': tr('تصغير') }, '−'),
      h('button', { onclick: z.fit }, tr('ملاءمة')), h('button', { onclick: z.actual }, tr('الحجم الفعلي')), extra || null);
    function fullScreen(src, alt, title) {
      const back = document.activeElement;
      const box = h('div', { class: 'qs-pic qs-big' });
      const dlg = h('div', { class: 'pv', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
        h('div', { class: 'pv-box' }, h('header', { class: 'pv-hd' }, h('div', { class: 'pv-ttl' }, h('h2', {}, title), h('span', { class: 'muted' }, tr('اسحب للتحريك، والعجلة للتكبير.'))),
          h('button', { class: 'quiet', onclick: () => close() }, tr('إغلاق'))), box));
      const key = (ev) => { if (ev.key === 'Escape') close(); };
      const close = () => { dlg.remove(); document.removeEventListener('keydown', key); if (back && back.focus) back.focus(); };
      document.addEventListener('keydown', key);
      document.body.append(dlg);
      const z = zoomer(box, src, alt);
      box.append(tools(z));
    }

    let token = 0;
    async function show(k) {
      if (!cards.length) return;
      state.idx = Math.max(0, Math.min(k, cards.length - 1));
      const card = cards[state.idx];
      paintList(); paintSide(card);
      const my = ++token;
      const floorName = card.picture && card.picture.floor;
      let img = state.images.get(card.id);
      if (!img) {
        stage.replaceChildren(h('p', { class: 'muted pv-wait' }, tr('جارٍ تحميل الصورة…')));
        const r = await api.questionImage(projectId, runId, card.id);
        img = r && r.ok ? r.src : null;
        if (img) state.images.set(card.id, img);
      }
      if (my !== token) return;
      const alt = tr('صورة السؤال: المنطقة مكبّرة، والطابق كله صغيرًا في الزاوية العليا اليسرى');
      let pic = h('div', { class: 'pv-none' }, h('b', {}, tr('لا صورة لهذا السؤال.')));
      if (img) {
        pic = h('div', { class: 'qs-pic' });
        const z = zoomer(pic, img, alt);
        pic.append(tools(z, h('button', { onclick: () => fullScreen(img, alt, KIND_TITLE[card.kind] || '') }, tr('ملء الشاشة'))));
      }
      stage.replaceChildren(pic,
      h('p', { class: 'muted small pv-cap' }, tr('الصورة من خطوط المخطط نفسه: المنطقة مكبّرة وأرقام الغرف عليها، والطابق كله صغيرًا في الزاوية العليا اليسرى (المربع الأحمر مكان اللقطة).'),
        floorName ? ' ' + tr('الطابق {0}.', [floorName]) : ''));
    }

    C.view.className = 'qs-view';                 // the footer stays in view and the toasts sit above it
    C.view.append(h('div', { class: 'wrap qs-wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, crossing ? tr('أسئلة المرور بعد الرسم الأول') : tr('أسئلة قراءة الرسمة')),
        h('div', { class: 'meta' }, h('span', {}, p.name), h('span', {}, C.fmtDate(q.started)), q.bundle ? h('span', {}, tr('المحرّك {0}', [q.bundle.version])) : null)),
      h('span', { class: 'sp' }), h('button', { class: 'quiet', onclick: () => C.go('project', projectId) }, tr('العودة إلى المشروع'))),
      h('p', { class: 'sub' }, crossing ? tr('رُسم المسار الأول. هذه غرف بلا اسم يمرّ فيها الأنبوب: قل هل يجوز المرور فيها.') : tr('هذه ما لم يحسمه التطبيق من الرسمة وحدها. كل جواب يُحفظ فورًا، ويمكنك العودة إليه.')),
      top,
      cards.length ? h('div', { class: 'qs' }, list, h('section', { class: 'qs-main' }, stage, side)) : h('section', { class: 'panel' }, h('p', { class: 'calm' }, tr('لا أسئلة في هذا التشغيل.'))),
      foot));
    paintTop();
    if (cards.length) show(state.idx);
  }

  const api = { KIND_TITLE, ANSWER, cardState, subjectRows, counts, choices, offersAll };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGQuestions = Object.assign(api, { init(ctx) { C = ctx; }, view });
})(typeof window !== 'undefined' ? window : globalThis);
