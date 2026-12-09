"""قواعد محمد المعتمدة (أجوبة الأسئلة الـ19، 22 تشرين الثاني 2026).

كل رقم متوقَّع هنا مثال ورد في ملف الأسئلة أو خلية في أحد المصنّفات الأربعة.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import medgas as mg

F = mg.approved_flow


class ApprovedFlowTests(unittest.TestCase):
    def test_answers_reproduce_the_examples_of_the_question_file(self):
        cases = [
            ('ward', 'VAC', 16, 190),          # س1: جناح 16 سريراً، القسمة على 4
            ('treatment', 'VAC', 7, 70),       # س1: غرف العلاج على 8
            ('radiology', 'VAC', 2, 45),       # س1: الأشعة على 8
            ('critical', 'MA4', 5, 240),       # س2: 80 + 4×40
            ('recovery', 'MA4', 3, 45),        # س3: 40 + 2×2.5
            ('recovery', 'MA4', 4, 47.5),      # س3
            ('newborn', 'O2', 6, 17.5),        # س4
            ('newborn', 'MA4', 6, 240),        # س4
            ('newborn', 'VAC', 6, 90),
            ('ldr', 'O2', 4, 14.5),            # س5
            ('ldr', 'MA4', 3, 60),
            ('emergency', 'O2', 2, 101.5),     # س6: وحدتا إنعاش
            ('emergency', 'N2O', 2, 16.5),
            ('emergency', 'MA4', 2, 45),
            ('emergency', 'VAC', 2, 50),
            ('emergency', 'AGSS', 2, 162.5),
            ('theatre', 'CO2', 3, 60),         # س8
            ('theatre', 'CO2', 4, 70),         # س8
            ('theatre', 'O2', 3, 120), ('theatre', 'N2O', 2, 21), ('theatre', 'VAC', 2, 120),
            ('theatre', 'AGSS', 2, 260), ('nicu', 'MA4', 9, 360), ('nicu', 'O2', 9, 46),
            ('ward', 'O2', 23, 43), ('ward', 'MA4', 7, 35),
        ]
        for dept, gas, n, expected in cases:
            self.assertAlmostEqual(F(dept, gas, n), expected, msg=(dept, gas, n))
        self.assertEqual(F('ward', 'VAC', 0), 0)

    def test_surgical_air_rule(self):
        # س7 كما أُشّر في PDF: n الصالات التي يدخلها MA7، وعند 4 بالضبط القسمة على 2.
        self.assertEqual([F('theatre', 'MA7', n) for n in (1, 2, 3, 4, 5, 6)], [350, 525, 700, 875, 700, 787.5])
        self.assertEqual(F('theatre', 'SA7', 2), 525)
        self.assertFalse(mg.is_provisional('theatre', 'MA7'))                       # أكّده محمد في المتابعة
        self.assertFalse(mg.is_provisional('ward', 'VAC'))

    def test_every_choice_is_the_printed_htm_row_where_one_exists(self):
        """النمط: كل ما اختاره محمد في الصيغ المختلف عليها هو صف HTM 02-01 نفسه."""
        same = [
            ('ward', 'O2', 'inpatient.ward'), ('ward', 'MA4', 'inpatient.ward'), ('ward', 'VAC', 'inpatient.multiple_ward_units'),
            ('treatment', 'VAC', 'ae.treatment_room'), ('radiology', 'VAC', 'radiological'),
            ('critical', 'O2', 'critical_care'), ('critical', 'MA4', 'critical_care'), ('critical', 'VAC', 'critical_care'),
            ('recovery', 'O2', 'operating.post_anaesthesia_recovery'), ('recovery', 'MA4', 'operating.post_anaesthesia_recovery'),
            ('recovery', 'VAC', 'operating.post_anaesthesia_recovery'),
            ('newborn', 'O2', 'maternity.nursery'), ('newborn', 'MA4', 'maternity.scbu'),
            ('ldr', 'O2', 'maternity.ldrp_mother'), ('ldr', 'MA4', 'maternity.ldrp'), ('ldr', 'VAC', 'maternity.ldrp_mother'),
            ('emergency', 'O2', 'ae.resuscitation'), ('emergency', 'MA4', 'ae.resuscitation'),
            ('emergency', 'VAC', 'ae.resuscitation'), ('emergency', 'AGSS', 'ae.resuscitation'),
            ('theatre', 'O2', 'operating.operating_rooms'), ('theatre', 'N2O', 'operating'),
            ('theatre', 'MA4', 'operating.operating_rooms'), ('theatre', 'VAC', 'operating.suites'),
            ('theatre', 'AGSS', 'operating'),
        ]
        for dept, gas, key in same:
            for n in range(1, 13):
                self.assertAlmostEqual(F(dept, gas, n), mg.diversified_flow(gas, key, n), msg=(dept, gas, key, n))
        for n in (1, 2, 3):
            self.assertEqual(F('theatre', 'MA7', n), mg.diversified_flow('SA7', 'operating.lt4', n))
        for n in (5, 6, 8):
            self.assertEqual(F('theatre', 'MA7', n), mg.diversified_flow('SA7', 'operating.gt4', n))
        # الاستثناءات المعروفة عن المطبوع في HTM:
        self.assertEqual(mg.diversified_flow('N2O', 'ae.resuscitation', 2), 11.5)   # محمد يبدأ من 15: 16.5
        self.assertEqual(mg.diversified_flow('VAC', 'maternity.nursery', 6), 0)     # محمد: 90
        self.assertEqual(mg.diversified_flow('O2', 'radiological', 2), 12)          # المصنّفات: 11.5
        self.assertEqual(mg.load('flow_rules')['gases']['CO2']['rows'], [])         # HTM لا يطبع صيغة لـ CO2

    def test_unknown_inputs_are_refused(self):
        for args in (('ward', 'N2O', 2), ('kitchen', 'O2', 2), ('radiology', 'MA4', 1)):
            with self.assertRaises(KeyError):
                F(*args)
        for n in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                F('ward', 'O2', n)


class ApprovedPressureTests(unittest.TestCase):
    def test_limits_for_all_projects(self):
        project = mg.approved_project()
        seg = [(22, 8, 25)]
        self.assertEqual([mg.path_drop(g, seg, project=project)['allowed'] for g in ('O2', 'MA4', 'N2O', 'CO2', 'MA7', 'VAC')],
                         [3, 3, 3, 3, 5, 50])
        self.assertEqual(mg.path_drop('CO2', seg, project=project)['system'], '400kPa')
        self.assertEqual(mg.path_drop('VAC', seg, project=project)['unit'], 'mmHg')

    def test_row_length(self):
        self.assertAlmostEqual(mg.design_length(15.2, round_up=False), 16.72)       # س15: زيادة 10%
        self.assertEqual(mg.design_length(15.2), 17)                                # افتراض عمل: تقريب للأعلى
        self.assertEqual(mg.design_length(10), 11)                                  # 10×1.1 لا تصير 12
        self.assertEqual(mg.design_length(3.2), 4)                                  # 3.2 ← 4
        self.assertEqual(mg.design_length(10, floors_crossed=2), 21)                # س17: 5 م لكل طابق
        self.assertEqual(mg.design_length(0, floors_crossed=1), 5)
        self.assertAlmostEqual(mg.unit_drop('bedhead', 4.0), 2.5)                   # رأس السرير 1.5 م تحت منسوب 4.0 م
        self.assertAlmostEqual(mg.unit_drop('wall_outlet', 4.0), 3.1)
        self.assertEqual(mg.unit_drop('pendant', 4.0), 0)                           # س16: تقف الأنابيب فوق الـpendant
        self.assertAlmostEqual(mg.design_length(4, unit='bedhead', pipe_level_m=4.0, round_up=False), 6.9)
        self.assertEqual(mg.design_length(4, unit='bedhead'), 7)                    # المنسوب الافتراضي 4.0 م
        self.assertAlmostEqual(mg.unit_drop('bedhead'), 2.5)
        self.assertAlmostEqual(mg.unit_drop('bedhead', 3.5), 2.0)
        with self.assertRaises(ValueError):
            mg.unit_drop('bedhead', 1.0)
        with self.assertRaises(KeyError):
            mg.unit_drop('trolley', 4.0)

    def test_minimum_diameters_and_group_default(self):
        self.assertEqual([mg.minimum_diameter(g) for g in ('O2', 'N2O', 'MA4', 'CO2', 'MA7', 'VAC')], [12, 12, 12, 12, 15, 22])
        self.assertEqual(mg.approved_flow('theatre', 'CO2', 3), 60)
        self.assertEqual(mg.approved_flow('ward', 'VAC', 16), 190)

    def test_rules_are_fixed_and_take_no_project(self):
        """المبدأ الحاكم: القاعدة ثابتة لكل المشاريع، والخروج عنها يدوي بعد الاستخراج."""
        import inspect
        for f in (mg.approved_flow, mg.approved_rule, mg.design_length, mg.unit_drop, mg.minimum_diameter, mg.approved_project):
            self.assertFalse({'project', 'hospital', 'profile'} & set(inspect.signature(f).parameters), f.__name__)
        self.assertIn('principle', mg.approved_rules())
        self.assertEqual(mg.approved_flow('ward', 'VAC', 16), mg.approved_flow('ward', 'VAC', 16))

    def test_open_points_are_listed(self):
        rules = mg.approved_rules()
        self.assertEqual(rules['open'][0]['q'], '12')
        self.assertNotIn('working_assumptions', rules)
        self.assertEqual([i['q'] for i in rules['confirmed_follow_up']['items']], ['7', '15', '16', '6+9'])
        self.assertEqual(len(rules['open']), 1)
        self.assertEqual(rules['pressure']['unit_drop']['pipe_level_m'], 4.0)
        self.assertEqual(len(mg.departments()), 10)


if __name__ == '__main__':
    unittest.main()
