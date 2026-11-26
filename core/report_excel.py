"""Read-only Excel export of the same records selected by the report views."""
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from io import BytesIO
import math

from django.conf import settings
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.merge import MergedCellRange
from openpyxl.worksheet.pagebreak import Break

from .finishing import decimal_quantity, precise_quantity, quantity_places
from .models import Estimate, Project, SURFACE_TYPES
from .services import summarize_surface_measurements


MIME_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
# No thousands separator, as on screen; only the decimals that exist are shown.
NUMBER_FORMAT = '0.###############'
LABELS = {
    'formula_version': 'Versión del cálculo', 'scope': 'Alcance', 'zones': 'Zonas parciales',
    'name': 'Nombre', 'width': 'Ancho', 'height': 'Alto', 'length': 'Largo',
    'thickness': 'Espesor (m)', 'dosage': 'Dosificación', 'yield_per_sack': 'Rendimiento R (m³/bulto)',
    'bucket_liters': 'Litros por balde', 'area_exact': 'Área parcial exacta (m²)',
    'openings': 'Tramos sin zócalo', 'variant': 'Tipo o referencia', 'length_source': 'Origen de la longitud',
    'floor_parts': 'Partes del piso', 'floor_layout': 'Forma del piso',
    'sheet_width': 'Ancho de lámina (m)', 'sheet_length': 'Largo de lámina (m)',
    'sheet_area': 'Área por lámina (m²)', 'area': 'Área de trabajo (m²)',
    'base': 'Cantidad base', 'waste': 'Adicional', 'total': 'Total',
    'raw_total': 'Total antes del formato de pantalla', 'exact_total': 'Total exacto',
    'packages': 'Cantidad de presentaciones', 'base_sacks': 'Bultos sin desperdicio',
    'sacks': 'Bultos con desperdicio (5 %)', 'cans': 'Latas de arena', 'buckets': 'Baldes de arena',
    'sand_volume': 'Arena (m³)', 'gallons': 'Galones de pintura', 'paint': 'Equivalencias de pintura',
}
PARAMETER_UNITS = {LABELS[key]: unit for key, unit in {
    'width': 'm', 'height': 'm', 'length': 'm', 'thickness': 'm', 'area': 'm²', 'area_exact': 'm²',
    'yield_per_sack': 'm³/bulto', 'bucket_liters': 'L', 'sheet_width': 'm', 'sheet_length': 'm',
    'sheet_area': 'm²', 'base_sacks': 'bultos', 'sacks': 'bultos', 'cans': 'latas',
    'buckets': 'baldes', 'sand_volume': 'm³',
}.items()}


def parameter_unit(path, fallback=''):
    return PARAMETER_UNITS.get(path.rsplit(' / ', 1)[-1], fallback)


