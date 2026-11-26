"""Numbers must be easy to read: no surplus zeros and nothing that looks like thousands."""
import re
from decimal import Decimal
from fractions import Fraction
from io import BytesIO

from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .finishing import decimal_quantity, quantity_places
from .models import Activity, Consumption, Estimate, PlasterConsumption, Project, Space, Surface

# 5,000 · 5,500 · 35,750 · 0,800 (surplus zeros) and 5.000 (dot).
SURPLUS_ZEROS = re.compile(r'(?<![\d,.])\d+,\d*0(?![\d])')
DOTTED = re.compile(r'(?<![\d.])\d+\.\d+(?![\d.])')


def visible_text(response):
    html = re.sub(r'<(script|style|template)\b.*?</\1>', ' ', response.content.decode(), flags=re.S)
    return re.sub(r'<[^>]+>', ' ', html)


class DisplayFilterTests(TestCase):
    def render(self, source, value, **extra):
        return Template('{% load quantities %}' + source).render(Context({'v': value, **extra}))

    def test_surplus_zeros_and_thousands_separator_never_appear(self):
        for value, expected in [('5.000', '5'), ('5.0004', '5'), ('5.5', '5,5'), ('35.750', '35,75'),
                ('0.800', '0,8'), ('5000', '5000'), ('5000.50', '5000,5'), ('1234567', '1234567'), ('0', '0')]:
            for name in ('measure', 'result_quantity', 'entered'):
                with self.subTest(value=value, filter=name):
                    shown = self.render('{{ v|' + name + ' }}', Decimal(value))
                    if name == 'entered' and value == '5.0004':
                        expected_here = '5,0004'
                    else:
                        expected_here = expected
                    self.assertEqual(shown, expected_here)

    def test_materials_show_two_decimals_and_measures_three_without_rounding(self):
        for unit in ('kg', 'L', 'bultos', 'latas', 'láminas', 'und', 'caja'):
            self.assertEqual(quantity_places(unit), 2)
            self.assertEqual(self.render('{{ v|material_quantity:u }}', Decimal('5.129'), u=unit), '5,12')
        for unit in ('m', 'm²', 'm³', 'm2'):
            self.assertEqual(quantity_places(unit), 3)
            self.assertEqual(self.render('{{ v|material_quantity:u }}', Decimal('5.1299'), u=unit), '5,129')
        self.assertEqual(decimal_quantity(Fraction(-1999, 1000), 2), '-1,99')
        self.assertEqual(decimal_quantity(Fraction(-1, 1000), 2), '0')
        self.assertEqual(decimal_quantity(None, 2), '')

    def test_difference_never_shows_plus_zero(self):
        for value, expected in [('0.004', ''), ('0.01', '+'), ('-1', ''), ('0', '')]:
            self.assertEqual(self.render('{{ v|difference_sign:"kg" }}', Decimal(value)), expected)


class DisplayPageTests(TestCase):
    def setUp(self):
        self.space = Space.objects.create(project=Project.objects.create(name='Obra de números'), name='Sala')
        self.wall = Surface.objects.create(space=self.space, name='Pared', surface_type='wall', width='5.5', height=1000)

    def create(self, kind, **extra):
        response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.space.pk, 'estimate-surfaces': [self.wall.pk],
            'estimate-activity': Activity.objects.get(calculation_kind=kind).pk, 'finish-details': '{}', **extra})
        self.assertEqual(response.status_code, 302)
        return Estimate.objects.latest('pk')

    def test_every_page_shows_clean_numbers(self):
        stucco = self.create('stucco', **{'finish-rate': '0.8', 'finish-coats': '2', 'finish-package_size': '20'})
        plaster = self.create('plaster', **{'finish-thickness': '.015', 'finish-yield_per_sack': '.08',
            'finish-bucket_liters': '10'})
        scraping = self.create('scraping')
        use = Consumption.objects.create(line=stucco.materials.get(), quantity='5000.000', date='2026-11-26')
        both = PlasterConsumption.objects.create(line=plaster.materials.get(), cement='5.0000', sand=0, date='2026-11-26')
        for item in (stucco, plaster):
            self.client.post(reverse('core:estimate_status', args=[item.pk]), {'status': 'completed'})
        urls = [reverse('core:project_detail', args=[self.space.project_id]), reverse('core:space_detail', args=[self.space.pk]),
            reverse('core:report'), reverse('core:estimate_list'),
            *[reverse('core:estimate_detail', args=[item.pk]) for item in (stucco, plaster, scraping)],
            reverse('core:consumption_new', args=[stucco.materials.get().pk])]
        for url in urls:
            with self.subTest(url=url):
                text = visible_text(self.client.get(url))
                # Fixed conversion constants (1 galón = 3,785 L) are not results.
                self.assertEqual(SURPLUS_ZEROS.findall(text), [])
                self.assertEqual(DOTTED.findall(text), [])
        detail = visible_text(self.client.get(reverse('core:estimate_detail', args=[stucco.pk])))
        self.assertIn('5000 kg', ' '.join(detail.split()))
        self.assertEqual(str(use).split(' · ')[0], '5000 kg')
        self.assertTrue(str(both).startswith('5 bultos · 0 latas'))

    def test_edit_boxes_are_filled_without_surplus_zeros(self):
        stucco = self.create('stucco', **{'finish-rate': '0.8', 'finish-coats': '2', 'finish-package_size': '20'})
        use = Consumption.objects.create(line=stucco.materials.get(), quantity='5.000', date='2026-11-26')
        page = self.client.get(reverse('core:surface_edit', args=[self.wall.pk]))
        self.assertContains(page, 'name="width" value="5.5"')
        self.assertContains(page, 'name="height" value="1000"')
        page = self.client.get(reverse('core:estimate_edit', args=[stucco.pk]))
        self.assertContains(page, 'name="finish-rate" value="0.8"')
        self.assertContains(page, 'name="finish-package_size" value="20"')
        url = reverse('core:consumption_edit', args=[use.pk])
        self.assertContains(self.client.get(url), 'name="quantity" value="5"')
        # Saving the form exactly as it is filled keeps the same quantity.
        self.assertEqual(self.client.post(url, {'quantity': '5', 'date': '2026-11-26'}).status_code, 302)
        use.refresh_from_db()
        self.assertEqual(use.quantity, 5)

    def test_stored_values_and_calculations_are_not_changed_by_the_display(self):
        stucco = self.create('stucco', **{'finish-rate': '0.7777', 'finish-coats': '1', 'finish-package_size': '20'})
        line = stucco.materials.get()
        before = (line.estimated_quantity, line.breakdown['exact_total'], line.rate, stucco.measured_quantity)
        for url in (reverse('core:estimate_detail', args=[stucco.pk]), reverse('core:report_excel')):
            self.assertEqual(self.client.get(url).status_code, 200)
        line.refresh_from_db()
        self.assertEqual((line.estimated_quantity, line.breakdown['exact_total'], line.rate,
            Estimate.objects.get(pk=stucco.pk).measured_quantity), before)
        self.assertEqual(line.estimated_quantity, Decimal('4491.218'))
        book = load_workbook(BytesIO(self.client.get(reverse('core:report_excel')).content), data_only=True)
        numbers = {Decimal(str(cell.value)) for sheet in book for row in sheet.iter_rows() for cell in row
            if isinstance(cell.value, (int, float))}
        self.assertIn(Decimal('4491.21'), numbers)
