import re
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import Activity, Estimate, Project, Space, Surface


# A fraction such as 63/44 or 25000/3721; dates and mix ratios (1:4) do not match.
FRACTION = re.compile(r'(?<![\w/.,-])\d+/\d+(?![\w/])')


class ScreenUpdateTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra de decimales')
        self.space = Space.objects.create(project=self.project, name='Oficina')
        self.wall = Surface.objects.create(space=self.space, name='Pared', surface_type='wall', width=5, height=2)
        self.ceiling = Surface.objects.create(space=self.space, name='Techo', surface_type='ceiling',
            measurement_method='area', length=5, width=4)

    def create(self, kind, surface, **extra):
        response = self.client.post(reverse('core:estimate_new'), {
            'estimate-space': self.space.pk, 'estimate-surfaces': [surface.pk],
            'estimate-activity': Activity.objects.get(calculation_kind=kind).pk,
            'finish-details': '{}', **extra})
        self.assertEqual(response.status_code, 302)
        return Estimate.objects.latest('pk')

    def create_periodic_estimates(self):
        return [
            self.create('plaster', self.wall, **{'finish-thickness': '.015',
                'finish-yield_per_sack': '.11', 'finish-bucket_liters': '10'}),
            self.create('painting', self.wall, **{'finish-rate': '9', 'finish-coats': '2'}),
            self.create('stucco', self.wall, **{'finish-rate': '1', 'finish-coats': '1',
                'finish-package_size': '9'}),
            self.create('drywall', self.ceiling),
        ]

    def test_pages_show_decimals_instead_of_divisions(self):
        estimates = self.create_periodic_estimates()
        urls = [reverse('core:space_detail', args=[self.space.pk]), reverse('core:report'),
            *[reverse('core:estimate_detail', args=[item.pk]) for item in estimates]]
        urls += [reverse('core:consumption_new', args=[item.materials.get().pk]) for item in estimates]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                text = re.sub(r'<[^>]+>', ' ', response.content.decode())
                self.assertEqual(FRACTION.findall(text), [])

    def test_excel_stores_results_as_truncated_numbers(self):
        self.create_periodic_estimates()
        response = self.client.get(reverse('core:report_excel'))
        self.assertEqual(response.status_code, 200)
        book = load_workbook(BytesIO(response.content), data_only=True)
        values = [cell.value for sheet in book for row in sheet.iter_rows() for cell in row]
        self.assertEqual([v for v in values if isinstance(v, str) and FRACTION.fullmatch(v.strip())], [])
        numbers = {round(float(v), 10) for v in values if isinstance(v, (int, float))}
        # 63/44 bultos, 63/11 latas and 25000/3721 sheets, without rounding up.
        self.assertTrue({1.43, 5.72, 6.71} <= numbers, numbers)
        formats = {cell.number_format for sheet in book for row in sheet.iter_rows() for cell in row}
        self.assertEqual([f for f in formats if ',' in f], [], 'Excel no debe separar los miles')

    def test_saved_estimate_offers_a_new_one_for_the_same_space(self):
        estimate = self.create('drywall', self.ceiling)
        page = self.client.get(reverse('core:estimate_detail', args=[estimate.pk]))
        url = f'{reverse("core:estimate_new")}?space={self.space.pk}'
        self.assertContains(page, f'href="{url}"')
        self.assertContains(page, 'Agregar nueva estimación')
        form = self.client.get(url).context['form']
        self.assertEqual(form['space'].value(), self.space.pk)

    def test_sidebar_has_no_workspace_footer(self):
        page = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(page, 'Tu espacio de trabajo')
        self.assertNotContains(page, 'sidebar-bottom')

    def test_project_totals_are_grouped_in_cards_with_their_breakdown(self):
        page = self.client.get(reverse('core:project_detail', args=[self.project.pk]))
        self.assertContains(page, 'class="space-total-grid"', count=1)
        self.assertContains(page, 'class="space-total-line"', count=2)
        self.assertContains(page, '<span>Descuentos</span> <b>0 m²</b>', count=2)
