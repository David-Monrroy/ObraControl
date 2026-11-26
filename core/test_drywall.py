from decimal import Decimal
from fractions import Fraction

from django.test import TestCase
from django.urls import reverse

from .finishing import drywall_breakdown, precise_quantity, decimal_quantity
from .models import Activity, Consumption, Estimate, Material, Project, Space, Surface, SurfaceDeduction
from .services import summarize_materials


class DrywallTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra de cielo raso')
        self.space = Space.objects.create(project=self.project, name='Oficina')
        self.ceiling = Surface.objects.create(space=self.space, name='Techo', surface_type='ceiling',
            measurement_method='area', length=5, width=4)
        self.activity = Activity.objects.get(calculation_kind='drywall')
        self.url = reverse('core:estimate_new')

    def payload(self, **extra):
        return {'estimate-space': self.space.pk, 'estimate-surfaces': [self.ceiling.pk],
            'estimate-activity': self.activity.pk, 'finish-details': '{}', **extra}

    def create(self, **extra):
        response = self.client.post(self.url, self.payload(**extra))
        self.assertEqual(response.status_code, 302, response.context and
            (response.context['form'].errors, response.context['finishing_form'].errors))
        return Estimate.objects.latest('pk')

    def test_ceiling_automatically_selects_drywall_and_its_product(self):
        response = self.client.get(self.url, {'surface': self.ceiling.pk})
        self.assertEqual(response.context['form']['activity'].value(), self.activity.pk)
        form = response.context['finishing_form']
        self.assertEqual(form.kind, 'drywall')
        self.assertEqual(form.automatic_material, self.activity.material)
        self.assertEqual(form.automatic_material.unit, 'láminas')
        self.assertFalse(form.fields['rate'].required)
        self.assertFalse(form.fields['coats'].required)
        self.assertContains(response, '2,9768')

    def test_formula_uses_exact_sheet_area_for_whole_finite_and_periodic_results(self):
        for area, expected in [('2.9768', Fraction(1)), ('7.442', Fraction(5, 2)),
                ('20', Fraction(25000, 3721)), ('0.001', Fraction(5, 14884))]:
            with self.subTest(area=area):
                result = drywall_breakdown(Decimal(area), {})
                self.assertEqual(result['sheet_area'], Fraction('2.9768'))
                self.assertEqual(result['total'], expected)
                self.assertEqual(result['waste'], 0)
        self.assertEqual(precise_quantity(drywall_breakdown(Decimal('7.442'), {})['total']), '2,5')

    def test_save_uses_deductions_and_fixed_dimensions_with_no_extra_or_manual_parameters(self):
        SurfaceDeduction.objects.create(surface=self.ceiling, name='Abertura', width=1, height=2)
        estimate = self.create(**{'finish-details': '{"%s":{"sheet_width":"10","sheet_length":"10"}}' % self.ceiling.pk,
            'finish-rate': '99', 'finish-coats': '5', 'finish-material': Material.objects.get(name='Pintura').pk,
            'material-waste_percent': '99'})
        self.assertEqual(estimate.measured_quantity, Decimal(18))
        self.assertEqual(estimate.calculation_parameters, {'formula_version': 1,
            'sheet_width': '1.22', 'sheet_length': '2.44'})
        self.assertTrue(estimate.follows_space)
        line = estimate.materials.get()
        self.assertEqual(line.material, self.activity.material)
        self.assertEqual(line.estimated_quantity, Fraction(22500, 3721))
        self.assertEqual((line.rate, line.coats, line.waste_percent, line.package_size), (1, 1, 0, None))
        self.assertEqual(estimate.materials.count(), 1)

    def test_only_one_reviewed_ceiling_in_square_meters_can_use_drywall(self):
        for kind, unit, review in [('wall', 'm²', False), ('floor', 'm²', False),
                ('ceiling', 'm', False), ('ceiling', 'm²', True)]:
            with self.subTest(kind=kind, unit=unit, review=review):
                surface = Surface.objects.create(space=self.space, name=kind + unit, surface_type=kind,
                    measurement_method='manual', direct_quantity=10, quantity_unit=unit,
                    needs_measurement_review=review)
                response = self.client.post(self.url, self.payload(**{'estimate-surfaces': [surface.pk]}))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
        response = self.client.post(self.url, self.payload(**{'estimate-surfaces': [self.ceiling.pk, surface.pk]}))
        self.assertIn('surfaces', response.context['form'].errors)
        self.assertEqual(Estimate.objects.count(), 0)

    def test_detail_space_and_report_preserve_exact_quantity(self):
        estimate = self.create()
        line = estimate.materials.get()
        self.assertEqual(line.estimated_quantity, Fraction(25000, 3721))
        for route, args in [('estimate_detail', [estimate.pk]), ('space_detail', [self.space.pk]), ('report', [])]:
            with self.subTest(route=route):
                page = self.client.get(reverse('core:' + route, args=args))
                self.assertContains(page, decimal_quantity(Fraction(25000, 3721), 2))
                self.assertNotContains(page, '25000/3721')
                if route == 'estimate_detail':
                    self.assertNotContains(page, 'Adicional 5 %')
                    self.assertContains(page, '2,9768 m² por lámina')

    def test_consumption_and_totals_compare_fractions_without_rounding(self):
        estimate = self.create()
        line = estimate.materials.get()
        response = self.client.post(reverse('core:consumption_new', args=[line.pk]),
            {'quantity': '3.1234567891', 'date': '2026-11-13', 'notes': 'Primera entrega'})
        self.assertEqual(response.status_code, 302)
        line.refresh_from_db()
        actual = Fraction('3.1234567891')
        self.assertEqual(line.difference, actual - Fraction(25000, 3721))
        self.assertEqual(line.comparison_rows[0]['difference'], line.difference)
        second = self.create()
        rows = summarize_materials([line, second.materials.get()])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['estimated'], Fraction(50000, 3721))
        self.assertEqual(rows[0]['actual'], actual)
        self.assertEqual(rows[0]['difference'], actual - Fraction(50000, 3721))
        self.client.post(reverse('core:estimate_status', args=[estimate.pk]), {'status': 'completed'})
        page = self.client.get(reverse('core:estimate_detail', args=[estimate.pk]))
        self.assertContains(page, decimal_quantity(line.difference, 2))
        self.assertContains(page, '3,12')
        self.assertNotContains(page, '3,123')
        self.assertNotContains(page, '3,1234567891')
        self.assertEqual(self.client.get(reverse('core:report')).status_code, 200)

    def test_surface_recalculation_preserves_completed_estimates_and_sheet_dimensions(self):
        active = self.create()
        completed = self.create()
        completed.status = Estimate.COMPLETED
        completed.save(update_fields=['status'])
        data = {'name': self.ceiling.name, 'surface_type': 'ceiling', 'measurement_method': 'area',
            'length': '6', 'width': '4', 'floor_layout': 'single',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0'}
        url = reverse('core:surface_edit', args=[self.ceiling.pk])
        response = self.client.post(url, data)
        self.assertIn('confirm_recalculation', response.context['form'].errors)
        response = self.client.post(url, {**data, 'confirm_recalculation': 'on'})
        self.assertEqual(response.status_code, 302)
        active.refresh_from_db(); completed.refresh_from_db()
        self.assertEqual(active.measured_quantity, 24)
        self.assertEqual(completed.measured_quantity, 20)
        self.assertEqual(active.materials.get().estimated_quantity, Fraction(30000, 3721))
        self.assertEqual(completed.materials.get().estimated_quantity, Fraction(25000, 3721))
        response = self.client.post(url, {**data, 'surface_type': 'wall'})
        self.assertIn('surface_type', response.context['form'].errors)

    def test_edit_and_completed_history_keep_formula_and_product(self):
        estimate = self.create()
        line = estimate.materials.get()
        Consumption.objects.create(line=line, quantity=2, date='2026-11-13')
        other = Material.objects.create(name='Otra lámina', unit='láminas')
        self.activity.material = other
        self.activity.save(update_fields=['material'])
        url = reverse('core:estimate_edit', args=[estimate.pk])
        data = {'space': self.space.pk, 'surfaces': [self.ceiling.pk], 'notes': 'Revisado', 'finish-details': '{}'}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        line.refresh_from_db()
        self.assertNotEqual(line.material_id, other.pk)
        self.assertEqual(line.estimated_quantity, Fraction(25000, 3721))
        estimate.status = Estimate.COMPLETED
        estimate.save(update_fields=['status'])
        self.ceiling.length = 10
        self.ceiling.save(update_fields=['length'])
        self.assertEqual(self.client.post(url, data).status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.measured_quantity, 20)
        self.assertEqual(estimate.calculation_parameters['sheet_width'], '1.22')

    def test_decimal_display_truncates_to_three_places_without_ellipsis_or_rounding(self):
        for value, expected in [(Fraction(43750, 3721), '11,757'),
                (Fraction(-43750, 3721), '-11,757'), (Fraction(5, 2), '2,5'),
                (Fraction(1, 10**12), '0'), (Fraction(-1, 10**12), '0'), (Fraction(0), '0'),
                (Fraction(1, 3), '0,333'), (Fraction('1.9999'), '1,999'), (None, '')]:
            with self.subTest(value=value):
                self.assertEqual(decimal_quantity(value), expected)
