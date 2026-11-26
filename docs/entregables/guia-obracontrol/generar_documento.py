"""Build the illustrated project guide without changing any source image."""
from pathlib import Path
from decimal import Decimal
import hashlib
import json
import zipfile

from PIL import Image
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parent
ORIGINALS = ROOT / 'imagenes_originales' / 'Proceso del aplicativo Angie'
OUTPUT = ROOT / 'ObraControl_Guia_visual_del_proyecto.docx'
GREEN = '173F35'
GOLD = 'B3834F'
INK = '273F38'
MUTED = '62766D'
PALE = 'F0F5EF'


def filename(time, number=None):
    suffix = '' if number is None else f' ({number})'
    return f'WhatsApp Image 2026-11-03 at {time} AM{suffix}.jpeg'


FIGURES = [
    ('01', 'Resumen', 'Conocer el panel general', filename('8.50.31'),
     'Vista inicial de la pestaña Resumen.',
     'En Resumen se reúne la información general del aplicativo. Desde esta pantalla se accede a las obras, los espacios y las estimaciones. También aparecen los accesos Crear una obra y Nueva estimación para iniciar el trabajo.',
     'La captura corresponde al estado inicial, antes de registrar Casa David.'),
    ('01', 'Resumen', 'Consultar indicadores y actividad reciente', filename('8.50.31', 1),
     'Indicadores y registros recientes del panel general.',
     'Al desplazarse hacia abajo se observan una obra, un espacio, una estimación y cero materiales excedidos. La actividad reciente corresponde a Estuco de paredes, en Casa Angie, con estado Terminada. Esta obra sirve como antecedente del recorrido.'),
    ('02', 'Obras y espacios', 'Abrir el listado de obras', filename('8.59.39'),
     'Cambio a la pestaña Obras y espacios.',
     'En Obras y espacios se organiza el lugar donde se ejecutará el trabajo. La tarjeta Casa Angie muestra la obra existente y sus registros asociados. Para crear el caso nuevo, se utiliza el botón Nueva obra.'),
    ('02', 'Obras y espacios', 'Registrar una nueva obra', filename('8.59.39', 1),
     'Formulario de creación de la obra Casa David.',
     'Se escribe Casa David como nombre de la obra, La carolina, Conjunto el club como ubicación y Desarrollo de interiores como descripción. Al pulsar Guardar se crea el registro que contendrá los espacios y sus actividades.'),
    ('02', 'Obras y espacios', 'Entrar a la obra creada', filename('8.59.39', 2),
     'Detalle de Casa David, todavía sin espacios.',
     'La obra Casa David ya aparece registrada con su ubicación y descripción. El listado indica cero espacios porque aún no se ha agregado ninguno. El siguiente paso es pulsar Agregar espacio para identificar un lugar de trabajo dentro de la obra.'),
    ('02', 'Obras y espacios', 'Crear el espacio de trabajo', filename('8.59.39', 3),
     'Registro del espacio Habitación 1.',
     'Dentro de Casa David se crea el espacio Habitación 1 y se ubica en Segundo piso. Las notas permiten agregar información complementaria. En este formulario se identifica el espacio; las dimensiones se registran después en cada superficie.'),
    ('02', 'Obras y espacios', 'Abrir el espacio y agregar una superficie', filename('8.59.39', 4),
     'Habitación 1 antes de registrar sus superficies.',
     'El espacio ya está creado, pero todavía no tiene mediciones. El botón Agregar superficie permite incorporar paredes, pisos o cielos rasos con nombres propios. La cantidad final del espacio se calculará al guardar esas superficies.'),
    ('02', 'Obras y espacios', 'Identificar y medir la pared', filename('8.59.39', 5),
     'Registro de Pared 1 y sus dimensiones.',
     'Se asigna el nombre Pared 1, el tipo Pared y la medición Pared o superficie rectangular. El ancho de 5 m y el alto de 3 m producen 15 m². La vista previa ya incorpora el descuento de 2 m² que se detalla a continuación.'),
    ('02', 'Obras y espacios', 'Descontar el área de la puerta', filename('8.59.39', 6),
     'Descuento con nombre y medidas de la puerta.',
     'En Áreas a descontar se registra Puerta con 1 m de ancho y 2 m de alto. El sistema calcula 2 m² de descuento y los resta de los 15 m² de la pared. El área final es 13 m². Después se pulsa Guardar.',
     'El botón Agregar área a descontar permite registrar otras aberturas cuando existan.'),
    ('02', 'Obras y espacios', 'Revisar la medición guardada', filename('8.59.39', 7),
     'Cantidad final de Pared 1 y del espacio Habitación 1.',
     'La tarjeta de Pared 1 conserva 15 m² totales, 2 m² de descuentos y 13 m² finales. Como el espacio contiene una sola superficie, su cantidad final también es 13 m². Desde Estimar se continúa con la actividad sobre esta pared.'),
    ('03', 'Estimaciones', 'Consultar las actividades registradas', filename('9.06.05'),
     'Cambio a la pestaña Estimaciones.',
     'En Estimaciones se consultan las actividades, su obra, su espacio, la cantidad de trabajo y su estado. La captura aún muestra el registro anterior de Casa Angie, con 14,034 m². Para crear el cálculo de Casa David se utiliza Nueva estimación.',
     'Los 14,034 m² pertenecen a Casa Angie; el ejemplo nuevo utiliza 13 m².'),
    ('03', 'Estimaciones', 'Seleccionar el espacio, la pared y la actividad', filename('9.06.05', 1),
     'Selección de Casa David, Habitación 1 y Pared 1.',
     'Se elige Casa David · Habitación 1, se marca Pared 1 y se selecciona Estuco de paredes. La actividad se escoge después de la superficie y debe ser compatible con ella. La vista previa utiliza los 13 m² guardados y los parámetros del cálculo.'),
    ('03', 'Estimaciones', 'Reutilizar las medidas de la superficie', filename('9.06.05', 2),
     'Medición guardada y fórmula de Estuco de paredes.',
     'La estimación recupera automáticamente los 15 m² totales y los 2 m² descontados, para trabajar sobre 13 m². No es necesario escribir las medidas otra vez. La fórmula de esta actividad es área neta × capas × consumo por capa.'),
    ('03', 'Estimaciones', 'Ingresar los parámetros del estuco', filename('9.06.05', 3),
     'Material automático, parámetros y resultado individual.',
     'El producto Estuco aparece asignado automáticamente. Se ingresan 2 capas, un consumo de 1 kg/m² por capa y 25 kg por saco. La base es 26 kg; el 5 % adicional aporta 1,3 kg. El total es 27,3 kg, equivalente a 1,092 sacos.',
     'La cantidad de sacos conserva sus decimales; no se eleva a un número entero.'),
    ('03', 'Estimaciones', 'Revisar el total y guardar la estimación', filename('9.06.05', 4),
     'Total de la selección, observaciones y guardado.',
     'El total de la selección es 27,3 kg, con el 5 % incluido, y equivale a 1,092 sacos de 25 kg. Coincide con el resultado individual porque solo se seleccionó una pared. Se pueden añadir observaciones antes de pulsar Guardar estimación.'),
    ('03', 'Estimaciones', 'Consultar la estimación creada', filename('9.06.05', 5),
     'Detalle guardado de Estuco de paredes para Casa David.',
     'La estimación queda asociada a Casa David, Habitación 1 y Pared 1. El detalle muestra 13 m² de trabajo, un material y el estado Planeada. Desde esta pantalla se consulta el cálculo y, una vez completado el seguimiento, se puede marcar la actividad como terminada.'),
    ('03', 'Estimaciones', 'Comparar el consumo real con lo estimado', filename('9.06.05', 6),
     'Control del estuco y consumo registrado.',
     'En esta captura ya se observan 27 kg utilizados frente a 27,3 kg estimados. El historial registra el consumo y la diferencia final es −0,3 kg: se usaron 0,3 kg menos de lo previsto. La equivalencia estimada se mantiene en 1,092 sacos de 25 kg.',
     'Se muestra el resultado del seguimiento; no se incluyeron capturas intermedias del formulario de consumo ni del clic de cierre.'),
    ('04', 'Reportes', 'Consultar y comparar los resultados', filename('9.06.05', 7),
     'Cambio a la pestaña Reportes y comparación de las dos obras.',
     'En Reportes se comparan las cantidades estimadas, utilizadas y su diferencia final. La tabla muestra Casa Angie y Casa David como actividades terminadas. Los filtros permiten consultar una obra o un estado específico.',
     'Para Casa David: 27,3 kg estimados, 27 kg utilizados y una diferencia de −0,3 kg.'),
]


