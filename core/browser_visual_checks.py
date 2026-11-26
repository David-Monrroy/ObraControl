"""Visual regression checks using isolated data and the existing Chrome workflow."""
import importlib.util
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserVisualChecks(StaticLiveServerTestCase):
    def test_surface_estimates_start_closed_and_open_independently(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de desplegables')
        space = Space.objects.create(project=project, name='Oficina de revisión')
        wall = Surface.objects.create(space=space, name='Pared principal', surface_type='wall', width=5, height=3)
        SurfaceDeduction.objects.create(surface=wall, name='Ventana', width=1, height=2)
        ceiling = Surface.objects.create(space=space, name='Cielo raso', surface_type='ceiling',
            measurement_method='area', width=4, length=3)
        empty = Surface.objects.create(space=space, name='Pared sin estimaciones', surface_type='wall', width=3, height=2)
        material = Material.objects.create(name='Material de prueba de desplegables', unit='kg')
        first = Activity.objects.create(name='Primera actividad', material=material, method='manual',
            quantity_unit='m²', allowed_surface_types=['wall', 'ceiling'])
        second = Activity.objects.create(name='Segunda actividad', material=material, method='manual',
            quantity_unit='m²', allowed_surface_types=['wall'])
        estimates = []
        for surface, activity in [(wall, first), (wall, second), (ceiling, first)]:
            estimate = Estimate.objects.create(space=space, surface=surface, activity=activity,
                method='manual', quantity_unit='m²', quantity_snapshot=surface.net_quantity)
            line = EstimateMaterial.objects.create(estimate=estimate, material=material,
                rate_mode='consumption', rate=1, coats=1, waste_percent=0)
            estimates.append(estimate)
        Consumption.objects.create(line=line, quantity=2, date='2026-11-13')
        out = settings.BASE_DIR / 'docs' / 'redisenio-visual'
        out.mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                for width in (1440, 390):
                    page.set_viewport_size({'width': width, 'height': 950})
                    page.goto(f'{self.live_server_url}/espacios/{space.pk}/')
                    cards = page.locator('[data-surface-card]')
                    wall_card = cards.filter(has=page.get_by_role('heading', name=wall.name, exact=True))
                    ceiling_card = cards.filter(has=page.get_by_role('heading', name=ceiling.name, exact=True))
                    empty_card = cards.filter(has=page.get_by_role('heading', name=empty.name, exact=True))
                    self.assertEqual(page.locator('[data-surface-estimates][open]').count(), 0)
                    self.assertFalse(wall_card.locator('.surface-estimate').first.is_visible())
                    self.assertTrue(wall_card.get_by_text('Ventana', exact=True).is_visible())
                    self.assertEqual(wall_card.locator('[data-surface-net]').inner_text(), '13 m²')
                    self.assertEqual(wall_card.locator('summary .count-pill').inner_text(), '2')
                    self.assertEqual(ceiling_card.locator('summary .count-pill').inner_text(), '1')
                    self.assertEqual(empty_card.locator('summary .count-pill').inner_text(), '0')
                    self.assertEqual(page.get_by_text('Ver medidas y áreas a descontar', exact=True).count(), 0)
                    self.assertEqual(page.locator('[data-total-material]').inner_text().strip(), '38 kg')
                    self.assertFalse(page.locator('[data-space-quantity-summary]').is_visible())
                    self.assertFalse(page.locator('[data-space-material-summary]').is_visible())
                    self.assertTrue(wall_card.locator('[data-surface-net]').is_visible())
                    wall_card.locator('summary').click()
                    self.assertTrue(wall_card.locator('.surface-estimate').first.is_visible())
                    self.assertEqual(wall_card.locator('.surface-estimate').count(), 2)
                    self.assertFalse(ceiling_card.locator('.surface-estimate').is_visible())
                    ceiling_card.locator('summary').focus()
                    page.keyboard.press('Enter')
                    self.assertTrue(ceiling_card.locator('.surface-estimate').is_visible())
                    self.assertTrue(wall_card.locator('.surface-estimate').first.is_visible())
                    wall_card.locator('summary').click()
                    self.assertFalse(wall_card.locator('.surface-estimate').first.is_visible())
                    self.assertTrue(ceiling_card.locator('.surface-estimate').is_visible())
                    empty_card.locator('summary').click()
                    self.assertTrue(empty_card.get_by_text('Aún no hay estimaciones para esta superficie.', exact=True).is_visible())
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    page.evaluate('window.scrollTo({top: 0, behavior: "instant"})')
                    page.screenshot(path=str(out / f'superficies-desplegables-{width}.png'), full_page=True)
                    ceiling_card.get_by_role('link', name='Ver detalle', exact=False).click()
                    page.wait_for_url(f'**/estimaciones/{estimates[-1].pk}/')
                    page.goto(f'{self.live_server_url}/espacios/{space.pk}/')
                    self.assertEqual(page.locator('[data-surface-estimates][open]').count(), 0)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_layout_navigation_field_instructions_and_hidden_formulas(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de revisión visual')
        space = Space.objects.create(project=project, name='Sala de revisión')
        wall = Surface.objects.create(space=space, name='Pared principal', surface_type='wall', width=5, height=3)
        ceiling = Surface.objects.create(space=space, name='Cielo raso', surface_type='ceiling',
            measurement_method='area', length=5, width=3)
        activities = []
        for kind, name, unit in [('painting', 'Pintura', 'L'), ('stucco', 'Estuco', 'kg'),
                ('mortar', 'Sika mortero', 'kg'), ('plaster', 'Pañete', 'm³'),
                ('baseboard', 'Zócalo', 'm'), ('scraping', 'Raspado', 'm²'), ('drywall', 'Drywall', 'láminas')]:
            material = Material.objects.create(name=f'Material visual {kind}', unit=unit)
            activity = Activity.objects.create(name=f'Actividad visual {name}', calculation_kind=kind,
                material=None if kind == 'scraping' else material, method='manual', quantity_unit='m²',
                allowed_surface_types=['ceiling' if kind == 'drywall' else 'wall'])
            activities.append((kind, activity.pk))
        out = settings.BASE_DIR / 'docs' / 'redisenio-visual'
        out.mkdir(exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                for width in (1440, 1024, 390):
                    page.set_viewport_size({'width': width, 'height': 950})
                    for route in ('/', '/obras/', f'/obras/{project.pk}/', f'/espacios/{space.pk}/',
                            '/estimaciones/', '/reportes/', f'/espacios/{space.pk}/superficies/nueva/'):
                        response = page.goto(self.live_server_url + route)
                        self.assertEqual(response.status, 200)
                        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    page.goto(self.live_server_url + '/estimaciones/nueva/')
                    self.assertEqual(page.locator('nav.sidebar-nav a').evaluate_all('(items) => items.map(a => new URL(a.href).pathname)'),
                        ['/', '/obras/', '/estimaciones/', '/reportes/'])
                    if width == 390:
                        page.locator('[data-menu-toggle]').click()
                        self.assertTrue(page.locator('#sidebar').evaluate('(e) => e.classList.contains("open")'))
                        page.get_by_role('navigation').get_by_role('link', name='Estimaciones', exact=True).click()
                        page.wait_for_url('**/estimaciones/')
                        page.goto(self.live_server_url + '/estimaciones/nueva/')
                    page.locator('[name="estimate-space"]').select_option(str(space.pk))
                    page.locator(f'[name="estimate-surfaces"][value="{wall.pk}"]').check()
                    for kind, activity_id in activities:
                        if kind == 'drywall':
                            page.locator('[data-clear-surfaces]').click()
                            page.locator(f'[name="estimate-surfaces"][value="{ceiling.pk}"]').check()
                        page.locator('[name="estimate-activity"]').select_option(str(activity_id))
                        self.assertFalse(page.locator('[data-finishing-formula]').is_visible())
                        visible_fields = page.locator('[data-finishing-panel] .field:visible')
                        for index in range(visible_fields.count()):
                            self.assertTrue(visible_fields.nth(index).locator('.help').is_visible())
                        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                        if width in (1440, 390) and kind in ('plaster', 'drywall'):
                            page.screenshot(path=str(out / f'{kind}-{width}.png'), full_page=True)
                self.assertEqual(errors, [])
            finally:
                browser.close()
