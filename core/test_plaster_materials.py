from decimal import Decimal
from fractions import Fraction

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Activity, Consumption, PlasterConsumption, Estimate, EstimateMaterial, Project, Space, Surface
from .services import summarize_materials


class PlasterMaterialControlTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Control independiente de pañete')
        self.space = Space.objects.create(project=self.project, name='Oficina')
        self.wall = Surface.objects.create(space=self.space, name='Pared', surface_type='wall', width=5, height=2)
        self.activity = Activity.objects.get(name='Pañete de paredes')
        response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.space.pk, 'estimate-surfaces': [self.wall.pk],
            'estimate-activity': self.activity.pk, 'finish-thickness': '.015',
            'finish-yield_per_sack': '.08', 'finish-bucket_liters': '10', 'finish-details': '{}'})
        self.assertEqual(response.status_code, 302)
        self.estimate = Estimate.objects.latest('pk')
        self.line = self.estimate.materials.get()
        self.url = reverse('core:consumption_new', args=[self.line.pk])

    def register(self, cement='1.5', sand='7'):
        response = self.client.post(self.url, {'cement': cement, 'sand': sand, 'date': '2026-11-12', 'notes': 'Uso real'})
        self.assertEqual(response.status_code, 302)
        return PlasterConsumption.objects.latest('pk')

    def test_estimates_and_actuals_have_two_exact_independent_units(self):
        self.assertEqual([(r['unit'], r['estimated']) for r in self.line.comparison_rows],
            [('bultos', Fraction(Decimal('1.96875'))), ('latas', Fraction(Decimal('7.875')))])
        self.register()
        self.register('.5', '.5')
        rows = self.line.comparison_rows
        self.assertEqual(rows[0]['actual'], 2)
        self.assertEqual(rows[1]['actual'], Fraction(15, 2))
        self.assertEqual(rows[0]['difference'], Fraction(1, 32))
        self.assertEqual(rows[1]['difference'], Fraction(-3, 8))
        self.estimate.refresh_from_db()
        self.assertEqual(self.estimate.status, Estimate.IN_PROGRESS)
        totals = summarize_materials(EstimateMaterial.objects.filter(pk=self.line.pk))
        self.assertEqual({row['unit'] for row in totals}, {'bultos', 'latas'})
        self.assertEqual([row['actual'] for row in totals], [2, Fraction(15, 2)])
        self.assertFalse(Consumption.objects.exists())

    def test_invalid_values_do_not_create_partial_consumptions_or_change_status(self):
        for extra in [{'cement': '-1'}, {'sand': '-1'}, {'cement': 'NaN'}, {'sand': 'Infinity'},
            {'cement': ''}, {'sand': ''}, {'cement': '0', 'sand': '0'},
            {'sand': '.00000000001'}, {'cement': '100000000000000'}]:
            data = {'cement': '1', 'sand': '4', 'date': '2026-11-12', **extra}
            with self.subTest(extra=extra):
                response = self.client.post(self.url, data)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                self.assertFalse(PlasterConsumption.objects.exists())
                self.estimate.refresh_from_db()
                self.assertEqual(self.estimate.status, Estimate.PLANNED)
        self.register('0', '.0000000001')
        self.assertEqual(self.line.comparison_rows[1]['actual'], Fraction(1, 10000000000))

    def test_edit_and_confirmed_delete_replace_values_without_double_counting(self):
        entry = self.register()
        url = reverse('core:plaster_consumption_edit', args=[entry.pk])
        self.assertContains(self.client.get(url), 'Arena utilizada (latas)')
        response = self.client.post(url, {'cement': '1.75', 'sand': '6.125', 'date': '2026-11-12'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PlasterConsumption.objects.count(), 1)
        self.assertEqual([row['actual'] for row in self.line.comparison_rows], [Fraction(7, 4), Fraction(49, 8)])
        delete = reverse('core:delete', args=['consumo-panete', entry.pk])
        self.assertEqual(self.client.get(delete).status_code, 200)
        self.assertEqual(self.client.post(delete).status_code, 400)
        self.assertTrue(PlasterConsumption.objects.filter(pk=entry.pk).exists())
        self.assertEqual(self.client.post(delete, {'confirm_delete': 'yes'}).status_code, 302)
        self.assertTrue(all(row['actual'] == 0 for row in self.line.comparison_rows))

    def test_closed_activity_blocks_consumption_changes_until_reopened(self):
        entry = self.register()
        self.client.post(reverse('core:estimate_status', args=[self.estimate.pk]), {'status': 'completed'})
        edit = reverse('core:plaster_consumption_edit', args=[entry.pk])
        for url in (self.url, edit, reverse('core:delete', args=['consumo-panete', entry.pk])):
            self.assertEqual(self.client.post(url, {'cement': '99', 'sand': '99', 'date': '2026-11-12',
                'confirm_delete': 'yes'}).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.cement, Decimal('1.5'))
        self.assertEqual(PlasterConsumption.objects.count(), 1)
        self.client.post(reverse('core:estimate_status', args=[self.estimate.pk]), {'status': 'in_progress'})
        self.register('0', '.875')
        self.assertEqual(PlasterConsumption.objects.count(), 2)

    def test_detail_report_space_and_dashboard_compare_each_material(self):
        self.register('2', '7.5')
        self.client.post(reverse('core:estimate_status', args=[self.estimate.pk]), {'status': 'completed'})
        for name, args in [('estimate_detail', [self.estimate.pk]), ('space_detail', [self.space.pk]), ('report', [])]:
            page = self.client.get(reverse('core:' + name, args=args))
            self.assertContains(page, '1,96 bultos')
            self.assertContains(page, '7,87 latas')
            self.assertContains(page, '0,03 bultos')
            self.assertContains(page, '-0,37 latas')
            self.assertNotContains(page, 'Volumen de mortero')
            self.assertNotContains(page, '0,157 m³')
        self.assertEqual(self.client.get(reverse('core:dashboard')).context['over_count'], 1)

    def test_old_volume_history_is_preserved_and_never_inferred_as_ingredients(self):
        old = Consumption.objects.create(line=self.line, quantity='.1575', date='2026-11-08')
        self.assertTrue(all(row['actual'] == 0 for row in self.line.comparison_rows))
        page = self.client.get(reverse('core:estimate_detail', args=[self.estimate.pk]))
        self.assertContains(page, 'Ver consumos anteriores registrados en m³')
        self.assertContains(page, '0,157 m³')
        old.refresh_from_db()
        self.assertEqual(old.quantity, Decimal('.1575'))
        self.assertEqual(PlasterConsumption.objects.count(), 0)

    def test_deletion_counts_and_cascades_both_material_values(self):
        entry = self.register()
        url = reverse('core:delete', args=['superficie', self.wall.pk])
        impact = self.client.get(url, HTTP_ACCEPT='application/json').json()['impact']
        self.assertIn({'label': 'Registros de consumo', 'count': 1}, impact)
        self.client.post(url, {'confirm_delete': 'yes'})
        self.assertFalse(PlasterConsumption.objects.filter(pk=entry.pk).exists())

    def test_model_rejects_consumption_for_a_different_activity(self):
        self.estimate.calculation_kind = 'generic'
        self.estimate.save(update_fields=['calculation_kind'])
        record = PlasterConsumption(line=self.line, cement=1, sand=4, date='2026-11-12')
        with self.assertRaises(ValidationError):
            record.full_clean()