def shade(cell, fill):
    element = OxmlElement('w:shd')
    element.set(qn('w:fill'), fill)
    cell._tc.get_or_add_tcPr().append(element)


def cell_margins(cell, top=100, start=150, bottom=100, end=150):
    margins = OxmlElement('w:tcMar')
    for name, value in [('top', top), ('start', start), ('bottom', bottom), ('end', end)]:
        element = OxmlElement('w:' + name)
        element.set(qn('w:w'), str(value))
        element.set(qn('w:type'), 'dxa')
        margins.append(element)
    cell._tc.get_or_add_tcPr().append(margins)


def set_run(run, size=None, color=None, bold=False):
    run.font.name = 'Calibri'
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold
    return run


def add_paragraph(document, text='', size=11, color=INK, bold=False, before=0, after=6, keep=False):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.keep_with_next = keep
    set_run(paragraph.add_run(text), size, color, bold)
    return paragraph


def title(document, eyebrow, heading):
    add_paragraph(document, eyebrow.upper(), 9, GOLD, True, after=5, keep=True)
    add_paragraph(document, heading, 23, GREEN, True, after=10, keep=True)


def field(paragraph, code):
    run = paragraph.add_run()
    element = OxmlElement('w:fldSimple')
    element.set(qn('w:instr'), code)
    run._r.addnext(element)


