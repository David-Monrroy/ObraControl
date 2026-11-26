from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Activity, Consumption, Estimate, EstimateMaterial, Project, Space, Surface


class VinylFloorTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Piso vinílico de prueba')
        self.space = Space.objects.create(project=self.project, name='Sala')
        self.activity = Activity.objects.get(name='Piso vinílico')
        self.url = reverse('core:surface_new', args=[self.space.pk])

    def data(self, **extra):
        return {'name': 'Piso de la sala', 'surface_type': 'floor', 'measurement_method': 'area',
            'floor_layout': 'two', 'length': '4', 'width': '3', 'length_second': '2', 'width_second': '1.5',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0', **extra}

    def floor(self, **extra):
        response = self.client.post(self.url, self.data(**extra))
        self.assertEqual(response.status_code, 302, response.context and response.context['form'].errors)
        return self.space.surfaces.latest('pk')

    def legacy_estimate(self, surface):
        # These fixtures represent records saved before floors became measurements only.
        estimate = Estimate.objects.create(space=self.space, surface=surface, activity=self.activity,
            method='manual', quantity_unit='m²', quantity_snapshot=surface.net_quantity,
            calculation_kind='vinyl', calculation_parameters={'formula_version': 1,
                'floor_layout': surface.floor_layout, 'floor_parts': surface.floor_parts})
        EstimateMaterial.objects.create(estimate=estimate, material=self.activity.material,
            rate_mode='consumption', rate=1, coats=1, waste_percent=0)
        return estimate

    def test_legacy_activity_formula_still_matches_saved_floor_records(self):
        self.assertFalse(Activity.objects.filter(name='Enchape de piso').exists())
        self.assertEqual(self.activity.calculation_kind, 'vinyl')
        self.assertEqual(self.activity.material.name, 'Piso vinílico')
        self.assertEqual(self.activity.material.unit, 'm²')
        for surface_type, allowed in [('floor', True), ('wall', False), ('ceiling', False)]:
            surface = Surface(space=self.space, name=surface_type, surface_type=surface_type, width=3, height=4)
            self.assertEqual(self.activity.supports_surface(surface), allowed)

    def test_single_and_two_parts_use_saved_area_and_clear_unused_dimensions(self):
        single = self.floor(floor_layout='single')
        self.assertEqual(single.gross_quantity, Decimal('12'))
        self.assertIsNone(single.length_second)
        self.assertIsNone(single.width_second)
        split = self.floor(name='Dos partes')
        self.assertEqual(split.gross_quantity, Decimal('15'))
        self.assertEqual(len(split.floor_parts), 2)
        page = self.client.get(reverse('core:surface_edit', args=[split.pk]))
        self.assertEqual(page.context['form']['floor_layout'].value(), 'two')
        self.assertEqual(page.context['form']['width_second'].value(), Decimal('1.5'))
        response = self.client.post(reverse('core:surface_edit', args=[split.pk]), self.data(name='Dos partes', floor_layout='single'))
        self.assertEqual(response.status_code, 302)
        split.refresh_from_db()
        self.assertEqual(split.gross_quantity, Decimal('12'))
        self.assertIsNone(split.length_second)
        self.assertIsNone(split.width_second)

    def test_two_parts_and_deductions_show_area_without_an_activity(self):
        floor = self.floor(**{'deductions-TOTAL_FORMS': '1', 'deductions-0-name': 'Zona sin instalar',
            'deductions-0-width': '.5', 'deductions-0-height': '2'})
        self.assertEqual(floor.gross_quantity, Decimal('15'))
        self.assertEqual(floor.net_quantity, Decimal('14'))
        self.assertEqual(self.space.measurement_totals[0]['net'], Decimal('14'))
        self.assertEqual(Estimate.objects.count(), 0)
        self.assertEqual(EstimateMaterial.objects.count(), 0)
        page = self.client.get(reverse('core:space_detail', args=[self.space.pk]))
        self.assertContains(page, '14 m²')
        self.assertContains(page, 'Parte 2:')
        self.assertNotContains(page, '?surface=' + str(floor.pk))
        self.assertNotContains(page, 'Crear estimación')
        self.assertNotContains(page, 'Estimaciones individuales')
        self.assertNotContains(page, 'Estimación total del espacio')

    def test_invalid_parts_do_not_save_or_overwrite_a_surface(self):
        floor = self.floor()
        url = reverse('core:surface_edit', args=[floor.pk])
        for extra in [{'length_second': ''}, {'width_second': '0'}, {'length_second': '-1'},
            {'length_second': 'NaN'}, {'length_second': '10000000'}, {'width_second': '.1234'},
            {'surface_type': 'wall'}, {'floor_layout': 'invalid'}]:
            with self.subTest(extra=extra):
                response = self.client.post(url, self.data(**extra))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                floor.refresh_from_db()
                self.assertEqual(floor.gross_quantity, Decimal('15'))
                self.assertEqual(floor.length_second, 2)

    def test_partial_floor_updates_require_confirmation_and_keep_completed_history(self):
        floor = self.floor()
        active = self.legacy_estimate(floor)
        completed = self.legacy_estimate(floor)
        completed.status = Estimate.COMPLETED
        completed.save(update_fields=['status'])
        saved = dict(completed.calculation_parameters)
        line = active.materials.get()
        Consumption.objects.create(line=line, quantity=13, date='2026-11-13')
        url = reverse('core:surface_edit', args=[floor.pk])
        changed = self.data(length_second='4')
        response = self.client.post(url, changed)
        self.assertEqual(response.status_code, 200)
        self.assertIn('confirm_recalculation', response.context['form'].errors)
        floor.refresh_from_db()
        self.assertEqual(floor.gross_quantity, 15)
        changed['confirm_recalculation'] = 'on'
        self.assertEqual(self.client.post(url, changed).status_code, 302)
        active.refresh_from_db(); completed.refresh_from_db()
        self.assertEqual(active.measured_quantity, 18)
        self.assertEqual(active.materials.get().estimated_quantity, 18)
        self.assertEqual(active.materials.get().actual_quantity, 13)
        self.assertEqual(completed.measured_quantity, 15)
        self.assertEqual(completed.calculation_parameters, saved)
        self.assertEqual(self.space.measurement_totals[0]['net'], 18)
        # New dimensions can have the same total area; keep the current formula's
        # dimensions in sync while retaining the completed estimate's snapshot.
        same_area = self.data(length='3.5', length_second='5', confirm_recalculation='on')
        self.assertEqual(self.client.post(url, same_area).status_code, 302)
        active.refresh_from_db(); completed.refresh_from_db()
        self.assertEqual(active.measured_quantity, 18)
        self.assertEqual(Decimal(active.calculation_parameters['floor_parts'][0]['length']), Decimal('3.5'))
        self.assertEqual(completed.calculation_parameters, saved)
        wrong_type = self.data(surface_type='wall', floor_layout='single', confirm_recalculation='on')
        self.assertEqual(self.client.post(url, wrong_type).status_code, 200)
        floor.refresh_from_db()
        self.assertEqual(floor.surface_type, 'floor')

    def test_legacy_measurement_and_consumption_remain_in_reports(self):
        floor = self.floor(floor_layout='single')
        estimate = self.legacy_estimate(floor)
        line = estimate.materials.get()
        self.assertEqual(self.client.post(reverse('core:consumption_new', args=[line.pk]), {
            'quantity': '13.5', 'date': '2026-11-13'}).status_code, 302)
        self.client.post(reverse('core:estimate_status', args=[estimate.pk]), {'status': 'completed'})
        self.assertEqual(line.difference, Decimal('1.5'))
        page = self.client.get(reverse('core:report'))
        self.assertContains(page, 'Piso vinílico')
        self.assertContains(page, '13,5 m²')

    def test_floor_links_open_measurements_and_forged_new_estimates_are_rejected(self):
        floor = self.floor()
        self.assertRedirects(self.client.get(reverse('core:estimate_new'), {'surface': floor.pk}),
            reverse('core:space_detail', args=[self.space.pk]))
        page = self.client.get(reverse('core:estimate_new'))
        self.assertContains(page, 'Consulta el área de tus pisos')
        self.assertNotContains(page, 'data-estimate-form')
        generic = Activity.objects.create(name='Actividad anterior de piso', quantity_unit='m²',
            method='area', allowed_surface_types=['floor'], material=self.activity.material)
        for activity in (self.activity, generic):
            response = self.client.post(reverse('core:estimate_new'), {
                'estimate-space': self.space.pk, 'estimate-surfaces': [floor.pk], 'estimate-activity': activity.pk,
                'material-rate_mode': 'consumption', 'material-rate': '1', 'material-coats': '1',
                'material-waste_percent': '0', 'finish-details': '{}'})
            self.assertEqual(response.status_code, 200)
            self.assertIn('surfaces', response.context['form'].errors)
            self.assertEqual(Estimate.objects.count(), 0)
            self.assertEqual(EstimateMaterial.objects.count(), 0)

    def test_new_estimation_lists_hide_floors_and_vinyl_while_keeping_history_editable(self):
        floor = self.floor()
        wall = Surface.objects.create(space=self.space, name='Pared', surface_type='wall', width=3, height=2)
        page = self.client.get(reverse('core:estimate_new'), {'surface': wall.pk})
        self.assertFalse(page.context['form'].fields['surfaces'].queryset.filter(pk=floor.pk).exists())
        self.assertTrue(page.context['form'].fields['surfaces'].queryset.filter(pk=wall.pk).exists())
        self.assertTrue(all(row['kind'] != 'vinyl' for row in page.context['activities_data']))
        estimate = self.legacy_estimate(floor)
        original = dict(estimate.calculation_parameters)
        page = self.client.get(reverse('core:estimate_detail', args=[estimate.pk]))
        self.assertEqual(page.status_code, 200)
        page = self.client.get(reverse('core:estimate_edit', args=[estimate.pk]))
        self.assertTrue(page.context['form'].fields['surfaces'].queryset.filter(pk=floor.pk).exists())
        self.assertTrue(page.context['form'].fields['activity'].queryset.filter(pk=self.activity.pk).exists())
        estimate.refresh_from_db()
        self.assertEqual(estimate.calculation_parameters, original)
        page = self.client.get(reverse('core:space_detail', args=[self.space.pk]))
        self.assertContains(page, 'Registros anteriores')
