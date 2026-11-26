import importlib.util
import re
from pathlib import Path
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Activity, Estimate, Material, Project, Space


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserVinylChecks(StaticLiveServerTestCase):
    def test_floor_area_can_be_saved_and_edited_without_any_estimation(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de pisos')
        space = Space.objects.create(project=project, name='Sala')
        material, _ = Material.objects.get_or_create(name='Piso vinílico', defaults={'unit': 'm²'})
        activity, _ = Activity.objects.get_or_create(name='Piso vinílico', defaults={
            'method': 'area', 'quantity_unit': 'm²', 'allowed_surface_types': ['floor'],
            'calculation_kind': 'vinyl', 'material': material})
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                for width in (1440, 390):
                    page = browser.new_page(viewport={'width': width, 'height': 1000})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(f'{self.live_server_url}/espacios/{space.pk}/superficies/nueva/')
                    self.assertFalse(page.locator('[data-floor-layout-group]').is_visible())
                    page.locator('[name="name"]').fill(f'Piso {width}')
                    page.locator('[name="surface_type"]').select_option('floor')
                    self.assertEqual(page.locator('[name="measurement_method"]').input_value(), 'area')
                    self.assertTrue(page.locator('[name="floor_layout"]').is_visible())
                    self.assertFalse(page.locator('[name="height"]').is_visible())
                    self.assertTrue(page.locator('[name="length_second"]').is_disabled())
                    page.locator('[name="width"]').fill('3')
                    page.locator('[name="length"]').fill('4')
                    self.assertEqual(page.locator('[data-space-net]').inner_text(), '12 m²')
                    page.locator('[name="floor_layout"]').select_option('two')
                    self.assertTrue(page.locator('[name="width_second"]').is_visible())
                    self.assertEqual(page.locator('[data-space-net]').inner_text(), '—')
                    page.locator('[name="width_second"]').fill('1.5')
                    page.locator('[name="length_second"]').fill('2')
                    self.assertEqual(page.locator('[data-space-gross]').inner_text(), '15 m²')
                    page.locator('[data-add-deduction]').click()
                    page.locator('[data-deduction-name]').fill('Zona sin intervenir')
                    page.locator('[data-deduction-width]').fill('.5')
                    page.locator('[data-deduction-height]').fill('2')
                    self.assertEqual(page.locator('[data-space-net]').inner_text(), '14 m²')
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    page.get_by_role('button', name='Guardar', exact=True).click()
                    page.wait_for_url(f'**/espacios/{space.pk}/')
                    card = page.locator('[data-surface-card]').filter(has=page.get_by_role('heading', name=f'Piso {width}', exact=True))
                    self.assertIn('Parte 2:', card.inner_text())
                    self.assertEqual(card.get_by_role('link', name='Estimar', exact=True).count(), 0)
                    self.assertEqual(page.get_by_role('link', name='Crear estimación', exact=True).count(), 0)
                    self.assertEqual(card.locator('[data-surface-net]').inner_text(), '14 m²')
                    self.assertNotIn('Estimaciones individuales', card.inner_text())
                    edit = card.get_by_role('link', name='Editar medidas', exact=True)
                    surface_id = re.search(r'/superficies/(\d+)/editar/', edit.get_attribute('href')).group(1)
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/?surface={surface_id}')
                    page.wait_for_url(f'**/espacios/{space.pk}/')
                    edit.click()
                    self.assertEqual(page.locator('[name="floor_layout"]').input_value(), 'two')
                    self.assertEqual(page.locator('[name="length_second"]').input_value(), '2')
                    self.assertEqual(page.locator('[data-space-net]').inner_text(), '14 m²')
                    page.locator('[name="length_second"]').fill('4')
                    page.get_by_role('button', name='Guardar', exact=True).click()
                    page.wait_for_url(f'**/espacios/{space.pk}/')
                    card = page.locator('[data-surface-card]').filter(has=page.get_by_role('heading', name=f'Piso {width}', exact=True))
                    self.assertIn('17 m²', card.inner_text())
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()
        self.assertEqual(Estimate.objects.count(), 0)