def configure(document):
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Cm(29.7)
    section.page_height = Cm(21)
    section.top_margin = Cm(1.6)
    section.bottom_margin = Cm(1.3)
    section.left_margin = section.right_margin = Cm(1.6)
    section.header_distance = Cm(.55)
    section.footer_distance = Cm(.5)
    normal = document.styles['Normal']
    normal.font.name = 'Calibri'
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.03
    settings = document.settings.element
    settings.append(OxmlElement('w:doNotAutoCompressPictures'))
    header = section.header.paragraphs[0]
    header.style = document.styles['Normal']
    header.paragraph_format.space_after = Pt(0)
    header.paragraph_format.tab_stops.clear_all()
    header.paragraph_format.tab_stops.add_tab_stop(Cm(26.5), WD_ALIGN_PARAGRAPH.RIGHT)
    set_run(header.add_run('ObraControl'), 10, GREEN, True)
    set_run(header.add_run('\tGUÍA VISUAL DEL PROYECTO'), 8, MUTED)
    border = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    for name, value in [('val', 'single'), ('sz', '7'), ('color', GOLD), ('space', '5')]:
        bottom.set(qn('w:' + name), value)
    border.append(bottom)
    header._p.get_or_add_pPr().append(border)
    footer = section.footer.paragraphs[0]
    footer.style = document.styles['Normal']
    footer.paragraph_format.tab_stops.clear_all()
    footer.paragraph_format.tab_stops.add_tab_stop(Cm(26.5), WD_ALIGN_PARAGRAPH.RIGHT)
    set_run(footer.add_run('Gestión de cantidades y materiales'), 8, MUTED)
    set_run(footer.add_run('\t'), 8, MUTED)
    field(footer, 'PAGE')
    set_run(footer.add_run(' / '), 8, MUTED)
    field(footer, 'NUMPAGES')
    document.core_properties.title = 'ObraControl · Guía visual del proyecto'
    document.core_properties.subject = 'Recorrido ilustrado: Resumen, Obras y espacios, Estimaciones y Reportes'
    document.core_properties.author = 'ObraControl'
    document.core_properties.keywords = 'obra, espacios, superficies, estuco, estimaciones, reportes'


def add_table(document, headers, rows, widths=None):
    table = document.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    if widths:
        for column, width in zip(table.columns, widths):
            column.width = Cm(width)
        for cell, width in zip(table.rows[0].cells, widths):
            cell.width = Cm(width)
    for cell, header in zip(table.rows[0].cells, headers):
        shade(cell, GREEN)
        cell_margins(cell)
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(0)
        set_run(paragraph.add_run(header), 10, 'FFFFFF', True)
    for index, values in enumerate(rows):
        row = table.add_row()
        if widths:
            for cell, width in zip(row.cells, widths):
                cell.width = Cm(width)
        for cell, value in zip(row.cells, values):
            shade(cell, PALE if index % 2 == 0 else 'FFFFFF')
            cell_margins(cell, top=80, bottom=80)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            set_run(paragraph.add_run(str(value)), 10, INK)
    return table


