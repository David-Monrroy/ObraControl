from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Activity, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction


class SurfaceTypeTotalsTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra con superficies distintas')
        self.space = Space.objects.create(project=self.project, name='Habitación')
        self.wall = self.surface('Pared 1', 'wall', width=5, height=3)
        self.deduction(self.wall, 1, 2)
        self.wall2 = self.surface('Pared 2', 'wall', width=4, height=3)
        self.deduction(self.wall2, 1, 2)
        self.floor = self.surface('Piso 1', 'floor', measurement_method='area', length=4, width=3)
        self.floor2 = self.surface('Piso dividido', 'floor', measurement_method='area', floor_layout='two',
            length=2, width=3, length_second=2, width_second=2)
        self.deduction(self.floor2, 1, 1)
        self.ceiling = self.surface('Techo', 'ceiling', measurement_method='area', length=5, width=4)
        self.deduction(self.ceiling, 1, 2)
        self.surface('Cielo raso adicional', 'ceiling', measurement_method='area', length=3, width=2)
        self.surface('Elemento anterior', 'other', measurement_method='manual', direct_quantity=7)
        self.surface('Longitud de pared', 'wall', measurement_method='length', length=4, quantity_unit='m')
        self.surface('Pared pendiente', 'wall', width=99, height=1, needs_measurement_review=True)
        elsewhere = Space.objects.create(project=self.project, name='Otro espacio')
        Surface.objects.create(space=elsewhere, name='Pared ajena', surface_type='wall', width=100, height=1)

    def surface(self, name, kind, **kwargs):
        return Surface.objects.create(space=self.space, name=name, surface_type=kind, **kwargs)

    def deduction(self, surface, width, height):
        return SurfaceDeduction.objects.create(surface=surface, name='Descuento', width=width, height=height)

    def totals(self):
        return {(row['surface_type'], row['unit']): row for row in self.space.measurement_totals}

    def test_each_type_and_unit_has_its_own_gross_deductions_net_and_count(self):
        rows = self.totals()
        actual = {key: (row['gross'], row['deducted'], row['net'], row['count']) for key, row in rows.items()}
        self.assertEqual(actual, {('wall', 'm²'): (27, 4, 23, 2), ('floor', 'm²'): (22, 1, 21, 2),
            ('ceiling', 'm²'): (26, 2, 24, 2), ('other', 'm²'): (7, 0, 7, 1), ('wall', 'm'): (4, 0, 4, 1)})
        self.assertEqual([r['type_label'] for r in self.space.measurement_totals if r['unit'] == 'm²'],
            ['Paredes', 'Pisos', 'Cielos rasos', 'Otros elementos'])
        self.assertEqual(self.space.pending_surface_count, 1)

    def test_multiple_activities_do_not_duplicate_surfaces_or_change_individual_results(self):
        material = Material.objects.create(name='Producto para verificar invariantes', unit='kg')
        activity = Activity.objects.create(name='Actividad de prueba', material=material,
            method='manual', quantity_unit='m²', allowed_surface_types=['wall'])
        for rate in (1, 2):
            estimate = Estimate.objects.create(space=self.space, surface=self.wall, activity=activity,
                method='manual', quantity_unit='m²', quantity_snapshot=self.wall.net_quantity)
            EstimateMaterial.objects.create(estimate=estimate, material=material, rate=rate, rate_mode='consumption')
        before = [(e.pk, e.measured_quantity, e.materials.get().estimated_quantity) for e in self.space.estimates.all()]
        self.assertEqual(self.totals()[('wall', 'm²')]['net'], 23)
        after = [(e.pk, e.measured_quantity, e.materials.get().estimated_quantity) for e in self.space.estimates.all()]
        self.assertEqual(before, after)
        self.assertEqual(self.wall.gross_quantity, 15)
        self.assertEqual(self.wall.deducted_quantity, 2)
        self.assertEqual(self.wall.net_quantity, 13)

    def test_type_changes_and_deletion_update_only_their_groups(self):
        self.wall2.surface_type = 'floor'
        self.wall2.save(update_fields=['surface_type'])
        rows = self.totals()
        self.assertEqual((rows[('wall', 'm²')]['net'], rows[('floor', 'm²')]['net'], rows[('ceiling', 'm²')]['net']), (13, 31, 24))
        self.floor2.delete()
        self.assertEqual(self.totals()[('floor', 'm²')]['net'], 22)

    def test_surface_names_do_not_determine_the_type_and_legacy_elements_remain_separate(self):
        self.wall.name = 'Piso o techo es solo un nombre'
        self.wall.save(update_fields=['name'])
        self.assertEqual(self.totals()[('wall', 'm²')]['net'], 23)
        self.assertEqual(self.totals()[('other', 'm²')]['net'], 7)

    def test_empty_or_pending_only_space_has_no_invented_totals(self):
        empty = Space.objects.create(project=self.project, name='Vacío')
        self.assertEqual(empty.measurement_totals, [])
        Surface.objects.create(space=empty, name='Pendiente', surface_type='ceiling', needs_measurement_review=True)
        self.assertEqual(empty.measurement_totals, [])
        self.assertEqual(empty.pending_surface_count, 1)

    def test_decimal_precision_and_other_units_are_kept_within_their_type(self):
        self.surface('Longitud de piso A', 'floor', measurement_method='length', length=Decimal('2.111'), quantity_unit='m')
        self.surface('Longitud de piso B', 'floor', measurement_method='length', length=Decimal('3.222'), quantity_unit='m')
        rows = self.totals()
        self.assertEqual(rows[('floor', 'm')]['net'], Decimal('5.333'))
        self.assertEqual(rows[('floor', 'm²')]['net'], 21)
        self.assertEqual(rows[('wall', 'm')]['net'], 4)

    def test_project_table_labels_every_group_without_a_combined_area(self):
        page = self.client.get(reverse('core:project_detail', args=[self.project.pk]))
        for kind, label, quantity in [('wall', 'Paredes', 23), ('floor', 'Pisos', 21), ('ceiling', 'Cielos rasos', 24)]:
            self.assertContains(page, f'data-surface-type="{kind}" data-unit="m²">{quantity} m²</strong>')
            self.assertContains(page, f'class="space-total-label">{label}</span>')
        self.assertNotContains(page, '>75 m²</strong>')
        page = self.client.get(reverse('core:space_detail', args=[self.space.pk]))
        self.assertContains(page, 'hidden data-space-quantity-summary')
        self.assertContains(page, 'hidden data-space-material-summary')

    def test_prefetched_surfaces_keep_the_same_totals_without_extra_queries(self):
        expected = self.space.measurement_totals
        loaded = Space.objects.prefetch_related('surfaces__deductions').get(pk=self.space.pk)
        with self.assertNumQueries(0):
            self.assertEqual(loaded.measurement_totals, expected)
