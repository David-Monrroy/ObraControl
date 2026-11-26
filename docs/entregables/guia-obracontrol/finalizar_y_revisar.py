"""Preserve source JPEG streams in the PDF, then validate both deliverables."""
from pathlib import Path
import hashlib
import json
import zipfile

import pymupdf

from generar_documento import ROOT, OUTPUT, verify_source_integrity


PDF = ROOT / 'ObraControl_Guia_visual_del_proyecto.pdf'
figures = json.loads((ROOT / 'contenido_guia.json').read_text(encoding='utf-8'))
manifest = json.loads((ROOT / 'integridad_imagenes_originales.json').read_text(encoding='utf-8'))
by_name = {Path(item['file']).name: item for item in manifest}

# Office recompresses images when exporting. Replace only the image streams in
# the document with the original JPEG bytes, retaining every placement and size.
with pymupdf.open(PDF) as document:
    assert len(document) == 21
    for index, figure in enumerate(figures):
        page = document[index + 2]
        visible = page.get_image_info(xrefs=True)
        assert len(visible) == 1, (index + 3, visible)
        source = ROOT / by_name[figure['source_image']]['file']
        page.replace_image(visible[0]['xref'], filename=str(source))
        # Render figure headings with the complete local Calibri font. Some
        # Office PDF subsets omit a visible initial glyph despite correct text.
        heading = f"{figure['figure']:02d}. {figure['title']}"
        spans = [span for block in page.get_text('dict')['blocks'] if 'lines' in block
                 for line in block['lines'] for span in line['spans']]
        span = next(span for span in spans if span['text'].strip() == heading)
        heading_rect = pymupdf.Rect(span['bbox'])
        page.add_redact_annot(heading_rect, fill=(1, 1, 1))
        page.apply_redactions(images=0, graphics=0)
        page.insert_text(span['origin'], heading, fontsize=span['size'],
                         fontname='GuideHeading', fontfile='C:/Windows/Fonts/calibrib.ttf',
                         color=(23/255, 63/255, 53/255), overlay=True)
    temporary = PDF.with_suffix('.verified.pdf')
    document.save(temporary, garbage=4, deflate=True)
temporary.replace(PDF)

report = {'pages': 21, 'figures': 18, 'word_original_image_streams': verify_source_integrity(),
          'pdf_original_image_streams': 0, 'checks': []}
with pymupdf.open(PDF) as document:
    for index, page in enumerate(document):
        text = page.get_text()
        assert 'ObraControl' in text, index + 1
        for block in page.get_text('blocks'):
            if len(block) > 6 and block[6] == 0:
                assert block[0] >= -1 and block[2] <= page.rect.width + 1, (index + 1, block[:4], block[4])
                assert block[1] >= -1 and block[3] <= page.rect.height + 1, (index + 1, block[:4])
        if 2 <= index <= 19:
            figure = figures[index - 2]
            assert f"Figura {figure['figure']:02d}." in text, index + 1
            visible = page.get_image_info(xrefs=True)
            assert len(visible) == 1, (index + 1, len(visible))
            item = visible[0]
            source = by_name[figure['source_image']]
            blob = document.extract_image(item['xref'])
            assert hashlib.sha256(blob['image']).hexdigest() == source['sha256'], index + 1
            assert (blob['width'], blob['height']) == (source['width'], source['height'])
            rect = pymupdf.Rect(item['bbox'])
            assert 0 <= rect.x0 < rect.x1 <= page.rect.width
            assert 0 <= rect.y0 < rect.y1 <= page.rect.height
            assert abs(rect.width / rect.height - blob['width'] / blob['height']) < .003
            report['pdf_original_image_streams'] += 1
            report['checks'].append({'page': index + 1, 'figure': figure['figure'], 'section': figure['section'],
                                     'image': source['file'], 'original_bytes_preserved': True})
    preview = ROOT / 'revision_visual'
    preview.mkdir(exist_ok=True)
    for number in range(1, len(document) + 1):
        document[number - 1].get_pixmap(matrix=pymupdf.Matrix(1.35, 1.35)).save(preview / f'pagina_{number:02d}.png')
report['image_layout'] = 'Complete images, original dimensions and bytes, proportional placement, no clipping.'
(ROOT / 'revision_documento.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps({key: value for key, value in report.items() if key != 'checks'}))
