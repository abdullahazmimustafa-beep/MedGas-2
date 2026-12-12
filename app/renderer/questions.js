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
    // engine 5.0, legend mode
    sheet_frame: tr('هل هذا الإطار إطار لوحة أم جزء من المبنى؟'),
    legend_block: tr('هل هذا البلوك أحد البلوكات القياسية؟'),
    unknown_block: tr('أيّ بلوك قياسي هذا؟'),
    floor_part: tr('هل المرسوم هنا جزء من الطابق؟'),
    drawn_pipes: tr('في هذه الرسمة أنابيب مرسومة. ماذا تريد؟'),
    corridors: tr('أيّ المناطق الملوّنة ممرات؟'),
    room_block: tr('أيّ بلوك قياسي يخدم هذه الغرف؟'),
    unit_capacity: tr('كم مريضًا تخدم الوحدة الواحدة؟'),
    unit_place: tr('هل توضع الوحدات كما في الصورة؟'),
    riser: tr('أين يخدم الصاعد هذا الطابق؟'),
    valve_box: tr('هل توضع صناديق الصمامات كما في الصورة؟'),
    // engine 5.1: asked again after routing (recovery)
    valve_box_place: tr('لم يصل الرسم إلى صندوق الصمامات هذا. أين يوضع؟'),
    room_door: tr('من أين تُدخَل هذه الغرفة من الممر؟'),
    branch_blocked: tr('لم يجد الأنبوب طريقًا إلى هذه الوحدة. أين الباب؟'),
    corridor_split: tr('ممرات هذا الطابق المؤكَّدة قطع منفصلة. كيف تتصل؟'),
  };
  const KIND_SHORT = { symbol_role: tr('رمز'), room_kind_label: tr('اسم غرفة'), room_kind_unnamed: tr('غرف بلا اسم'), crossing: tr('مرور الأنبوب'),
    sheet_frame: tr('إطار لوحة'), legend_block: tr('بلوك'), unknown_block: tr('بلوك غير قياسي'), drawn_pipes: tr('أنابيب مرسومة'), floor_part: tr('جزء من الطابق؟'), corridors: tr('ممرات الطابق'), room_block: tr('بلوك الغرف'), unit_capacity: tr('سعة الوحدة'),
    unit_place: tr('مواضع الوحدات'), riser: tr('الصاعد'), valve_box: tr('صناديق الصمامات'), valve_box_place: tr('صندوق لم يُوصل'), room_door: tr('مدخل الغرفة'), branch_blocked: tr('فرع بلا طريق'), corridor_split: tr('ممرات منفصلة') };
  // legend answers whose words depend on the card (the engine's values are English and the same on every drawing)
  const LEGEND_ANSWER = {
    corridors: { corridor: tr('ممر'), 'not corridor': tr('ليس ممرًا') },
    sheet_frame: { frame: tr('إطار لوحة'), building: tr('جزء من المبنى') },
    room_block: { none: tr('لا وحدة غاز طبي في هذه الغرف') },
    legend_block: { none: tr('ليس بلوكًا قياسيًا') },
    unknown_block: { none: tr('ليس عنصر غاز طبي'), plant: tr('محطة أو معدّة مصدر') },
    floor_part: { outside: tr('ليس جزءًا من الطابق (تفصيل بجانب اللوحة)'), floor: tr('جزء من الطابق') },
    drawn_pipes: { calculation_only: tr('احسب الأنابيب المرسومة فقط (زر «حساب فقط»)'), route_anew: tr('تجاهل الأنابيب المرسومة وارسم من جديد'), stop: tr('توقف') },
    unit_place: { accept: tr('ضعها'), skip: tr('لا تضعها') },
    valve_box: { accept: tr('ضعه'), skip: tr('لا تضعه') },
    riser: { none: tr('ولا واحدة منها: لا يُوصل هذا الطابق حتى يُحدَّد صاعده') },
    valve_box_place: { move: tr('انقله إلى أقرب نقطة من شبكة الممرات التي تصل إلى الصاعد (مبيّنة في الصورة)'), keep: tr('أبقِه مكانه، وأوصله أنا في مرحلة التعديل') },
    room_door: { edit_stage: tr('أقرّر مدخلها أنا في مرحلة التعديل') },
    branch_blocked: { edit_stage: tr('أوصلها أنا في مرحلة التعديل') },
    corridor_split: { edit_stage: tr('اترك صناديق الصمامات التي ليست على قطعة الصاعد لمرحلة التعديل') },
  };
  const LEGEND_DEFAULT = {
    sheet_frame: tr('إن لم تجب: يبقى الخط كما رُسم ويُذكر في القائمة.'),
    legend_block: tr('إن لم تجب: لا يُعدّ بلوكًا قياسيًا ويُذكر في القائمة.'),
    unknown_block: tr('إن لم تجب: لا يُقرأ وحدةً ويُذكر في القائمة أنه بلا جواب.'),
    drawn_pipes: tr('إن لم تجب: لا يُرسم شيء حتى تجيب.'),
    floor_part: tr('إن لم تجب: يبقى جزءًا من الطابق كما قُرئ ويُذكر في القائمة.'),
    corridors: tr('إن لم تجب: لا يُوصل هذا الطابق حتى تؤكَّد ممراته.'),
    room_block: tr('إن لم تجب: لا توضع وحدة في هذه الغرف وتُذكر في القائمة.'),
    unit_capacity: tr('إن لم تجب: لا توضع وحدات هذا النوع حتى تُعطى سعتها.'),
    unit_place: tr('إن لم تجب: لا توضع الوحدات وتُذكر في القائمة.'),
    riser: tr('إن لم تجب: لا يُوصل هذا الطابق؛ الصاعد لا يُخترع.'),
    valve_box: tr('إن لم تجب: لا يوضع الصندوق، وغرفه لا تُوصل وتُذكر في القائمة.'),
    valve_box_place: tr('إن لم تجب: تبقى غرف الصندوق بلا توصيل وتُذكر في القائمة.'),
    room_door: tr('إن لم تجب: تبقى وحدات الغرفة بلا توصيل وتُذكر في القائمة؛ تقرّر مدخلها في مرحلة التعديل.'),
    branch_blocked: tr('إن لم تجب: تبقى الوحدة بلا توصيل وتُذكر في القائمة؛ توصلها في مرحلة التعديل.'),
    corridor_split: tr('إن لم تجب: تبقى صناديق القطع الأخرى بلا توصيل وتُذكر في القائمة.'),
  };
  const PAGE = 25;                                  // at most this many cards on screen; the rest are counted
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
  function answerText(a, card) {
    const k = card && card.kind;
    // integ8 item 4: the move of a valve box says how far, and how many of its units still cannot reach it
    if (k === 'valve_box_place' && a.value === 'move' && typeof a.distance_m === 'number') {
      return tr('انقله {0} م إلى أقرب نقطة من شبكة الممرات التي تصل إلى الصاعد (مبيّنة في الصورة)', [a.distance_m.toFixed(1)])
        + (Number(a.unreachable) > 0 ? ' · ' + tr('{0} من {1} وحدات لا تصل إليه من هناك: لا يُنصح به', [a.unreachable, a.units]) : '');
    }
    if (k && LEGEND_ANSWER[k] && LEGEND_ANSWER[k][a.value]) return LEGEND_ANSWER[k][a.value];
    if (k === 'unit_capacity' && Number.isInteger(Number(a.value))) return trn(Number(a.value), ['مريض واحد لكل وحدة', 'مريضان لكل وحدة', '{0} مرضى لكل وحدة', '{0} مريضًا لكل وحدة']);
    // riser: the option's number on the picture (c0, c1 …) first, then the engine's words for the place
    if (k === 'riser' && /^c\d+$/.test(String(a.value)) && a.by === 'visual reading') return tr('النقطة {0} في الصورة · اقترحتها القراءة البصرية', [a.value]);
    if (k === 'riser' && /^c\d+$/.test(String(a.value)) && /main corridor network/.test(String(a.text || ''))) return tr('النقطة {0} في الصورة · أقرب نقطة من شبكة الممرات الرئيسية في الطابق', [a.value]);
    if (k === 'riser' && /^c\d+$/.test(String(a.value))) return tr('النقطة {0} في الصورة', [a.value]) + ' · ' + String(a.text || '').replace(/: the corridor point beside it$/, '');
    // engine 5.1, a room without a way in: Python's openings (o…) and the sides toward a corridor (s…), numbered on the picture
    if ((k === 'room_door' || k === 'branch_blocked') && /^o(-?\d+_-?\d+|\d+)$/.test(String(a.value))) return tr('النقطة {0} في الصورة: عبر الباب إلى الغرفة المجاورة ثم من بابها على الممر', [a.mark || a.value]);
    if ((k === 'room_door' || k === 'branch_blocked') && /^s(-?\d+_-?\d+|\d+)$/.test(String(a.value))) return tr('النقطة {0} في الصورة: باب في الجدار المواجه للممر هنا', [a.mark || a.value]);
    if ((k === 'branch_blocked' || k === 'room_door') && /^d(-?\d+_-?\d+|\d+)$/.test(String(a.value))) return tr('النقطة {0} في الصورة: هنا باب (فتحة وجدها التطبيق)', [a.mark || a.value]);
    // an unknown block's nearest standard blocks come first, each with how alike it is (the engine's ranking)
    if (k === 'unknown_block' && typeof a.similarity === 'number') return (a.text || String(a.value)) + ' · ' + tr('تشابه {0}%', [Math.round(a.similarity * 100)]);
    if (card && card.stage === 'legend') return a.text || String(a.value);
    return ANSWER[a.value] || a.text || a.value;
  }
  // One-round cards carry the Python default, which may differ from a visual proposal.
  // Older 5.2 bundles lack this field. Name their known pipe behavior without guessing other values.
  function defaultText(card, rows) {
    const pending = rows.filter((r) => r.saved === null);
    if (!pending.length) return '';
    if (card.kind === 'drawn_pipes') return tr('عند التخطي يتجاهل التطبيق الأنابيب المرسومة ويقترح شبكة جديدة. لحساب الأنابيب الحالية اختر «حساب فقط».');
    const values = card.one_round_default && card.one_round_default.answers;
    if (card.one_round_default && values == null && card.kind !== 'sheet_frame') return tr('لا يوجد افتراض مستقل لهذا السؤال. لن يُطبَّق الاقتراح البصري دون موافقتك.');
    const parts = [];
    for (const row of pending) {
      if (!values || !Object.prototype.hasOwnProperty.call(values, row.key)) continue;
      const value = values[row.key];
      const option = (card.answers || []).find((a) => a.value === value);
      const text = card.kind === 'riser' && value === 'g' ? tr('موضع صاعد تقديري يحسبه المحرّك')
        : option ? answerText(option, card) : String(value);
      parts.push(rows.length > 1 ? (row.subject.region || row.key) + ' — ' + text : text);
    }
    if (parts.length) return tr('الافتراض عند التخطي هو {0}', [parts.join(tr('، '))]);
    if (card.kind === 'sheet_frame') return LEGEND_DEFAULT.sheet_frame;
    return tr('إذا تخطّيت السؤال فسيستخدم التطبيق تقديره عند الإمكان ويُدرجه في سجل الافتراضات.');
  }

  const LEGEND_KINDS = Object.keys(LEGEND_ANSWER).concat(['unit_capacity']);
  // engine 5.2: the questions of the one round that are not on the page (Arabic number forms)
  const notAskedText = (n) => trn(n, ['سؤال واحد آخر لن يُسأل: يأخذ اقتراح التطبيق (مفترض).', 'سؤالان آخران لن يُسألا: يأخذان اقتراح التطبيق (مفترض).',
    '{0} أسئلة أخرى لن تُسأل: تأخذ اقتراح التطبيق (مفترض).', '{0} سؤالًا آخر لن يُسأل: يأخذ اقتراح التطبيق (مفترض).']);
  // the cards on screen: at most PAGE, never a card without options; the others are counted
  function visibleCards(cards, pageSize) {
    const withOptions = (cards || []).filter((c) => choices(c).length > 0);
    const n = Math.min(PAGE, Math.max(1, Math.trunc(Number(pageSize)) || PAGE));
    return { shown: withOptions.slice(0, n), rest: withOptions.length - Math.min(n, withOptions.length), withoutOptions: (cards || []).length - withOptions.length };
  }
  // the standard block a legend card is about for one subject (its own picture is shown beside the answers)
  function blockOf(card, row) {
    if (!card || !row) return null;
    if (card.kind === 'room_block') { const v = row.selected; return v && v !== 'none' ? String(v) : null; }
    if (card.kind === 'unit_capacity') return row.key;
    if (card.kind === 'unit_place' || card.kind === 'valve_box') return (row.subject && row.subject.block) || null;
    if (card.kind === 'legend_block') { const v = row.selected; return v && v !== 'none' ? String(v) : null; }
    if (card.kind === 'unknown_block') { const v = row.selected; return v && v !== 'none' && v !== 'plant' ? String(v) : null; }
    return null;
  }

  // ---------- pure parts ----------
  // The picture's own transform (engine: questions/<card id>.json, medgas-picture-transform/1.0): a pixel (px, py) from
  // the picture's top-left corner is the drawing point x = origin[0] + px * scale[0], y = origin[1] -/+ py * scale[1].
  const round6 = (v) => Math.round(v * 1e6) / 1e6;
  function pixelToDrawing(T, px, py) {
    if (!T || !Array.isArray(T.origin) || !Array.isArray(T.scale)) return null;
    const sy = T.flip_y === false ? 1 : -1;
    return [round6(T.origin[0] + px * T.scale[0]), round6(T.origin[1] + sy * py * T.scale[1])];
  }
  function drawingToPixel(T, x, y) {
    if (!T || !Array.isArray(T.origin) || !Array.isArray(T.scale)) return null;
    const sy = T.flip_y === false ? 1 : -1;
    return [round6((x - T.origin[0]) / T.scale[0]), round6((y - T.origin[1]) / (sy * T.scale[1]))];
  }
  // a click in window coordinates -> the picture's own pixel, from where the picture is drawn now (rect: its bounding
  // box on screen, whatever the zoom and pan); null outside the picture
  function clickPixel(rect, naturalW, naturalH, clientX, clientY) {
    if (!rect || !rect.width || !rect.height) return null;
    const px = (clientX - rect.left) * naturalW / rect.width, py = (clientY - rect.top) * naturalH / rect.height;
    if (px < 0 || py < 0 || px > naturalW || py > naturalH) return null;
    return [round6(px), round6(py)];
  }
  // The text of a point card: the filled areas of its picture are the floor's confirmed corridors, and a click is accepted
  // within the engine's tolerance of them (card.pick.tolerance_m, engine 5.0); an older card names no tolerance.
  function pickHint(card, clickable) {
    if (!clickable) return tr('لا يمكن النقر على هذه الصورة: لا تحويل محفوظ معها.');
    if (card && card.kind === 'corridor_split') return tr('القطع P1، P2… هي الممرات المؤكدة المنفصلة. انقر على الممر الذي يصل قطعة الصاعد بالقطع الأخرى، ثم «استعمل هذه النقطة»: تصير المنطقة تحت النقرة ممرًا. يمكنك النقر أكثر من مرة في جولات متتالية.');
    if (card && card.kind === 'branch_blocked') return tr('أو انقر على الجدار حيث الباب، ثم «استعمل هذه النقطة»: يُفتح باب بعرض 1 م هناك. الخط الأحمر المتقطّع هو الطريق المباشر الذي لم يجده الأنبوب.');
    if (card && card.kind === 'room_door') return tr('أو انقر على الجدار حيث الباب، ثم «استعمل هذه النقطة»: يُفتح باب بعرض 1 م هناك بين الغرفة والممر المؤكد.');
    if (card && card.kind === 'valve_box_place') return tr('أو انقر موضع الصندوق في ممر مؤكد (المساحات الملوّنة)، ثم «استعمل هذه النقطة». يُنقل إلى أقرب خلية من شبكة الممرات التي تصل إلى الصاعد، على بعد 3 م على الأكثر.');
    const tol = card && card.pick ? Number(card.pick.tolerance_m) : NaN;
    if (!(tol > 0)) return tr('انقر موضع الصاعد على الصورة، ثم «استعمل هذه النقطة». يُنقل إلى أقرب خلية ممر، ولا يُقبل في جدار أو خارج المبنى.');
    return tr('المساحات الملوّنة في الصورة هي الممرات المؤكدة. انقر موضع الصاعد داخلها أو على بعد {0} م منها على الأكثر، ثم «استعمل هذه النقطة». يُنقل إلى أقرب خلية ممر مؤكد، ولا يُقبل أبعد من ذلك أو في جدار أو خارج المبنى.', [String(Math.round(tol * 100) / 100)]);
  }
  // Engine 5.1: the engine's causes (English) in the engineer's language; an unknown sentence is shown as written.
  const CAUSES = [
    [/^riser point not on a passable cell/i, () => tr('نقطة الصاعد ليست على خلية ممر يمكن المرور فيها')],
    [/^the route finder found no passable corridor cell within (\d+) m of it/i, (m) => tr('لم يجد الرسم خلية ممر يمكن المرور فيها على بعد {0} م منها (جيب تغلقه الجدران، أو جدار)', [m[1]])],
    [/^AVSU point not passable/i, () => tr('نقطة صندوق الصمامات ليست على خلية ممر يمكن المرور فيها')],
    [/^no free cell for the AVSU/i, () => tr('لا خلية حرة لصندوق الصمامات')],
    [/^its point is not on a passable corridor cell/i, () => tr('نقطة صندوق الصمامات ليست على خلية ممر يمكن المرور فيها')],
    [/^no corridor route joins it to the riser/i, () => tr('لا مسار في الممرات المؤكدة يصل الصندوق بالصاعد (ممرات بينهما غير مؤكدة، أو جدار يغلقها)')],
    [/^no passable route/i, () => tr('لا مسار يمكن المرور فيه (تمنعه عناصر إنشائية أو حدود المبنى أو أماكن ممنوعة)')],
    [/^no door of the room was found/i, () => tr('لم يُعثر على باب للغرفة: تقرّر مدخلها في مرحلة التعديل')],
    [/^the room has no door onto a confirmed corridor(?: \(it opens only to (.*?)\))?/i, (m) => (m[1] ? tr('ليس للغرفة باب على ممر مؤكد (تُفتح فقط على {0}): تقرّر العبور في مرحلة التعديل', [m[1]]) : tr('ليس للغرفة باب على ممر مؤكد: تقرّر العبور في مرحلة التعديل'))],
    [/^no corridor door$/i, () => tr('ليس للغرفة باب على ممر مؤكد')],
    [/^no door found$/i, () => tr('لم يُعثر على باب للغرفة')],
    [/^no riser planned for this floor/i, () => tr('لا صاعد لهذا الطابق')],
    [/^the engineer decides the way into the room at the edit stage/i, () => tr('تقرّر مدخل الغرفة في مرحلة التعديل')],
    [/^corridor network split/i, () => tr('ممرات الطابق المؤكدة قطع منفصلة: لا تصل الصناديق بالصاعد')],
    [/^its valve box is kept where it is drawn/i, () => tr('صندوقها باقٍ حيث رُسم: توصله في مرحلة التعديل')],
  ];
  function causeText(reason) {
    const s = String(reason || '').trim().replace(/^(riser|avsu|backbone|branch|terminal): /i, '');
    for (const [re, f] of CAUSES) { const m = re.exec(s); if (m) return f(m); }
    return String(reason || '');
  }
  // A whole stop message of the engine ("No outlet could be routed ... Cause: ...") read for the engineer: the headline
  // and each floor's causes in his language; the engine's own text stays under it on the page.
  function stopCauses(msg) {
    const m = String(msg || '');
    const head = /No outlet could be routed \((\d+) of (\d+)/i.exec(m);
    if (!head) return '';
    const out = [tr('لم يُوصل أي مخرج ({0} من {1} مخرجًا مخطّطًا).', [head[1], head[2]])];
    for (const f of m.matchAll(/floor (\S+): none of its (\d+) planned outlet\(s\) is routed\. Cause: (.*?)(?=\. Answer|\. Each|$)/gi)) {
      const parts = f[3].split(/;\s*/).map((x) => { const n = /^(\d+) x (.*)$/.exec(x.trim()); return n ? tr('{0} × {1}', [n[1], causeText(n[2])]) : causeText(x.trim()); });
      out.push(tr('الطابق {0}: لم يُوصل أي من مخارجه ({1}). السبب: {2}', [f[1], f[2], parts.join('؛ ')]));
    }
    return out.join(' ');
  }
  // the visual reading's words on a subject or an option (the agent's evidence stays as it wrote it)
  // fix 2 revised: a corridor area that overlaps a region the engine reads as a room is shown with this warning and is
  // never pre-selected (the engineer's explicit choice)
  const warningText = (w) => { const m = /^overlaps a region read as a room \((.*)\)$/.exec(String(w || '')); return m ? tr('تتداخل مع منطقة قرأها التطبيق غرفةً ({0}): لا تُختار إلا باختيارك', [m[1]]) : String(w || ''); };
  // integ8 item 3: a room asked again shows its earlier answer and why it did not connect the room
  const previousText = (pv) => (!pv ? '' : tr('جوابك السابق ({0}) لم يُوصل الغرفة: {1}', [pv.answer === 'a clicked point' ? tr('نقرة على الصورة') : pv.answer, causeText(pv.why)])
    + (Number(pv.failed) >= 2 ? ' ' + tr('فشل جوابان: يبقى «مرحلة التعديل» أو نقرة أو وصف بكلماتك.') : ''));
  const visualNote = (v) => (v && v.by === 'visual reading' ? tr('اقترحتها القراءة البصرية') + (v.evidence ? ': ' + v.evidence : '') : '');
  const fmtPoint = (p) => (Array.isArray(p) ? Number(p[0]).toFixed(2) + ', ' + Number(p[1]).toFixed(2) : '');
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
    if (!p || !q || !q.ok) { C.toast(q && q.error === 'stale-questions' ? C.errText(q) : tr('تعذّر فتح الأسئلة: هذا التشغيل لا يحمل ملف أسئلة.'), true); return C.go('project', projectId); }
    const legend = q.stage === 'legend' || (q.questions && q.questions.stage === 'legend');
    const vis = legend ? visibleCards(q.questions.cards, q.questions.page_size) : { shown: q.questions.cards || [], rest: 0, withoutOptions: 0 };
    const cards = vis.shown;
    const crossing = q.stage === 'crossing';
    const legendPics = new Map();
    // the standard block's own picture (drawn from the engine's legend by the main process), beside the answers
    function blockPicture(name) {
      const slot = h('div', { class: 'qs-block-img' });
      const box = h('figure', { class: 'qs-block' }, slot, h('figcaption', { class: 'muted small', dir: 'ltr' }, tr('البلوك القياسي: {0}', [name])));
      const put = (src) => slot.replaceChildren(src ? h('img', { src, alt: tr('صورة البلوك القياسي {0}', [name]), draggable: 'false' }) : h('span', { class: 'muted small' }, tr('لا صورة لهذا البلوك.')));
      if (legendPics.has(name)) put(legendPics.get(name));
      else if (api.legendPicture) api.legendPicture(projectId, runId, name).then((r) => { const src = r && r.ok ? r.src : null; legendPics.set(name, src); put(src); }, () => put(null));
      return box;
    }
    // "another standard block": any terminal unit of the run's legend (the main process checks the name again)
    let blockList = null;
    function otherBlock(card, r) {
      const sel = h('select', { 'aria-label': tr('بلوك قياسي آخر'), onchange: (ev) => { if (ev.currentTarget.value) save(card, { action: 'set', values: { [r.key]: ev.currentTarget.value } }); } },
        h('option', { value: '' }, tr('— بلوك قياسي آخر من الدليل —')));
      const fill = (list) => { for (const b of list) if (!choices(card).some((a) => a.value === b.name)) sel.append(h('option', { value: b.name, selected: r.saved === b.name }, b.name + (b.gases && b.gases.length ? ' · ' + b.gases.join(' ') : ''))); };
      if (blockList) fill(blockList);
      else if (api.legendBlocks) api.legendBlocks(projectId, runId).then((x) => { blockList = x && x.ok ? x.blocks.filter((b) => b.role === 'terminal_unit') : []; fill(blockList); }, () => {});
      return h('label', { class: 'qs-other' }, h('span', { class: 'muted small' }, tr('أو بلوك آخر:')), sel);
    }
    const state = { idx: 0, choices: q.choices || {}, images: new Map(), transforms: new Map(), pending: null, marker: null };
    const first = cards.findIndex((c) => cardState(c, state.choices[c.id]) === 'open');
    state.idx = first >= 0 ? first : 0;

    const top = h('div', { class: 'qs-sum' });
    const list = h('nav', { class: 'qs-list', 'aria-label': tr('الأسئلة') });
    const stage = h('div', { class: 'qs-stage' });
    const side = h('div', { class: 'qs-side' });
    const foot = h('div', { class: 'next qs-foot' });
    const sm = q.questions.summary || {};

    const one = legend && q.questions.one_round ? q.questions.one_round : null;     // engine 5.2: the one page of questions
    let saving = Promise.resolve(), continuing = false;
    const failed = new Set();
    const paintTop = () => {
      const n = counts(cards, state.choices);
      top.replaceChildren(...[
        one ? h('span', { class: 'chip ok' }, tr('أُجيب {0} من {1}', [n.answered, n.cards])) : null,
        one && Number(one.assumed) > 0 ? h('span', { class: 'chip' }, notAskedText(Number(one.assumed))) : null,
        h('span', { class: 'chip' }, trn(n.cards, ['سؤال واحد', 'سؤالان', '{0} أسئلة', '{0} سؤالًا'])),
        h('span', { class: 'chip ok' }, tr('أُجيب: {0}', [n.answered])),
        h('span', { class: 'chip' + (n.open ? ' warn' : '') }, tr('بلا جواب: {0}', [n.open])),
        n.notSure ? h('span', { class: 'chip' }, tr('لست متأكدًا: {0}', [n.notSure])) : null,
        sm.without_suggestion !== undefined && !legend ? h('span', { class: 'chip' }, tr('بلا اقتراح من الوكيل: {0}', [sm.without_suggestion])) : null,
        vis.rest && !one ? h('span', { class: 'chip warn' }, tr('أسئلة أخرى بعد هذه: {0} (تظهر في الجولة التالية)', [vis.rest])) : null,
        vis.withoutOptions ? h('span', { class: 'chip' }, tr('بلا خيارات (في قائمة البنود): {0}', [vis.withoutOptions])) : null].filter(Boolean));
      foot.replaceChildren(h('div', { class: 'q' }, h('b', {}, n.open || n.notSure ? tr('ما لم تُجب عنه ({0}) يبقى على افتراضه.', [n.open + n.notSure]) : tr('أُجيب عن كل الأسئلة.')),
        h('span', {}, !one && q.continued ? tr('بدأ الرسم من هذه الأسئلة من قبل. «تابع» يرسم مرة أخرى بأجوبتك الحالية.') : one ? tr('جولة واحدة. يستخدم «تابع» إجاباتك ويُسجّل الافتراضات للأسئلة المتروكة. راجعها في مرحلة التعديل.') : legend ? tr('«تابع» يرسم بأجوبتك؛ قد تأتي بعدها أسئلة تعتمد عليها (الصاعد بعد الممرات، والصناديق بعد الوحدات).') : crossing ? tr('«تابع» يعيد الرسم بأجوبتك، ثم يكمل وحده حتى ملف التعديل.') : tr('«تابع» يرسم ويحسب بأجوبتك.'))),
        one && (n.open || n.notSure) ? h('button', { disabled: C.state.info.busy || continuing, onclick: cont }, tr('تخطَّ الباقي واستعمل الافتراضات')) : null,
        h('button', { class: 'primary', disabled: C.state.info.busy || continuing, onclick: cont }, tr('تابع')));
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

    // Serialize IPC writes. A delayed reply may update the count, but never a different card's controls.
    function save(card, choice) {
      if (continuing) return Promise.resolve(false);
      const note = choice.action === 'note';
      const key = card.id + (note ? '/note' : '/choice');
      const pending = state.pending;
      saving = saving.then(async () => {
        const r = await api.saveAnswer(projectId, runId, card.id, choice);
        if (!r || !r.ok) {
          failed.add(key);
          C.toast(r && r.error === 'stale-questions' ? C.errText(r) : tr('تعذّر حفظ الجواب: {0}', [(r && r.error) || '']), true);
          return false;
        }
        failed.delete(key);
        state.choices[card.id] = r.choice;
        paintTop(); paintList();
        if (!note && cards[state.idx] === card) {
          if (state.pending === pending) state.pending = null;
          placeMarker(card); paintSide(card);
        }
        return true;
      }).catch(() => { failed.add(key); C.toast(tr('تعذّر حفظ الإجابة. أعد المحاولة قبل المتابعة.'), true); return false; });
      return saving;
    }
    async function cont() {
      if (continuing) return;
      continuing = true;
      side.inert = true; list.inert = true;
      paintTop();
      await saving;
      const unlock = () => { continuing = false; side.inert = false; list.inert = false; paintTop(); };
      if (failed.size) {
        unlock();
        const index = cards.findIndex((c) => failed.has(c.id + '/choice') || failed.has(c.id + '/note'));
        if (index >= 0 && index !== state.idx) show(index);
        return C.toast(tr('تعذّر حفظ الإجابة. أعد المحاولة قبل المتابعة.'), true);
      }
      let r;
      try { r = await api.continueQuestions(projectId, runId); } catch (e) { r = null; }
      if (!r || !r.ok) { unlock(); return C.toast(C.errText(r), true); }
      C.go('run', { projectId, runId: r.runId, kind: 'draw' });
    }

    function subjectTitle(card, s) {
      const n = (v, f) => trn(Number(v) || 0, f);
      if (card.kind === 'corridors') return [h('b', { class: 'mono', dir: 'ltr' }, s.region || s.declared || s.key), s.label ? h('span', { class: 'muted', dir: 'auto' }, ' «' + s.label + '»') : null,
        s.declared ? h('small', { class: 'muted' }, ' · ' + tr('مساحة ممر ليست منطقة في القراءة (مخطّطة في الصورة)')) : null,
        s.warning ? h('p', { class: 'small warn', dir: 'auto' }, warningText(s.warning)) : null,
        s.refused ? h('p', { class: 'small warn', dir: 'auto' }, tr('جوابك السابق «ممر» لم يُستعمل: القراءة الحالية ترفضه'), h('span', { class: 'muted', dir: 'ltr' }, ' — ' + s.refused)) : null,
        s.area_m2 !== undefined ? h('small', { class: 'muted' }, ' · ' + tr('{0} م²', [Math.round(s.area_m2)])) : null,
        (s.evidence || []).length && !s.declared ? h('small', { class: 'muted', dir: 'ltr' }, ' · ' + s.evidence.join('; ')) : null,
        s.visual ? h('small', { class: 'qs-visual', dir: 'auto' }, ' · ', s.visual.kind === 'corridor' ? visualNote(s.visual) : tr('القراءة البصرية: {0}', [s.visual.kind]) + (s.visual.evidence ? ': ' + s.visual.evidence : '')) : null];
      if (card.kind === 'valve_box_place') return [h('b', { dir: 'ltr' }, s.block || s.key), h('small', { class: 'muted' }, ' · ' + n(s.units, ['وحدة واحدة', 'وحدتان', '{0} وحدات', '{0} وحدة'])),
        h('small', { class: 'muted', dir: 'auto' }, ' · ' + (s.rooms || []).slice(0, 4).join('، ')), h('p', { class: 'small warn', dir: 'auto' }, tr('السبب: {0}', [causeText(s.reason)]))];
      if (card.kind === 'corridor_split') return [h('b', { dir: 'auto' }, s.key), h('small', { class: 'muted' }, ' · ' + tr('{0} قطع؛ الصاعد على {1}', [(s.pieces || []).length, s.riser_piece || '?'])),
        h('p', { class: 'small warn', dir: 'auto' }, tr('صناديق على قطع أخرى: {0}', [(s.boxes_elsewhere || []).map((b) => b.box + (b.piece ? ' (' + b.piece + ')' : '')).join('، ')]))];
      if (card.kind === 'branch_blocked') return [h('b', { dir: 'auto' }, s.room || s.region || s.key), h('small', { class: 'muted', dir: 'ltr' }, ' · ' + [s.unit, s.box].filter(Boolean).join(' → ')),
        h('small', { class: 'muted' }, ' · ' + n(s.units, ['وحدة واحدة', 'وحدتان', '{0} وحدات', '{0} وحدة'])),
        h('p', { class: 'small warn', dir: 'auto' }, tr('السبب: {0}', [causeText(s.reason)]))];
      if (s.not_applied) return [h('b', { dir: 'auto' }, s.label || s.region || s.key), h('p', { class: 'small warn', dir: 'auto' }, tr('جوابك السابق لم يُستعمل'), h('span', { class: 'muted', dir: 'ltr' }, ' — ' + s.not_applied))];
      if (card.kind === 'room_door' && s.previous) return [h('b', { dir: 'auto' }, s.label || s.region || s.key), h('p', { class: 'small warn', dir: 'auto' }, previousText(s.previous))];
      if (card.kind === 'room_door') return [h('b', { dir: 'auto' }, s.label || s.region || s.key), h('small', { class: 'muted' }, ' · ' + n(s.units, ['وحدة واحدة', 'وحدتان', '{0} وحدات', '{0} وحدة'])),
        h('p', { class: 'small warn', dir: 'auto' }, tr('السبب: {0}', [causeText(s.state)])),
        (s.opens_to || []).length ? h('small', { class: 'muted', dir: 'auto' }, tr('تُفتح على: {0}', [s.opens_to.map((o) => o.label || o.region).join('، ')])) : null];
      if (card.kind === 'room_block') return [h('b', { dir: 'ltr' }, s.key), h('small', { class: 'muted' }, ' · ' + n(s.rooms, ['غرفة واحدة', 'غرفتان', '{0} غرف', '{0} غرفة'])),
        (s.labels || []).length ? h('small', { class: 'muted', dir: 'auto' }, ' · ' + s.labels.slice(0, 6).join('، ')) : null];
      if (card.kind === 'unit_capacity') return [h('b', { dir: 'ltr' }, s.key), h('small', { class: 'muted' }, ' · ' + n(s.rooms, ['غرفة واحدة', 'غرفتان', '{0} غرف', '{0} غرفة']) + ' · ' + tr('مواضع مرسومة: {0}', [s.positions_drawn || 0]))];
      if (card.kind === 'unit_place') return [h('b', { dir: 'ltr' }, (s.room_kind || '') + ' · ' + (s.block || '')), h('small', { class: 'muted' }, ' · ' + n(s.units, ['وحدة واحدة', 'وحدتان', '{0} وحدات', '{0} وحدة'])
        + (s.assumed ? ' · ' + tr('مفترضة: لا مواضع مرسومة') : ''))];
      if (card.kind === 'valve_box') return [h('b', { dir: 'ltr' }, s.block || s.key), h('small', { class: 'muted', dir: 'ltr' }, ' · ' + (s.gases || []).join(' ')),
        h('small', { class: 'muted', dir: 'auto' }, ' · ' + (s.rooms || []).slice(0, 4).join('، '))];
      if (card.kind === 'riser') return [h('b', { dir: 'auto' }, s.key), h('small', { class: 'muted' }, ' · ' + n(s.candidates, ['موضع مقترح واحد', 'موضعان مقترحان', '{0} مواضع مقترحة', '{0} موضعًا مقترحًا']))];
      if (card.kind === 'sheet_frame') return [h('span', { class: 'muted', dir: 'ltr' }, s.reason || s.key)];
      if (card.kind === 'legend_block') return [h('b', { class: 'mono', dir: 'ltr' }, s.key), h('small', { class: 'muted' }, ' · ' + n(s.inserts, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا'])),
        h('small', { class: 'muted', dir: 'ltr' }, ' · ' + (s.reason || ''))];
      if (card.kind === 'unknown_block') return [h('b', { class: 'mono', dir: 'ltr' }, s.key), h('small', { class: 'muted' }, ' · ' + n(s.inserts, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا'])),
        h('small', { class: 'muted', dir: 'ltr' }, ' · ' + (s.clues || []).join(', ')),
        (s.nearest || []).length ? h('small', { class: 'muted', dir: 'ltr' }, ' · ' + s.nearest[0].block + ': ' + s.nearest[0].reason) : null];
      if (card.kind === 'floor_part') return [h('b', { dir: 'auto' }, s.key.split('|')[0]), h('small', { class: 'muted' }, ' · ' + n(s.blocks, ['بلوك واحد', 'بلوكان', '{0} بلوكات', '{0} بلوكًا'])),
        h('small', { class: 'muted', dir: 'ltr' }, ' · ' + (s.reason || ''))];
      if (card.kind === 'drawn_pipes') return [h('b', {}, tr('{0} م من الأنابيب المرسومة', [s.length_m])), h('small', { class: 'muted', dir: 'ltr' }, ' · ' + Object.entries(s.by_gas || {}).map(([g, v]) => `${g === 'SA7' ? 'MA7' : g} ${v} m`).join(' · ')),
        h('small', { class: 'muted' }, ' · ' + tr('تصل إلى {0} من الوحدات المرسومة', [s.units_reached || 0]))];
      if (card.kind === 'symbol_role') return [h('span', { class: 'mono', dir: 'ltr' }, s.family || s.key), h('small', { class: 'muted' }, ' · ' + trn(s.positions || 0, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا']))];
      if (card.kind === 'room_kind_label') return [h('span', { dir: 'auto' }, '«' + (s.label || s.key) + '»'), h('small', { class: 'muted' }, ' · ' + trn(s.positions || 0, ['موضع واحد', 'موضعان', '{0} مواضع', '{0} موضعًا']))];
      return [h('b', { class: 'mono', dir: 'ltr' }, s.region || s.key), s.label ? h('span', { class: 'muted', dir: 'auto' }, ' «' + s.label + '»') : null];
    }
    const sugTag = () => h('span', { class: 'qs-sug' }, sugName(cards[state.idx]));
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
        }, answerText(a, card), r.suggested === a.value ? sugTag() : null))));
        if (reasonOf(card, r.key)) body.push(h('p', { class: 'muted small qs-why', dir: 'auto' }, tr('سبب الوكيل: '), reasonOf(card, r.key)));
        // engine 5.1: what the visual reading says, with its evidence (a proposal: nothing is used until you answer)
        if (card.visual) body.push(h('p', { class: 'small qs-visual', dir: 'auto' }, tr('القراءة البصرية: {0}', [card.visual.is]), card.visual.evidence ? h('span', { class: 'muted', dir: 'ltr' }, ' — ' + card.visual.evidence) : null));
        for (const a of opts) if (a.by === 'visual reading' && a.evidence) body.push(h('p', { class: 'small qs-visual', dir: 'auto' }, tr('النقطة {0}: ', [a.value]), visualNote(a)));
      } else {
        body.push(h('div', { class: 'qs-rows', role: 'table' }, h('div', { class: 'qs-row hd', role: 'row' }, h('span', { role: 'columnheader' }, card.kind === 'crossing' ? tr('الغرفة') : tr('الغرفة في الصورة')), h('span', { role: 'columnheader' }, tr('الجواب'))),
          rows.map((r) => {
            let ctl;
            if (opts.length <= 3) {
              ctl = h('div', { class: 'qs-seg' }, opts.map((a) => h('button', {
                class: ['qs-ans', 'sm', r.saved === a.value ? 'on' : '', r.saved === null && r.suggested === a.value ? 'pre' : ''].filter(Boolean).join(' '),
                'aria-pressed': r.saved === a.value ? 'true' : 'false', onclick: () => save(card, { action: 'set', values: { [r.key]: a.value } }),
              }, answerText(a, card))));
            } else {
              ctl = h('select', { class: r.saved === null && r.suggested !== null ? 'pre' : '', 'aria-label': tr('جواب الغرفة {0}', [r.subject.region || r.key]),
                // "not answered" takes the saved answer back, so the file and the screen agree
                onchange: (ev) => save(card, ev.currentTarget.value ? { action: 'set', values: { [r.key]: ev.currentTarget.value } } : { action: 'clear', keys: [r.key] }) },
              h('option', { value: '', selected: r.selected === null }, tr('— بلا جواب —')),
              opts.map((a) => h('option', { value: a.value, selected: r.selected === a.value }, answerText(a, card) + (r.suggested === a.value ? ' · ' + sugName(card) : ''))));
            }
            const why = reasonOf(card, r.key);
            return h('div', { class: 'qs-row' + (r.saved !== null ? ' saved' : ''), role: 'row' },
              h('span', { class: 'qs-who', role: 'cell' }, subjectTitle(card, r.subject)),
              h('span', { class: 'qs-ctl', role: 'cell' }, ctl, r.saved !== null ? [h('span', { class: 'qs-ok', 'aria-label': tr('محفوظ') }, '✓'),
                h('button', { class: 'quiet qs-unsure', title: tr('لست متأكدًا من هذه الغرفة: يُمسح جوابها وتبقى على افتراضها'), 'aria-label': tr('لست متأكدًا من الغرفة {0}', [r.subject.region || r.key]),
                  onclick: () => save(card, { action: 'not_sure', keys: [r.key] }) }, '؟')] : null),
              r.saved === null && r.suggested !== null ? h('span', { class: 'qs-sug qs-rowsug' }, sugName(card) + ': ' + answerText(choices(card).find((a) => a.value === r.suggested) || { value: r.suggested }, card)) : null,
              why ? h('span', { class: 'qs-why muted small', dir: 'auto', title: why }, tr('سبب الوكيل: '), why.slice(0, 160)) : null);
          })));
      }
      if (card.pick && card.pick.kind === 'point' && one) body.push(pickBlock(card, rows[0], choice));
      if (legend && blockOf(card, rows[0])) body.push(blockPicture(blockOf(card, rows[0])));
      if (card.kind === 'room_block' && one) body.push(otherBlock(card, rows[0]));
      const pending = rows.filter((r) => r.saved === null && r.suggested !== null).length;
      if (pending && !q.questions.one_round) body.push(h('p', { class: 'muted small' }, tr('الاقتراحات المعلّمة لم تُعتمد بعد: اعتمدها أو اختر غيرها.')));
      const note = h('textarea', { rows: 3, placeholder: card.stage === 'legend' ? tr('اكتب أو صِف بكلماتك إن لم يناسبك خيار (يُحفظ ويُعرض في «ما تعلّمه التطبيق»، ولا يُطبَّق تلقائيًا)') : tr('ملاحظة على هذا السؤال (تُحفظ مع الأجوبة)'), 'aria-label': tr('ملاحظة') });
      note.value = choice.note || '';
      note.addEventListener('change', () => save(card, { action: 'note', text: note.value }));
      const st = cardState(card, choice);
      side.replaceChildren(
        h('div', { class: 'qs-head' }, h('span', { class: 'qs-kind' }, KIND_SHORT[card.kind] || card.kind), h('h2', {}, KIND_TITLE[card.kind] || card.kind),
          h('span', { class: 'badge ' + (st === 'answered' ? 'ok' : st === 'open' ? 'warn' : '') }, STATE_NAME[st])),
        ...body,
        h('div', { class: 'row qs-acts' },
          offersAll(card) ? h('button', { class: 'primary', onclick: () => save(card, { action: 'all_as_suggested' }) },
            card.kind === 'corridors' ? tr('أكّد ممرات هذا الطابق كما اقتُرحت') : legend ? tr('اعتمد كما اقترح التطبيق') : tr('اعتمد الكل كما اقترح الوكيل')) : null,
          unsureButton(card, rows)),
        h('p', { class: 'muted small qs-def' }, q.questions.one_round ? defaultText(card, rows) : (legend ? LEGEND_DEFAULT[card.kind] : '') || DEFAULT[card.default && card.default.answer] || ''),
        h('label', { class: 'qs-note' }, h('span', {}, tr('ملاحظة')), note),
        h('div', { class: 'row qs-nav' },
          h('button', { disabled: state.idx === 0, onclick: () => show(state.idx - 1) }, tr('السابق')),
          h('span', { class: 'muted small' }, tr('{0} من {1}', [state.idx + 1, cards.length])),
          h('button', { disabled: state.idx >= cards.length - 1, onclick: () => show(state.idx + 1) }, tr('التالي'))));
    }

    // A card that takes a point (the riser): a click on the picture chooses it (marker), «use this point» saves it as
    // {action: 'point'}, «clear» takes it back. The numbered options and "none" stay.
    function pickBlock(card, r, choice) {
      const savedPt = (choice.points || {})[r.key] || null;
      const pend = state.pending && state.pending.card === card.id ? state.pending.point : null;
      const T = state.transforms.get(card.id);
      const rej = r.subject && r.subject.rejected;
      return h('div', { class: 'qs-pick' },
        h('p', { class: 'small' }, pickHint(card, !!T)),
        rej ? h('p', { class: 'small warn', dir: 'auto' }, tr('لم يقبل التطبيق النقطة السابقة: {0}', [causeText(rej.reason)])) : null,
        pend ? h('p', { class: 'small mono', dir: 'ltr' }, tr('النقطة المختارة (إحداثيات الرسم): {0}', [fmtPoint(pend)])) : null,
        !pend && savedPt ? h('p', { class: 'small mono', dir: 'ltr' }, tr('النقطة المحفوظة (إحداثيات الرسم): {0}', [fmtPoint(savedPt)])) : null,
        h('div', { class: 'row' },
          h('button', { class: 'primary', disabled: !pend, onclick: () => save(card, { action: 'point', key: r.key, point: pend }) }, tr('استعمل هذه النقطة')),
          h('button', { disabled: !pend && !savedPt, onclick: async () => {
            state.pending = null;
            if (savedPt) return save(card, { action: 'clear', keys: [r.key] });
            placeMarker(card); paintSide(card);
          } }, tr('امسح النقطة'))));
    }
    function placeMarker(card) {
      const m = state.marker;
      if (!m) return;
      const T = state.transforms.get(card.id);
      const ch = state.choices[card.id] || {};
      const key = card.subjects && card.subjects[0] && card.subjects[0].key;
      const pt = state.pending && state.pending.card === card.id ? state.pending.point : ((ch.points || {})[key] || null);
      const px = pt && T ? drawingToPixel(T, pt[0], pt[1]) : null;
      if (!px) { m.hidden = true; return; }
      m.hidden = false;
      m.style.cssText = `left: ${px[0]}px; top: ${px[1]}px`;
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
    // onPick(clientX, clientY, img): a click that did not move (a drag pans), on a picture that takes a point
    function zoomer(box, src, alt, onPick) {
      const img = h('img', { src, alt, draggable: 'false' });
      const layer = onPick ? h('div', { class: 'qs-layer' }, img) : img;
      let k = 1, x = 0, y = 0, fitK = 1, drag = null;
      const apply = () => { layer.style.transform = `translate(${x}px, ${y}px) scale(${k})`; if (onPick && layer.style.setProperty) layer.style.setProperty('--k', String(k)); };
      const fit = () => {
        const w = img.naturalWidth || 1, hh = img.naturalHeight || 1, bw = box.clientWidth || 1, bh = box.clientHeight || 1;
        fitK = Math.min(bw / w, bh / hh); k = fitK; x = (bw - w * k) / 2; y = (bh - hh * k) / 2; apply();
      };
      const zoomAt = (f, cx, cy) => { const nk = Math.min(fitK * 16, Math.max(fitK * 0.5, k * f)); x = cx - (cx - x) * (nk / k); y = cy - (cy - y) * (nk / k); k = nk; apply(); };
      const centre = () => [box.clientWidth / 2, box.clientHeight / 2];
      box.addEventListener('wheel', (ev) => { ev.preventDefault(); const r = box.getBoundingClientRect(); zoomAt(ev.deltaY > 0 ? 1 / 1.2 : 1.2, ev.clientX - r.left, ev.clientY - r.top); }, { passive: false });
      box.addEventListener('pointerdown', (ev) => { if (ev.target.closest && ev.target.closest('button')) return; drag = { x: ev.clientX, y: ev.clientY, x0: x, y0: y, moved: 0 }; box.setPointerCapture(ev.pointerId); box.classList.add('grab'); });
      box.addEventListener('pointermove', (ev) => { if (!drag) return; drag.moved = Math.max(drag.moved, Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y)); x = drag.x0 + ev.clientX - drag.x; y = drag.y0 + ev.clientY - drag.y; apply(); });
      const end = (ev) => {
        const d = drag; drag = null; box.classList.remove('grab');
        if (onPick && d && ev && ev.type === 'pointerup' && d.moved < 4 && Math.hypot(ev.clientX - d.x, ev.clientY - d.y) < 4) onPick(ev.clientX, ev.clientY, img);
      };
      box.addEventListener('pointerup', end); box.addEventListener('pointercancel', end);
      img.addEventListener('load', fit);
      if ('ResizeObserver' in root) new root.ResizeObserver(() => { if (Math.abs(k - fitK) < 1e-9) fit(); }).observe(box);
      box.append(layer);
      return { layer, in: () => zoomAt(1.4, ...centre()), out: () => zoomAt(1 / 1.4, ...centre()), fit,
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
      state.pending = null; state.marker = null;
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
        if (r && r.ok && r.transform) state.transforms.set(card.id, r.transform);
        if (my === token && card.pick) paintSide(card);
      }
      if (my !== token) return;
      const alt = tr('صورة السؤال: المنطقة مكبّرة، والطابق كله صغيرًا في الزاوية العليا اليسرى');
      let pic = h('div', { class: 'pv-none' }, h('b', {}, tr('لا صورة لهذا السؤال.')));
      if (img) {
        const T = card.pick && card.pick.kind === 'point' ? state.transforms.get(card.id) : null;
        pic = h('div', { class: 'qs-pic' + (T ? ' pick' : '') });
        state.marker = null;
        const z = zoomer(pic, img, alt, T ? (cx, cy, im) => {
          if (continuing || my !== token) return;
          const px = clickPixel(im.getBoundingClientRect(), im.naturalWidth || T.width_px, im.naturalHeight || T.height_px, cx, cy);
          if (!px) return;
          state.pending = { card: card.id, point: pixelToDrawing(T, px[0], px[1]) };
          placeMarker(card); paintSide(card);
        } : null);
        if (T) { state.marker = h('span', { class: 'qs-marker', 'aria-hidden': 'true' }); state.marker.hidden = true; z.layer.append(state.marker); placeMarker(card); }
        pic.append(tools(z, h('button', { onclick: () => fullScreen(img, alt, KIND_TITLE[card.kind] || '') }, tr('ملء الشاشة'))));
      }
      stage.replaceChildren(pic,
      h('p', { class: 'muted small pv-cap' }, tr('الصورة من خطوط المخطط نفسه: المنطقة مكبّرة وأرقام الغرف عليها، والطابق كله صغيرًا في الزاوية العليا اليسرى (المربع الأحمر مكان اللقطة).'),
        floorName ? ' ' + tr('الطابق {0}.', [floorName]) : ''));
    }

    C.view.className = 'qs-view';                 // the footer stays in view and the toasts sit above it
    C.view.append(h('div', { class: 'wrap qs-wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, legend ? tr('أسئلة الدليل') : crossing ? tr('أسئلة المرور بعد الرسم الأول') : tr('أسئلة قراءة الرسمة')),
        h('div', { class: 'meta' }, h('span', {}, p.name), h('span', {}, C.fmtDate(q.started)), q.bundle ? h('span', {}, tr('المحرّك {0}', [q.bundle.version])) : null)),
      h('span', { class: 'sp' }), h('button', { class: 'quiet', onclick: () => C.go('project', projectId) }, tr('العودة إلى المشروع'))),
      h('p', { class: 'sub' }, one ? tr('راجع الافتراض المعروض قبل تخطي أي سؤال. قد يختلف الافتراض عن الاقتراح المعلّم.') : legend ? tr('هذا ما لم يحسمه التطبيق في وضع الدليل: الممرات، والبلوكات القياسية في الغرف، والصاعد وصناديق الصمامات. لا يُعتمد اقتراح بلا جوابك.') : crossing ? tr('رُسم المسار الأول. هذه غرف بلا اسم يمرّ فيها الأنبوب: قل هل يجوز المرور فيها.') : tr('هذه ما لم يحسمه التطبيق من الرسمة وحدها. كل جواب يُحفظ فورًا، ويمكنك العودة إليه.')),
      top,
      cards.length ? h('div', { class: 'qs' }, list, h('section', { class: 'qs-main' }, stage, side)) : h('section', { class: 'panel' }, h('p', { class: 'calm' }, tr('لا أسئلة في هذا التشغيل.'))),
      foot));
    paintTop();
    if (cards.length) show(state.idx);
  }

  const sugName = (card) => { const by = card && card.suggestion && card.suggestion.by; return by === 'engine' ? tr('اقتراح التطبيق') : by === 'engine and visual reading' ? tr('اقتراح التطبيق والقراءة البصرية') : by === 'visual reading' ? tr('اقتراح القراءة البصرية') : tr('اقتراح الوكيل'); };
  const api = { notAskedText, KIND_TITLE, KIND_SHORT, ANSWER, LEGEND_DEFAULT, PAGE, cardState, subjectRows, counts, choices, offersAll, answerText, visibleCards, blockOf, pixelToDrawing, drawingToPixel, clickPixel, pickHint,
    sugName, causeText, stopCauses, visualNote, warningText, previousText };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGQuestions = Object.assign(api, { init(ctx) { C = ctx; }, view });
})(typeof window !== 'undefined' ? window : globalThis);
