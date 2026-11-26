import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from openpyxl import load_workbook

from .models import Activity, Estimate, EstimateMaterial, Material, Project, Space, Surface
from .test_report_excel import sheet_rows
from .report_excel import SHEET_NAMES


CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


@skipUnless(importlib.util.find_spec('playwright') and CHROME.exists(), 'Requires Playwright and Chrome')
class BrowserExcelReportChecks(StaticLiveServerTestCase):
    def test_download_is_excel_and_preserves_filters_on_desktop_and_mobile(self):
        from playwright.sync_api import sync_playwright

        project = Project.objects.create(name='Obra seleccionada')
        other = Project.objects.create(name='Obra fuera del filtro')
        material = Material.objects.create(name='Material para descarga', unit='kg')
        activity = Activity.objects.create(name='Actividad para descarga', method='manual', quantity_unit='m²',
            material=material, allowed_surface_types=['wall'])
        included_id = None
        for owner, status in [(project, 'completed'), (project, 'in_progress'), (other, 'completed')]:
            space = Space.objects.create(project=owner, name=f'Sala {status}')
            surface = Surface.objects.create(space=space, name='Pared', surface_type='wall', width=5, height=3)
            estimate = Estimate.objects.create(space=space, surface=surface, activity=activity, method='manual',
                quantity_unit='m²', quantity_snapshot=15, status=status)
            EstimateMaterial.objects.create(estimate=estimate, material=material, rate=2, rate_mode='consumption')
            if owner == project and status == 'completed':
                included_id = estimate.pk
        with sync_playwright() as p, TemporaryDirectory(prefix='obracontrol-excel-') as folder:
            browser = p.chromium.launch(executable_path=str(CHROME), headless=True)
            try:
                page = browser.new_page(accept_downloads=True)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                for width in (1440, 390):
                    page.set_viewport_size({'width': width, 'height': 950})
                    page.goto(self.live_server_url + '/reportes/')
                    page.locator('[name="project"]').select_option(str(project.pk))
                    page.locator('[name="status"]').select_option('completed')
                    page.get_by_role('button', name='Aplicar filtros').click()
                    page.wait_for_url('**/reportes/?*')
                    link = page.get_by_role('link', name='Descargar Excel')
                    self.assertIn(f'project={project.pk}', link.get_attribute('href'))
                    self.assertIn('status=completed', link.get_attribute('href'))
                    with page.expect_download() as event:
                        link.click()
                    download = event.value
                    self.assertEqual(download.suggested_filename, 'ObraControl_reporte.xlsx')
                    self.assertIsNone(download.failure())
                    target = Path(folder) / f'reporte-{width}.xlsx'
                    download.save_as(target)
                    book = load_workbook(target)
                    try:
                        self.assertEqual(book.sheetnames, SHEET_NAMES)
                        for sheet in book:
                            self.assertIsNone(sheet.freeze_panes)
                            self.assertIsNone(sheet.sheet_view.pane)
                        records = sheet_rows(book, 'Reporte')
                        self.assertEqual(len(records), 1)
                        self.assertEqual(records[0]['ID estimación'], included_id)
                        self.assertEqual(records[0]['Obra'], project.name)
                        self.assertEqual(records[0]['Estado'], 'Terminada')
                        self.assertEqual(records[0]['Estimado'], 30)
                    finally:
                        book.close()
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                self.assertEqual(errors, [])
            finally:
                browser.close()
