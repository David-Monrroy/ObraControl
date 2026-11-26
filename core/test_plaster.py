import json
from decimal import Decimal
from fractions import Fraction

from django.test import TestCase
from django.urls import reverse

from .finishing import plaster_breakdown, precise_quantity
from .models import Activity, Consumption, PlasterConsumption, Estimate, EstimateMaterial, Material, Project, Space, Surface
from .services import summarize_materials


class PlasterTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Pañete del documento')
        self.space = Space.objects.create(project=self.project, name='Sala')
        self.wall = Surface.objects.create(space=self.space, name='Pared A', surface_type='wall', width=5, height=2)
        self.second = Surface.objects.create(space=self.space, name='Pared B', surface_type='wall', width=5, height=2)
        self.activity = Activity.objects.get(name='Pañete de paredes')
        # Engineering values here are test fixtures, never production defaults.
        self.activity.plaster_yield_13 = Decimal('.06')
        self.activity.plaster_yield_14 = Decimal('.07')
        self.activity.plaster_bucket_liters = Decimal('10')
        self.activity.save()
        self.url = reverse('core:estimate_new')

    def payload(self, **extra):
        data = {'estimate-space': self.space.pk, 'estimate-surfaces': [self.wall.pk],
            'estimate-activity': self.activity.pk, 'finish-thickness': '.015', 'finish-dosage': '1:4',
            'finish-details': '{}', 'finish-material': Material.objects.get(name='Pintura').pk,
            'material-waste_percent': '0', 'finish-yield_per_sack': '.07', 'finish-bucket_liters': '10'}
        data.update(extra)
        return data

    def create(self, **extra):
        response = self.client.post(self.url, self.payload(**extra))
        self.assertEqual(response.status_code, 302, response.context and response.context['finishing_form'].errors)
        return Estimate.objects.latest('pk')

    def test_dosage_defaults_to_only_one_to_four(self):
        from .finishing_forms import FinishingForm
        form = FinishingForm(kind='plaster', activity=self.activity, surfaces=[self.wall])
        self.assertEqual(list(form.fields['dosage'].choices), [('1:4', '1:4 — 4 latas u 8 baldes por bulto')])
        self.assertEqual(form['dosage'].value(), '1:4')
        self.assertTrue(form.fields['dosage'].disabled)
        self.assertTrue(form.fields['dosage'].widget.is_hidden)
        self.assertIsNone(form['bucket_liters'].value())
        self.assertIsNone(form['yield_per_sack'].value())
        self.assertTrue(form.fields['yield_per_sack'].required)
        estimate = self.create()
        self.assertEqual(estimate.calculation_parameters['dosage'], '1:4')

    def test_previous_one_to_three_estimates_keep_saved_dosage_on_edit(self):
        estimate = self.create()
        estimate.calculation_parameters.update(dosage='1:3', yield_per_sack='0.060000')
        estimate.save(update_fields=['calculation_parameters'])
        before = estimate.materials.get().breakdown
        url = reverse('core:estimate_edit', args=[estimate.pk])
        page = self.client.get(url)
        form = page.context['finishing_form']
        self.assertEqual(form['dosage'].value(), '1:3')
        self.assertTrue(form.fields['dosage'].disabled)
        response = self.client.post(url, {'space': self.space.pk, 'surfaces': [self.wall.pk],
            'activity': self.activity.pk, 'finish-thickness': '.015', 'finish-dosage': '1:4',
            'finish-bucket_liters': '10', 'finish-yield_per_sack': '.06', 'finish-details': '{}'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.calculation_parameters['dosage'], '1:3')
        self.assertEqual(estimate.materials.get().breakdown, before)

    def test_document_example_and_both_dosages_without_integer_rounding(self):
        for dosage, sacks, cans, buckets, sand in [('1:3', '2.625', '7.875', '15.75', '.1575'),
                                                  ('1:4', '2.25', '9', '18', '.18')]:
            with self.subTest(dosage=dosage):
                estimate = self.create()
                line = estimate.materials.get()
                parameters = {**estimate.calculation_parameters, 'dosage': dosage,
                    'yield_per_sack': '.06' if dosage == '1:3' else '.07'}
                b = plaster_breakdown(estimate.measured_quantity, parameters)
                self.assertEqual(b['base'], Decimal('.15'))
                self.assertEqual(b['waste'], Decimal('.0075'))
                self.assertEqual(b['total'], Decimal('.1575'))
                self.assertEqual(b['base_sacks'] * Fraction(parameters['yield_per_sack']), Fraction(Decimal('.15')))
                self.assertEqual(b['sacks'], b['base_sacks'] * Fraction(105, 100))
                for key, value in [('sacks', sacks), ('cans', cans), ('buckets', buckets), ('sand_volume', sand)]:
                    self.assertEqual(b[key], Fraction(Decimal(value)))
                self.assertEqual(line.material.name, 'Pañete')
                self.assertEqual(line.unit, 'm³')
                self.assertEqual(line.estimated_quantity, Decimal('.1575'))
                self.assertEqual(estimate.calculation_parameters['bucket_liters'], '10.0000')

    def test_partial_areas_use_their_exact_dimensions_and_do_not_change_wall(self):
        details = {str(self.wall.pk): {'scope': 'partial', 'zones': [
            {'name': 'Zona A', 'width': '1.2345', 'height': '1.2345'},
            {'name': 'Zona B', 'width': '1', 'height': '1'}]}}
        estimate = self.create(**{'finish-details': json.dumps(details)})
        self.assertEqual(estimate.measured_quantity, Decimal('2.52399025'))
        self.assertFalse(estimate.follows_space)
        self.assertEqual(estimate.materials.get().breakdown['area'], Fraction(Decimal('2.52399025')))
        self.assertEqual(self.wall.net_quantity, Decimal('10'))
        tiny = {str(self.wall.pk): {'scope': 'partial', 'zones': [{'name': 'Pequeña', 'width': '.0001', 'height': '.0001'}]}}
        estimate = self.create(**{'finish-details': json.dumps(tiny), 'finish-thickness': '.0001'})
        self.assertEqual(estimate.measured_quantity, Decimal('.00000001'))
        self.assertEqual(estimate.materials.get().breakdown['total'], Fraction(21, 20000000000000))

    def test_periodic_values_show_decimals_in_detail_space_and_report(self):
        self.activity.plaster_yield_14 = Decimal('.11')
        self.activity.save()
        estimate = self.create(**{'finish-yield_per_sack': '.11'})
        line = estimate.materials.get()
        self.assertEqual(line.breakdown['sacks'], Fraction(63, 44))
        self.assertEqual(line.breakdown['base_sacks'], Fraction(15, 11))
        for name, args in [('estimate_detail', [estimate.pk]), ('space_detail', [self.space.pk]), ('report', [])]:
            response = self.client.get(reverse('core:' + name, args=args))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, '1,43 bultos')
            self.assertContains(response, '5,72 latas')
            self.assertNotContains(response, '63/44')
            self.assertNotContains(response, '63/11')
            self.assertNotContains(response, 'Volumen de mortero')
            self.assertNotContains(response, 'Bultos a comprar')

    def test_combined_totals_and_legacy_kg_are_separate(self):
        for surface in (self.wall, self.second):
            self.create(**{'estimate-surfaces': [surface.pk]})
        legacy = Estimate.objects.create(activity=self.activity, space=self.space, surface=self.wall,
            method='manual', quantity_unit='m²', quantity_snapshot=10)
        EstimateMaterial.objects.create(estimate=legacy, material=self.activity.material,
            rate_mode='consumption', rate=2, waste_percent=10)
        totals = summarize_materials(EstimateMaterial.objects.select_related('estimate', 'material'))
        self.assertEqual({row['unit'] for row in totals}, {'bultos', 'latas', 'kg'})
        cement = next(row for row in totals if row['unit'] == 'bultos')
        sand = next(row for row in totals if row['unit'] == 'latas')
        self.assertEqual(cement['estimated'], Fraction(9, 2))
        self.assertEqual(sand['estimated'], Fraction(18))
        self.assertContains(self.client.get(reverse('core:space_detail', args=[self.space.pk])), '4,5 bultos')
        self.assertEqual(legacy.materials.get().estimated_quantity, Decimal('22'))

    def test_manual_yield_works_without_activity_configuration(self):
        self.activity.plaster_yield_14 = None
        self.activity.save()
        estimate = self.create(**{'finish-yield_per_sack': '.13'})
        self.assertEqual(estimate.calculation_parameters['yield_per_sack'], '0.130000')
        self.assertEqual(estimate.materials.get().breakdown['sacks'], Fraction(63, 52))

    def test_invalid_thickness_bucket_and_partial_areas_never_save(self):
        for extra in [{'finish-thickness': '0'}, {'finish-thickness': '-.015'}, {'finish-thickness': '.00001'},
                      *[{'finish-bucket_liters': value} for value in ['', '0', '-1', 'NaN', 'Infinity', '.00001', '1000000']],
                      *[{'finish-yield_per_sack': value} for value in ['', '0', '-1', 'NaN', 'Infinity', '.0000001', '1000000']],
                      {'finish-details': json.dumps({str(self.wall.pk): {'scope': 'partial', 'zones': []}})},
                      {'finish-details': json.dumps({str(self.wall.pk): {'scope': 'partial', 'zones': [
                          {'name': 'Excede', 'width': '6', 'height': '1'}]}})},
                      {'finish-details': json.dumps({'99999': {'scope': 'full'}})}]:
            with self.subTest(extra=extra):
                response = self.client.post(self.url, self.payload(**extra))
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Estimate.objects.exists())

    def test_saved_configuration_survives_admin_changes_and_completed_edit(self):
        estimate = self.create()
        line = estimate.materials.get()
        Consumption.objects.create(line=line, date='2026-11-08', quantity=Decimal('.15'))
        self.activity.plaster_yield_14 = Decimal('.9')
        self.activity.plaster_bucket_liters = Decimal('20')
        self.activity.save()
        data = {'space': self.space.pk, 'surfaces': [self.wall.pk], 'activity': self.activity.pk,
            'finish-thickness': '.02', 'finish-dosage': '1:4', 'finish-bucket_liters': '10',
            'finish-yield_per_sack': '.07', 'finish-details': '{}'}
        url = reverse('core:estimate_edit', args=[estimate.pk])
        self.assertEqual(self.client.post(url, data).status_code, 302)
        estimate.refresh_from_db(); line.refresh_from_db()
        self.assertEqual(estimate.calculation_parameters['yield_per_sack'], '0.070000')
        self.assertEqual(estimate.calculation_parameters['bucket_liters'], '10.0000')
        self.assertEqual(line.estimated_quantity, Decimal('.21'))
        estimate.status = 'completed'; estimate.save()
        data.update({'finish-thickness': '.99', 'finish-yield_per_sack': '.5', 'notes': 'Solo nota'})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.estimated_quantity, Decimal('.21'))
        self.assertEqual(line.actual_quantity, Decimal('.15'))
        estimate.refresh_from_db()
        self.assertEqual(estimate.calculation_parameters['yield_per_sack'], '0.070000')

    def test_supplied_yield_exact_results_and_engineer_bucket_survive_edit(self):
        self.activity.plaster_yield_14 = Decimal('.08')
        self.activity.save(update_fields=['plaster_yield_14'])
        estimate = self.create(**{'finish-dosage': '1:3', 'finish-yield_per_sack': '.08'})
        self.assertEqual(estimate.calculation_parameters['dosage'], '1:4')
        b = estimate.materials.get().breakdown
        self.assertEqual(b['total'], Fraction(Decimal('.1575')))
        self.assertEqual(b['sacks'], Fraction(Decimal('1.96875')))
        self.assertEqual(b['base_sacks'], Fraction(Decimal('1.875')))
        self.assertEqual(b['cans'], Fraction(Decimal('7.875')))
        self.assertEqual(b['buckets'], Fraction(Decimal('15.75')))
        self.assertEqual(b['sand_volume'], Fraction(Decimal('.1575')))
        url = reverse('core:estimate_edit', args=[estimate.pk])
        form = self.client.get(url).context['finishing_form']
        self.assertEqual(Decimal(form['bucket_liters'].value()), Decimal('10'))
        self.assertEqual(Decimal(form['yield_per_sack'].value()), Decimal('.08'))
        response = self.client.post(url, {'space': self.space.pk, 'surfaces': [self.wall.pk],
            'activity': self.activity.pk, 'finish-thickness': '.015',
            'finish-bucket_liters': '20', 'finish-yield_per_sack': '.08', 'finish-details': '{}'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        after = estimate.materials.get().breakdown
        self.assertEqual(after['sand_volume'], Fraction(Decimal('.315')))
        self.assertEqual(after['sacks'], b['sacks'])
        self.assertEqual(after['total'], b['total'])
        self.assertEqual(estimate.calculation_parameters['bucket_liters'], '20.0000')

    def test_bucket_must_be_explicit_even_when_activity_has_a_default(self):
        data = self.payload()
        data.pop('finish-bucket_liters')
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('bucket_liters', response.context['finishing_form'].errors)
        self.assertFalse(Estimate.objects.exists())

    def test_yield_must_be_explicit_and_edit_recalculates_both_sack_counts(self):
        data = self.payload()
        data.pop('finish-yield_per_sack')
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('yield_per_sack', response.context['finishing_form'].errors)
        self.assertFalse(Estimate.objects.exists())
        estimate = self.create(**{'finish-yield_per_sack': '.08'})
        saved = dict(estimate.calculation_parameters)
        url = reverse('core:estimate_edit', args=[estimate.pk])
        self.client.get(url)
        estimate.refresh_from_db()
        self.assertEqual(estimate.calculation_parameters, saved)
        response = self.client.post(url, {'space': self.space.pk, 'surfaces': [self.wall.pk],
            'activity': self.activity.pk, 'finish-thickness': '.015', 'finish-bucket_liters': '10',
            'finish-yield_per_sack': '.16', 'finish-details': '{}'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        b = estimate.materials.get().breakdown
        self.assertEqual(b['base_sacks'], Fraction(Decimal('.9375')))
        self.assertEqual(b['sacks'], Fraction(Decimal('.984375')))
        self.assertEqual(b['total'], Fraction(Decimal('.1575')))
        self.assertEqual(b['sand_volume'], Fraction(Decimal('.07875')))

    def test_surface_changes_recalculate_full_work_and_validate_partial_bounds(self):
        estimate = self.create()
        url = reverse('core:surface_edit', args=[self.wall.pk])
        data = {'name': self.wall.name, 'surface_type': 'wall', 'measurement_method': 'surface', 'width': '5',
            'height': '3', 'deductions-TOTAL_FORMS': '0', 'deductions-INITIAL_FORMS': '0', 'confirm_recalculation': 'on'}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.materials.get().estimated_quantity, Decimal('.23625'))
        self.create(**{'finish-details': json.dumps({str(self.wall.pk): {'scope': 'partial', 'zones': [
            {'name': 'Zona', 'width': '5', 'height': '2'}]}})})
        data.update(width='4')
        self.assertEqual(self.client.post(url, data).status_code, 200)

    def test_consumptions_accept_material_values(self):
        estimate = self.create()
        line = estimate.materials.get()
        self.assertEqual(self.client.post(reverse('core:consumption_new', args=[line.pk]), {
            'cement': '2.25', 'sand': '9', 'date': '2026-11-08'}).status_code, 302)
        self.assertEqual(line.comparison_rows[0]['actual'], Fraction(9, 4))
        self.client.post(reverse('core:estimate_status', args=[estimate.pk]), {'status': 'completed'})
        self.assertContains(self.client.get(reverse('core:estimate_detail', args=[estimate.pk])), '2,25 bultos')
        self.assertTrue(all(row['difference'] == 0 for row in line.comparison_rows))
