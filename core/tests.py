from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse

from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction
from .services import calculate_material, calculate_quantity


class CalculationTests(TestCase):
    def test_walls_and_paint_with_deductions_coats_and_extra(self):
        quantity = calculate_quantity('walls', Decimal('8'), Decimal('6'), Decimal('3'), Decimal('4'))
        self.assertEqual(quantity, Decimal('80.000'))
        paint = calculate_material(quantity, 'coverage', Decimal('10'), 2, Decimal('10'))
        self.assertEqual(paint, Decimal('17.600'))

    def test_supported_methods_and_invalid_area(self):
        self.assertEqual(calculate_quantity('area', 8, 6, deductions=4), Decimal('44.000'))
        self.assertEqual(calculate_quantity('length', 8, repetitions=3), Decimal('24.000'))
        self.assertEqual(calculate_quantity('volume', 2, 3, 4), Decimal('24.000'))
        self.assertEqual(calculate_quantity('manual', direct_quantity=7), Decimal('7.000'))
        self.assertEqual(calculate_material(Decimal('4'), 'consumption', Decimal('2'), 1, Decimal('5')), Decimal('8.400'))
        with self.assertRaises(ValidationError):
            calculate_quantity('area', 2, 2, deductions=5)


class WorkflowTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Colegio Central', location='Bogotá')
        self.room = Space.objects.create(project=self.project, name='Salón 203')
        self.space = Surface.objects.create(space=self.room, name='Superficie existente', measurement_method='walls', length=8, width=6, height=3)
        SurfaceDeduction.objects.create(surface=self.space, name='Descuento de prueba', width=2, height=2)
        self.activity = Activity.objects.create(allowed_surface_types=['other'], name='Pintura de prueba', method='walls', quantity_unit='m²')
        self.material = Material.objects.create(name='Pintura de prueba', unit='L')
        self.activity.material = self.material
        self.activity.save(update_fields=['material'])

    def test_create_estimate_record_consumption_and_report(self):
        response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.room.pk, 'estimate-surfaces': [self.space.pk],
            'estimate-activity': self.activity.pk,
            'estimate-length': '8', 'estimate-width': '6', 'estimate-height': '3',
            'estimate-deductions': '4', 'estimate-repetitions': '1',
            'estimate-notes': 'Dos manos',
            'material-material': self.material.pk, 'material-rate_mode': 'coverage',
            'material-rate': '10', 'material-coats': '2', 'material-waste_percent': '10',
        })
        self.assertEqual(response.status_code, 302)
        estimate = Estimate.objects.get(activity=self.activity)
        line = EstimateMaterial.objects.get(estimate=estimate)
        self.assertEqual(line.estimated_quantity, Decimal('17.600'))
        response = self.client.post(reverse('core:consumption_new', args=[line.pk]), {
            'quantity': '20', 'date': date.today().isoformat(), 'notes': 'Consumo final',
        })
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.status, Estimate.IN_PROGRESS)
        self.assertEqual(line.actual_quantity, Decimal('20'))
        response = self.client.post(reverse('core:estimate_status', args=[estimate.pk]), {'status': 'completed'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(line.difference, Decimal('2.400'))
        self.assertContains(self.client.get(reverse('core:estimate_detail', args=[estimate.pk])), 'Diferencia final')
        self.assertContains(self.client.get(reverse('core:report')), 'Pintura de prueba')

    def test_custom_activity_and_invalid_deduction(self):
        programmer = get_user_model().objects.create(username='test_programmer', is_staff=True, is_superuser=True)
        self.client.force_login(programmer)
        response = self.client.post(reverse('core:activity_new'), {
            'name': 'Impermeabilización especial', 'method': 'manual',
            'quantity_unit': 'm²', 'description': 'Medición en campo', 'allowed_surface_types': ['other'],
            'material': self.material.pk,
        })
        self.assertEqual(response.status_code, 302)
        custom = Activity.objects.get(name='Impermeabilización especial')
        self.assertEqual(custom.quantity_unit, 'm²')
        custom_unit = self.client.post(reverse('core:activity_new'), {
            'name': 'Transporte especial', 'method': 'manual', 'quantity_unit': 'viaje', 'allowed_surface_types': ['other'],
            'material': self.material.pk,
        })
        self.assertEqual(custom_unit.status_code, 302)
        self.assertEqual(Activity.objects.get(name='Transporte especial').quantity_unit, 'viaje')
        self.client.logout()
        bad_activity = Activity.objects.create(allowed_surface_types=['other'], name='Actividad incompatible', method='length', quantity_unit='m')
        bad = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.room.pk, 'estimate-surfaces': [self.space.pk], 'estimate-activity': bad_activity.pk,
            'estimate-length': '8', 'estimate-width': '6', 'estimate-height': '3',
            'estimate-deductions': '100', 'estimate-repetitions': '1',
            'material-material': self.material.pk, 'material-rate_mode': 'coverage',
            'material-rate': '10', 'material-coats': '2', 'material-waste_percent': '10',
        })
        self.assertEqual(bad.status_code, 200)
        self.assertIn('activity', bad.context['form'].errors)
        self.assertFalse(Estimate.objects.exists())
        custom_response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.room.pk, 'estimate-surfaces': [self.space.pk], 'estimate-activity': custom.pk,
            'estimate-deductions': '0', 'estimate-repetitions': '1',
            'estimate-direct_quantity': '25',
            'material-material': self.material.pk, 'material-rate_mode': 'consumption',
            'material-rate': '0.5', 'material-coats': '1', 'material-waste_percent': '0',
        })
        self.assertEqual(custom_response.status_code, 302)
        # Extra measurement fields from older clients are ignored: the space is authoritative.
        self.assertEqual(Estimate.objects.get(activity=custom).measured_quantity, Decimal('80.000'))
        self.assertEqual(EstimateMaterial.objects.get(estimate__activity=custom).estimated_quantity, Decimal('40.000'))

    def test_main_pages_render(self):
        for name, args in [
            ('dashboard', []), ('project_list', []), ('project_detail', [self.project.pk]),
            ('estimate_list', []), ('estimate_new', []), ('report', []),
        ]:
            with self.subTest(page=name):
                response = self.client.get(reverse(f'core:{name}', args=args))
                self.assertEqual(response.status_code, 200)
