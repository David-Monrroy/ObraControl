from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction
from .services import summarize_materials


class CompleteSpaceTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra principal')
        self.space = Space.objects.create(project=self.project, name='Aula principal', level='Segundo piso')
        self.first = Surface.objects.create(space=self.space, name='Frente norte', width=5, height=3)
        SurfaceDeduction.objects.create(surface=self.first, name='Aberturas', width=2, height=2)
        self.second = Surface.objects.create(space=self.space, name='Frente sur', width=4, height=3)
        self.floor = Surface.objects.create(space=self.space, name='Piso', measurement_method='area', length=5, width=6)
        self.activity = Activity.objects.create(allowed_surface_types=['other'], name='Acabado de superficies', method='manual', quantity_unit='m²')
        self.material = Material.objects.create(name='Pintura para acabado', unit='L')
        self.activity.material = self.material
        self.activity.save(update_fields=['material'])

    def estimate_data(self, surfaces=None):
        return {
            'estimate-space': self.space.pk,
            'estimate-surfaces': surfaces or [self.first.pk],
            'estimate-activity': self.activity.pk,
            'material-material': self.material.pk, 'material-rate_mode': 'coverage',
            'material-rate': '10', 'material-coats': '2', 'material-waste_percent': '10',
        }

    def create_individual_estimates(self):
        for surface in (self.first, self.second):
            response = self.client.post(reverse('core:estimate_new'), self.estimate_data([surface.pk]))
            self.assertRedirects(response, reverse('core:estimate_detail', args=[surface.estimates.latest('pk').pk]))

    def test_create_space_has_only_identification_fields(self):
        page = self.client.get(reverse('core:space_new', args=[self.project.pk]))
        self.assertEqual(list(page.context['form'].fields), ['name', 'level', 'notes'])
        response = self.client.post(reverse('core:space_new', args=[self.project.pk]), {'name': 'Oficina', 'level': 'Tercer piso'})
        new_space = Space.objects.get(name='Oficina')
        self.assertRedirects(response, reverse('core:space_detail', args=[new_space.pk]))
        self.assertEqual(new_space.surfaces.count(), 0)

    def test_totals_group_units_without_duplicate_area_from_activities(self):
        Surface.objects.create(space=self.space, name='Conducto', measurement_method='length', length=5, quantity_unit='m')
        Surface.objects.create(space=self.space, name='Base', measurement_method='volume', length=2, width=1, height=1, quantity_unit='m³')
        Surface.objects.create(space=self.space, name='Por revisar', needs_measurement_review=True)
        self.create_individual_estimates()
        self.client.post(reverse('core:estimate_new'), self.estimate_data([self.first.pk]))
        totals = {row['unit']: row['net'] for row in self.space.measurement_totals}
        self.assertEqual(totals, {'m²': Decimal('53'), 'm': Decimal('5'), 'm³': Decimal('2')})
        self.assertEqual(self.space.pending_surface_count, 1)
        page = self.client.get(reverse('core:project_detail', args=[self.project.pk]))
        self.assertContains(page, '53 m²')
        self.assertContains(page, reverse('core:space_detail', args=[self.space.pk]))

    def test_individual_estimates_preserve_space_total(self):
        self.create_individual_estimates()
        self.assertEqual(self.space.estimates.count(), 2)
        first = self.first.estimates.get()
        second = self.second.estimates.get()
        self.assertEqual(first.measured_quantity, Decimal('11'))
        self.assertEqual(second.measured_quantity, Decimal('12'))
        self.assertEqual(first.materials.get().estimated_quantity, Decimal('2.420'))
        self.assertEqual(second.materials.get().estimated_quantity, Decimal('2.640'))
        totals = summarize_materials(EstimateMaterial.objects.select_related('estimate', 'material'))
        self.assertEqual(totals[0]['estimated'], Decimal('5.060'))
        page = self.client.get(reverse('core:space_detail', args=[self.space.pk]))
        self.assertContains(page, '5,06 L')
        self.assertContains(page, reverse('core:estimate_detail', args=[first.pk]))
        self.assertContains(page, reverse('core:estimate_detail', args=[second.pk]))

    def test_disclosure_counts_saved_estimates_after_creation_and_deletion(self):
        self.create_individual_estimates()
        url = reverse('core:space_detail', args=[self.space.pk])
        page = self.client.get(url)
        self.assertContains(page, 'aria-label="1 estimaciones"', count=2)
        self.assertContains(page, 'aria-label="0 estimaciones"', count=1)
        self.client.post(reverse('core:estimate_new'), self.estimate_data([self.first.pk]))
        added = self.first.estimates.latest('pk')
        # Extra material lines and deductions must not be counted as estimates.
        extra_material = Material.objects.create(name='Material adicional del historial', unit='kg')
        EstimateMaterial.objects.create(estimate=added, material=extra_material,
            rate_mode='consumption', rate=1, coats=1, waste_percent=0)
        SurfaceDeduction.objects.create(surface=self.first, name='Otra abertura', width=1, height=1)
        page = self.client.get(url)
        self.assertContains(page, 'aria-label="2 estimaciones"', count=1)
        self.assertContains(page, 'aria-label="1 estimaciones"', count=1)
        self.assertContains(page, 'aria-label="0 estimaciones"', count=1)
        response = self.client.post(reverse('core:delete', args=['estimacion', added.pk]), {'confirm_delete': 'yes'})
        self.assertEqual(response.status_code, 302)
        page = self.client.get(url)
        self.assertContains(page, 'aria-label="1 estimaciones"', count=2)
        self.assertNotContains(page, 'aria-label="2 estimaciones"')

    def test_invalid_mixed_units_foreign_space_and_unreviewed_selection_are_atomic(self):
        wrong_unit = Surface.objects.create(space=self.space, name='Longitud', measurement_method='length', length=5, quantity_unit='m')
        other_space = Space.objects.create(project=self.project, name='Otro lugar')
        foreign = Surface.objects.create(space=other_space, name='No pertenece', width=5, height=3)
        pending = Surface.objects.create(space=self.space, name='Pendiente', width=5, height=3, needs_measurement_review=True)
        for invalid in (wrong_unit, foreign, pending):
            with self.subTest(surface=invalid.pk):
                response = self.client.post(reverse('core:estimate_new'), self.estimate_data([invalid.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(Estimate.objects.count(), 0)
                self.assertEqual(EstimateMaterial.objects.count(), 0)

    def test_surface_change_updates_only_its_active_estimates(self):
        self.create_individual_estimates()
        first = self.first.estimates.get()
        second = self.second.estimates.get()
        second_line = second.materials.get()
        Consumption.objects.create(line=second_line, quantity=1, date='2026-10-25')
        data = {'name': self.second.name, 'measurement_method': 'surface', 'surface_type': 'wall', 'width': '6', 'height': '3',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0'}
        url = reverse('core:surface_edit', args=[self.second.pk])
        self.assertEqual(self.client.post(url, data).status_code, 200)
        data['confirm_recalculation'] = 'on'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.measured_quantity, Decimal('11'))
        self.assertEqual(second.measured_quantity, Decimal('18'))
        self.assertEqual(second_line.actual_quantity, Decimal('1'))
        self.assertEqual({(row['surface_type'], row['unit']): row['net'] for row in self.space.measurement_totals},
            {('wall', 'm²'): Decimal('18'), ('other', 'm²'): Decimal('41')})

    def test_individual_edit_cannot_split_or_duplicate_an_estimate(self):
        self.client.post(reverse('core:estimate_new'), self.estimate_data([self.first.pk]))
        estimate = self.first.estimates.get()
        response = self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), {
            'space': self.space.pk, 'surfaces': [self.first.pk, self.second.pk], 'activity': self.activity.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Estimate.objects.count(), 1)
        estimate.refresh_from_db()
        self.assertEqual(estimate.surface_id, self.first.pk)

    def test_create_rejects_multiple_surfaces_without_creating_any_records(self):
        response = self.client.post(reverse('core:estimate_new'), self.estimate_data([self.first.pk, self.second.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn('surfaces', response.context['form'].errors)
        self.assertContains(response, 'Selecciona una sola superficie por estimación.')
        self.assertEqual(Estimate.objects.count(), 0)
        self.assertEqual(EstimateMaterial.objects.count(), 0)

    def test_save_and_add_another_and_delete_surface_update_space_totals(self):
        response = self.client.post(reverse('core:surface_new', args=[self.space.pk]), {
            'name': 'Otra superficie', 'measurement_method': 'surface', 'surface_type': 'wall', 'width': '2', 'height': '3',
            'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0', 'save_action': 'add_another'})
        self.assertRedirects(response, reverse('core:surface_new', args=[self.space.pk]))
        created = Surface.objects.get(name='Otra superficie')
        self.assertEqual({(row['surface_type'], row['unit']): row['net'] for row in self.space.measurement_totals},
            {('wall', 'm²'): Decimal('6'), ('other', 'm²'): Decimal('53')})
        self.client.post(reverse('core:delete', args=['superficie', created.pk]), {'confirm_delete': 'yes'})
        self.assertEqual(self.space.measurement_totals[0]['net'], Decimal('53'))