def excel_number(value):
    """Keep quantities that Excel cannot represent numerically as literal text."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return str(value) if abs(value) >= 10 ** 15 else value
    if isinstance(value, (Decimal, Fraction)):
        text = precise_quantity(value, decimal_separator='.')
        digits = text.lstrip('-').replace('.', '').lstrip('0').rstrip('0')
        if len(digits) > 15:
            return text
        return Decimal(text)
    return value


def truncated_quantity(value, places=2):
    """Same value as on screen, without rounding: two decimals, or three for measures."""
    return None if value is None else Decimal(decimal_quantity(value, places).replace(',', '.'))


def material_amount(value, unit):
    return truncated_quantity(value, quantity_places(unit))


def parameter_rows(value, path=''):
    """Flatten every saved parameter, including optional/unknown fields and empty collections."""
    if isinstance(value, dict) and value:
        for key, item in value.items():
            label = LABELS.get(key, key)
            yield from parameter_rows(item, f'{path} / {label}' if path else label)
    elif isinstance(value, list) and value:
        for index, item in enumerate(value, 1):
            yield from parameter_rows(item, f'{path} [{index}]')
    else:
        yield path or 'Parámetros', '{}' if value == {} else '[]' if value == [] else value


SHEET_NAMES = ['Resumen', 'Superficies y medidas', 'Actividades']
MISSING = 'Sin registrar'


class ReportBook:
    """Three concise sheets, backed by the existing filtered report datasets."""

    def __init__(self):
        self.book = Workbook()
        self.book.remove(self.book.active)
        self.book.properties.creator = 'ObraControl'
        self.book.properties.title = 'Resumen, superficies y actividades'
        self.dark = PatternFill('solid', fgColor='62432F')
        self.paper = PatternFill('solid', fgColor='F3EBE0')
        self.white = PatternFill('solid', fgColor='FFFEFA')
        self.body_font = Font(name='Calibri', size=11, color='30261F')
        self.line = Side(style='thin', color='DFD3C5')
        self.sections = {}
        self.surface_totals = []
        self.cursor = 1

    def cell(self, sheet, row, column, value):
        value = excel_number(value)
        if isinstance(value, datetime) and timezone.is_aware(value):
            value = timezone.localtime(value).replace(tzinfo=None)
        if isinstance(value, str):
            value = ILLEGAL_CHARACTERS_RE.sub(lambda match: f'\\u{ord(match.group()):04x}', value)
            if len(value) > 32767:
                raise ValueError('El texto debe dividirse en filas antes de escribirlo en Excel.')
        cell = sheet.cell(row, column, value)
        if isinstance(value, str):
            cell.data_type = 's'
        cell.font = self.body_font
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        cell.border = Border(left=self.line, right=self.line, top=self.line, bottom=self.line)
        if isinstance(value, datetime):
            cell.number_format = 'dd/mm/yyyy hh:mm'
        elif isinstance(value, date):
            cell.number_format = 'dd/mm/yyyy'
        elif isinstance(value, (Decimal, Fraction, float)):
            cell.number_format = '0' if value == int(value) else NUMBER_FORMAT
        return cell

    def sheet(self, name, description, headers, rows, group_column=0):
        self.sections[name] = [dict(zip(headers, row)) for row in rows]

    def named_block(self, name, start, end):
        if end >= start:
            self.book.defined_names.add(DefinedName(name,
                attr_text=f"'{self.page.title}'!$A${start}:$H${end}"))

    def merged(self, row, first, last, value, bold=False, fill=None):
        if last > first:
            # These ranges are disjoint and appended once, avoiding quadratic merging.
            block = MergedCellRange(self.page,
                f'{get_column_letter(first)}{row}:{get_column_letter(last)}{row}')
            self.page.merged_cells.ranges.add(block)
            block.format()
        cell = self.cell(self.page, row, first, value)
        if bold:
            cell.font = Font(name='Calibri', size=11, bold=True, color='62432F')
        for column in range(first, last + 1):
            target = self.page.cell(row, column)
            target.border = Border(left=self.line if column == first else Side(),
                right=self.line if column == last else Side(), top=self.line, bottom=self.line)
            if fill:
                target.fill = fill
        return cell

    def heading(self, title, level=0):
        row = self.cursor
        cell = self.merged(row, 1, 8, title, fill=self.dark if level < 2 else self.paper)
        cell.font = Font(name='Calibri', size=20 if level == 0 else 13,
            bold=True, color='FFFFFF' if level < 2 else '62432F')
        self.page.row_dimensions[row].height = max(42 if level == 0 else 30,
            18 * math.ceil(len(title) / 120))
        self.cursor += 1
        return row

    def note(self, text):
        # Long user notes continue in this sheet instead of being silently truncated.
        for offset in range(0, len(text), 700):
            chunk = text[offset:offset + 700]
            cell = self.merged(self.cursor, 1, 8, chunk)
            cell.font = Font(name='Calibri', size=10, color='66584B')
            self.page.row_dimensions[self.cursor].height = max(28,
                min(300, 15 * (math.ceil(len(chunk) / 120) + chunk.count('\n'))))
            self.cursor += 1

    def fields(self, title, values, name=None):
        if title:
            self.heading(title, 2)
        start = self.cursor
        for offset in range(0, len(values), 2):
            pair = values[offset:offset + 2]
            height = 27
            for index, (label, value) in enumerate(pair):
                first = 1 + index * 4
                self.merged(self.cursor, first, first + 1, label, bold=True, fill=self.paper)
                self.merged(self.cursor, first + 2, first + 3, value if value is not None else MISSING)
                height = max(height, 15 * math.ceil(max(len(str(label)), len(str(value or ''))) / 30))
            self.page.row_dimensions[self.cursor].height = min(150, height)
            self.cursor += 1
        if name:
            self.named_block(f'F_{name}', start, self.cursor - 1)

    def table(self, title, headers, rows, spans, name=None, totals=False):
        if title:
            self.heading(title, 2)
        start = self.cursor
        for index, values in enumerate([headers] + rows):
            column, height = 1, 34 if index == 0 else 30
            for label, value, span in zip(headers, values, spans):
                cell = self.merged(self.cursor, column, column + span - 1,
                    value if value is not None else MISSING,
                    fill=self.dark if index == 0 else self.paper if index % 2 else self.white)
                if index == 0:
                    cell.font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
                elif totals:
                    cell.font = Font(name='Calibri', size=11, bold=True, color='62432F')
                if index and label == 'Diferencia final':
                    color = '9B431E' if isinstance(value, str) else 'A3392A' if value > 0 else '386146'
                    cell.font = Font(name='Calibri', size=11, bold=True, color=color)
                width = sum(self.page.column_dimensions[get_column_letter(c)].width
                    for c in range(column, column + span))
                height = max(height, min(300, 15 * (math.ceil(len(str(value or '')) / max(8, width - 2)) + str(value or '').count('\n'))))
                column += span
            self.page.row_dimensions[self.cursor].height = height
            self.cursor += 1
        if name:
            self.named_block(f'T_{name}', start, self.cursor - 1)

    def new_page(self, name, subtitle, project, status):
        self.page = self.book.create_sheet(name)
        self.cursor = 1
        for column, width in enumerate((24, 18, 18, 18, 18, 18, 19, 23), 1):
            self.page.column_dimensions[get_column_letter(column)].width = width
        self.heading(f'ObraControl | {name}')
        self.note(subtitle)
        for index, target in enumerate(SHEET_NAMES):
            first = 1 + index * 2
            link = self.merged(self.cursor, first, first + (3 if index == 2 else 1),
                target, bold=True, fill=self.paper)
            link.hyperlink = f"#'{target}'!A1"
        self.page.row_dimensions[self.cursor].height = 29
        self.cursor += 1
        self.fields(None, [('Obra filtrada', project), ('Estado filtrado', status)])
        self.cursor += 1

    def finish_page(self):
        sheet = self.page
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.tabColor = '62432F'
        sheet.freeze_panes = None
        sheet.sheet_view.pane = None
        sheet.sheet_view.zoomScale = 85
        sheet.sheet_view.topLeftCell = 'A1'
        sheet.print_options.horizontalCentered = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1 if sheet.title == 'Resumen' and sheet.max_row <= 45 else 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_area = f'A1:H{sheet.max_row}'
        sheet.oddFooter.center.text = f'{sheet.title} | Página &P de &N'

    def render_summary(self, project, status):
        self.new_page('Resumen', 'Panorama del reporte filtrado. Cantidades separadas por material y unidad.', project, status)
        estimates = self.sections['Estimaciones']
        surfaces = self.sections['Superficies']
        self.fields('Panorama general', [
            ('Obras', len({s['ID obra'] for s in surfaces})),
            ('Espacios', len({s['ID espacio'] for s in surfaces})),
            ('Superficies', len(surfaces)), ('Estimaciones', len(estimates)),
            ('Tipos de actividad', len({e['ID actividad'] for e in estimates})),
            ('Terminadas', sum(e['Estado'] == dict(Estimate.STATUSES)[Estimate.COMPLETED] for e in estimates)),
            ('Generado', timezone.now()), ('Zona horaria', settings.TIME_ZONE)], 'Panorama_0')
        groups = {}
        for row in self.sections['Materiales']:
            key = (row['ID material'], row['Material'], row['Unidad'])
            group = groups.setdefault(key, {'estimated': Fraction(0), 'actual': Fraction(0), 'complete': True})
            group['estimated'] += Fraction(row['Estimado completo'])
            group['actual'] += Fraction(row['Utilizado completo'])
            group['complete'] &= row['Diferencia final completa'] is not None
        values = []
        for (_, material, unit), group in groups.items():
            values.append([material, unit, material_amount(group['estimated'], unit),
                material_amount(group['actual'], unit),
                material_amount(group['actual'] - group['estimated'], unit) if group['complete'] else 'Pendiente',
                'Cerrado' if group['complete'] else 'Consumo en curso'])
        self.cursor += 1
        self.table('Totales por material', ['Material', 'Unidad', 'Estimado', 'Utilizado', 'Diferencia final', 'Comparación'],
            values, [2, 1, 1, 1, 1, 2], 'Totales_0', totals=True)
        if not values:
            self.note('No hay materiales para los filtros aplicados.')
        pending = sum(surface['Medición pendiente de revisión'] for surface in surfaces)
        self.cursor += 1
        self.table('Superficies · totales por tipo y unidad', ['Tipo de superficie', 'Unidad', 'Cantidad neta', 'Superficies'],
            [[row['type_label'], row['unit'], row['net'], row['count']] for row in self.surface_totals],
            [3, 1, 2, 2], 'Areas_0', totals=True)
        if pending:
            self.note(f'Superficies pendientes de revisar, excluidas del total de medidas: {pending}.')
        self.cursor += 1
        self.note('Alcance: superficies vinculadas a las estimaciones del reporte filtrado. Cada superficie se suma una sola vez dentro de su tipo y unidad, con sus descuentos; las actividades se cuentan por estimación.')
        self.note('Diferencia final: utilizado menos estimado; solo se cierra cuando todas las estimaciones de ese material están terminadas. Cero utilizado significa que aún no se registró consumo.')
        self.note('Las cantidades de material, presentaciones y equivalencias muestran hasta 2 decimales (hasta 3 en m, m² y m³) y las medidas de obra hasta 3, sin redondear. La coma o el punto decimal depende de la configuración de Excel; no se usa separador de miles. Los cálculos internos no cambian.')
        self.finish_page()

    def render_surfaces(self, project, status):
        self.new_page('Superficies y medidas', 'Superficies, dimensiones actuales y descuentos identificados por nombre.', project, status)
        previous = None
        for position, surface in enumerate(self.sections['Superficies']):
            if position:
                self.page.row_breaks.append(Break(id=self.cursor - 1))
            group = (surface['ID obra'], surface['ID espacio'])
            if previous != group:
                self.heading(f"{surface['Obra']} / {surface['Espacio']}", 1)
                previous = group
            pk = surface['ID superficie']
            self.heading(surface['Superficie'], 2)
            self.fields(None, [('Obra', surface['Obra']), ('Espacio', surface['Espacio']),
                ('Superficie', surface['Superficie']), ('Tipo', surface['Tipo']),
                ('Bloque o nivel', surface['Bloque o nivel'] or MISSING),
                ('Medición', surface['Medición'].split(' (')[0])], f'Superficies_{pk}')
            measure_keys = ['Largo (m)', 'Ancho (m)', 'Alto (m)', 'Cantidad medida directamente']
            measurements = [['Parte 1' if surface['Forma del piso'] == 'Dos rectángulos' else 'Principal'] +
                [surface[key] if surface[key] is not None else
                    MISSING if surface['Medición pendiente de revisión'] else 'No aplica'
                    for key in measure_keys] + [surface['Unidad']]]
            if surface['Forma del piso'] == 'Dos rectángulos':
                measurements.append(['Parte 2', surface['Largo parte 2 (m)'], surface['Ancho parte 2 (m)'], 'No aplica', 'No aplica', surface['Unidad']])
            self.table(None, ['Medida', *measure_keys, 'Unidad de obra'], measurements,
                [2, 1, 1, 1, 2, 1], f'Medidas_{pk}')
            self.fields(None, [('Cantidad bruta', surface['Total actual']), ('Descuento total', surface['Descuentos actuales']),
                ('Cantidad neta', surface['Cantidad neta actual']), ('Unidad', surface['Unidad'])], f'Cantidades_{pk}')
            if surface['Medición pendiente de revisión']:
                self.note('Medidas pendientes de revisión. Las cantidades no disponibles se identifican como Sin registrar.')
            discounts = [r for r in self.sections['Descuentos'] if r['ID superficie'] == pk]
            if discounts:
                headers = ['Área a descontar', 'Ancho (m)', 'Alto (m)', 'Área (m²)']
                self.table('Descuentos aplicados', headers, [[r[h] for h in headers] for r in discounts],
                    [3, 1, 1, 3], f'Descuentos_{pk}')
            else:
                self.note('Sin áreas a descontar registradas.')
            if surface['Notas de superficie']:
                self.note(f"Observaciones: {surface['Notas de superficie']}")
            self.cursor += 1
        if not self.sections['Superficies']:
            self.note('Sin superficies para los filtros aplicados.')
        self.finish_page()

    def render_activities(self, project, status):
        self.new_page('Actividades', 'Una estimación por bloque; cada material conserva su cantidad y su unidad.', project, status)
        self.note('Las cantidades de obra son las guardadas al estimar; las medidas actuales están en Superficies y medidas. La diferencia final permanece pendiente hasta terminar la actividad.')
        material_groups, result_groups = {}, {}
        for row in self.sections['Materiales']:
            material_groups.setdefault(row['ID estimación'], []).append(row)
        for row in self.sections['Reporte']:
            result_groups.setdefault(row['ID estimación'], []).append(row)
        for position, estimate in enumerate(self.sections['Estimaciones']):
            if position:
                self.page.row_breaks.append(Break(id=self.cursor - 1))
            pk = estimate['ID estimación']
            self.heading(f"Estimación {pk} | {estimate['Actividad']}", 1)
            shown = dict(estimate)
            shown['Cantidad de obra utilizada'] = truncated_quantity(estimate['Cantidad de obra utilizada'], 3)
            self.fields(None, [(key, shown[key]) for key in ('Obra', 'Espacio', 'Superficie', 'Actividad',
                'Estado', 'Cantidad de obra utilizada', 'Unidad')], f'Estimaciones_{pk}')
            materials = material_groups.get(pk, [])
            report = result_groups.get(pk, [])
            values = []
            for row, result in zip(materials, report):
                values.append([row['Material'], row['Unidad'], result['Estimado'], result['Utilizado'],
                    result['Diferencia final']])
            if values:
                self.table('Materiales de esta estimación', ['Material', 'Unidad', 'Estimado', 'Utilizado', 'Diferencia final'],
                    values, [2, 1, 2, 1, 2], f'Reporte_{pk}')
            # Equivalences and meaningful inputs only; no internal codes or obsolete settings.
            seen_lines = set()
            for row, result in zip(materials, report):
                line_id = row['ID línea']
                if line_id in seen_lines:
                    continue
                seen_lines.add(line_id)
                equivalences = []
                if result['Cantidad de presentaciones'] is not None:
                    equivalences = [('Presentación', f"{precise_quantity(row['Contenido por presentación'])} {row['Unidad']}"),
                        (result['Presentación'] or 'Presentaciones', truncated_quantity(result['Cantidad de presentaciones']))]
                if result['Galones de pintura'] is not None:
                    equivalences += [('Galones', truncated_quantity(result['Galones de pintura'])),
                        ('Cuñetes', truncated_quantity(result['Cuñetes de pintura']))]
                if equivalences:
                    self.fields(f"Equivalencias | {row['Material']}", equivalences, f'Equivalencias_{pk}_{line_id}')
                kind = estimate['Código de cálculo guardado']
                inputs = []
                if kind not in ('plaster', 'drywall'):
                    inputs = [(row['Tipo de rendimiento'], row['Consumo, rendimiento o espesor']),
                        ('Capas o aplicaciones', row['Capas'])]
                    inputs.append(('Adicional (%)', 5 if kind in ('mortar', 'stucco', 'painting', 'baseboard') else row['Adicional guardado (%)']))
                if inputs:
                    self.fields(f"Datos utilizados | {row['Material']}", inputs, f'Insumos_{pk}_{line_id}')
            parameters = [r for r in self.sections['Parámetros'] if r['ID estimación'] == pk and
                r['Sección'] == 'Parámetros guardados' and r['Dato'] not in ('Versión del cálculo', 'Alcance', 'Zonas parciales')
                and r['Valor completo'] not in ('[]', '{}')]
            if parameters:
                def parameter_value(row):
                    value = row['Valor completo']
                    if isinstance(value, str) and row['Unidad o referencia']:
                        try:
                            if row['Dato'] == LABELS['area_exact']:
                                return truncated_quantity(value, 3)
                            return Fraction(value)
                        except (ValueError, ZeroDivisionError):
                            pass
                    return value
                self.table('Datos de la actividad', ['Dato', 'Valor', 'Unidad o referencia'],
                    [[r['Dato'], parameter_value(r), r['Unidad o referencia'] or 'No aplica'] for r in parameters],
                    [3, 3, 2], f'Parametros_{pk}')
            for work in (r for r in self.sections['Raspado'] if r['ID estimación'] == pk):
                self.table('Trabajo sin materiales', ['Área base', 'Adicional (5 %)', 'Previsión total', 'Unidad'],
                    [[work[key] for key in ('Área base', 'Adicional (5 %)', 'Previsión total', 'Unidad')]],
                    [2, 2, 2, 2], f'Raspado_{pk}')
            legacy = [r for r in self.sections['Consumos'] if r['ID estimación'] == pk and r['Tipo de registro'] == 'Histórico de pañete en m³']
            if legacy:
                self.note('Consumo anterior de mortero en m³: no se suma a cemento ni arena.')
                self.table(None, ['Material', 'Unidad', 'Utilizado'],
                    [['Mortero (registro anterior)', 'm³',
                        truncated_quantity(sum((Fraction(r['Cantidad utilizada']) for r in legacy), Fraction(0)), 3)]],
                    [4, 1, 3], f'Anterior_{pk}')
            if estimate['Notas']:
                self.note(f"Observaciones: {estimate['Notas']}")
            self.cursor += 1
        if not self.sections['Estimaciones']:
            self.note('Sin actividades para los filtros aplicados.')
        self.finish_page()

    def finish(self, project_label, status_label, estimate_count, surface_count):
        self.render_summary(project_label, status_label)
        self.render_surfaces(project_label, status_label)
        self.render_activities(project_label, status_label)
        self.book.active = 0
        stream = BytesIO()
        self.book.save(stream)
        return stream.getvalue()


def build_report_workbook(lines, work, project_id, status):
    lines, work = list(lines), list(work)
    # Use the union of report materials and work without materials; never slice/paginate.
    ids = list(dict.fromkeys([line.estimate_id for line in lines] + [item.pk for item in work]))
    estimates_by_id = {item.pk: item for item in Estimate.objects.filter(pk__in=ids).select_related(
        'space__project', 'surface__space__project', 'activity__material').prefetch_related('surface__deductions')}
    estimates = sorted((estimates_by_id[pk] for pk in ids), key=lambda item: (
        item.space.project.name.casefold(), item.space.project_id, item.space.name.casefold(),
        item.space_id, item.surface_id, item.pk))
    surfaces = list({item.surface_id: item.surface for item in estimates}.values())
    activities = list({item.activity_id: item.activity for item in estimates}.values())
    book = ReportBook()
    book.surface_totals = summarize_surface_measurements(surfaces)
    report_rows, material_rows, consumption_rows, parameters = [], [], [], []
    grouped_lines = {}
    for line in lines:
        grouped_lines.setdefault(line.estimate_id, []).append(line)
    for group in grouped_lines.values():
        for line in group:
            estimate = estimates_by_id[line.estimate_id]
            project, space, surface = estimate.space.project, estimate.space, estimate.surface
            identity = [estimate.pk, project.name, space.name, surface.name, estimate.activity.name]
            result, paint = line.breakdown, line.paint_equivalents or {}
            for row in line.comparison_rows:
                finished = estimate.status == Estimate.COMPLETED
                show_extra = estimate.is_finishing and not (line.is_plaster or line.is_drywall)
                report_rows.append(identity + [row['name'], row['unit'], material_amount(row['estimated'], row['unit']),
                    material_amount(row['actual'], row['unit']),
                    material_amount(row['difference'], row['unit']) if finished else 'Pendiente',
                    estimate.get_status_display(), truncated_quantity(estimate.measured_quantity, 3), estimate.quantity_unit,
                    result['base'] if show_extra else None, result['waste'] if show_extra else None,
                    result['packages'], line.package_display_label, line.package_size,
                    paint.get('gallons'), paint.get('buckets')])
                material_rows.append([estimate.pk, line.pk, row.get('component', ''), line.material_id,
                    row['name'], row['unit'], row['estimated'], row['actual'], row['difference'] if finished else None,
                    estimate.get_status_display(), row.get('base', result['base']), row.get('waste', result['waste']),
                    'Espesor del pañete (m)' if line.is_plaster else line.get_rate_mode_display(),
                    line.rate, line.coats, line.waste_percent, line.package_size,
                    line.package_display_label, result['packages'], line.material.name, line.material.unit,
                    line.material.notes])
            for key, value in parameter_rows(result):
                parameters.append([estimate.pk, f'Resultado de material · línea {line.pk}', key, value,
                    line.package_display_label if key == LABELS['packages'] else parameter_unit(key, line.unit)])
            if line.is_plaster:
                parameters.append([estimate.pk, f'Configuración de material · línea {line.pk}',
                    'Tipo de rendimiento guardado en la línea', line.get_rate_mode_display(), ''])
            for key, value in paint.items():
                label = 'Galones de pintura' if key == 'gallons' else 'Cuñetes de pintura'
                parameters.append([estimate.pk, f'Equivalencias de pintura · línea {line.pk}', label, value,
                    'galones' if key == 'gallons' else 'cuñetes'])
            for entry in line.consumptions.all():
                legacy = line.is_plaster
                consumption_rows.append([estimate.pk, line.pk, entry.pk,
                    'Histórico de pañete en m³' if legacy else 'Consumo de material', project.name, space.name,
                    surface.name, estimate.activity.name, 'Mortero (registro anterior)' if legacy else line.material.name,
                    line.unit, entry.quantity, entry.date, entry.notes])
            for entry in line.plaster_consumptions.all():
                for label, unit, quantity in [('Cemento', 'bultos', entry.cement), ('Arena', 'latas', entry.sand)]:
                    consumption_rows.append([estimate.pk, line.pk, entry.pk, 'Consumo de pañete', project.name,
                        space.name, surface.name, estimate.activity.name, label, unit, quantity, entry.date, entry.notes])

    book.sheet('Reporte', 'Resultados de materiales del reporte filtrado, agrupados por estimación; las diferencias pendientes siguen pendientes.',
        ['ID estimación', 'Obra', 'Espacio', 'Superficie', 'Actividad', 'Material', 'Unidad', 'Estimado',
         'Utilizado', 'Diferencia final', 'Estado', 'Cantidad de obra guardada', 'Unidad de obra', 'Base', 'Adicional',
         'Cantidad de presentaciones', 'Presentación', 'Contenido por presentación', 'Galones de pintura', 'Cuñetes de pintura'], report_rows)
    surface_rows, deduction_rows = [], []
    for surface in surfaces:
        space, project = surface.space, surface.space.project
        surface_rows.append([surface.pk, project.pk, project.name, project.location, project.description, project.created_at,
            space.pk, space.name, space.level, space.notes, surface.name, surface.get_surface_type_display(),
            surface.get_measurement_method_display(), surface.quantity_unit, surface.length, surface.width, surface.height,
            surface.direct_quantity, surface.get_floor_layout_display(), surface.length_second, surface.width_second,
            surface.gross_quantity, surface.deducted_quantity, surface.net_quantity,
            surface.needs_measurement_review, surface.notes])
        for deduction in surface.deductions.all():
            deduction_rows.append([surface.pk, deduction.pk, project.name, space.name, surface.name,
                deduction.name, deduction.width, deduction.height, deduction.area])
    book.sheet('Superficies', 'Medidas actuales de las superficies vinculadas al reporte; las cantidades históricas figuran en Estimaciones.',
        ['ID superficie', 'ID obra', 'Obra', 'Ubicación', 'Descripción de obra', 'Creación de obra', 'ID espacio',
         'Espacio', 'Bloque o nivel', 'Notas del espacio', 'Superficie', 'Tipo', 'Medición', 'Unidad', 'Largo (m)',
         'Ancho (m)', 'Alto (m)', 'Cantidad medida directamente', 'Forma del piso', 'Largo parte 2 (m)',
         'Ancho parte 2 (m)', 'Total actual', 'Descuentos actuales', 'Cantidad neta actual', 'Medición pendiente de revisión', 'Notas de superficie'], surface_rows)
    book.sheet('Descuentos', 'Todas las áreas descontadas de las superficies incluidas, con sus nombres y dimensiones.',
        ['ID superficie', 'ID descuento', 'Obra', 'Espacio', 'Superficie', 'Área a descontar', 'Ancho (m)', 'Alto (m)', 'Área (m²)'], deduction_rows)
    activity_rows = [[a.pk, a.name, a.description, a.get_calculation_kind_display(), a.calculation_kind,
        a.get_method_display(), a.quantity_unit, ', '.join(dict(SURFACE_TYPES).get(kind, kind) for kind in a.allowed_surface_types),
        a.material_id, a.material.name if a.material else '', a.plaster_yield_13, a.plaster_yield_14, a.plaster_bucket_liters] for a in activities]
    book.sheet('Actividades', 'Configuración actual de las actividades incluidas. Los parámetros propios de cada estimación están en Parámetros.',
        ['ID actividad', 'Actividad', 'Descripción', 'Tipo de cálculo', 'Código de cálculo', 'Medición configurada',
         'Unidad de obra', 'Tipos de superficie compatibles', 'ID material asignado', 'Material asignado',
         'R 1:3 de configuración anterior', 'R 1:4 de configuración anterior', 'Litros por balde de configuración anterior'], activity_rows)
    estimate_rows = []
    for estimate in estimates:
        estimate_rows.append([estimate.pk, estimate.space.project.name, estimate.space_id, estimate.space.name,
            estimate.surface_id, estimate.surface.name, estimate.activity_id, estimate.activity.name,
            estimate.get_status_display(), estimate.get_calculation_kind_display(), estimate.calculation_kind,
            estimate.measured_quantity, estimate.quantity_unit, estimate.quantity_snapshot, estimate.get_method_display(),
            estimate.follows_space, estimate.direct_quantity, estimate.length, estimate.width, estimate.height,
            estimate.deductions, estimate.repetitions, estimate.created_at, estimate.notes])
        for key, value in parameter_rows(estimate.calculation_parameters):
            parameters.append([estimate.pk, 'Parámetros guardados', key, value, parameter_unit(key)])
    book.sheet('Estimaciones', 'Cantidades y configuración guardadas en cada estimación, conservando el historial aunque cambien las superficies.',
        ['ID estimación', 'Obra', 'ID espacio', 'Espacio', 'ID superficie', 'Superficie', 'ID actividad', 'Actividad',
         'Estado', 'Cálculo guardado', 'Código de cálculo guardado', 'Cantidad de obra utilizada', 'Unidad',
         'Cantidad guardada', 'Medición guardada', 'Sigue medidas de superficie', 'Cantidad directa anterior',
         'Largo anterior (m)', 'Ancho anterior (m)', 'Alto anterior (m)', 'Descuento anterior', 'Repeticiones', 'Fecha de creación', 'Notas'], estimate_rows)
    book.sheet('Parámetros', 'Todos los parámetros guardados y resultados completos; incluye zonas parciales, tramos, presentaciones y conversiones.',
        ['ID estimación', 'Sección', 'Dato', 'Valor completo', 'Unidad o referencia'], parameters)
    book.sheet('Materiales', 'Una fila por material y estimación, con cantidades completas. En pañete, cemento y arena se distinguen por componente y unidad.',
        ['ID estimación', 'ID línea', 'Componente', 'ID material', 'Material', 'Unidad', 'Estimado completo',
         'Utilizado completo', 'Diferencia final completa', 'Estado', 'Cantidad base', 'Adicional', 'Tipo de rendimiento',
         'Consumo, rendimiento o espesor', 'Capas', 'Adicional guardado (%)', 'Contenido por presentación',
         'Presentación', 'Cantidad de presentaciones', 'Producto guardado', 'Unidad del producto guardado', 'Notas del producto'], material_rows)
    book.sheet('Consumos', 'Historial completo de registros de las estimaciones filtradas. Cada componente de pañete aparece con su unidad y fecha.',
        ['ID estimación', 'ID línea', 'ID registro', 'Tipo de registro', 'Obra', 'Espacio', 'Superficie', 'Actividad',
         'Material', 'Unidad', 'Cantidad utilizada', 'Fecha', 'Observaciones'], consumption_rows)
    work_rows = []
    for estimate in work:
        result = estimate.work_breakdown
        work_rows.append([estimate.pk, estimate.space.project.name, estimate.space.name, estimate.surface.name,
            estimate.activity.name, estimate.get_status_display(), result['base'], result['waste'], result['total'],
            estimate.quantity_unit, estimate.notes])
    book.sheet('Raspado', 'Trabajo de raspado incluido por los mismos filtros del reporte, también cuando no tiene materiales.',
        ['ID estimación', 'Obra', 'Espacio', 'Superficie', 'Actividad', 'Estado', 'Área base', 'Adicional (5 %)',
         'Previsión total', 'Unidad', 'Notas'], work_rows)
    project = Project.objects.filter(pk=project_id).first() if project_id.isdigit() else None
    project_label = project.name if project else f'Obra {project_id} (sin coincidencias)' if project_id.isdigit() else 'Todas las obras'
    status_label = dict(Estimate.STATUSES).get(status, 'Todos los estados')
    return book.finish(project_label, status_label, len(estimates), len(surfaces))
