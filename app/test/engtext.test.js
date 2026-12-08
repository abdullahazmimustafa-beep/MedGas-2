'use strict';
// The engine writes its notes in English for the audit; the engineer reads them in plain Arabic, with names,
// gases and ids kept as they are. A note the reader does not know stays as written (never guessed).
const test = require('node:test');
const assert = require('node:assert');
const E = require('../renderer/engtext.js');

test('mixed departments become departments with counts and the one used', () => {
  const r = E.read("departments {'theatre': 2, 'treatment': 1, 'ward': 1}: flows use 'theatre' for the whole group; the engineer confirms");
  assert.deepStrictEqual(r.departments, [['theatre', 2], ['treatment', 1], ['ward', 1]]);
  assert.strictEqual(r.used, 'theatre');
  assert.strictEqual(E.text(r), 'الأقسام: عمليات 2، علاج 1، جناح 1. حُسب تدفق المجموعة كلها كأنها «عمليات».');
});
test('a gas the valve box does not list', () => {
  const r = E.read("the units of the group need AGSS, but valve box 'AVSU 4 GASES -2026' lists only O2, N2O, MA4, VAC: the pipe is drawn past the box; the engineer confirms how this gas is isolated");
  assert.strictEqual(E.text(r), 'وحدات المجموعة تحتاج ⁦AGSS⁩، وصندوق الصمامات ⁦AVSU 4 GASES -2026⁩ لا يذكر إلا ⁦O2, N2O, MA4, VAC⁩. رُسم الأنبوب مارًّا بجانب الصندوق؛ تأكد من طريقة عزل هذا الغاز.');
});
test('a theatre pendant gas without a riser', () => {
  const r = E.read("rule ENG-110 (engineer's theatre table: general surgery (speciality not named: default), either pendant (same outlets)) gives N2O,SA7,CO2, but no riser of that gas is marked on this floor: not routed (mark the riser, or name the theatre's speciality)");
  assert.strictEqual(E.text(r), 'حسب القاعدة ⁦ENG-110⁩ تحتاج غرفة العمليات ⁦N2O, MA7, CO2⁩، ولا صاعد لهذا الغاز في هذا الطابق، فلم تُرسم. حدّد الصاعد، أو اكتب تخصص غرفة العمليات.');
});
test('riser circles, plant groups, layers and units outside', () => {
  assert.strictEqual(E.text(E.read('3 riser circles outside the main row on this floor: not used (second shaft?)')), '3 دوائر صاعد خارج الصف الرئيسي في هذا الطابق لم تُستعمل (صاعد ثانٍ؟).');
  assert.strictEqual(E.text(E.read('more than one riser circle for AGSS in the row: the first is used')), 'أكثر من دائرة صاعد لغاز ⁦AGSS⁩ في الصف: استُعملت الأولى.');
  assert.strictEqual(E.text(E.read('another group of plant items: the source is taken at the largest group; the engineer confirms')), 'مجموعة أخرى من معدّات المحطة: أُخذ المصدر عند المجموعة الأكبر. تأكد من ذلك.');
  assert.strictEqual(E.text(E.read('terminal symbol on a non-gas layer')), 'رمز مخرج على طبقة ليست طبقة غاز.');
  assert.strictEqual(E.text(E.read('terminal outside every MG-ZONE group: not routed (the engineer assigns it)')), 'وحدة خارج كل مجموعات ⁦MG-ZONE⁩: لم تُرسم.');
});
test('rule measurements', () => {
  assert.strictEqual(E.text(E.read('36 FAIL, 0 UNVERIFIED of 36')), 'لم تتحقّق في 36 من 36.');
  assert.strictEqual(E.text(E.read('sets the minimum of 1 sections; hospital size is an ESTIMATE (1041 marked units outside theatres): set hospital_beds in the project file')),
    'حجم المستشفى تقدير (1041 وحدة خارج العمليات): أدخل عدد الأسرّة في المشروع.');
});
test('a note it does not know stays as the engine wrote it', () => {
  const r = E.read('something new the engine says');
  assert.strictEqual(r.kind, 'raw');
  assert.strictEqual(E.text(r), '⁦something new the engine says⁩');
});
test('in English the note is kept, departments made readable', () => {
  const r = E.read("departments {'ward': 19, 'nicu': 5}: flows use 'ward' for the whole group; the engineer confirms");
  assert.strictEqual(E.text(r, 'en'), 'Departments: ward 19, nicu 5. Flows of the whole group as “ward”.');
  assert.strictEqual(E.text(E.read('terminal symbol on a non-gas layer'), 'en'), 'terminal symbol on a non-gas layer');
});

test('the engine titles of decisions and of unrouted outlets read in Arabic; unknown titles stay as written', () => {
  assert.strictEqual(E.title('group gas not listed by its valve box'), 'غاز لا يذكره صندوق الصمامات');
  assert.strictEqual(E.title('connection point lies on another zone\'s pipe run'), 'نقطة الوصل على خط منطقة أخرى');
  assert.strictEqual(E.title('no passable route (blocked by structure, envelope or prohibited spaces)'), 'لا مسار ممكن: تسدّه الإنشاءات أو حدود المبنى أو غرف ممنوعة');
  assert.strictEqual(E.title('something new from the engine'), 'something new from the engine');
});

test('a mixed-departments note gives the table row: departments with counts, and what the app assumed', () => {
  const r = E.deptRow("departments {'theatre': 2, 'ward': 1}: flows use 'theatre' for the whole group; the engineer confirms");
  assert.deepStrictEqual(r, { departments: 'عمليات 2، جناح 1', assumed: 'حُسب تدفق المجموعة كلها كأنها «عمليات»' });
  assert.strictEqual(E.deptRow('something else'), null);
});

test('a rule-coverage note reads in Arabic', () => {
  assert.strictEqual(E.say('23 of 40 units with N2O outside the rule; 17 placed by unit type or in rooms without a readable name'),
    '23 من 40 وحدة فيها ⁦N2O⁩ خارج القاعدة؛ 17 منها حُدّدت من نوع الوحدة أو في غرف بلا اسم مقروء.');
});
