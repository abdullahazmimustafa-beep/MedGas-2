// "Show the problem on the drawing": a panel over the project page with a cropped picture of the drawing the run used,
// a marker and a short label drawn by the app on top (can be hidden), where the picture sits on the floor and in the
// whole drawing, how to reach the same place in CAD, and what the problem does and what to review.
// The picture comes from runner/preview.py through the bridge (preview:show); it is real geometry, never generated.
'use strict';
(function () {
  let C = null;
  const gasName = (g) => (g === 'SA7' ? 'MA7' : g);
  const fmtN = (v) => (typeof v === 'number' ? (Math.abs(v) >= 1000 ? v.toFixed(1) : String(Math.round(v * 100) / 100)) : '');
  // label on the picture, the effect, and what to review, per kind of problem
  const TEXT = {
    legend_unknown_block: [tr('بلوك ليس في الدليل'), tr('يبدو من الغازات الطبية وليس من البلوكات القياسية: لا يُستعمل ولا يُهمل قبل جوابك.'), tr('أيّ بلوك قياسي هو؟ ستُسأل عنه مرة واحدة لكل الاسم في الخطوة التالية.')],
    legend_look_alike: [tr('يشبه بلوكًا قياسيًا'), tr('يشبه بلوكًا قياسيًا ولا يطابقه تمامًا: لا يُستعمل قبل جوابك.'), tr('هل هو ذلك البلوك القياسي؟ ستُسأل عنه مرة واحدة لكل الاسم في الخطوة التالية.')],
    no_zone: [tr('خارج حدود المناطق'), tr('استبعد التطبيق هذه الوحدة من الرسم لأنها تقع خارج كل مضلّعات MG-ZONE.'), tr('الوحدة أبعد من مسافة الإسناد (zone_snap_m)، أو قريبة من مجموعتين، أو يفصلها جدار عن أقرب مجموعة. حدّد المجموعة التي تخدمها، ثم عدّل حدود المجموعة وأعد الفحص.')],
    zone_overlap: [tr('داخل أكثر من منطقة'), tr('الوحدة داخل أكثر من مضلّع MG-ZONE، فلم تُرسم.'), tr('اجعل حدود المجموعتين لا تتداخل عند هذه الوحدة، ثم أعد الفحص.')],
    outside_floor: [tr('خارج حدود الطوابق'), tr('الوحدة خارج إطار كل الطوابق، فلم تدخل الرسم.'), tr('تأكد أنها مرسومة داخل إطار طابقها، أو أنها ليست مخرجًا (معدّات محطة مثلًا).')],
    unknown_block: [tr('بلوك غير معروف'), tr('بلوك على طبقة غاز باسم غير معروف وخارج كل مجموعة: أُهمل.'), tr('إن كان مخرجًا فأدخله في مجموعته وسمِّه باسم معروف؛ وإلا فلا إجراء.')],
    unit_on_other_floor: [tr('في غير طابق صندوقه'), tr('الوحدة في طابق غير طابق صندوق صماماتها، فلم تُرسم.'), tr('راجع حدود المجموعة والطابق، ثم أعد الفحص.')],
    extra_riser_circles: [tr('دوائر صاعد إضافية'), tr('دوائر صاعد خارج الصف الرئيسي لم تُستعمل.'), tr('إن كان هنا صاعد ثانٍ فالتطبيق لا يستعمله بعد؛ وإلا فاحذف الدوائر الزائدة.')],
    repeated_riser_gas: [tr('دائرة صاعد مكررة'), tr('أكثر من دائرة لنفس الغاز في صف الصاعد: استُعملت الأولى.'), tr('احذف الدائرة المكررة أو صحّح طبقتها.')],
    zone_assumed: [tr('أُسندت إلى أقرب مجموعة'), tr('الوحدة خارج كل مضلّعات MG-ZONE بمسافة قصيرة، وأقرب إلى مجموعة واحدة بوضوح، فرُسمت ضمنها.'), tr('تأكد أن هذه المجموعة تخدمها؛ وإلا فعدّل حدود المجموعة وأعد الفحص.')],
    layer_assumed: [tr('قُرئت من طبقة ليست طبقة غاز'), tr('البلوك داخل مجموعة على طبقة ليست طبقة غاز، وغازاته مكتوبة فيه، فقُرئ بها.'), tr('تأكد أنها مخرج فعلًا وأن غازاتها صحيحة؛ يمكنك نقلها إلى طبقة غاز.')],
    pressure: [tr('أسوأ مسار فوق الحد'), tr('الفقد الكلي حتى هذا المخرج يتجاوز الحد.'), tr('راجع أقطار المسار في «الحسابات»، ثم أعد الحساب.')],
    not_routed: [tr('مخرج غير موصول'), tr('لا أنبوب يصل هذا المخرج: ليس له فقد ضغط، وتدفقه لا يدخل في الأقطار.'), tr('صِله بيدك في ملف التعديل (أو بإكمال الوصل في الرسمة المعلَّمة)، ثم أعد الحساب.')],
    NEAR_MISS: [tr('فجوة لم تُغلق'), tr('نهاية خطك قريبة من الخط التالي ولا تلمسه، فلم يُحسب.'), tr('مدّ الخط حتى يلمس، واحفظ، ثم أعد الحساب.')],
    LOOP: [tr('حلقة مغلقة'), tr('خطوطك تشكّل حلقة، والشبكة يجب أن تكون شجرة.'), tr('اقطع الحلقة في موضع واحد، ثم أعد الحساب.')],
    NOT_JOINED_TO_RISER: [tr('خطوط منفصلة عن الصاعد'), tr('هذه الخطوط لا تتصل بالصاعد، فما عليها لا يُحسب.'), tr('صِلها بالشبكة، ثم أعد الحساب.')],
    GAP_JOINED: [tr('فجوة أُغلقت تلقائيًا'), tr('التطبيق وصل فجوة صغيرة بنفسه.'), tr('تأكد أن الوصل مقصود.')],
    DEAD_END: [tr('خط ينتهي بلا شيء'), tr('خط لا يحمل غازًا وحُذف من النتيجة.'), tr('احذفه أو صِله بمخرج.')],
    LOOSE_PIECE: [tr('خط منفصل'), tr('خط لا يغذي مخرجًا: أُهمل.'), tr('احذفه أو صِله.')],
    OUTLET_WITHOUT_PIPE: [tr('مخرج بلا أنبوب'), tr('المخرج خارج الحساب.'), tr('ارسم له خطًا من شبكته، ثم أعد الحساب.')],
  };
  const DEFAULT_TEXT = [tr('موضع المشكلة'), tr('هذا موضع العنصر الذي يذكره التنبيه.'), tr('راجع العنصر في هذا الموضع.')];
  const SOURCE = { input: tr('من مخطط الإدخال الذي فُحص'), draw: tr('من نتيجة الرسم والحساب'), recalc: tr('من نتيجة إعادة الحساب') };
  const CHECK_NAME = {
    handle_found: tr('العنصر موجود بمعرّفه في هذا الرسم'), single_element: tr('عنصر واحد فقط في هذا الموضع'), on_floor: tr('العنصر داخل الطابق المذكور'),
    target_in_frame: tr('العنصر كله داخل الصورة'), not_blank: tr('في الصورة خطوط من الرسم'), zone_in_frame: tr('حد مجموعة قريب ظاهر في الصورة'),
    outside_floor_frame: tr('الموضع خارج إطار الطابق'),
  };
  const REASON = { no_location: tr('لا يوجد لهذا البند موقع موثوق في بيانات المحرّك.'), no_index: tr('هذا التشغيل لا يملك نسخة المخطط اللازمة للمعاينة. أعد تشغيله بهذا الإصدار من التطبيق.'), error: tr('تعذّر إنشاء المعاينة.') };

  const NS = 'http://www.w3.org/2000/svg';
  const svgEl = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; };
  function parseSvg(text) {
    const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    const root = doc.documentElement;
    if (!root || root.nodeName !== 'svg') return null;
    return document.importNode(root, true);
  }
  async function copy(text) { try { await navigator.clipboard.writeText(text); C.toast(tr('نُسخ.')); } catch (e) { C.toast(tr('تعذّر النسخ.'), true); } }

  // Zoom and pan of one SVG by its viewBox. The marker is redrawn at a size readable at every zoom.
  function zoomable(svg, onChange) {
    const vb0 = svg.getAttribute('viewBox').split(/\s+/).map(Number);
    let vb = vb0.slice();
    const set = () => { svg.setAttribute('viewBox', vb.map((v) => +v.toFixed(3)).join(' ')); onChange(vb); };
    const at = (ev) => { const r = svg.getBoundingClientRect(); const s = Math.max(vb[2] / r.width, vb[3] / r.height); const ox = (r.width * s - vb[2]) / 2, oy = (r.height * s - vb[3]) / 2; return [vb[0] - ox + (ev.clientX - r.left) * s, vb[1] - oy + (ev.clientY - r.top) * s]; };
    const zoom = (k, cx, cy) => { const nw = Math.min(vb0[2] * 8, Math.max(vb0[2] / 40, vb[2] * k)); const kk = nw / vb[2]; vb = [cx - (cx - vb[0]) * kk, cy - (cy - vb[1]) * kk, vb[2] * kk, vb[3] * kk]; set(); };
    svg.addEventListener('wheel', (ev) => { ev.preventDefault(); const [x, y] = at(ev); zoom(ev.deltaY > 0 ? 1.18 : 1 / 1.18, x, y); }, { passive: false });
    let drag = null;
    svg.addEventListener('pointerdown', (ev) => { drag = { x: ev.clientX, y: ev.clientY, vb: vb.slice() }; svg.setPointerCapture(ev.pointerId); svg.classList.add('grab'); });
    svg.addEventListener('pointermove', (ev) => { if (!drag) return; const r = svg.getBoundingClientRect(); const s = Math.max(vb[2] / r.width, vb[3] / r.height); vb = [drag.vb[0] - (ev.clientX - drag.x) * s, drag.vb[1] - (ev.clientY - drag.y) * s, vb[2], vb[3]]; set(); });
    const end = () => { drag = null; svg.classList.remove('grab'); };
    svg.addEventListener('pointerup', end); svg.addEventListener('pointercancel', end);
    set();
    return { in: () => zoom(1 / 1.4, vb[0] + vb[2] / 2, vb[1] + vb[3] / 2), out: () => zoom(1.4, vb[0] + vb[2] / 2, vb[1] + vb[3] / 2), fit: () => { vb = vb0.slice(); set(); } };
  }

  // The marker over the picture: a box on the element, an arrow, and the label. y is flipped like the drawing group.
  function marker(svg, res, label, verified) {
    const g = svgEl('g', { class: 'mark' + (verified ? '' : ' unsure') });
    const [x0, y0, x1, y1] = res.target.bbox;
    const box = svgEl('rect', { class: 'mark-box' });
    const ring = svgEl('circle', { class: 'mark-ring' });
    const arrow = svgEl('path', { class: 'mark-arrow' });
    const tagBg = svgEl('rect', { class: 'mark-tag-bg', rx: '0' });
    const tag = svgEl('text', { class: 'mark-tag' });
    tag.textContent = label;
    g.append(ring, box, arrow, tagBg, tag);
    svg.append(g);
    const cx = (x0 + x1) / 2, cy = -(y0 + y1) / 2;
    return (vb) => {
      const r = svg.getBoundingClientRect();                   // a marker of the same size on screen at every zoom and window size
      const u = r.width > 0 && r.height > 0 ? Math.max(vb[2] / r.width, vb[3] / r.height) * 9 : vb[2] / 100;
      const pad = u * 0.6;
      box.setAttribute('x', x0 - pad); box.setAttribute('y', -y1 - pad); box.setAttribute('width', x1 - x0 + 2 * pad); box.setAttribute('height', y1 - y0 + 2 * pad);
      ring.setAttribute('cx', cx); ring.setAttribute('cy', cy); ring.setAttribute('r', Math.max((x1 - x0), (y1 - y0)) / 2 + u * 3);
      const fs = u * 2.6;
      const tx = cx, ty = -y1 - u * 9;
      tag.setAttribute('x', tx); tag.setAttribute('y', ty); tag.setAttribute('font-size', fs);
      let w = fs * label.length * 0.55;
      try { w = tag.getBBox().width || w; } catch (e) { /* not laid out yet */ }
      tagBg.setAttribute('x', tx - w / 2 - u); tagBg.setAttribute('y', ty - fs); tagBg.setAttribute('width', w + 2 * u); tagBg.setAttribute('height', fs * 1.45); tagBg.setAttribute('rx', u * 0.8);
      const head = -y1 - pad - u * 0.4;
      arrow.setAttribute('d', `M${tx} ${ty + fs * 0.5} L${cx} ${head} M${cx - u} ${head - u * 1.6} L${cx} ${head} L${cx + u} ${head - u * 1.6}`);
      [box, ring, arrow].forEach((e) => e.setAttribute('stroke-width', u * 0.35));
    };
  }

  function mapBox(text, cls) {
    const s = parseSvg(text);
    if (!s) return null;
    s.setAttribute('class', cls);
    return s;
  }

  // ---------- the panel ----------
  // opts: {projectId, runId, runLabel, source: 'input'|'draw'|'recalc', title, code, items: [{kind,id,floor,xy,gases,name}], index, unit}
  function open(opts) {
    const h = C.h;
    const back = document.activeElement;
    let idx = Math.max(0, Math.min(opts.index || 0, opts.items.length - 1));
    const stage = h('div', { class: 'pv-stage' }, h('p', { class: 'muted' }, tr('جارٍ رسم المقطع من المخطط…')));
    const side = h('div', { class: 'pv-side' });
    const head = h('header', { class: 'pv-hd' });
    const list = opts.items.length > 1 ? h('div', { class: 'pv-list', role: 'listbox', 'aria-label': tr('المواضع') }) : null;
    const dlg = h('div', { class: 'pv', role: 'dialog', 'aria-modal': 'true', 'aria-label': tr('وضّح المشكلة على المخطط') },
      h('div', { class: 'pv-box' }, head, h('div', { class: 'pv-body' }, stage, side), list));
    const close = () => { dlg.remove(); document.removeEventListener('keydown', key); if (back && back.focus) back.focus(); };
    const key = (ev) => { if (ev.key === 'Escape') close(); };
    document.addEventListener('keydown', key);
    dlg.addEventListener('click', (ev) => { if (ev.target === dlg) close(); });
    document.body.append(dlg);
    let token = 0;
    const show = async (i) => {
      idx = i;
      const it = opts.items[i];
      const t = it.text || TEXT[it.kind] || TEXT[opts.code] || DEFAULT_TEXT;
      head.replaceChildren(h('div', { class: 'pv-ttl' }, opts.phase ? h('span', { class: 'pv-phase' }, opts.phase) : null, h('h2', {}, it.title || opts.title), h('span', { class: 'muted' }, (SOURCE[opts.source] || '') + (opts.runLabel ? ' · ' + opts.runLabel : '')), h('small', { class: 'who' }, '⚙ ' + window.MGStages.who('preview'))),
        h('button', { class: 'quiet', onclick: close, 'aria-label': tr('إغلاق') }, tr('إغلاق')));
      if (list) list.replaceChildren(h('span', { class: 'muted small' }, opts.phase ? tr('{0} مشكلة: اختر واحدة', [opts.items.length]) : tr('{0} مواضع: اختر واحدًا', [opts.items.length])), ...opts.items.map((x, k) => h('button', { class: 'pv-li' + (k === i ? ' on' : '') + (x.textOnly ? ' txt' : ''), role: 'option', 'aria-selected': k === i ? 'true' : 'false', onclick: () => show(k) },
        h('span', { class: 'n' }, String(k + 1)), x.textOnly ? h('span', { class: 'tt' }, '✎ ' + String(x.title || '').slice(0, 34)) : [h('span', { class: 'tt' }, (TEXT[x.kind] || DEFAULT_TEXT)[0]), h('b', {}, x.floor || tr('بلا طابق')), h('span', { class: 'mono', dir: 'ltr' }, x.id || (x.xy ? x.xy.map(fmtN).join(', ') : ''))])));
      if (list) { const on = list.querySelector('.pv-li.on'); if (on) on.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
      stage.replaceChildren(h('p', { class: 'muted pv-wait' }, tr('جارٍ رسم المقطع من المخطط…')));
      side.replaceChildren();
      const my = ++token;
      if (it.textOnly) {                                                  // no place on the drawing: words only, never a picture
        stage.replaceChildren(h('div', { class: 'pv-text' }, h('span', { class: 'pv-kindtag' }, it.chip || ''), h('h3', {}, it.title || opts.title),
          it.detail ? h('p', { class: 'pv-detail' }, it.detail) : null,
          h('h4', {}, tr('الأثر')), h('p', {}, t[1]), h('h4', {}, tr('ما الذي تراجعه؟')), h('p', {}, t[2]),
          h('p', { class: 'muted small' }, tr('هذه المشكلة ليس لها موضع واحد على المخطط، فتُعرض كتابةً.'))));
        side.replaceChildren();
        side.hidden = true;
        return;
      }
      side.hidden = false;
      const res = await C.api.showPreview(opts.projectId, opts.runId, { kind: it.kind, id: it.id || null, floor: it.floor || null, xy: it.xy || null, gases: it.gases || [] });
      if (my !== token || !dlg.isConnected) return;                       // a later choice or a closed panel wins
      const facts = h('dl', { class: 'kv small pv-facts' },
        it.floor || (res && res.floor) ? [h('dt', {}, tr('الطابق')), h('dd', {}, (res && res.ok && res.floor ? [res.floor.id, res.floor.name].filter(Boolean).join(' · ') : it.floor) || '')] : null,
        it.id ? [h('dt', {}, tr('المعرّف في الرسم')), h('dd', {}, h('span', { class: 'mono', dir: 'ltr' }, it.id), ' ', window.MGDetails.copyBtn(it.id, tr('نسخ المعرّف')))] : null,
        it.name ? [h('dt', {}, tr('البلوك')), h('dd', { class: 'mono', dir: 'ltr' }, it.name)] : null,
        (it.gases || []).length ? [h('dt', {}, tr('الغازات')), h('dd', { class: 'mono', dir: 'ltr' }, it.gases.map(gasName).join(' '))] : null);
      const what = h('div', { class: 'pv-what' }, h('h3', {}, tr('الأثر')), h('p', {}, t[1]), h('h3', {}, tr('ما الذي تراجعه؟')), h('p', {}, t[2]));
      if (!res || !res.ok) {
        stage.replaceChildren(h('div', { class: 'pv-none' }, h('b', {}, tr('تعذّر عرض هذا الموضع على المخطط')), h('p', {}, REASON[(res && res.reason) || 'error'] || REASON.error),
          it.xy ? h('p', {}, tr('الإحداثيات من المحرّك: '), h('span', { class: 'mono', dir: 'ltr' }, it.xy.map(fmtN).join(', ') + ' (' + (opts.unit || '?') + ')')) : null));
        side.replaceChildren(facts, what);
        return;
      }
      const verified = !!res.verified;
      const svg = parseSvg(res.svg);
      if (!svg) { stage.replaceChildren(h('p', {}, REASON.error)); return; }
      svg.setAttribute('class', 'pv-svg');
      const redraw = marker(svg, res, t[0], verified);
      const z = zoomable(svg, redraw);
      const ro = new ResizeObserver(() => redraw(svg.getAttribute('viewBox').split(/\s+/).map(Number)));
      ro.observe(svg);
      const markOn = h('input', { type: 'checkbox', checked: true, id: 'pv-mark' });
      markOn.addEventListener('change', () => { svg.querySelector('.mark').style.display = markOn.checked ? '' : 'none'; });
      const status = verified
        ? h('div', { class: 'pv-status ok' }, res.located_by === 'handle' ? tr('الموضع مؤكَّد: العنصر وُجد بمعرّفه في هذا الرسم.') : tr('الموضع من إحداثيات المحرّك، وتحقّق التطبيق منه.'))
        : h('div', { class: 'pv-status warn' }, h('b', {}, tr('تعذّر التحقق من هذه المعاينة — لا تعتمد الموضع قبل مراجعته.')),
          h('ul', {}, res.checks.filter((c) => c.must && !c.ok).map((c) => h('li', {}, CHECK_NAME[c.id] || c.id, ': ', tr('لا')))));
      const inset = mapBox(res.floor_map, 'pv-inset-map');
      stage.replaceChildren(status, h('div', { class: 'pv-pic' }, svg,
        inset ? h('figure', { class: 'pv-inset', 'aria-label': tr('مكان اللقطة في الطابق {0}', [res.floor.id]) }, inset, h('figcaption', {}, tr('الطابق {0}', [res.floor.id]) + (res.floor.name ? ' · ' + res.floor.name : ''))) : null,
        h('div', { class: 'pv-tools' }, h('button', { onclick: z.in, 'aria-label': tr('تكبير') }, '+'), h('button', { onclick: z.out, 'aria-label': tr('تصغير') }, '−'), h('button', { onclick: z.fit }, tr('ملاءمة')),
          h('label', { class: 'pv-toggle' }, markOn, ' ', tr('العلامة')))),
        h('p', { class: 'muted small pv-cap' }, opts.project && opts.project.mode === 'legend'      // a legend project has no group polygons: its caption names none
          ? tr('مقطع {0} × {1} م من الطابق {2}. اسحب للتحريك، والعجلة للتكبير. الألوان: رمادي للمعماري، وألوان الغازات لما رُسم على طبقات الغاز.', [res.frame_m[0], res.frame_m[1], res.floor.id])
          : tr('مقطع {0} × {1} م من الطابق {2}. اسحب للتحريك، والعجلة للتكبير. الألوان: رمادي للمعماري، كهرماني متقطع لحدود MG-ZONE، وألوان الغازات للأنابيب.', [res.frame_m[0], res.frame_m[1], res.floor.id])));
      const cad = res.cad || {};
      const xyTxt = cad.centre ? cad.centre.map(fmtN).join(', ') : '';
      const drawingMap = mapBox(res.drawing_map, 'pv-map whole');
      const unsureNotes = res.checks.filter((c) => !c.must && !c.ok).map((c) => h('li', {}, CHECK_NAME[c.id] || c.id, c.id === 'zone_in_frame' && c.nearest_m ? tr(' (أقرب حد على بعد {0} م)', [c.nearest_m]) : ''));
      side.replaceChildren(
        h('section', {}, h('h3', {}, tr('أين هذا في المخطط؟')),
          h('div', { class: 'pv-maps one' }, h('figure', {}, drawingMap, h('figcaption', {}, tr('المخطط كله: الطابق المعني مظلَّل، والنقطة مكان اللقطة. مكانها داخل الطابق في أعلى يسار الصورة.'))))),
        h('section', {}, h('h3', {}, tr('اذهب إليه في CAD')),
          h('dl', { class: 'kv small' }, h('dt', {}, tr('المركز X, Y')), h('dd', {}, h('span', { class: 'mono', dir: 'ltr' }, xyTxt + ' (' + (opts.unit || '?') + ')'), ' ', window.MGDetails.copyBtn(xyTxt, tr('نسخ الإحداثيات'))),
            h('dt', {}, tr('أمر AutoCAD')), h('dd', {}, h('span', { class: 'mono', dir: 'ltr' }, cad.command || ''), ' ', window.MGDetails.copyBtn(cad.command || '', tr('نسخ الأمر')))),
          h('p', { class: 'muted small' }, tr('الصق الأمر في سطر الأوامر فيكبّر CAD على المكان نفسه.'))),
        facts, what,
        unsureNotes.length ? h('section', {}, h('h3', {}, tr('ملاحظات')), h('ul', { class: 'small' }, unsureNotes)) : null,
        h('p', { class: 'muted small' }, tr('المعاينة رسم من هندسة المخطط نفسه، لا صورة مولَّدة.') + (res.cached ? ' ' + tr('(محفوظة من فتح سابق)') : '')));
    };
    show(idx);
    return { close };
  }

  // Items with a place on the drawing, from one attention entry of a result. Kinds whose engine id is a CAD handle keep it.
  const HANDLE_KINDS = new Set(['legend_unknown_block', 'legend_look_alike', 'no_zone', 'zone_overlap', 'outside_floor', 'unknown_block', 'unit_on_other_floor', 'not_routed', 'excluded']);
  function itemsOf(a) {
    const out = [];
    const xyOk = (p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === 'number');
    const add = (kind, x) => { if (xyOk(x.xy) || (x.id && HANDLE_KINDS.has(kind))) out.push({ kind, id: HANDLE_KINDS.has(kind) ? (x.id || null) : null, floor: x.floor || null, xy: xyOk(x.xy) ? x.xy : null, gases: x.gases || [], name: x.name || x.block || null }); };
    if (a.units) a.units.forEach((u) => add(a.code === 'excluded' ? ((u.reasons || [])[0] || 'no_zone') : a.code, u));
    else if (a.where) a.where.forEach((w) => add(a.code, w));
    else if (a.item) add(a.code, a.item);
    else if (a.list) a.list.forEach((x) => { if (x.code) add(x.code, x); });
    return out;
  }

  window.MGViewer = { init(ctx) { C = ctx; }, open, itemsOf, TEXT };
})();
