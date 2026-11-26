"""Optional Chrome check using Django's isolated test database."""
import importlib.util
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Activity, Material, Project, Space, Surface, Estimate, EstimateMaterial, Consumption


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserMeasurementChecks(StaticLiveServerTestCase):
    def test_full_workflow_and_mobile(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de demostración')
        activity = Activity.objects.create(name='Acabado de prueba', method='manual', quantity_unit='m²', allowed_surface_types=['wall'])
        material = Material.objects.create(name='Pintura de prueba', unit='L')
        activity.material = material
        activity.save(update_fields=['material'])
        worker = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(worker.shutdown)
        def query(callback):
            return worker.submit(callback).result()
        def capture(page, name, full_page=False):
            page.evaluate('scrollTo(0, 0)')
            page.screenshot(path=str(settings.BASE_DIR / 'docs' / name), full_page=full_page)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1050})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'{self.live_server_url}/obras/{project.pk}/espacios/nuevo/')
                self.assertEqual(page.locator('[name="width"]').count(), 0)
                page.locator('[name="name"]').fill('Aula principal')
                page.locator('[name="level"]').fill('Segundo piso')
                page.locator('button.button-primary[type="submit"]').click()
                page.wait_for_url('**/espacios/*/')
                space = query(lambda: Space.objects.get(project=project))
                page.get_by_role('link', name='Agregar superficie', exact=True).first.click()
                page.wait_for_url('**/superficies/nueva/')
                self.assertEqual(page.locator('[data-deduction-row]').count(), 0)
                self.assertEqual(page.locator('[name="name"]').input_value(), '')
                page.locator('[name="name"]').fill('Frente norte')
                page.locator('[name="surface_type"]').select_option('wall')
                page.locator('[name="width"]').fill('5')
                page.locator('[name="height"]').fill('3')
                for name, width, height in [('Abertura lateral', '1', '1'), ('Abertura alta', '1', '1'), ('Acceso', '1', '2')]:
                    page.locator('[data-add-deduction]').click()
                    row = page.locator('[data-deduction-row]').last
                    self.assertEqual(row.locator('[data-deduction-name]').input_value(), '')
                    row.locator('[data-deduction-name]').fill(name)
                    row.locator('[data-deduction-width]').fill(width)
                    row.locator('[data-deduction-height]').fill(height)
                self.assertEqual(page.locator('[data-space-net]').inner_text(), '11 m²')
                page.locator('[data-add-deduction]').click()
                page.locator('[data-deduction-row]').last.locator('[data-remove-deduction]').click()
                self.assertTrue(page.locator('[data-space-form]').evaluate('(form) => form.checkValidity()'))
                capture(page, 'superficie-desktop.png', True)
                page.get_by_role('button', name='Guardar y agregar otra', exact=True).click()
                page.wait_for_url('**/superficies/nueva/')
                self.assertEqual(page.locator('[name="name"]').input_value(), '')
                page.locator('[name="name"]').fill('Frente sur')
                page.locator('[name="surface_type"]').select_option('wall')
                page.locator('[name="width"]').fill('4')
                page.locator('[name="height"]').fill('3')
                page.get_by_role('button', name='Guardar', exact=True).click()
                page.wait_for_url(f'**/espacios/{space.pk}/')
                self.assertEqual(page.locator('[data-surface-card]').count(), 2)
                self.assertEqual(page.locator('[data-space-total]').inner_text(), '23 m²')
                surfaces = query(lambda: list(Surface.objects.filter(space=space).order_by('id')))
                for surface, quantity, total in zip(surfaces, ['11 m²', '12 m²'], ['2,42 L', '2,64 L']):
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/?space={space.pk}')
                    self.assertEqual(page.locator('input[name="estimate-width"]').count(), 0)
                    self.assertTrue(page.locator('[name="estimate-activity"]').is_disabled())
                    page.locator(f'[name="estimate-surfaces"][value="{surface.pk}"]').check()
                    page.locator('[name="estimate-activity"]').select_option(str(activity.pk))
                    self.assertEqual(page.locator('[name="estimate-surfaces"]:checked').count(), 1)
                    self.assertEqual(page.locator('#preview-quantity').inner_text(), quantity)
                    self.assertEqual(page.locator('[data-assigned-material]').input_value(), 'Pintura de prueba (L)')
                    self.assertFalse(page.locator('[name="material-material"]').is_visible())
                    page.locator('[name="material-rate"]').fill('10')
                    page.locator('[name="material-coats"]').fill('2')
                    page.locator('[name="material-waste_percent"]').fill('10')
                    self.assertEqual(page.locator('#preview-material').inner_text(), total)
                    self.assertEqual(page.locator('.individual-preview-row').count(), 1)
                    capture(page, 'estimacion-desktop.png', True)
                    page.get_by_role('button', name='Guardar estimación').click()
                    page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                page.goto(f'{self.live_server_url}/espacios/{space.pk}/')
                self.assertEqual(query(lambda: space.estimates.count()), 2)
                self.assertEqual(page.locator('[data-total-material]').inner_text().strip(), '5,06 L')
                capture(page, 'espacio-desktop.png', True)
                page.goto(f'{self.live_server_url}/obras/{project.pk}/')
                self.assertEqual(page.locator('[data-space-total]').inner_text(), '23 m²')
                capture(page, 'obra-desktop.png', True)

                page.set_viewport_size({'width': 390, 'height': 844})
                page.goto(f'{self.live_server_url}/superficies/{surfaces[0].pk}/editar/')
                page.locator('[name="width"]').fill('6')
                page.get_by_role('button', name='Guardar', exact=True).click()
                self.assertTrue(page.locator('.field-error').filter(has_text='Confirma el recálculo').is_visible())
                self.assertEqual(query(lambda: Surface.objects.get(pk=surfaces[0].pk).width), 5)
                page.locator('[name="confirm_recalculation"]').check()
                page.get_by_role('button', name='Guardar', exact=True).click()
                page.wait_for_url(f'**/espacios/{space.pk}/')
                self.assertEqual(page.locator('[data-space-total]').inner_text(), '26 m²')
                self.assertEqual(query(lambda: surfaces[0].estimates.get().measured_quantity), 14)
                self.assertEqual(query(lambda: surfaces[1].estimates.get().measured_quantity), 12)
                self.assertEqual(page.evaluate('document.documentElement.scrollWidth - innerWidth'), 0)
                capture(page, 'espacio-mobile.png')
                page.goto(f'{self.live_server_url}/estimaciones/nueva/?surface={surfaces[0].pk}')
                page.locator('[name="estimate-activity"]').select_option(str(activity.pk))
                self.assertEqual(page.locator('#preview-quantity').inner_text(), '14 m²')
                self.assertEqual(page.evaluate('document.documentElement.scrollWidth - innerWidth'), 0)
                capture(page, 'estimacion-mobile.png')
                page.goto(f'{self.live_server_url}/espacios/{space.pk}/superficies/nueva/')
                for method, visible, hidden in [('length', 'length', 'height'), ('area', 'width', 'height'), ('manual', 'direct_quantity', 'width')]:
                    page.locator('[name="measurement_method"]').select_option(method)
                    self.assertTrue(page.locator(f'[name="{visible}"]').is_visible())
                    self.assertFalse(page.locator(f'[name="{hidden}"]').is_visible())
                self.assertEqual(errors, [])
            finally:
                browser.close()


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserDeletionChecks(StaticLiveServerTestCase):
    def test_cancel_and_confirm_each_level(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de demostración de eliminación')
        space = Space.objects.create(project=project, name='Oficina de prueba')
        surface = Surface.objects.create(space=space, name='Superficie de prueba', width=5, height=3)
        activity = Activity.objects.create(name='Actividad de prueba', method='manual', quantity_unit='m²')
        material = Material.objects.create(name='Material de prueba', unit='L')
        estimate = Estimate.objects.create(space=space, surface=surface, activity=activity,
            method='manual', quantity_unit='m²', quantity_snapshot=15)
        line = EstimateMaterial.objects.create(estimate=estimate, material=material, rate=10)
        Consumption.objects.create(line=line, quantity=1, date='2026-10-25')
        worker = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(worker.shutdown)
        def query(callback):
            return worker.submit(callback).result()

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'{self.live_server_url}/obras/')
                page.locator(f'[data-delete-confirm][href="/eliminar/obra/{project.pk}/"]').click()
                modal = page.locator('#delete-dialog')
                modal.wait_for(state='visible')
                self.assertTrue(modal.is_visible())
                self.assertEqual(modal.locator('[data-delete-name]').inner_text(), project.name)
                self.assertEqual(modal.get_by_role('button', name='Cancelar').evaluate('(e) => e === document.activeElement'), True)
                modal.get_by_role('button', name='Cancelar').click()
                self.assertFalse(modal.is_visible())
                self.assertTrue(query(lambda: Project.objects.filter(pk=project.pk).exists()))
                page.goto(f'{self.live_server_url}/obras/{project.pk}/')
                page.locator(f'[data-delete-confirm][href="/eliminar/espacio/{space.pk}/"]').click()
                modal.wait_for(state='visible')
                self.assertTrue(modal.is_visible())
                page.keyboard.press('Escape')
                self.assertFalse(modal.is_visible())
                self.assertTrue(query(lambda: Space.objects.filter(pk=space.pk).exists()))
                page.goto(f'{self.live_server_url}/espacios/{space.pk}/')
                page.locator(f'[data-delete-confirm][href="/eliminar/superficie/{surface.pk}/"]').click()
                modal.wait_for(state='visible')
                self.assertTrue(modal.is_visible())
                self.assertIn('Registros de consumo', modal.locator('[data-delete-impact]').inner_text())
                page.screenshot(path=str(settings.BASE_DIR / 'docs' / 'eliminar-desktop.png'))
                page.set_viewport_size({'width': 390, 'height': 844})
                self.assertEqual(page.evaluate('document.documentElement.scrollWidth - innerWidth'), 0)
                page.screenshot(path=str(settings.BASE_DIR / 'docs' / 'eliminar-mobile.png'))
                modal.wait_for(state='visible')
                modal.get_by_role('button', name='Sí, eliminar').click()
                page.wait_for_url(f'**/espacios/{space.pk}/')
                self.assertFalse(query(lambda: Surface.objects.filter(pk=surface.pk).exists()))
                self.assertTrue(query(lambda: Space.objects.filter(pk=space.pk).exists()))
                self.assertFalse(query(lambda: Consumption.objects.filter(line__estimate=estimate).exists()))
                page.locator(f'[data-delete-confirm][href="/eliminar/espacio/{space.pk}/"]').click()
                modal.wait_for(state='visible')
                modal.get_by_role('button', name='Sí, eliminar').click()
                page.wait_for_url(f'**/obras/{project.pk}/')
                self.assertFalse(query(lambda: Space.objects.filter(pk=space.pk).exists()))
                page.locator(f'[data-delete-confirm][href="/eliminar/obra/{project.pk}/"]').click()
                modal.wait_for(state='visible')
                modal.get_by_role('button', name='Sí, eliminar').click()
                page.wait_for_url('**/obras/')
                self.assertFalse(query(lambda: Project.objects.filter(pk=project.pk).exists()))
                self.assertEqual(errors, [])
            finally:
                browser.close()


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserActivitySelectionChecks(StaticLiveServerTestCase):
    def test_surface_first_filter_and_reset_on_desktop_and_mobile(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra de selección')
        space = Space.objects.create(project=project, name='Espacio de selección')
        wall = Surface.objects.create(space=space, name='Frente norte', surface_type='wall', width=5, height=3)
        floor = Surface.objects.create(space=space, name='Zona inferior', surface_type='floor', width=5, height=6)
        ceiling = Surface.objects.create(space=space, name='Zona superior', surface_type='ceiling', width=5, height=6)
        pending = Surface.objects.create(space=space, name='Por revisar', surface_type='wall', width=5, height=3,
            needs_measurement_review=True)
        other_space = Space.objects.create(project=project, name='Otro espacio')
        other_wall = Surface.objects.create(space=other_space, name='Otra pared', surface_type='wall', width=4, height=3)
        wall_activity = Activity.objects.create(name='Acabado de paredes', method='manual', quantity_unit='m²', allowed_surface_types=['wall'])
        floor_activity = Activity.objects.create(name='Acabado de pisos', method='manual', quantity_unit='m²', allowed_surface_types=['floor'])
        common = Activity.objects.create(name='Acabado de paredes y techos', method='manual', quantity_unit='m²', allowed_surface_types=['wall', 'ceiling'])
        drywall_material, _ = Material.objects.get_or_create(name='Lámina de drywall', defaults={'unit': 'láminas'})
        drywall, _ = Activity.objects.get_or_create(name='Cielo raso en drywall', defaults={
            'calculation_kind': 'drywall', 'method': 'manual', 'quantity_unit': 'm²',
            'allowed_surface_types': ['ceiling'], 'material': drywall_material})
        assigned_material = Material.objects.create(name='Pintura de selección', unit='L')
        Activity.objects.filter(pk__in=[wall_activity.pk, floor_activity.pk, common.pk]).update(material=assigned_material)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                for width in (1440, 390):
                    page = browser.new_page(viewport={'width': width, 'height': 950})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/')
                    activity = page.locator('[name="estimate-activity"]')
                    material = page.locator('[name="material-material"]')
                    self.assertTrue(activity.is_disabled())
                    self.assertTrue(material.is_disabled())
                    self.assertEqual(page.locator('nav a[href="/catalogo/"]').count(), 0)
                    page.locator('[name="estimate-space"]').select_option(str(space.pk))
                    self.assertTrue(activity.is_disabled())
                    def choose(surface):
                        return page.locator(f'[name="estimate-surfaces"][value="{surface.pk}"]')
                    self.assertEqual(page.locator('[data-select-surfaces]').count(), 0)
                    self.assertTrue(choose(pending).is_disabled())
                    self.assertEqual(choose(floor).count(), 0)
                    self.assertTrue(choose(ceiling).is_enabled())
                    # Chrome can restore the checkbox without an input/change event.
                    page.evaluate('''id => {
                        document.querySelector(`[name="estimate-surfaces"][value="${id}"]`).checked = true;
                        window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));
                    }''', str(wall.pk))
                    page.wait_for_function('!document.querySelector("[name=estimate-activity]").disabled')
                    self.assertEqual(choose(floor).count(), 0)
                    self.assertTrue(choose(ceiling).is_disabled())
                    self.assertTrue(choose(wall).is_enabled())
                    choose(wall).uncheck()
                    self.assertEqual(choose(floor).count(), 0)
                    self.assertTrue(choose(ceiling).is_enabled())
                    self.assertTrue(choose(pending).is_disabled())
                    choose(wall).check()
                    options = activity.locator('option').evaluate_all('(items) => items.map(item => item.value)')
                    self.assertIn(str(wall_activity.pk), options)
                    self.assertIn(str(common.pk), options)
                    self.assertNotIn(str(floor_activity.pk), options)
                    self.assertFalse(activity.is_disabled())
                    self.assertTrue(material.is_disabled())
                    activity.select_option(str(wall_activity.pk))
                    self.assertTrue(material.is_disabled())
                    self.assertEqual(page.locator('[data-assigned-material]').input_value(), 'Pintura de selección (L)')
                    self.assertTrue(choose(ceiling).is_disabled())
                    # Attempt a real click without Playwright waiting for this
                    # intentionally disabled control to become enabled.
                    choose(ceiling).locator('..').click(force=True)
                    self.assertEqual(page.locator('[name="estimate-surfaces"]:checked').count(), 1)
                    self.assertEqual(activity.input_value(), str(wall_activity.pk))
                    choose(wall).uncheck()
                    choose(ceiling).check()
                    self.assertEqual(activity.input_value(), str(drywall.pk))
                    self.assertTrue(material.is_disabled())
                    options = activity.locator('option').evaluate_all('(items) => items.map(item => item.value)')
                    self.assertEqual(set(options), {'', str(common.pk), str(drywall.pk)})
                    activity.select_option(str(common.pk))
                    self.assertTrue(material.is_disabled())
                    self.assertEqual(page.locator('[data-assigned-material]').input_value(), 'Pintura de selección (L)')
                    self.assertEqual(choose(floor).count(), 0)
                    page.locator('[data-clear-surfaces]').click()
                    self.assertEqual(choose(floor).count(), 0)
                    self.assertTrue(choose(pending).is_disabled())
                    choose(wall).check()
                    options = activity.locator('option').evaluate_all('(items) => items.map(item => item.value)')
                    self.assertNotIn(str(floor_activity.pk), options)
                    self.assertIn(str(wall_activity.pk), options)
                    activity.select_option(str(wall_activity.pk))
                    page.evaluate('scrollTo(0, 0)')
                    page.screenshot(path=str(settings.BASE_DIR / 'docs' / f'filtro-actividad-{width}.png'), full_page=width > 700)
                    self.assertEqual(page.evaluate('document.documentElement.scrollWidth - innerWidth'), 0)
                    page.locator('[data-clear-surfaces]').click()
                    self.assertTrue(activity.is_disabled())
                    self.assertEqual(activity.input_value(), '')
                    self.assertTrue(material.is_disabled())
                    # Reconcile several checks restored by the browser to one.
                    page.evaluate('''ids => {
                        for (const id of ids) document.querySelector(`[name="estimate-surfaces"][value="${id}"]`).checked = true;
                        window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));
                    }''', [wall.pk, ceiling.pk])
                    page.wait_for_function('document.querySelectorAll("[name=estimate-surfaces]:checked").length === 1')
                    page.locator('[name="estimate-space"]').select_option(str(other_space.pk))
                    self.assertEqual(page.locator('[name="estimate-surfaces"]:checked').count(), 0)
                    self.assertTrue(choose(other_wall).is_enabled())
                    self.assertTrue(activity.is_disabled())
                    choose(other_wall).check()
                    page.locator('[name="estimate-space"]').select_option(str(space.pk))
                    self.assertTrue(choose(wall).is_enabled())
                    self.assertEqual(choose(floor).count(), 0)
                    self.assertTrue(choose(pending).is_disabled())
                    self.assertTrue(activity.is_disabled())
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()
