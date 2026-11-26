import importlib.util
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from openpyxl import load_workbook

from .models import Activity, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction
from .test_report_excel import sheet_rows


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserSurfaceTypeTotalsChecks(StaticLiveServerTestCase):
    def test_visible_type_totals_and_excel_agree_without_affecting_surface_disclosures(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de revisión por tipo')
        space = Space.objects.create(project=project, name='Habitación de revisión')
        wall = Surface.objects.create(space=space, name='Pared principal', surface_type='wall', width=5, height=3)
        SurfaceDeduction.objects.create(surface=wall, name='Ventana', width=1, height=2)
        wall2 = Surface.objects.create(space=space, name='Segunda pared', surface_type='wall', width=4, height=3)
        floor = Surface.objects.create(space=space, name='Primer piso', surface_type='floor', measurement_method='area', length=4, width=3)
        floor2 = Surface.objects.create(space=space, name='Piso dividido', surface_type='floor', measurement_method='area',
            floor_layout='two', length=2, width=3, length_second=2, width_second=2)
        SurfaceDeduction.objects.create(surface=floor2, name='Hueco', width=1, height=1)
        ceiling = Surface.objects.create(space=space, name='Primer cielo raso', surface_type='ceiling', measurement_method='area', length=4, width=3)
        ceiling2 = Surface.objects.create(space=space, name='Segundo techo', surface_type='ceiling', measurement_method='area', length=2, width=2)
        material = Material.objects.create(name='Producto de revisión de agrupación', unit='kg')
        activity = Activity.objects.create(name='Actividad de registros anteriores', material=material, method='manual',
            quantity_unit='m²', allowed_surface_types=['wall', 'floor', 'ceiling'])
        # Include historical floor estimates without changing the current floor measurement-only flow.
        for surface in (wall, wall2, floor, floor2, ceiling, ceiling2, wall):
            estimate = Estimate.objects.create(space=space, surface=surface, activity=activity, method='manual',
                quantity_unit='m²', quantity_snapshot=surface.net_quantity)
            EstimateMaterial.objects.create(estimate=estimate, material=material, rate=1, rate_mode='consumption')
        expected = {'wall': ('Paredes', '25 m²'), 'floor': ('Pisos', '21 m²'), 'ceiling': ('Cielos rasos', '16 m²')}
        output = settings.BASE_DIR / 'backups' / 'surface-type-checks'
        output.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page(accept_downloads=True)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                for width in (1440, 390):
                    page.set_viewport_size({'width': width, 'height': 950})
                    page.goto(f'{self.live_server_url}/obras/{project.pk}/')
                    row = page.locator('tbody tr').filter(has=page.get_by_role('link', name=space.name, exact=True))
                    self.assertEqual(row.locator('[data-surface-group]').count(), 3)
                    for kind, (label, quantity) in expected.items():
                        group = row.locator(f'[data-surface-group="{kind}"]')
                        self.assertTrue(group.is_visible())
                        self.assertEqual(group.locator('.space-total-label').inner_text(), label)
                        self.assertEqual(group.locator('[data-space-total]').inner_text(), quantity)
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    page.screenshot(path=str(output / f'totales-{width}.png'), full_page=True)
                    row.get_by_role('link', name=space.name, exact=True).click()
                    page.wait_for_url(f'**/espacios/{space.pk}/')
                    self.assertFalse(page.locator('[data-space-quantity-summary]').is_visible())
                    self.assertFalse(page.locator('[data-space-material-summary]').is_visible())
                    self.assertEqual(page.locator('[data-surface-estimates][open]').count(), 0)
                    card = page.locator('[data-surface-card]').filter(has=page.get_by_role('heading', name=wall.name, exact=True))
                    self.assertEqual(card.locator('[data-surface-net]').inner_text(), '13 m²')
                    self.assertEqual(card.locator('summary .count-pill').inner_text(), '2')
                    card.locator('summary').click()
                    self.assertEqual(card.locator('.surface-estimate:visible').count(), 2)
                    page.goto(f'{self.live_server_url}/reportes/')
                    with page.expect_download() as event:
                        page.get_by_role('link', name='Descargar Excel').click()
                    target = output / f'reporte-{width}.xlsx'
                    self.assertIsNone(event.value.failure())
                    event.value.save_as(target)
                    book = load_workbook(target)
                    try:
                        self.assertEqual(book.sheetnames, ['Resumen', 'Superficies y medidas', 'Actividades'])
                        self.assertEqual({r['Tipo de superficie']: r['Cantidad neta'] for r in sheet_rows(book, 'Areas')},
                            {'Paredes': 25, 'Pisos': 21, 'Cielos rasos': 16})
                        self.assertEqual(len(sheet_rows(book, 'Reporte')), 7)
                        self.assertTrue(all(sheet.freeze_panes is None for sheet in book))
                    finally:
                        book.close()
                self.assertEqual(errors, [])
            finally:
                browser.close()
