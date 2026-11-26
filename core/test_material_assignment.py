from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .forms import ActivityForm
from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface


class AutomaticMaterialTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Material por actividad')
        self.space = Space.objects.create(project=self.project, name='Sala')
        self.wall = Surface.objects.create(space=self.space, name='Frente A', surface_type='wall', width=7, height=5)
        self.second = Surface.objects.create(space=self.space, name='Frente B', surface_type='wall', width=5, height=4)
        self.activity = Activity.objects.get(name='Pañete de paredes')
        self.activity.plaster_yield_14 = Decimal('.06')
        self.activity.plaster_bucket_liters = Decimal('10')
        self.activity.save(update_fields=['plaster_yield_14', 'plaster_bucket_liters'])
        self.material = Material.objects.get(name='Pañete')
        self.url = reverse('core:estimate_new')

    def payload(self, **extra):
        data = {'estimate-space': self.space.pk, 'estimate-surfaces': [self.wall.pk],
            'estimate-activity': self.activity.pk, 'material-rate_mode': 'consumption',
            'material-rate': '.5', 'material-coats': '1', 'material-waste_percent': '0',
            'finish-thickness': '.015', 'finish-dosage': '1:4', 'finish-bucket_liters': '10',
            'finish-yield_per_sack': '.06', 'finish-details': '{}'}
        data.update(extra)
        return data

    def test_current_catalog_has_one_corresponding_material_per_activity(self):
        expected = {'Pañete de paredes': 'Pañete', 'Pintura de paredes': 'Pintura',
            'Aplicación de Sika mortero': 'Sika mortero', 'Estuco de paredes': 'Estuco',
            'Instalación de zócalos en PVC': 'Zócalo en PVC', 'Piso vinílico': 'Piso vinílico',
            'Instalación de tubería': 'Tubería', 'Vaciado de concreto': 'Concreto',
            'Cielo raso en drywall': 'Lámina de drywall'}
        for name, product in expected.items():
            with self.subTest(activity=name):
                self.assertEqual(Activity.objects.get(name=name).material.name, product)
        self.assertIsNone(Activity.objects.get(calculation_kind='scraping').material_id)

    def test_panete_assigns_only_panete_without_posted_material_and_ignores_forged_choice(self):
        for extra in [{}, {'material-material': Material.objects.get(name='Pintura').pk}]:
            for surface in (self.wall, self.second):
                with self.subTest(extra=extra, surface=surface.pk):
                    response = self.client.post(self.url, self.payload(**extra, **{'estimate-surfaces': [surface.pk]}))
                    self.assertEqual(response.status_code, 302)
        lines = list(EstimateMaterial.objects.filter(estimate__activity=self.activity))
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line.material_id == self.material.pk for line in lines))
        self.assertEqual(sum(line.estimated_quantity for line in lines), Decimal('1.7325'))
        self.assertTrue(all(estimate.materials.count() == 1 for estimate in Estimate.objects.all()))

    def test_second_material_cannot_be_added_and_assigned_activity_is_kept_on_edit(self):
        self.client.post(self.url, self.payload())
        estimate = Estimate.objects.first()
        add_url = reverse('core:estimate_material_new', args=[estimate.pk])
        detail = self.client.get(reverse('core:estimate_detail', args=[estimate.pk]))
        self.assertNotContains(detail, f'href="{add_url}"')
        self.assertEqual(self.client.post(add_url, {'material': Material.objects.get(name='Pintura').pk,
            'rate_mode': 'coverage', 'rate': 1, 'coats': 1, 'waste_percent': 0}).status_code, 302)
        self.assertEqual(estimate.materials.count(), 1)
        response = self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), {
            'space': self.space.pk, 'surfaces': [estimate.surface_id],
            'activity': Activity.objects.get(calculation_kind='painting').pk, 'notes': 'Conservar material',
            'finish-thickness': '.015', 'finish-dosage': '1:4', 'finish-bucket_liters': '10',
            'finish-yield_per_sack': '.06', 'finish-details': '{}'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.activity_id, self.activity.pk)
        self.assertEqual(estimate.materials.get().material_id, self.material.pk)

    def test_missing_assignment_gives_error_without_saving_estimates(self):
        self.activity.material = None
        self.activity.save(update_fields=['material'])
        response = self.client.post(self.url, self.payload(**{'material-material': self.material.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertIn('material', response.context['line_form'].errors)
        self.assertEqual(response.context['line_form'].fields['material'].queryset.count(), 0)
        self.assertFalse(Estimate.objects.exists())

    def test_existing_product_with_consumption_keeps_its_history_on_edit(self):
        old_material = Material.objects.get(name='Pintura')
        estimate = Estimate.objects.create(space=self.space, surface=self.wall, activity=self.activity,
            method='manual', quantity_unit='m²', quantity_snapshot=35, status='in_progress')
        line = EstimateMaterial.objects.create(estimate=estimate, material=old_material,
            rate_mode='coverage', rate=10, coats=2, waste_percent=10)
        Consumption.objects.create(line=line, quantity=3, date='2026-11-03')
        url = reverse('core:estimate_material_edit', args=[line.pk])
        response = self.client.get(url)
        self.assertTrue(response.context['form'].preserve_material)
        self.assertContains(response, 'Pintura (L)')
        self.assertEqual(self.client.post(url, {'material': self.material.pk, 'rate_mode': 'coverage',
            'rate': 10, 'coats': 2, 'waste_percent': 10}).status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.material_id, old_material.pk)
        self.assertEqual(line.actual_quantity, Decimal('3'))
        self.assertEqual(line.estimated_quantity, Decimal('7.7'))

    def test_programmer_must_assign_material_and_respect_formula_units(self):
        data = {'name': 'Nueva actividad', 'quantity_unit': 'm²', 'allowed_surface_types': ['wall']}
        form = ActivityForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('material', form.errors)
        painting = Activity.objects.get(calculation_kind='painting')
        form = ActivityForm(instance=painting, data={**data, 'name': painting.name, 'material': self.material.pk})
        self.assertFalse(form.is_valid())
        self.assertIn('material', form.errors)
        scraping = Activity.objects.get(calculation_kind='scraping')
        form = ActivityForm(instance=scraping, data={**data, 'name': scraping.name})
        self.assertTrue(form.is_valid(), form.errors)
