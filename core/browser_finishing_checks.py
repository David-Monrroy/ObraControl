import importlib.util
import re
from decimal import Decimal
from pathlib import Path
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Activity, Material, Project, Space, Surface


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserFinishingChecks(StaticLiveServerTestCase):
    def test_panete_material_is_automatic_and_only_one_is_saved(self):
        from playwright.sync_api import sync_playwright

        material, _ = Material.objects.get_or_create(name='Pañete', defaults={'unit': 'kg'})
        activity, _ = Activity.objects.get_or_create(name='Pañete de paredes', defaults={
            'method': 'manual', 'quantity_unit': 'm²', 'allowed_surface_types': ['wall']})
        activity.material = material
        activity.calculation_kind = 'plaster'
        activity.plaster_yield_13 = Decimal('.06')
        activity.plaster_yield_14 = Decimal('.07')
        activity.plaster_bucket_liters = Decimal('10')
        activity.save()
        missing = Activity.objects.create(name='Pañete sin configuración', calculation_kind='plaster',
            method='manual', quantity_unit='m²', allowed_surface_types=['wall'], material=material)
        project = Project.objects.create(name='Prueba de material de pañete')
        space = Space.objects.create(project=project, name='Sala')
        wall = Surface.objects.create(space=space, name='Frente', surface_type='wall', width=7, height=5)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                for viewport in (1440, 390):
                    page = browser.new_page(viewport={'width': viewport, 'height': 950})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(f'{self.live_server_url}/estimaciones/nueva/?surface={wall.pk}')
                    page.locator('[name="estimate-activity"]').select_option(str(missing.pk))
                    page.locator('[name="finish-thickness"]').fill('0.015')
                    self.assertEqual(page.locator('[name="finish-dosage"]').input_value(), '1:4')
                    self.assertTrue(page.locator('[data-estimate-form] button[type="submit"]').is_disabled())
                    self.assertEqual(page.locator('[name="finish-yield_per_sack"]').input_value(), '')
                    self.assertTrue(page.locator('[name="finish-yield_per_sack"]').is_enabled())
                    page.locator('[name="finish-bucket_liters"]').fill('10')
                    page.locator('[name="finish-yield_per_sack"]').fill('.08')
                    self.assertTrue(page.locator('[data-estimate-form] button[type="submit"]').is_enabled())
                    page.locator('[name="estimate-activity"]').select_option(str(activity.pk))
                    # An activity's stored R must never replace the manual input.
                    self.assertEqual(page.locator('[name="finish-yield_per_sack"]').input_value(), '.08')
                    page.locator('[name="finish-yield_per_sack"]').fill('')
                    page.locator('[name="finish-bucket_liters"]').fill('')
                    panel = page.locator('[data-finishing-panel]')
                    self.assertTrue(panel.is_visible())
                    self.assertFalse(panel.locator('.finishing-rule').is_visible())
                    self.assertEqual(panel.locator('[data-finishing-formula]').inner_text(), '')
                    self.assertEqual(panel.locator('[data-finishing-note]').inner_text(), '')
                    self.assertEqual(page.locator('select[name="finish-dosage"]').count(), 0)
                    self.assertTrue(panel.locator('[data-fixed-dosage]').evaluate('(e)=>e.readOnly'))
                    self.assertIn('1:4', panel.locator('[data-fixed-dosage]').input_value())
                    self.assertEqual(page.locator('[name="finish-bucket_liters"]').input_value(), '')
                    self.assertTrue(page.locator('[data-estimate-form] button[type="submit"]').is_disabled())
                    self.assertEqual(panel.locator('[data-finishing-results]').inner_text(), '')
                    self.assertNotIn('Falta configurar el rendimiento R', page.locator('body').inner_text())
                    self.assertNotIn('Completa las medidas, el espesor y una dosificación configurada', page.locator('body').inner_text())
                    self.assertEqual(panel.locator('[data-automatic-product]').input_value(), 'Cemento y arena (bultos y latas)')
                    self.assertTrue(panel.locator('[data-automatic-product]').evaluate('(e)=>e.readOnly'))
                    self.assertFalse(page.locator('[name="material-rate_mode"]').is_visible())
                    page.locator('[name="finish-thickness"]').fill('0.015')
                    page.locator('[name="finish-bucket_liters"]').fill('10')
                    self.assertTrue(page.locator('[data-estimate-form] button[type="submit"]').is_disabled())
                    page.locator('[name="finish-yield_per_sack"]').fill('.07')
                    self.assertEqual(page.locator('[name="finish-dosage"]').input_value(), '1:4')
                    self.assertEqual(page.locator('#preview-material').inner_text(), '7,87 bultos · 31,5 latas')
                    result = panel.locator('.plaster-result').first
                    self.assertEqual(panel.locator('.plaster-result').count(), 1)
                    def sack_value(label):
                        return result.locator('.preview-line').filter(has=page.get_by_text(label, exact=True)).locator('strong').inner_text()
                    self.assertEqual(sack_value('Cemento con desperdicio (5 %)'), '7,87 bultos')
                    self.assertEqual(sack_value('Arena en latas (5 % incluido)'), '31,5 latas')
                    self.assertEqual(result.locator('.preview-line').count(), 2)
                    self.assertNotIn('Volumen de mortero', result.inner_text())
                    self.assertNotIn('Adicional 5 %', result.inner_text())
                    self.assertNotIn('Bultos a comprar', result.inner_text())
                    page.locator('[name="finish-yield_per_sack"]').fill('.08')
                    self.assertEqual(sack_value('Cemento con desperdicio (5 %)'), '6,89 bultos')
                    self.assertEqual(sack_value('Arena en latas (5 % incluido)'), '27,56 latas')
                    page.locator('[name="finish-yield_per_sack"]').fill('.07')
                    self.assertIn('7,87 bultos', result.inner_text())
                    self.assertIn('31,5 latas', result.inner_text())
                    page.locator('[name="finish-bucket_liters"]').fill('20')
                    self.assertIn('7,87 bultos', result.inner_text())
                    self.assertIn('31,5 latas', result.inner_text())
                    page.locator('[name="finish-bucket_liters"]').fill('10')
                    panel.locator('[data-scope]').select_option('partial')
                    panel.get_by_role('button', name='Agregar área parcial').click()
                    zone = panel.locator('[data-zone]')
                    zone.locator('[data-control="name"]').fill('Zona de trabajo')
                    zone.locator('[data-control="width"]').fill('5')
                    zone.locator('[data-control="height"]').fill('2')
                    self.assertEqual(page.locator('#preview-material').inner_text(), '2,25 bultos · 9 latas')
                    self.assertIn('2,25 bultos', result.inner_text())
                    self.assertIn('9 latas', result.inner_text())
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), viewport)
                    page.locator('[data-estimate-form] button[type="submit"]').click()
                    page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                    self.assertEqual(page.locator('.material-card').count(), 1)
                    self.assertEqual(page.locator('.material-card h3').inner_text(), 'Cemento y arena')
                    self.assertNotIn('0,157', page.locator('.material-card').inner_text())
                    self.assertIn('2,25 bultos', page.locator('.material-card').inner_text())
                    page.get_by_role('link', name='Editar cálculo', exact=True).click()
                    self.assertEqual(page.locator('[name="finish-thickness"]').input_value(), '0.015')
                    self.assertEqual(Decimal(page.locator('[name="finish-bucket_liters"]').input_value()), Decimal('10'))
                    self.assertEqual(Decimal(page.locator('[name="finish-yield_per_sack"]').input_value()), Decimal('.07'))
                    self.assertEqual(page.locator('[name="finish-dosage"]').input_value(), '1:4')
                    self.assertEqual(page.locator('[data-control="width"]').input_value(), '5')
                    self.assertEqual(page.locator('#preview-material').inner_text(), '2,25 bultos · 9 latas')
                    self.assertEqual(panel.locator('.plaster-result').count(), 1)
                    page.locator('[name="finish-yield_per_sack"]').fill('.08')
                    self.assertEqual(sack_value('Cemento con desperdicio (5 %)'), '1,96 bultos')
                    self.assertEqual(sack_value('Arena en latas (5 % incluido)'), '7,87 latas')
                    page.locator('[data-estimate-form] button[type="submit"]').click()
                    page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                    comparison = page.locator('[data-plaster-comparison]')
                    self.assertEqual(comparison.count(), 1)
                    self.assertIn('1,96 bultos', comparison.inner_text())
                    self.assertIn('7,87 latas', comparison.inner_text())
                    self.assertNotIn('Adicional 5 %', comparison.inner_text())
                    page.get_by_role('link', name='Registrar consumo', exact=True).click()
                    self.assertEqual(page.locator('[name="quantity"]').count(), 0)
                    page.locator('[name="cement"]').fill('2')
                    page.locator('[name="sand"]').fill('7.5')
                    page.locator('[name="date"]').fill('2026-11-12')
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), viewport)
                    page.get_by_role('button', name='Guardar consumo', exact=True).click()
                    page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                    cement = comparison.locator('[data-component="cement"]')
                    sand = comparison.locator('[data-component="sand"]')
                    self.assertIn('2 bultos', cement.inner_text())
                    self.assertIn('7,5 latas', sand.inner_text())
                    self.assertIn('Pendiente de cierre', comparison.inner_text())
                    page.get_by_role('button', name='Marcar terminada', exact=True).click()
                    page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                    self.assertIn('+0,03 bultos', cement.inner_text())
                    self.assertIn('-0,37 latas', sand.inner_text())
                    self.assertEqual(page.get_by_role('link', name='Agregar material', exact=True).count(), 0)
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), viewport)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                if browser.is_connected():
                    browser.close()

    def test_five_activities_preview_save_and_mobile(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Ejemplos de acabados')
        space = Space.objects.create(project=project, name='Salón de prueba')
        large = Surface.objects.create(space=space, name='Pared de 35 m²', surface_type='wall', width=7, height=5)
        small = Surface.objects.create(space=space, name='Pared de 20 m²', surface_type='wall', width=5, height=4)
        for kind in ['scraping', 'mortar', 'stucco', 'painting', 'baseboard']:
            if not Activity.objects.filter(calculation_kind=kind).exists():
                Activity.objects.create(name=f'Actividad {kind}', method='manual', quantity_unit='m' if kind == 'baseboard' else 'm²',
                    allowed_surface_types=['wall'], calculation_kind=kind)
        for unit in ['kg', 'L', 'm']:
            if not Material.objects.filter(unit=unit).exists(): Material.objects.create(name=f'Producto {unit}', unit=unit)
        names = [('mortar', 'Sika mortero', 'kg'), ('stucco', 'Estuco', 'kg'),
                 ('painting', 'Pintura', 'L'), ('baseboard', 'Zócalo en PVC', 'm')]
        for kind, name, unit in names:
            material, _ = Material.objects.get_or_create(name=name, defaults={'unit': unit})
            Activity.objects.filter(calculation_kind=kind).update(material=material)
        Material.objects.get_or_create(name='Mortero', defaults={'unit': 'kg'})
        activities = {a.calculation_kind: a.pk for a in Activity.objects.exclude(calculation_kind='generic')}
        products = {unit: Material.objects.filter(unit=unit).first().pk for unit in ['kg', 'L', 'm']}
        automatic = {kind: (name, Material.objects.get(name=name).pk)
                     for kind, name, _ in names}
        legacy_id = Material.objects.get(name='Mortero').pk
        cases = [('scraping', large.pk, None, None, None, None, '6,3 m²', None),
                 ('mortar', large.pk, 'kg', '1', '2', '20', '73,5 kg', '3,67 sacos'),
                 ('stucco', small.pk, 'kg', '0.8', '2', '20', '33,6 kg', '1,68 sacos'),
                 ('painting', large.pk, 'L', '10', '2', None, '7,35 L', None),
                 ('baseboard', large.pk, 'm', None, None, '2.40', '6,405 m', '2,66 piezas')]
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                for viewport in (1440, 390):
                    page = browser.new_page(viewport={'width': viewport, 'height': 950})
                    errors = []
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    for kind, surface_id, unit, rate, coats, package, total, purchase in cases:
                        with self.subTest(width=viewport, kind=kind):
                            page.goto(f'{self.live_server_url}/estimaciones/nueva/?surface={surface_id}')
                            self.assertEqual(page.locator('[data-activity-link]').count(), 0)
                            self.assertEqual(page.locator(f'[name="material-material"] option[value="{legacy_id}"]').count(), 0)
                            self.assertEqual(page.locator(f'[name="finish-material"] option[value="{legacy_id}"]').count(), 0)
                            activity = page.locator('[name="estimate-activity"]')
                            self.assertTrue(activity.is_enabled())
                            self.assertNotIn('Lijado de paredes', activity.inner_text())
                            activity.select_option(str(activities[kind]))
                            panel = page.locator('[data-finishing-panel]')
                            self.assertTrue(panel.is_visible())
                            self.assertFalse(page.locator('[name="material-rate_mode"]').is_visible())
                            if kind in automatic:
                                if kind in ('mortar', 'stucco'):
                                    self.assertEqual(panel.locator('[data-finish-group="package_size"] label').inner_text(), 'Kilogramos por saco *')
                                name, product_id = automatic[kind]
                                self.assertEqual(panel.locator('[data-automatic-product]').input_value(), f'{name} ({unit})')
                                self.assertTrue(panel.locator('[data-automatic-product]').evaluate('(e)=>e.readOnly'))
                                self.assertFalse(page.locator('[name="finish-material"]').is_visible())
                                self.assertTrue(page.locator('[name="finish-material"]').is_disabled())
                                self.assertEqual(page.locator('[name="finish-material"]').input_value(), str(product_id))
                                if kind == 'mortar':
                                    activity.select_option(str(activities['stucco']))
                                    self.assertEqual(panel.locator('[data-automatic-product]').input_value(), 'Estuco (kg)')
                                    activity.select_option(str(activities['mortar']))
                                    self.assertEqual(panel.locator('[data-automatic-product]').input_value(), 'Sika mortero (kg)')
                            elif unit: page.locator('[name="finish-material"]').select_option(str(products[unit]))
                            if rate: page.locator('[name="finish-rate"]').fill(rate)
                            if coats: page.locator('[name="finish-coats"]').fill(coats)
                            if package: page.locator('[name="finish-package_size"]').fill(package)
                            if kind == 'scraping':
                                panel.locator('[data-scope]').select_option('partial')
                                panel.get_by_role('button', name='Agregar zona a raspar').click()
                                zone = panel.locator('[data-zone]')
                                zone.locator('[data-control="name"]').fill('Zona central')
                                zone.locator('[data-control="width"]').fill('2')
                                zone.locator('[data-control="height"]').fill('3')
                            if kind == 'baseboard':
                                panel.get_by_role('button', name='Agregar tramo sin zócalo').click()
                                zone = panel.locator('[data-zone]')
                                zone.locator('[data-control="name"]').fill('Puerta')
                                zone.locator('[data-control="width"]').fill('0.90')
                            result = panel.locator('.finishing-results .finishing-result').first
                            self.assertEqual(result.locator('.preview-line strong').nth(2).inner_text(), total)
                            if purchase: self.assertIn(purchase, result.locator('.purchase-result').inner_text())
                            if kind == 'painting':
                                for conversion in ['1,94 galones', '0,38 cuñetes']:
                                    self.assertIn(conversion, result.locator('[data-paint-equivalents]').inner_text())
                                    self.assertIn(conversion, panel.locator('.finishing-total').inner_text())
                                second_wall = page.locator(f'[name="estimate-surfaces"][value="{small.pk}"]')
                                first_wall = page.locator(f'[name="estimate-surfaces"][value="{large.pk}"]')
                                self.assertTrue(second_wall.is_disabled())
                                first_wall.uncheck()
                                self.assertTrue(second_wall.is_enabled())
                                second_wall.check()
                                activity.select_option(str(activities[kind]))
                                self.assertIn('1,1 galones', panel.locator('.finishing-total').inner_text())
                                self.assertIn('0,22 cuñetes', panel.locator('.finishing-total').inner_text())
                                second_wall.uncheck()
                                first_wall.check()
                                activity.select_option(str(activities[kind]))
                            else:
                                self.assertEqual(panel.locator('[data-paint-equivalents]').count(), 0)
                            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), viewport)
                            submit = page.locator('[data-estimate-form] button[type="submit"]')
                            self.assertTrue(submit.is_enabled())
                            submit.click()
                            page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                            self.assertIn('Datos de esta actividad', page.locator('.finishing-detail').inner_text())
                            if kind != 'scraping':
                                if kind in automatic:
                                    self.assertIn(automatic[kind][0], page.locator('.material-card h3').inner_text())
                                rendered = page.locator('.material-card .finishing-result .preview-line strong').nth(2).inner_text()
                                self.assertEqual(Decimal(rendered.split()[0].replace('.', '').replace(',', '.')),
                                    Decimal(total.split()[0].replace(',', '.')))
                                if purchase: self.assertIn(purchase, page.locator('.material-card .purchase-result').inner_text())
                            if kind == 'painting':
                                self.assertIn('1,94 galones', page.locator('.material-card [data-paint-equivalents]').inner_text())
                                self.assertIn('0,38 cuñetes', page.locator('.material-card [data-paint-equivalents]').inner_text())
                                page.get_by_role('link', name='Editar cálculo', exact=True).click()
                                self.assertTrue(page.locator('[name="activity"]').is_disabled())
                                self.assertTrue(page.locator('[data-finishing-panel]').is_visible())
                                page.locator('[name="finish-rate"]').fill('20')
                                page.locator('[data-estimate-form] button[type="submit"]').click()
                                page.wait_for_url(re.compile(r'/estimaciones/\d+/$'))
                                rendered = page.locator('.material-card .finishing-result .preview-line strong').nth(2).inner_text()
                                self.assertEqual(Decimal(rendered.split()[0].replace(',', '.')), Decimal('3.67'))
                                self.assertIn('0,97 galones', page.locator('.material-card [data-paint-equivalents]').inner_text())
                                self.assertIn('0,19 cuñetes', page.locator('.material-card [data-paint-equivalents]').inner_text())
                            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), viewport)
                    self.assertEqual(errors, [])
                    page.close()
            finally:
                browser.close()
