from collections import Counter
from decimal import Decimal
from fractions import Fraction
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook
from openpyxl.utils import range_boundaries

from .finishing import decimal_quantity
from .models import Activity, Consumption, Estimate, EstimateMaterial, Material, PlasterConsumption, Project, Space, Surface, SurfaceDeduction
from .report_excel import MIME_TYPE, SHEET_NAMES, excel_number


def sheet_rows(book, name):
    """Inspect the visible report blocks, joining their estimate/surface context."""
    records = {}
    for block_name, definition in book.defined_names.items():
        if not block_name.startswith(('F_', 'T_')):
            continue
        kind, section, identity = block_name.split('_', 2)
        sheet_name, coordinates = next(definition.destinations)
        sheet = book[sheet_name]
        left, first, right, last = range_boundaries(coordinates)
        destination = records.setdefault(section, [])
        context_id = int(identity.split('_')[0])
        if kind == 'F':
            record = {}
            for row in sheet.iter_rows(min_row=first, max_row=last, min_col=left, max_col=right):
                for index in (0, 4):
                    if row[index].value is not None:
                        record[row[index].value] = row[index + 2].value
            record['ID superficie' if section == 'Superficies' else 'ID estimación'] = context_id
            destination.append(record)
        else:
            headers = [(column, sheet.cell(first, column).value) for column in range(left, right + 1)
                if sheet.cell(first, column).value is not None]
            for row in range(first + 1, last + 1):
                record = {key: sheet.cell(row, column).value for column, key in headers}
                record['ID superficie' if section in ('Medidas', 'Descuentos') else 'ID estimación'] = context_id
                destination.append(record)
    estimates = {row['ID estimación']: row for row in records.get('Estimaciones', [])}
    surfaces = {row['ID superficie']: row for row in records.get('Superficies', [])}
    for section in ('Reporte', 'Raspado', 'Anterior', 'Medidas', 'Descuentos'):
        for row in records.get(section, []):
            context = surfaces if section in ('Medidas', 'Descuentos') else estimates
            identity = row['ID superficie' if section in ('Medidas', 'Descuentos') else 'ID estimación']
            for key, value in context[identity].items():
                row.setdefault(key, value)
    return records.get(name, [])


class ExcelReportTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra A', location='Cartagena', description='Descripción de la obra')
        self.other = Project.objects.create(name='Obra B')
        self.space = Space.objects.create(project=self.project, name='Sala', level='Piso 2', notes='Notas del espacio')
        other_space = Space.objects.create(project=self.other, name='Sala B')
        self.wall = Surface.objects.create(space=self.space, name='Pared norte', surface_type='wall', width=5, height=3,
            notes='Notas de la superficie')
        SurfaceDeduction.objects.create(surface=self.wall, name='Ventana', width=1, height=2)
        self.ceiling = Surface.objects.create(space=self.space, name='Techo', surface_type='ceiling',
            measurement_method='area', length=4, width=3)
        self.outside = Surface.objects.create(space=other_space, name='Pared B', surface_type='wall', width=2, height=2)
        Surface.objects.create(space=self.space, name='Piso sin estimaciones', surface_type='floor',
            measurement_method='area', length=5, width=4)
        self.paint = Material.objects.create(name='Pintura para exportación', unit='L', notes='Referencia de pintura')
        self.product = Material.objects.create(name='Producto secundario', unit='kg')
        self.activity = Activity.objects.create(name='Actividad para exportación', material=self.paint, method='manual',
            quantity_unit='m²', allowed_surface_types=['wall', 'ceiling'], description='Descripción completa')
        self.complete = self.estimate(self.wall, status='completed')
        self.line = self.material(self.complete, self.paint, rate_mode='coverage', rate=10, coats=2, waste_percent=10)
        Consumption.objects.create(line=self.line, quantity='2.2', date='2026-11-13', notes='Entrega de pintura')
        self.active = self.estimate(self.ceiling, status='in_progress')
        self.material(self.active, self.paint)
        self.material(self.active, self.product)
        self.excluded = self.estimate(self.outside, status='completed')
        self.material(self.excluded, self.paint)
        scraping = Activity.objects.create(name='Raspado de exportación', calculation_kind='scraping', method='manual',
            quantity_unit='m²', allowed_surface_types=['wall'])
        self.scraping = self.estimate(self.wall, activity=scraping, calculation_kind='scraping',
            quantity_snapshot=3, calculation_parameters={'scope': 'partial',
                'zones': [{'name': 'Zona A', 'width': '1.5', 'height': '2'}]})
        plaster = Activity.objects.get(calculation_kind='plaster')
        self.plaster = self.estimate(self.wall, activity=plaster, calculation_kind='plaster',
            calculation_parameters={'formula_version': 1, 'scope': 'full', 'zones': [],
                'thickness': '.015', 'dosage': '1:4', 'yield_per_sack': '.11', 'bucket_liters': '10'})
        self.plaster_line = self.material(self.plaster, plaster.material, rate='.015', waste_percent=5)
        PlasterConsumption.objects.create(line=self.plaster_line, cement='1.25', sand='5',
            date='2026-11-13', notes='Entrega de ambos materiales')
        Consumption.objects.create(line=self.plaster_line, quantity='.2', date='2026-11-12', notes='Consumo antiguo')
        drywall = Activity.objects.get(calculation_kind='drywall')
        self.drywall = self.estimate(self.ceiling, activity=drywall, calculation_kind='drywall',
            calculation_parameters={'formula_version': 1, 'sheet_width': '1.22', 'sheet_length': '2.44'})
        self.drywall_line = self.material(self.drywall, drywall.material)
        Consumption.objects.create(line=self.drywall_line, quantity='3.1234567891', date='2026-11-13')
        self.without_material = self.estimate(self.wall)  # Not part of the current on-screen report.

    def estimate(self, surface, **extra):
        return Estimate.objects.create(space=surface.space, surface=surface, activity=extra.pop('activity', self.activity),
            method='manual', quantity_unit='m²', quantity_snapshot=extra.pop('quantity_snapshot', surface.net_quantity),
            status=extra.pop('status', 'completed'), **extra)

    def material(self, estimate, material, **extra):
        return EstimateMaterial.objects.create(estimate=estimate, material=material,
            rate_mode=extra.pop('rate_mode', 'consumption'), rate=extra.pop('rate', 1), coats=extra.pop('coats', 1),
            waste_percent=extra.pop('waste_percent', 0), **extra)

    def export(self, **filters):
        response = self.client.get(reverse('core:report_excel'), filters)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], MIME_TYPE)
        self.assertIn('.xlsx', response['Content-Disposition'])
        self.assertTrue(response.content.startswith(b'PK'))
        return load_workbook(BytesIO(response.content))

    def test_download_option_keeps_applied_filter_query(self):
        response = self.client.get(reverse('core:report'), {'project': self.project.pk, 'status': 'completed'})
        self.assertContains(response, 'Descargar Excel')
        self.assertContains(response, f'/reportes/excel/?project={self.project.pk}&amp;status=completed')

    def test_all_combinations_of_filters_match_screen_including_work_without_materials(self):
        for filters in ({}, {'project': self.project.pk}, {'status': 'in_progress'},
                {'project': self.project.pk, 'status': 'completed'}, {'project': self.other.pk},
                {'project': 'invalid', 'status': 'invalid'}, {'project': '999999'}, {'status': 'planned'}):
            with self.subTest(filters=filters):
                page = self.client.get(reverse('core:report'), filters)
                expected_rows = Counter((line.estimate_id, row['name'], row['unit'])
                    for line in page.context['lines'] for row in line.comparison_rows)
                book = self.export(**filters)
                actual_rows = Counter((row['ID estimación'], row['Material'], row['Unidad'])
                    for row in sheet_rows(book, 'Reporte'))
                self.assertEqual(actual_rows, expected_rows)
                work_ids = {item.pk for item in page.context['work_estimates']}
                self.assertEqual({row['ID estimación'] for row in sheet_rows(book, 'Raspado')}, work_ids)
                expected_ids = {line.estimate_id for line in page.context['lines']} | work_ids
                self.assertEqual({row['ID estimación'] for row in sheet_rows(book, 'Estimaciones')}, expected_ids)
                expected_surfaces = set(Estimate.objects.filter(pk__in=expected_ids).values_list('surface_id', flat=True))
                self.assertEqual({row['ID superficie'] for row in sheet_rows(book, 'Superficies')}, expected_surfaces)
                self.assertEqual(book.sheetnames, SHEET_NAMES)

    def test_surface_dimensions_discounts_two_parts_and_totals(self):
        floor = Surface.objects.create(space=self.space, name='Piso dividido', surface_type='floor',
            measurement_method='area', floor_layout='two', length=3, width=4, length_second=2, width_second=1)
        self.material(self.estimate(floor), self.product)
        book = self.export(project=self.project.pk)
        measures = next(r for r in sheet_rows(book, 'Medidas') if r['ID superficie'] == self.wall.pk)
        self.assertEqual((measures['Ancho (m)'], measures['Alto (m)'], measures['Largo (m)']), (5, 3, 'No aplica'))
        discount = next(r for r in sheet_rows(book, 'Descuentos') if r['ID superficie'] == self.wall.pk)
        self.assertEqual((discount['Área a descontar'], discount['Ancho (m)'], discount['Alto (m)'], discount['Área (m²)']), ('Ventana', 1, 2, 2))
        quantities = next(r for r in sheet_rows(book, 'Cantidades') if r['ID estimación'] == self.wall.pk)
        self.assertEqual((quantities['Cantidad bruta'], quantities['Descuento total'], quantities['Cantidad neta']), (15, 2, 13))
        parts = [r for r in sheet_rows(book, 'Medidas') if r['ID superficie'] == floor.pk]
        self.assertEqual([(r['Largo (m)'], r['Ancho (m)']) for r in parts], [(3, 4), (2, 1)])
        summary = sheet_rows(book, 'Areas')
        self.assertEqual({(row['Tipo de superficie'], row['Unidad']): (row['Cantidad neta'], row['Superficies']) for row in summary},
            {('Paredes', 'm²'): (13, 1), ('Pisos', 'm²'): (14, 1), ('Cielos rasos', 'm²'): (12, 1)})

    def test_surface_type_totals_follow_filters_and_exclude_pending_measurements(self):
        cases = [({'project': self.project.pk}, {'Paredes': 13, 'Cielos rasos': 12}),
            ({'project': self.project.pk, 'status': 'in_progress'}, {'Cielos rasos': 12}),
            ({'project': self.other.pk}, {'Paredes': 4}), ({'status': 'planned'}, {})]
        for filters, expected in cases:
            with self.subTest(filters=filters):
                rows = sheet_rows(self.export(**filters), 'Areas')
                self.assertEqual({row['Tipo de superficie']: row['Cantidad neta'] for row in rows}, expected)
        self.wall.needs_measurement_review = True
        self.wall.save(update_fields=['needs_measurement_review'])
        book = self.export(project=self.project.pk)
        self.assertEqual([(r['Tipo de superficie'], r['Cantidad neta']) for r in sheet_rows(book, 'Areas')],
            [('Cielos rasos', 12)])
        self.assertEqual({r['ID estimación'] for r in sheet_rows(book, 'Reporte')},
            {self.complete.pk, self.active.pk, self.plaster.pk, self.drywall.pk})

    def test_each_material_keeps_its_unit_estimated_actual_and_inputs(self):
        book = self.export(project=self.project.pk)
        rows = sheet_rows(book, 'Reporte')
        plaster = [r for r in rows if r['ID estimación'] == self.plaster.pk]
        self.assertEqual({r['Material'] for r in plaster}, {'Cemento', 'Arena'})
        for expected in self.plaster_line.comparison_rows:
            row = next(r for r in plaster if r['Material'] == expected['name'])
            self.assertEqual(row['Unidad'], expected['unit'])
            self.assertEqual(Fraction(str(row['Estimado'])), Fraction(decimal_quantity(expected['estimated'], 2).replace(',', '.')))
            self.assertEqual(Fraction(str(row['Utilizado'])), expected['actual'])
        active = [r for r in rows if r['ID estimación'] == self.active.pk]
        self.assertEqual({r['Material'] for r in active}, {self.paint.name, self.product.name})
        self.assertTrue(all(r['Diferencia final'] == 'Pendiente' for r in active))
        inputs = next(r for r in sheet_rows(book, 'Insumos') if r['ID estimación'] == self.complete.pk)
        self.assertEqual((inputs['Rendimiento: obra por unidad de material'], inputs['Capas o aplicaciones'], inputs['Adicional (%)']), (10, 2, 10))
        parameters = [r for r in sheet_rows(book, 'Parametros') if r['ID estimación'] == self.plaster.pk]
        self.assertTrue(any(r['Dato'] == 'Rendimiento R (m³/bulto)' and Fraction(str(r['Valor'])) == Fraction('.11') for r in parameters))
        self.assertFalse(any('Versión' in r['Dato'] for r in parameters))

    def test_drywall_uses_two_truncated_decimals_and_keeps_app_calculation_exact(self):
        before = self.drywall_line.estimated_quantity
        book = self.export()
        shown = next(r for r in sheet_rows(book, 'Reporte') if r['ID estimación'] == self.drywall.pk)
        self.assertEqual(Decimal(str(shown['Estimado'])), Decimal(decimal_quantity(before, 2).replace(',', '.')))
        self.assertEqual(Decimal(str(shown['Utilizado'])), Decimal('3.12'))
        self.drywall_line.refresh_from_db()
        self.assertEqual(self.drywall_line.estimated_quantity, before)

    def test_summary_totals_do_not_mix_materials_units_or_pending_differences(self):
        # Related materials in different units must not be combined.
        other_paint = Material.objects.create(name='Pintura en kilogramos', unit='kg')
        self.material(self.complete, other_paint, rate=2)
        book = self.export(project=self.project.pk)
        totals = sheet_rows(book, 'Totales')
        paint_liters = next(r for r in totals if (r['Material'], r['Unidad']) == (self.paint.name, 'L'))
        paint_kg = next(r for r in totals if (r['Material'], r['Unidad']) == (other_paint.name, 'kg'))
        self.assertEqual(paint_liters['Diferencia final'], 'Pendiente')
        self.assertEqual(Fraction(str(paint_liters['Utilizado'])), Fraction('2.2'))
        self.assertEqual(paint_kg['Estimado'], 26)
        self.assertEqual(paint_kg['Diferencia final'], -26)
        for name, unit in [('Cemento', 'bultos'), ('Arena', 'latas')]:
            total = next(r for r in totals if (r['Material'], r['Unidad']) == (name, unit))
            expected = next(r for r in self.plaster_line.comparison_rows if r['name'] == name)
            self.assertEqual(Fraction(str(total['Estimado'])), Fraction(decimal_quantity(expected['estimated'], 2).replace(',', '.')))
        panorama = sheet_rows(book, 'Panorama')[0]
        self.assertEqual(panorama['Superficies'], 2)
        self.assertEqual(panorama['Estimaciones'], 5)
        legacy = sheet_rows(book, 'Anterior')
        self.assertEqual([(r['Material'], r['Unidad'], r['Utilizado']) for r in legacy], [('Mortero (registro anterior)', 'm³', 0.2)])

    def test_paint_and_sack_equivalences_are_kept_without_rounding_packages_up(self):
        painting = Activity.objects.get(calculation_kind='painting')
        estimate = self.estimate(self.wall, activity=painting, calculation_kind='painting')
        line = self.material(estimate, painting.material, rate_mode='coverage', rate=10, coats=2)
        stucco = Activity.objects.get(calculation_kind='stucco')
        sacks = self.estimate(self.wall, activity=stucco, calculation_kind='stucco')
        sack_line = self.material(sacks, stucco.material, rate=2, coats=1, package_size=25, package_label='sacos')
        book = self.export(project=self.project.pk)
        equivalents = sheet_rows(book, 'Equivalencias')
        paint_row = next(r for r in equivalents if r['ID estimación'] == estimate.pk)
        # 546/757 galones and its buckets are shown with two decimals, without rounding.
        self.assertEqual(Fraction(str(paint_row['Galones'])), Fraction('0.72'))
        self.assertEqual(Fraction(str(paint_row['Cuñetes'])), Fraction('0.14'))
        sack_row = next(r for r in equivalents if r['ID estimación'] == sacks.pk)
        # 1,092 sacks are shown as 1,09, without rounding up to a whole package.
        self.assertEqual(Fraction(str(sack_row['sacos'])), Fraction('1.09'))

    def test_historical_estimate_quantity_is_not_replaced_by_current_surface_measurements(self):
        self.wall.width = 8
        self.wall.save(update_fields=['width'])
        book = self.export()
        estimate = next(r for r in sheet_rows(book, 'Estimaciones') if r['ID estimación'] == self.complete.pk)
        surface = next(r for r in sheet_rows(book, 'Cantidades') if r['ID estimación'] == self.wall.pk)
        self.assertEqual(estimate['Cantidad de obra utilizada'], 13)
        self.assertEqual(surface['Cantidad neta'], 22)

    def test_precision_literal_text_missing_data_and_long_notes(self):
        self.project.name = '=HYPERLINK("https://example.invalid", "texto")'
        self.project.save(update_fields=['name'])
        self.wall.notes = 'A' * 33000 + 'FIN DEL TEXTO'
        self.wall.needs_measurement_review = True
        self.wall.save(update_fields=['notes', 'needs_measurement_review'])
        book = self.export(project=self.project.pk)
        self.assertTrue(all(cell.data_type != 'f' for sheet in book for row in sheet for cell in row))
        surface = next(r for r in sheet_rows(book, 'Superficies') if r['ID superficie'] == self.wall.pk)
        self.assertEqual(surface['Obra'], self.project.name)
        cells = [str(cell.value) for row in book['Superficies y medidas'] for cell in row if cell.value is not None]
        self.assertIn('FIN DEL TEXTO', ''.join(cells))
        self.assertIn('Sin registrar', cells)
        self.assertEqual(excel_number(Decimal('123456789012345.1234')), '123456789012345.1234')
        self.assertEqual(excel_number(Fraction(1, 3)), Decimal('0.333'))
        self.assertEqual(book.sheetnames, SHEET_NAMES)

    def test_no_implicit_export_limit_navigation_and_presentation(self):
        records = [Estimate(space=self.space, surface=self.wall, activity=self.activity, method='manual',
            quantity_unit='m²', quantity_snapshot=13) for _ in range(151)]
        Estimate.objects.bulk_create(records)
        EstimateMaterial.objects.bulk_create([EstimateMaterial(estimate=item, material=self.paint, rate=1) for item in records])
        book = self.export(project=self.project.pk, status='planned')
        self.assertEqual(len(sheet_rows(book, 'Reporte')), 151)
        self.assertEqual(len(sheet_rows(book, 'Estimaciones')), 151)
        self.assertEqual(book.sheetnames, SHEET_NAMES)
        self.assertEqual(book.active.title, 'Resumen')
        self.assertEqual(book['Resumen'].page_setup.fitToHeight, 1)
        self.assertEqual(len(book['Actividades'].row_breaks.brk), 150)
        for sheet in book:
            self.assertIsNone(sheet.freeze_panes)
            self.assertIsNone(sheet.sheet_view.pane)
            self.assertEqual(sheet.max_column, 8)
            self.assertEqual(sheet['A1'].fill.fgColor.rgb[-6:], '62432F')
            self.assertTrue(sheet['A1'].font.bold)
            self.assertTrue(sheet.print_area)
            links = [cell.hyperlink.target for row in sheet for cell in row if cell.hyperlink]
            self.assertEqual(links[:3], [f"#'{name}'!A1" for name in SHEET_NAMES])
