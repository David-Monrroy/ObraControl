from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction


class DeletionTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra a revisar')
        self.space = Space.objects.create(project=self.project, name='Espacio a revisar')
        self.surface = Surface.objects.create(space=self.space, name='Superficie a revisar', width=5, height=3)
        self.other_space = Space.objects.create(project=self.project, name='Otro espacio')
        self.other_surface = Surface.objects.create(space=self.other_space, name='Otro elemento', width=2, height=3)
        self.outside_project = Project.objects.create(name='Otra obra')
        activity = Activity.objects.create(name='Actividad de eliminación', quantity_unit='m²', method='manual')
        material = Material.objects.create(name='Material de eliminación', unit='L')
        self.estimate = Estimate.objects.create(space=self.space, surface=self.surface, activity=activity,
            quantity_unit='m²', quantity_snapshot=Decimal('15'), method='manual')
        self.line = EstimateMaterial.objects.create(estimate=self.estimate, material=material, rate=10)
        self.entry = Consumption.objects.create(line=self.line, quantity=1, date='2026-10-25')
        self.deduction = SurfaceDeduction.objects.create(surface=self.surface, name='Abertura', width=1, height=1)

    def test_confirmation_and_json_do_not_delete_anything(self):
        for kind, record in [('obra', self.project), ('espacio', self.space), ('superficie', self.surface)]:
            with self.subTest(kind=kind):
                url = reverse('core:delete', args=[kind, record.pk])
                self.assertEqual(self.client.get(url).status_code, 200)
                response = self.client.get(url, HTTP_ACCEPT='application/json')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['record_name'], record.name)
                self.assertIn({'label': 'Registros de consumo', 'count': 1}, response.json()['impact'])
                self.assertTrue(type(record).objects.filter(pk=record.pk).exists())
                self.assertTrue(Consumption.objects.filter(pk=self.entry.pk).exists())

    def test_post_requires_explicit_confirmation(self):
        for kind, record in [('obra', self.project), ('espacio', self.space), ('superficie', self.surface)]:
            with self.subTest(kind=kind):
                response = self.client.post(reverse('core:delete', args=[kind, record.pk]))
                self.assertEqual(response.status_code, 400)
                self.assertContains(response, 'Confirma la eliminación', status_code=400)
                self.assertTrue(type(record).objects.filter(pk=record.pk).exists())

    def test_confirmed_surface_delete_preserves_space_and_other_surfaces(self):
        response = self.client.post(reverse('core:delete', args=['superficie', self.surface.pk]), {'confirm_delete': 'yes'})
        self.assertRedirects(response, reverse('core:space_detail', args=[self.space.pk]))
        self.assertFalse(Surface.objects.filter(pk=self.surface.pk).exists())
        self.assertFalse(Estimate.objects.filter(pk=self.estimate.pk).exists())
        self.assertFalse(Consumption.objects.filter(pk=self.entry.pk).exists())
        self.assertFalse(SurfaceDeduction.objects.filter(pk=self.deduction.pk).exists())
        self.assertTrue(Space.objects.filter(pk=self.space.pk).exists())
        self.assertTrue(Surface.objects.filter(pk=self.other_surface.pk).exists())

    def test_confirmed_space_delete_preserves_other_spaces(self):
        response = self.client.post(reverse('core:delete', args=['espacio', self.space.pk]), {'confirm_delete': 'yes'})
        self.assertRedirects(response, reverse('core:project_detail', args=[self.project.pk]))
        self.assertFalse(Space.objects.filter(pk=self.space.pk).exists())
        self.assertFalse(Surface.objects.filter(pk=self.surface.pk).exists())
        self.assertFalse(Consumption.objects.filter(pk=self.entry.pk).exists())
        self.assertTrue(Space.objects.filter(pk=self.other_space.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_confirmed_project_delete_preserves_other_projects_and_catalog(self):
        response = self.client.post(reverse('core:delete', args=['obra', self.project.pk]), {'confirm_delete': 'yes'})
        self.assertRedirects(response, reverse('core:project_list'))
        self.assertFalse(Project.objects.filter(pk=self.project.pk).exists())
        self.assertFalse(Space.objects.filter(pk=self.space.pk).exists())
        self.assertFalse(Space.objects.filter(pk=self.other_space.pk).exists())
        self.assertFalse(Estimate.objects.filter(pk=self.estimate.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.outside_project.pk).exists())
        self.assertTrue(Activity.objects.filter(name='Actividad de eliminación').exists())
        self.assertTrue(Material.objects.filter(name='Material de eliminación').exists())
