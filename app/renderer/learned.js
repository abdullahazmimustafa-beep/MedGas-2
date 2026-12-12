// The page "What the app learned" (engine 5.0): the answers the legend runs stored with their case signature (learning
// store, engine docs/LEARNING_STORE.md). A stored answer is reused on another drawing only for exactly the same case;
// two different answers for one case make it DISPUTED (never applied) until the engineer settles it here. The page
// reads and writes the store only through the main process (learning:list / learning:settle / learning:delete).
'use strict';
(function (root) {
  const tr = (s, a) => (root.tr ? root.tr(s, a) : (a ? String(s).replace(/\{(\d+)\}/g, (m, i) => (a[i] === undefined ? '' : String(a[i]))) : String(s)));
  const KIND = { room_block: tr('بلوك نوع الغرفة'), unit_capacity: tr('سعة الوحدة'), unit_place: tr('مواضع الوحدات'), legend_block: tr('بلوك يشبه القياسي'), unknown_block: tr('بلوك غير قياسي'), description: tr('ما وصفتَه بكلماتك') };
  const STATE = { DESCRIBED: tr('وصف محفوظ فقط'), ACTIVE: tr('نشط'), DISPUTED: tr('متعارض') };
  let C = null;

  async function view() {
    const h = C.h, api = C.api;
    const body = h('div', { class: 'lr-body' });
    const paint = (rows) => {
      if (!rows.length) { body.replaceChildren(h('section', { class: 'panel' }, h('p', { class: 'calm' }, tr('لم يتعلّم التطبيق شيئًا بعد. أجوبتك في أسئلة الدليل (بلوك الغرف، سعة الوحدة، مواضع الوحدات) تُحفظ هنا بعد التشغيل التالي.')))); return; }
      const disputed = rows.filter((r) => r.state === 'DISPUTED').length;
      body.replaceChildren(
        h('div', { class: 'qs-sum' }, h('span', { class: 'chip' }, tr('مدخلات: {0}', [rows.length])), disputed ? h('span', { class: 'chip warn' }, tr('متعارضة: {0}', [disputed])) : null),
        h('section', { class: 'panel' }, h('table', { class: 'lr-table' },
          h('thead', {}, h('tr', {}, [tr('ما تعلّمه'), tr('النوع'), tr('الرسمة المصدر'), tr('التاريخ'), tr('مرات التطبيق'), tr('الحالة'), ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, rows.map((r) => row(r))))));
    };
    async function act(p) {
      const r = await p;
      if (!r || !r.ok) { C.toast(r && r.error === 'busy' ? tr('تشغيل يعمل الآن وقد يكتب في الذاكرة: انتظر انتهاءه.') : tr('تعذّر الحفظ: {0}', [(r && r.error) || '']), true); return; }
      paint(r.rows || []);
    }
    function row(r) {
      const del = h('button', { class: 'quiet', onclick: (ev) => {
        const b = ev.currentTarget;
        if (b.dataset.sure !== '1') { b.dataset.sure = '1'; b.classList.add('danger'); b.textContent = tr('تأكيد الحذف'); return; }
        act(api.learningDelete(r.id));
      } }, tr('احذف'));
      const settle = r.state === 'DISPUTED' ? h('div', { class: 'lr-settle' }, h('span', { class: 'muted small' }, tr('اختر الجواب الصحيح:')),
        r.answers.map((a) => h('button', { onclick: () => act(api.learningSettle(r.id, a)) }, tr('اعتمد: {0}', [String(a)])))) : null;
      // a row whose sentence another row also reads: what differs between them, and its answers with their drawings
      const same = !!(r.differs && r.differs.length);
      const diff = same ? h('div', { class: 'lr-differs small' }, tr('يختلف عن صف بالنص نفسه في: '), h('span', { dir: 'ltr', class: 'mono' }, r.differs.map((d) => `${d.key} = ${Array.isArray(d.value) ? d.value.join(', ') : String(d.value)}`).join(' · '))) : null;
      const from = (r.rows || []).length > 1 || same ? h('ul', { class: 'lr-rows muted small' }, r.rows.map((x) => h('li', { dir: 'ltr' }, `${x.answer} · ${x.source} · ${x.date}`))) : null;
      return h('tr', { class: r.state === 'DISPUTED' ? 'lr-disputed' : '' },
        h('td', { dir: 'ltr' }, r.text, diff, from), h('td', {}, KIND[r.kind] || r.kind), h('td', { dir: 'ltr', class: 'mono' }, r.source), h('td', { class: 'mono' }, r.date),
        h('td', { class: 'mono' }, String(r.times_applied)), h('td', {}, h('span', { class: 'badge ' + (r.state === 'DISPUTED' ? 'warn' : r.state === 'DESCRIBED' ? '' : 'ok') }, STATE[r.state] || r.state)),
        h('td', {}, settle, del));
    }
    C.view.append(h('div', { class: 'wrap' },
      h('header', { class: 'ph' }, h('div', {}, h('h1', {}, tr('ما تعلّمه التطبيق')))),
      h('p', { class: 'sub' }, tr('أجوبتك في أسئلة الدليل محفوظة مع الحالة التي بُنيت عليها. يُعاد استعمال الجواب في رسمة أخرى فقط إذا تطابقت الحالة تمامًا، ويُعلَّم «متعلَّم» في المخرجات. جوابان مختلفان للحالة نفسها يجعلانها «متعارضة»: لا تُطبَّق حتى تختار الجواب هنا. الممرات والصاعد وصناديق الصمامات وإطارات اللوحات لا تُحفظ: تُسأل في كل رسمة.')),
      body));
    const r = await api.learningList();
    if (!r || !r.ok) { body.replaceChildren(h('section', { class: 'panel' }, h('p', {}, tr('تعذّرت قراءة ذاكرة التطبيق: {0}', [(r && r.error) || ''])))); return; }
    paint(r.rows || []);
  }

  const api = { KIND, STATE };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGLearned = Object.assign(api, { init(ctx) { C = ctx; }, view });
})(typeof window !== 'undefined' ? window : globalThis);
