import importlib.util
from pathlib import Path
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Activity, Estimate, Material, Project, Space, Surface, SurfaceDeduction


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserDrywallChecks(StaticLiveServerTestCase):
    def test_automatic_exact_preview_save_edit_and_consumption_on_desktop_and_mobile(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de drywall')
        space = Space.objects.create(project=project, name='Oficina')
        ceiling = Surface.objects.create(space=space, name='Techo oficina', surface_type='ceiling',
            measurement_method='area', length=5, width=4)
        SurfaceDeduction.objects.create(surface=ceiling, name='Abertura', width=1, height=2)
        wall = Surface.objects.create(space=space, name='Pared', surface_type='wall', width=4, height=3)
        product, _ = Material.objects.get_or_create(name='Lámina de drywall', defaults={'unit': 'láminas'})
        activity, _ = Activity.objects.get_or_create(name='Cielo raso en drywall', defaults={
            'calculation_kind': 'drywall', 'method': 'manual', 'quantity_unit': 'm²',
            'allowed_surface_types': ['ceiling'], 'material': product})
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                for width in (1440, 390):
                    page = browser.new_page(viewport={'width': width, 'height': 1000})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/')
                    activity_field = page.locator('[name="estimate-activity"], [name="activity"]')
                    self.assertTrue(activity_field.is_disabled())
                    page.locator('[name="estimate-space"]').select_option(str(space.pk))
                    page.locator(f'[name="estimate-surfaces"][value="{ceiling.pk}"]').check()
                    self.assertEqual(activity_field.input_value(), str(activity.pk))
                    self.assertTrue(page.locator(f'[name="estimate-surfaces"][value="{wall.pk}"]').is_disabled())
                    self.assertEqual(page.locator('[data-automatic-product]').input_value(), 'Lámina de drywall (láminas)')
                    result = page.locator('[data-finishing-results]')
                    self.assertIn('6,04 láminas', result.inner_text())
                    self.assertIn('18 m²', result.inner_text())
                    self.assertIn('2,9768 m²', result.inner_text())
                    self.assertEqual(result.locator('.finishing-result').count(), 1)
                    self.assertFalse(page.locator('[data-finishing-additional]').is_visible())
                    self.assertFalse(page.locator('[name="finish-rate"]').is_visible())
                    self.assertEqual(page.locator('#preview-material').inner_text(), '6,04 láminas')
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    page.locator('[data-clear-surfaces]').click()
                    self.assertTrue(activity_field.is_disabled())
                    page.locator(f'[name="estimate-surfaces"][value="{wall.pk}"]').check()
                    self.assertNotIn(str(activity.pk), activity_field.locator('option').evaluate_all('(items) => items.map(i => i.value)'))
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/?surface={ceiling.pk}')
                    self.assertEqual(activity_field.input_value(), str(activity.pk))
                    page.get_by_role('button', name='Guardar estimación').click()
                    page.wait_for_url('**/estimaciones/*/')
                    self.assertIn('6,04', page.locator('.material-numbers').inner_text())
                    self.assertIn('2,9768 m² por lámina', page.locator('.material-meta').inner_text())
                    page.get_by_role('link', name='Editar cálculo').click()
                    self.assertEqual(activity_field.input_value(), str(activity.pk))
                    self.assertTrue(activity_field.is_disabled())
                    self.assertIn('6,04 láminas', result.inner_text())
                    page.get_by_role('button', name='Guardar estimación').click()
                    page.wait_for_url('**/estimaciones/*/')
                    page.get_by_role('link', name='Registrar consumo').click()
                    page.locator('[name="quantity"]').fill('3.1234567891')
                    page.locator('[name="date"]').fill('2026-11-13')
                    page.get_by_role('button', name='Guardar consumo').click()
                    page.wait_for_url('**/estimaciones/*/')
                    self.assertIn('3,12', page.locator('.material-numbers').inner_text())
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()
        self.assertEqual(Estimate.objects.filter(calculation_kind='drywall').count(), 2)