def cover(document):
    add_paragraph(document, 'PROYECTO · RECORRIDO DOCUMENTADO', 10, GOLD, True, before=22, after=20)
    add_paragraph(document, 'ObraControl', 48, GREEN, True, after=4)
    add_paragraph(document, 'Guía visual del proyecto', 27, GREEN, after=15)
    add_paragraph(document, 'De las medidas al control de materiales', 17, MUTED, after=20)
    add_paragraph(document,
        'Explicación paso a paso del aplicativo mediante las capturas originales. '
        'El recorrido muestra cómo crear una obra, registrar una pared, estimar estuco '
        'y comparar lo calculado con el consumo real.', 13, after=24)
    table = document.add_table(rows=1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, number, label in zip(table.rows[0].cells,
                                  ['01', '02', '03', '04'],
                                  ['Resumen', 'Obras y espacios', 'Estimaciones', 'Reportes']):
        shade(cell, GREEN)
        cell_margins(cell, top=220, bottom=220)
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(7)
        set_run(paragraph.add_run(number), 22, 'E8B37B', True)
        paragraph = cell.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0)
        set_run(paragraph.add_run(label), 12, 'FFFFFF', True)
    add_paragraph(document, 'CASO PRINCIPAL', 9, GOLD, True, before=22, after=5)
    add_paragraph(document, 'Casa David  /  Habitación 1  /  Pared 1', 16, GREEN, True, after=8)
    add_paragraph(document, '18 capturas originales · 4 secciones · 3 de noviembre de 2026', 10, MUTED)


def overview(document):
    title(document, 'El proyecto y su recorrido', 'Qué hace ObraControl')
    add_paragraph(document,
        'ObraControl organiza las obras y sus lugares de trabajo, calcula cantidades de material '
        'a partir de las superficies medidas y compara la estimación con el consumo registrado. '
        'Su objetivo es mantener las medidas, los cálculos y el seguimiento en un mismo lugar.', 12, after=12)
    add_paragraph(document, 'Obra → Espacio → Superficie → Actividad → Estimación y consumo → Reporte',
                  14, GREEN, True, after=17)
    add_table(document, ['Sección', 'Para qué sirve', 'Figuras / páginas'], [
        ['Resumen', 'Consultar indicadores y acceder a registros recientes.', '01–02 / 3–4'],
        ['Obras y espacios', 'Crear la obra, el espacio y las superficies con sus descuentos.', '03–10 / 5–12'],
        ['Estimaciones', 'Elegir la actividad, calcular el material y registrar su seguimiento.', '11–17 / 13–19'],
        ['Reportes', 'Comparar lo estimado y lo utilizado; filtrar y exportar resultados.', '18 / 20'],
    ], [4.6, 16.7, 5.2])
    add_paragraph(document, 'El caso presentado', 15, GREEN, True, before=18, after=6)
    add_paragraph(document,
        'El ejemplo principal corresponde a una pared de Casa David, en Habitación 1 del segundo piso. '
        'La pared mide 5 × 3 m y tiene una puerta de 1 × 2 m. Sobre sus 13 m² netos se estima Estuco de paredes.', 11)
    add_paragraph(document,
        'Las vistas iniciales y una fila del reporte también muestran Casa Angie, una obra registrada previamente. '
        'Se distinguen ambos casos para evitar confundir sus áreas y consumos.', 10, MUTED, after=13)
    add_paragraph(document, 'Lectura del documento', 15, GREEN, True, after=6)
    add_paragraph(document,
        'Cada figura conserva la captura completa y está acompañada por una explicación breve. '
        'La última página comprueba las operaciones del ejemplo y precisa qué acciones se observan en las imágenes.', 11)


def figure_page(document, index, data):
    section, name, heading, image_name, caption, description, *notes = data
    title(document, f'{section} / {name}', f'{index:02d}. {heading}')
    path = ORIGINALS / image_name
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(4)
    picture = paragraph.add_run().add_picture(str(path), width=Cm(26.5))
    picture._inline.docPr.set('descr', f'Figura {index:02d}. {caption}')
    add_paragraph(document, f'Figura {index:02d}. {caption}', 9, MUTED, after=8)
    add_paragraph(document, description, 11, INK, after=7)
    if notes:
        add_paragraph(document, notes[0], 9, MUTED, after=0)


