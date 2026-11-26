import json
from decimal import Decimal
from fractions import Fraction

from django.test import TestCase
from django.urls import reverse

from .finishing import material_breakdown, paint_equivalents, precise_quantity, decimal_quantity
from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface
from .services import summarize_materials


class WallFinishingTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Acabados del documento')
        self.space = Space.objects.create(project=self.project, name='Salón')
        self.wall = Surface.objects.create(space=self.space, name='Pared principal', surface_type='wall', width=7, height=5)
        self.small = Surface.objects.create(space=self.space, name='Pared pequeña', surface_type='wall', width=5, height=4)
        self.url = reverse('core:estimate_new')

    def payload(self, kind, surfaces=None, **extra):
        activity = Activity.objects.get(calculation_kind=kind)
        unit = {'mortar': 'kg', 'stucco': 'kg', 'painting': 'L', 'baseboard': 'm'}.get(kind)
        data = {'estimate-space': self.space.pk, 'estimate-surfaces': [s.pk for s in (surfaces or [self.wall])],
            'estimate-activity': activity.pk, 'finish-coats': '2', 'finish-rate': '1',
            'finish-package_size': '20', 'finish-details': '{}'}
        if unit: data['finish-material'] = Material.objects.filter(unit=unit).first().pk
        data.update(extra)
        return data

    def create(self, kind, surfaces=None, **extra):
        response = self.client.post(self.url, self.payload(kind, surfaces, **extra))
        self.assertEqual(response.status_code, 302, response.context and
            (response.context['form'].errors, response.context['finishing_form'].errors))
        return Estimate.objects.latest('pk')

    def test_removed_activity_is_absent_from_configuration_and_estimate_choices(self):
        from .finishing import KINDS, RULES
        self.assertNotIn('sanding', dict(KINDS))
        self.assertNotIn('sanding', RULES)
        self.assertFalse(Activity.objects.filter(name__iexact='Lijado de paredes').exists())
        self.assertFalse(Activity.objects.filter(calculation_kind='sanding').exists())
        response = self.client.get(self.url, {'surface': self.wall.pk})
        self.assertNotContains(response, 'Lijado de paredes')
        self.assertNotIn('sanding', response.context['finishing_rules'])

    def test_removal_migration_refuses_to_delete_existing_estimates(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        migration = import_module('core.migrations.0015_remove_wall_sanding')
        activity = Activity.objects.create(name='Lijado de paredes', calculation_kind='sanding',
            method='manual', quantity_unit='m²', allowed_surface_types=['wall'])
        estimate = Estimate.objects.create(space=self.space, surface=self.wall, activity=activity,
            method='manual', quantity_unit='m²', quantity_snapshot=35, calculation_kind='sanding')
        with self.assertRaisesMessage(RuntimeError, 'Existen estimaciones de lijado'):
            migration.remove_wall_sanding(apps, SimpleNamespace(connection=connection))
        self.assertTrue(Estimate.objects.filter(pk=estimate.pk).exists())
        self.assertTrue(Activity.objects.filter(pk=activity.pk).exists())

    def test_document_mortar_stucco_and_paint_examples(self):
        cases = [
            ('mortar', self.wall, '1', '2', '70', '3.5', '73.5', Decimal('3.675')),
            ('stucco', self.small, '0.8', '2', '32', '1.6', '33.6', Decimal('1.68')),
            ('painting', self.wall, '10', '2', '7', '0.35', '7.35', None),
        ]
        for kind, wall, rate, coats, base, waste, total, packages in cases:
            with self.subTest(kind=kind):
                estimate = self.create(kind, [wall], **{'finish-rate': rate, 'finish-coats': coats})
                line = estimate.materials.get()
                self.assertEqual(line.breakdown['base'], Decimal(base))
                self.assertEqual(line.breakdown['waste'], Decimal(waste))
                self.assertEqual(line.estimated_quantity, Decimal(total))
                self.assertEqual(line.breakdown['packages'], packages)
                self.assertEqual(line.waste_percent, Decimal('5'))
                self.assertEqual(wall.net_quantity, estimate.measured_quantity)
                self.assertEqual(self.client.get(reverse('core:estimate_detail', args=[estimate.pk])).status_code, 200)

    def test_scraping_full_and_multiple_partial_zones_are_independent(self):
        full = self.create('scraping')
        self.assertEqual(full.work_breakdown['total'], Decimal('36.75'))
        details = {str(self.small.pk): {'scope': 'partial', 'zones': [
            {'name': 'Franja baja', 'width': '2', 'height': '1'},
            {'name': 'Lateral', 'width': '1', 'height': '3'}]}}
        partial = self.create('scraping', [self.small], **{'finish-details': json.dumps(details)})
        self.assertEqual(partial.measured_quantity, Decimal('5'))
        self.assertEqual(partial.work_breakdown['waste'], Decimal('.25'))
        self.assertFalse(partial.follows_space)
        self.assertFalse(partial.materials.exists())
        self.assertEqual(self.small.net_quantity, Decimal('20'))
        self.assertContains(self.client.get(reverse('core:report')), 'Trabajo de raspado')
        self.assertNotContains(self.client.get(reverse('core:space_detail', args=[self.space.pk])), '<title>Salón<section')

    def test_baseboard_document_example_and_combined_fractional_quantities(self):
        walls = [Surface.objects.create(space=self.space, name=f'Tramo {i}', surface_type='wall', width=w, height=3)
                 for i, w in enumerate([4, 3, 4, 3])]
        details = {str(walls[0].pk): {'openings': [{'name': 'Puerta', 'width': '.90'}]}}
        for wall in walls:
            own_details = {str(wall.pk): details[str(wall.pk)]} if str(wall.pk) in details else {}
            self.create('baseboard', [wall], **{'finish-package_size': '2.40', 'finish-details': json.dumps(own_details)})
        estimates = Estimate.objects.filter(calculation_kind='baseboard')
        self.assertEqual(sum(e.measured_quantity for e in estimates), Decimal('13.1'))
        totals = summarize_materials(EstimateMaterial.objects.filter(estimate__in=estimates).select_related('estimate', 'material'))
        self.assertEqual(totals[0]['base'], Decimal('13.1'))
        self.assertEqual(totals[0]['estimated'], Decimal('13.755'))
        self.assertEqual(totals[0]['purchases'][0]['count'], Decimal('5.73125'))
        self.assertEqual(sum(line.breakdown['packages'] for line in EstimateMaterial.objects.filter(estimate__in=estimates)),
            totals[0]['purchases'][0]['count'])
        self.assertEqual(estimates.count(), 4)
        self.assertTrue(all(e.quantity_unit == 'm' for e in estimates))

    def test_ceiling_and_floor_are_not_allowed_even_with_forged_post(self):
        for surface_type in ['ceiling', 'floor']:
            wall = Surface.objects.create(space=self.space, name=surface_type, surface_type=surface_type, width=5, height=4)
            for kind in ['scraping', 'mortar', 'stucco', 'painting', 'baseboard']:
                response = self.client.post(self.url, self.payload(kind, [wall]))
                self.assertEqual(response.status_code, 200)
        self.assertEqual(Estimate.objects.count(), 0)

    def test_invalid_parameters_never_save_partial_estimates(self):
        invalid = [
            ('painting', {'finish-rate': '0'}), ('mortar', {'finish-package_size': '-1'}),
            ('stucco', {'finish-coats': '1.5'}),
            ('scraping', {'finish-details': json.dumps({str(self.wall.pk): {'scope': 'partial', 'zones': []}})}),
            ('scraping', {'finish-details': json.dumps({str(self.wall.pk): {'scope': 'partial', 'zones': [{'name': 'Fuera', 'width': 8, 'height': 1}]}})}),
            ('baseboard', {'finish-details': json.dumps({str(self.wall.pk): {'openings': [{'name': 'Exceso', 'width': 8}]}})}),
            ('painting', {'finish-details': json.dumps({'999999': {}})}),
            ('scraping', {'finish-details': '[]'}),
        ]
        for kind, extra in invalid:
            with self.subTest(kind=kind, extra=extra):
                response = self.client.post(self.url, self.payload(kind, [self.wall], **extra))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(Estimate.objects.count(), 0)
                self.assertEqual(EstimateMaterial.objects.count(), 0)

    def test_fixed_five_percent_cannot_be_overridden(self):
        estimate = self.create('painting', **{'finish-rate': '10', 'material-waste_percent': '0', 'finish-waste_percent': '99'})
        self.assertEqual(estimate.materials.get().estimated_quantity, Decimal('7.35'))

    def test_paint_presentation_sizes_and_fractional_quantities_are_exact(self):
        self.assertEqual(paint_equivalents(Decimal('3.785')), {'gallons': 1, 'buckets': Fraction(1, 5)})
        self.assertEqual(paint_equivalents(Decimal('18.925')), {'gallons': 5, 'buckets': 1})
        result = paint_equivalents(Decimal('7.35'))
        self.assertEqual(result, {'gallons': Fraction(1470, 757), 'buckets': Fraction(294, 757)})
        self.assertEqual(precise_quantity(result['gallons']), '1,941')
        self.assertEqual(precise_quantity(paint_equivalents(Decimal('3.785'))['buckets']), '0,2')

    def test_paint_equivalents_match_individual_space_and_report_before_rounding(self):
        for wall in (self.wall, self.small):
            self.create('painting', [wall], **{'finish-rate': '9'})
        lines = list(EstimateMaterial.objects.select_related('estimate', 'material'))
        for line in lines:
            exact = line.breakdown['exact_total']
            self.assertNotEqual(line.paint_equivalents, paint_equivalents(line.estimated_quantity))
            self.assertEqual(line.paint_equivalents, paint_equivalents(exact))
            response = self.client.get(reverse('core:estimate_detail', args=[line.estimate_id]))
            for key, label in [('gallons', 'galones'), ('buckets', 'cuñetes')]:
                self.assertContains(response, f'{decimal_quantity(line.paint_equivalents[key], 2)} {label}')
        totals = summarize_materials(lines)
        expected = paint_equivalents(Fraction(77, 6))
        self.assertEqual(totals[0]['paint_equivalents'], expected)
        response = self.client.get(reverse('core:space_detail', args=[self.space.pk]))
        self.assertContains(response, f'{decimal_quantity(expected["gallons"], 2)} galones')
        report = self.client.get(reverse('core:report'))
        for line in lines:
            self.assertContains(report, f'{decimal_quantity(line.paint_equivalents["gallons"], 2)} galones')

    def test_paint_equivalents_exclude_other_materials_and_legacy_calculations(self):
        paint = self.create('painting', **{'finish-rate': '10'}).materials.get()
        legacy = Estimate.objects.create(space=self.space, surface=self.wall, activity=paint.estimate.activity,
            method='manual', quantity_unit='m²', quantity_snapshot=35)
        old_line = EstimateMaterial.objects.create(estimate=legacy, material=paint.material, rate=10, coats=2, waste_percent=10)
        self.assertIsNone(old_line.paint_equivalents)
        self.assertEqual(old_line.estimated_quantity, Decimal('7.7'))
        self.create('stucco')
        self.create('scraping')
        totals = summarize_materials(EstimateMaterial.objects.select_related('estimate', 'material'))
        paint_total = next(t for t in totals if t['unit'] == 'L')
        self.assertEqual(paint_total['paint_equivalents'], paint.paint_equivalents)
        self.assertTrue(all(t['paint_equivalents'] is None for t in totals if t['unit'] != 'L'))

    def test_presentation_uses_exact_value_before_display_rounding(self):
        b = material_breakdown(Decimal('1'), 'consumption', Decimal('19.0477'), package_size=Decimal('20'))
        self.assertEqual(b['total'], Decimal('20.000'))
        self.assertEqual(b['packages'], Decimal('1.00000425'))
        self.assertEqual(precise_quantity(b['packages']), '1,00000425')

    def test_fractional_sacks_match_detail_space_and_report(self):
        for kind, wall, rate, expected in [('stucco', self.small, '.8', '1,68'), ('mortar', self.wall, '1', '3,67')]:
            with self.subTest(kind=kind):
                estimate = self.create(kind, [wall], **{'finish-rate': rate})
                line = estimate.materials.get()
                self.assertEqual(line.package_label, 'sacos')
                edit = self.client.get(reverse('core:estimate_edit', args=[estimate.pk]))
                self.assertEqual(edit.context['finishing_form'].fields['package_size'].label, 'Kilogramos por saco')
                self.assertContains(self.client.get(reverse('core:estimate_detail', args=[estimate.pk])), f'{expected} sacos')
                self.assertContains(self.client.get(reverse('core:space_detail', args=[self.space.pk])), f'{expected} sacos')
                self.assertContains(self.client.get(reverse('core:report')), f'{expected} sacos')

    def test_previously_saved_mortar_presentations_show_sacks_without_changing_history(self):
        old = self.create('mortar')
        line = old.materials.get()
        line.package_label = 'presentaciones'
        line.save(update_fields=['package_label'])
        old.status = Estimate.COMPLETED
        old.save(update_fields=['status'])
        Consumption.objects.create(line=line, quantity=2, date='2026-11-02')
        before = (line.estimated_quantity, line.breakdown['packages'], line.actual_quantity)
        new = self.create('mortar')
        for url in [reverse('core:estimate_detail', args=[old.pk]), reverse('core:report')]:
            self.assertContains(self.client.get(url), '3,67 sacos')
        totals = summarize_materials(EstimateMaterial.objects.select_related('estimate', 'material'))
        self.assertEqual(totals[0]['purchases'], [{'size': Decimal('20'), 'label': 'sacos', 'count': Decimal('7.35')}])
        self.assertContains(self.client.get(reverse('core:space_detail', args=[self.space.pk])), '7,35 sacos')
        line.refresh_from_db()
        self.assertEqual(line.package_label, 'presentaciones')
        self.assertEqual((line.estimated_quantity, line.breakdown['packages'], line.actual_quantity), before)
        self.assertEqual(new.materials.get().package_label, 'sacos')

    def test_periodic_quantities_calculate_exactly_and_show_truncated_decimals(self):
        first = material_breakdown(Decimal('1'), 'coverage', Decimal('9'), package_size=Decimal('1'))
        second = material_breakdown(Decimal('1'), 'coverage', Decimal('18'), package_size=Decimal('1'))
        self.assertEqual(first['packages'], Fraction(7, 60))
        self.assertEqual(precise_quantity(first['packages']), '0,116')
        total = first['packages'] + second['packages']
        self.assertEqual(total, Fraction(7, 40))
        self.assertEqual(precise_quantity(total), '0,175')

    def test_legacy_paint_calculation_remains_generic(self):
        estimate = Estimate.objects.create(space=self.space, surface=self.wall,
            activity=Activity.objects.get(calculation_kind='painting'), method='manual', quantity_unit='m²', quantity_snapshot=35)
        line = EstimateMaterial.objects.create(estimate=estimate, material=Material.objects.get(name='Pintura'), rate=10, coats=2, waste_percent=10)
        self.assertFalse(estimate.is_finishing)
        self.assertEqual(line.estimated_quantity, Decimal('7.7'))
        self.assertEqual(self.client.get(reverse('core:estimate_edit', args=[estimate.pk])).status_code, 200)

    def test_edit_preserves_consumption_and_completed_snapshots(self):
        estimate = self.create('painting', **{'finish-rate': '10'})
        line = estimate.materials.get()
        Consumption.objects.create(line=line, quantity=2, date='2026-11-02')
        data = {'space': self.space.pk, 'surfaces': [self.wall.pk], 'activity': estimate.activity_id,
                'finish-material': line.material_id, 'finish-rate': '5', 'finish-coats': '2', 'finish-details': '{}'}
        response = self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), data)
        self.assertEqual(response.status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.estimated_quantity, Decimal('14.7'))
        self.assertEqual(line.actual_quantity, Decimal('2'))
        estimate.status = Estimate.COMPLETED; estimate.save()
        data.update({'finish-rate': '999', 'notes': 'Solo observación'})
        self.assertEqual(self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), data).status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.rate, Decimal('5'))
        self.assertEqual(line.actual_quantity, Decimal('2'))

    def test_surface_changes_recalculate_length_not_area_and_protect_partial_zones(self):
        baseboard = self.create('baseboard', **{'finish-package_size': '2.4'})
        paint = self.create('painting', **{'finish-rate': '10'})
        paint.status = Estimate.COMPLETED; paint.save()
        data = {'name': self.wall.name, 'surface_type': 'wall', 'measurement_method': 'surface', 'width': '5', 'height': '7',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0'}
        url = reverse('core:surface_edit', args=[self.wall.pk])
        self.assertEqual(self.client.post(url, data).status_code, 200)  # Same area, different baseboard length.
        data['confirm_recalculation'] = 'on'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        baseboard.refresh_from_db(); paint.refresh_from_db()
        self.assertEqual(baseboard.measured_quantity, Decimal('5'))
        self.assertEqual(baseboard.calculation_parameters['length'], '5')
        self.assertEqual(paint.measured_quantity, Decimal('35'))
        self.create('scraping', [self.small], **{'finish-details': json.dumps({str(self.small.pk): {'scope': 'partial', 'zones': [
            {'name': 'Ancha', 'width': '5', 'height': '2'}]}})})
        data.update(name=self.small.name, width='4', height='4')
        self.assertEqual(self.client.post(reverse('core:surface_edit', args=[self.small.pk]), data).status_code, 200)
        self.small.refresh_from_db(); self.assertEqual(self.small.width, Decimal('5'))

    def test_product_cannot_be_detached_from_formula_and_active_wall_keeps_its_type(self):
        estimate = self.create('stucco', **{'finish-rate': '.8'})
        line = estimate.materials.get()
        self.client.post(reverse('core:delete', args=['linea', line.pk]))
        self.assertTrue(EstimateMaterial.objects.filter(pk=line.pk).exists())
        data = {'name': self.wall.name, 'surface_type': 'floor', 'measurement_method': 'surface', 'width': 7, 'height': 5,
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0'}
        response = self.client.post(reverse('core:surface_edit', args=[self.wall.pk]), data)
        self.assertEqual(response.status_code, 200)
        self.wall.refresh_from_db(); self.assertEqual(self.wall.surface_type, 'wall')

    def test_manual_area_requires_wall_length_for_baseboard(self):
        wall = Surface.objects.create(space=self.space, name='Medición manual', surface_type='wall',
            measurement_method='manual', direct_quantity=20, quantity_unit='m²')
        response = self.client.post(self.url, self.payload('baseboard', [wall]))
        self.assertEqual(response.status_code, 200)
        estimate = self.create('baseboard', [wall], **{'finish-details': json.dumps({str(wall.pk): {
            'length': '4', 'openings': [{'name': 'Puerta', 'width': '1'}]}})})
        self.assertEqual(estimate.measured_quantity, Decimal('3'))
        self.assertEqual(estimate.materials.get().estimated_quantity, Decimal('3.15'))

    def test_all_finishing_activities_assign_their_product_without_trusting_posted_material(self):
        legacy = Material.objects.get(name='Mortero')
        for kind, expected in [('mortar', 'Sika mortero'), ('stucco', 'Estuco'), ('painting', 'Pintura'), ('baseboard', 'Zócalo en PVC')]:
            with self.subTest(kind=kind):
                data = self.payload(kind)
                data.pop('finish-material')
                self.assertEqual(self.client.post(self.url, data).status_code, 302)
                self.assertEqual(Estimate.objects.latest('pk').materials.get().material.name, expected)
                estimate = self.create(kind, **{'finish-material': legacy.pk})
                self.assertEqual(estimate.materials.get().material.name, expected)

    def test_legacy_mortar_is_removed_from_new_options_but_saved_records_stay_editable(self):
        from .forms import EstimateMaterialForm
        legacy = Material.objects.get(name='Mortero')
        response = self.client.get(self.url)
        self.assertNotIn(legacy.pk, response.context['line_form'].fields['material'].queryset.values_list('pk', flat=True))
        self.assertNotIn(legacy.pk, [m['id'] for m in response.context['finishing_materials']])
        self.assertNotIn(legacy.pk, [m['id'] for m in response.context['materials_data']])
        estimate = Estimate.objects.create(space=self.space, surface=self.wall, activity=Activity.objects.get(name='Pañete de paredes'),
            method='manual', quantity_unit='m²', quantity_snapshot=35)
        line = EstimateMaterial.objects.create(estimate=estimate, material=legacy, rate=2)
        form = EstimateMaterialForm(instance=line)
        self.assertTrue(form.fields['material'].disabled)
        self.assertIn(legacy, form.fields['material'].queryset)
        self.assertTrue(Material.objects.filter(pk=legacy.pk).exists())

    def test_automatic_product_keeps_historical_consumptions_attached_to_their_product(self):
        legacy = Material.objects.get(name='Mortero')
        estimate = Estimate.objects.create(space=self.space, surface=self.wall,
            activity=Activity.objects.get(calculation_kind='mortar'), calculation_kind='mortar',
            method='manual', quantity_unit='m²', quantity_snapshot=35)
        line = EstimateMaterial.objects.create(estimate=estimate, material=legacy, rate_mode='consumption', rate=1,
            coats=2, waste_percent=5, package_size=20, package_label='presentaciones')
        Consumption.objects.create(line=line, quantity=2, date='2026-11-02')
        data = {'space': self.space.pk, 'surfaces': [self.wall.pk], 'activity': estimate.activity_id,
            'finish-material': Material.objects.get(name='Sika mortero').pk, 'finish-rate': '2', 'finish-coats': '2',
            'finish-package_size': '20', 'finish-details': '{}'}
        url = reverse('core:estimate_edit', args=[estimate.pk])
        response = self.client.get(url)
        self.assertTrue(response.context['finishing_form'].preserve_material)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.material_id, legacy.pk)
        self.assertEqual(line.actual_quantity, Decimal('2'))

    def test_missing_automatic_product_does_not_fall_back_to_another_product(self):
        Material.objects.get(name='Sika mortero').delete()
        response = self.client.post(self.url, self.payload('mortar'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('material', response.context['finishing_form'].errors)
        self.assertFalse(Estimate.objects.exists())
