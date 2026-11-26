from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction


class SpaceFormHelpers:
    def setUp(self):
        self.project = Project.objects.create(name='Obra de pruebas')
        self.room = Space.objects.create(project=self.project, name='Espacio de pruebas')
        self.url = reverse('core:surface_new', args=[self.room.pk])

    def data(self, **overrides):
        values = {
            'name': 'Superficie norte', 'measurement_method': 'surface', 'surface_type': 'wall',
            'width': '5', 'height': '3',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0',
            'deductions-MIN_NUM_FORMS': '0', 'deductions-MAX_NUM_FORMS': '100',
        }
        values.update(overrides)
        return values

    def create_space(self, **overrides):
        response = self.client.post(self.url, self.data(**overrides))
        self.assertEqual(response.status_code, 302)
        return Surface.objects.get(space=self.room)


class SpaceMeasurementTests(SpaceFormHelpers, TestCase):
    def test_blank_names_and_no_prefilled_deductions_on_create(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['formset'].total_form_count(), 0)
        self.assertFalse(response.context['form'].initial.get('name'))
        self.assertNotContains(response, 'value="Ventana"')

    def test_multiple_named_deductions_and_saved_net(self):
        values = {'deductions-TOTAL_FORMS': '3'}
        for index, (name, width, height) in enumerate([
            ('Abertura lateral', '1', '1'), ('Abertura superior', '1', '1'), ('Acceso', '1', '2')]):
            values.update({f'deductions-{index}-name': name, f'deductions-{index}-width': width, f'deductions-{index}-height': height})
        space = self.create_space(**values)
        self.assertEqual(space.gross_quantity, Decimal('15.000'))
        self.assertEqual(space.deducted_quantity, Decimal('4.000'))
        self.assertEqual(space.net_quantity, Decimal('11.000'))
        self.assertEqual(list(space.deductions.values_list('name', flat=True)), ['Abertura lateral', 'Abertura superior', 'Acceso'])

    def test_no_deductions_and_no_third_dimension(self):
        space = self.create_space()
        self.assertEqual(space.net_quantity, Decimal('15.000'))
        self.assertIsNone(space.length)
        self.assertEqual(space.quantity_unit, 'm²')

    def test_excessive_equal_negative_and_incomplete_deductions_are_atomic(self):
        for name, width, height in [('Grande', '6', '3'), ('Igual', '5', '3'), ('Negativo', '-1', '1'), ('', '1', '1'), ('Incompleto', '', '1')]:
            with self.subTest(name=name):
                values = self.data(**{'deductions-TOTAL_FORMS': '1',
                    'deductions-0-name': name, 'deductions-0-width': width, 'deductions-0-height': height})
                response = self.client.post(self.url, values)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Surface.objects.filter(space=self.room).exists())
                self.assertEqual(SurfaceDeduction.objects.count(), 0)

    def test_edit_and_delete_deduction(self):
        space = self.create_space(**{'deductions-TOTAL_FORMS': '1', 'deductions-0-name': 'Abertura', 'deductions-0-width': '1', 'deductions-0-height': '1'})
        deduction = space.deductions.get()
        edit_url = reverse('core:surface_edit', args=[space.pk])
        values = self.data(**{'deductions-TOTAL_FORMS': '1', 'deductions-INITIAL_FORMS': '1',
            'deductions-0-id': deduction.pk, 'deductions-0-name': 'Abertura ajustada', 'deductions-0-width': '2', 'deductions-0-height': '1'})
        self.assertEqual(self.client.post(edit_url, values).status_code, 302)
        space.refresh_from_db()
        self.assertEqual(space.net_quantity, Decimal('13.000'))
        values['deductions-0-DELETE'] = 'on'
        self.assertEqual(self.client.post(edit_url, values).status_code, 302)
        self.assertEqual(space.deductions.count(), 0)
        self.assertEqual(space.net_quantity, Decimal('15.000'))

    def test_invalid_forms_do_not_overwrite_saved_measurements(self):
        space = self.create_space()
        response = self.client.post(reverse('core:surface_edit', args=[space.pk]), self.data(width='-1'))
        self.assertEqual(response.status_code, 200)
        space.refresh_from_db()
        self.assertEqual(space.width, Decimal('5'))
        self.assertEqual(space.net_quantity, Decimal('15.000'))

    def test_duplicate_name_and_missing_management_data(self):
        self.create_space()
        response = self.client.post(self.url, self.data())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ya existe una superficie')
        data = self.data(name='Otro espacio')
        del data['deductions-TOTAL_FORMS']
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertEqual(Surface.objects.count(), 1)

    def test_all_measurement_types(self):
        cases = [
            ('surface', {'width': '5', 'height': '3'}, '15.000', 'm²'),
            ('area', {'length': '5', 'width': '3'}, '15.000', 'm²'),
            ('length', {'length': '8'}, '8.000', 'm'),
            ('manual', {'direct_quantity': '8', 'quantity_unit': 'kg'}, '8.000', 'kg'),
        ]
        for method, dimensions, quantity, unit in cases:
            with self.subTest(method=method):
                values = self.data(name=method, measurement_method=method, **dimensions)
                self.assertEqual(self.client.post(self.url, values).status_code, 302)
                space = Surface.objects.get(name=method)
                self.assertEqual(space.net_quantity, Decimal(quantity))
                self.assertEqual(space.quantity_unit, unit)

    def test_removed_measurements_cannot_be_selected_or_posted_and_saved_records_are_preserved(self):
        page = self.client.get(self.url)
        self.assertEqual(list(page.context['form'].fields['measurement_method'].choices), [
            ('surface', 'Pared o superficie rectangular'),
            ('area', 'Piso o superficie horizontal (largo × ancho)'),
            ('length', 'Longitud'), ('manual', 'Cantidad medida directamente')])
        for method, dimensions, quantity, unit in [
            ('volume', {'length': 5, 'width': 3, 'height': 2}, '30', 'm³'),
            ('units', {'direct_quantity': 8}, '8', 'und'),
            ('walls', {'length': 8, 'width': 6, 'height': 3}, '84', 'm²'),
        ]:
            with self.subTest(method=method):
                payload = self.data(name=method, measurement_method=method, **dimensions)
                response = self.client.post(self.url, payload)
                self.assertEqual(response.status_code, 200)
                self.assertIn('measurement_method', response.context['form'].errors)
                self.assertFalse(Surface.objects.filter(name=method).exists())
                legacy = Surface.objects.create(space=self.room, name=method, surface_type='wall',
                    measurement_method=method, quantity_unit=unit, **dimensions)
                edit = self.client.get(reverse('core:surface_edit', args=[legacy.pk]))
                self.assertEqual(edit.context['form'].initial['measurement_method'], '')
                self.assertNotIn(method, dict(edit.context['form'].fields['measurement_method'].choices))
                legacy.refresh_from_db()
                self.assertEqual(legacy.measurement_method, method)
                self.assertEqual(legacy.net_quantity, Decimal(quantity))

    def test_deductions_not_allowed_for_nonarea_measurements(self):
        data = self.data(measurement_method='length', length='5', **{
            'deductions-TOTAL_FORMS': '1', 'deductions-0-name': 'Abertura',
            'deductions-0-width': '1', 'deductions-0-height': '1'})
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Surface.objects.exists())

    def test_foreign_deduction_cannot_be_edited_through_another_space(self):
        own_space = self.create_space()
        other = Surface.objects.create(space=self.room, name='Otro espacio', width=5, height=3)
        foreign = SurfaceDeduction.objects.create(surface=other, name='Solo del otro espacio', width=1, height=1)
        data = self.data(**{'deductions-TOTAL_FORMS': '1', 'deductions-INITIAL_FORMS': '1',
            'deductions-0-id': foreign.pk, 'deductions-0-name': 'Intento de cambio',
            'deductions-0-width': '2', 'deductions-0-height': '2'})
        response = self.client.post(reverse('core:surface_edit', args=[own_space.pk]), data)
        self.assertEqual(response.status_code, 200)
        foreign.refresh_from_db()
        self.assertEqual(foreign.name, 'Solo del otro espacio')
        self.assertEqual(own_space.deductions.count(), 0)