def verification(document):
    title(document, 'Comprobación del recorrido', 'Resultados y lectura de las capturas')
    add_paragraph(document, 'El cálculo de Casa David coincide con los valores que muestran las imágenes.',
                  11, after=8)
    add_table(document, ['Concepto', 'Operación', 'Resultado'], [
        ['Área bruta', '5 m × 3 m', '15 m²'],
        ['Puerta y área neta', '(1 m × 2 m) de descuento; 15 − 2', '2 m² / 13 m²'],
        ['Estuco base', '13 m² × 2 capas × 1 kg/m² por capa', '26 kg'],
        ['Adicional y total', '26 × 5 % = 1,3; 26 + 1,3', '27,3 kg'],
        ['Equivalencia en sacos', '27,3 kg ÷ 25 kg por saco', '1,092 sacos'],
        ['Consumo y diferencia', '27 kg utilizados − 27,3 kg estimados', '−0,3 kg'],
    ], [5.1, 15.2, 6.2])
    add_paragraph(document, 'Comparación visible en Reportes', 14, GREEN, True, before=12, after=6)
    add_table(document, ['Obra', 'Área', 'Estimado', 'Utilizado', 'Diferencia final'], [
        ['Casa Angie', '14,034 m²', '29,471 kg', '26 kg', '−3,471 kg'],
        ['Casa David', '13 m²', '27,300 kg', '27 kg', '−0,300 kg'],
    ], [5.6, 4.8, 5.3, 4.8, 6.0])
    add_paragraph(document,
        'La coma es decimal: 27,300 kg equivale a 27,3 kg. Una diferencia negativa indica '
        'que el consumo quedó por debajo de la estimación; no representa material negativo.', 10, MUTED,
        before=9, after=8)
    add_paragraph(document,
        'Alcance de la evidencia: las capturas muestran la estimación Planeada y luego su resultado final con consumo. '
        'No incluyen el formulario de consumo ni el clic de cierre. No se muestra '
        'un archivo exportado. Estas acciones se describen como opciones del aplicativo.', 10, after=8)
    add_paragraph(document,
        'El recorrido conecta la medición de una superficie con una estimación verificable y su seguimiento por obra. '
        'Las 18 imágenes se incorporan completas, sin recortes ni cambios en su contenido.', 10, GREEN, True, after=0)


def verify_source_integrity():
    manifest = json.loads((ROOT / 'integridad_imagenes_originales.json').read_text(encoding='utf-8'))
    expected = {item['sha256'] for item in manifest}
    for item in manifest:
        assert hashlib.sha256((ROOT / item['file']).read_bytes()).hexdigest() == item['sha256']
    with zipfile.ZipFile(OUTPUT) as archive:
        pictures = [archive.read(name) for name in archive.namelist() if name.startswith('word/media/')]
        assert len(pictures) == 18
        assert {hashlib.sha256(blob).hexdigest() for blob in pictures} == expected
        xml = archive.read('word/document.xml')
        assert b'srcRect' not in xml
    return len(pictures)


def main():
    assert len(FIGURES) == len(set(item[3] for item in FIGURES)) == 18
    assert Decimal('13') * 2 * Decimal('1') * Decimal('1.05') == Decimal('27.3')
    assert Decimal('27.3') / 25 == Decimal('1.092')
    document = Document()
    configure(document)
    cover(document)
    document.add_page_break()
    overview(document)
    for index, data in enumerate(FIGURES, 1):
        document.add_page_break()
        figure_page(document, index, data)
    document.add_page_break()
    verification(document)
    document.save(OUTPUT)
    count = verify_source_integrity()
    (ROOT / 'contenido_guia.json').write_text(json.dumps([
        {'figure': index, 'section': data[1], 'title': data[2], 'source_image': data[3],
         'caption': data[4], 'description': data[5], 'note': data[6] if len(data) > 6 else '',
         'expected_page': index + 2}
        for index, data in enumerate(FIGURES, 1)
    ], indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'document': str(OUTPUT), 'original_images_embedded': count,
                      'expected_pages': 21, 'integrity': 'Original bytes preserved; no cropping.'}))


if __name__ == '__main__':
    main()