class LinkedEstimationTests(SpaceFormHelpers, TestCase):
    # Keep the integration fixtures separate from the individual form scenarios.
    def setUp(self):
        super().setUp()
        self.space = self.create_space()
        self.activity = Activity.objects.create(allowed_surface_types=['wall'], name='Acabado libre', method='manual', quantity_unit='m²')
        self.material = Material.objects.create(name='Acabado', unit='L')
        self.activity.material = self.material
        self.activity.save(update_fields=['material'])

    def make_estimate(self, completed=False):
        response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.room.pk, 'estimate-surfaces': [self.space.pk], 'estimate-activity': self.activity.pk,
            'material-material': self.material.pk, 'material-rate_mode': 'coverage',
            'material-rate': '10', 'material-coats': '2', 'material-waste_percent': '10',
            # Must never override the stored measurement.
            'estimate-width': '999', 'estimate-height': '999', 'estimate-deductions': '999',
        })
        self.assertEqual(response.status_code, 302)
        estimate = Estimate.objects.latest('id')
        if completed:
            estimate.status = Estimate.COMPLETED
            estimate.save()
        return estimate

    def test_estimate_uses_only_saved_measurement(self):
        estimate = self.make_estimate()
        self.assertEqual(estimate.measured_quantity, Decimal('15.000'))
        self.assertEqual(estimate.materials.get().estimated_quantity, Decimal('3.300'))
        page = self.client.get(reverse('core:estimate_new'))
        self.assertNotContains(page, 'name="estimate-width"')
        self.assertNotContains(page, 'name="estimate-height"')
        self.assertNotContains(page, 'name="estimate-deductions"')

    def test_space_change_requires_confirmation_and_preserves_completed_and_consumption(self):
        active = self.make_estimate()
        completed = self.make_estimate(completed=True)
        line = active.materials.get()
        Consumption.objects.create(line=line, quantity=Decimal('2'), date=date.today())
        url = reverse('core:surface_edit', args=[self.space.pk])
        data = self.data(width='6')
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.space.refresh_from_db()
        active.refresh_from_db()
        self.assertEqual(self.space.net_quantity, Decimal('15.000'))
        self.assertEqual(active.measured_quantity, Decimal('15.000'))
        data['confirm_recalculation'] = 'on'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        active.refresh_from_db()
        completed.refresh_from_db()
        self.assertEqual(active.measured_quantity, Decimal('18.000'))
        self.assertEqual(completed.measured_quantity, Decimal('15.000'))
        self.assertEqual(active.materials.get().estimated_quantity, Decimal('3.960'))
        self.assertEqual(line.actual_quantity, Decimal('2'))

    def test_unchanged_measurement_does_not_require_confirmation(self):
        self.make_estimate()
        url = reverse('core:surface_edit', args=[self.space.pk])
        self.assertEqual(self.client.post(url, self.data(notes='Solo una nota')).status_code, 302)

    def test_incompatible_units_and_unreviewed_space_are_rejected(self):
        self.space.needs_measurement_review = True
        self.space.save()
        response = self.client.post(reverse('core:estimate_new'), {'estimate-space': self.room.pk, 'estimate-surfaces': [self.space.pk], 'estimate-activity': self.activity.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Estimate.objects.exists())
        self.assertContains(response, 'Revisa y guarda las medidas')

    def test_completed_estimate_edit_keeps_snapshot_after_space_change(self):
        estimate = self.make_estimate(completed=True)
        self.client.post(reverse('core:surface_edit', args=[self.space.pk]), self.data(width='6'))
        response = self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), {
            'space': self.room.pk, 'surfaces': [self.space.pk], 'activity': self.activity.pk, 'notes': 'Revisada'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.measured_quantity, Decimal('15.000'))

    def test_changing_unit_of_linked_space_is_blocked(self):
        estimate = self.make_estimate()
        response = self.client.post(reverse('core:surface_edit', args=[self.space.pk]),
            self.data(measurement_method='length', length='15', confirm_recalculation='on'))
        self.assertEqual(response.status_code, 200)
        self.space.refresh_from_db()
        estimate.refresh_from_db()
        self.assertEqual(self.space.quantity_unit, 'm²')
        self.assertEqual(estimate.quantity_unit, 'm²')
