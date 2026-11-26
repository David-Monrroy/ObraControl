"""Wall finishing rules. Decimal arithmetic is shared by forms and models."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction

from django.core.exceptions import ValidationError


KINDS = [('generic', 'Cálculo general'), ('scraping', 'Raspado de paredes'),
         ('mortar', 'Aplicación de Sika mortero'), ('stucco', 'Estuco'),
         ('painting', 'Pintura de paredes'),
         ('baseboard', 'Zócalos en PVC'), ('plaster', 'Pañete de paredes'), ('vinyl', 'Piso vinílico'),
         ('drywall', 'Cielo raso en drywall')]
RULES = {
    'drywall': {'unit': 'láminas', 'mode': 'consumption',
        'sheet_width': '1.22', 'sheet_length': '2.44',
        'formula': 'Láminas = área neta del cielo raso ÷ (1,22 × 2,44).',
        'note': 'Cada lámina cubre 2,9768 m², sin adicional ni redondeo a láminas enteras. Se muestran hasta 3 decimales, sin redondearlos. El cálculo completo se conserva.'},
    'vinyl': {'unit': 'm²', 'mode': 'consumption',
        'formula': 'Área = ancho × largo. En dos partes: área = (ancho 1 × largo 1) + (ancho 2 × largo 2).',
        'note': 'Se utiliza el área neta guardada del piso, con sus descuentos. Cada parte debe cubrir una zona distinta del mismo piso.'},
    'plaster': {'unit': 'm³', 'mode': 'consumption', 'formula': 'Volumen = área × espesor. Bultos estimados = volumen ÷ R. Bultos con desperdicio = volumen × 1,05 ÷ R.',
        'note': 'Dosificación 1:3: 3 latas o 6 baldes por bulto. Dosificación 1:4: 4 latas u 8 baldes por bulto. El rendimiento R y los litros por balde los configura el ingeniero. La dosificación no define por sí sola una resistencia en psi. Se conservan los bultos y la arena exactos, sin redondear a enteros.'},
    'scraping': {'unit': 'm²', 'formula': 'Suma de las áreas a raspar.', 'note': 'El 5 % es una previsión de trabajo; el área real de la pared se conserva.'},
    'mortar': {'unit': 'kg', 'mode': 'consumption', 'rate_label': 'Consumo (kg/m² por capa)', 'coats_label': 'Capas', 'package_label': 'Kilogramos por saco', 'package_name': 'sacos', 'formula': 'Área × capas × consumo.', 'note': 'Ingresa el consumo de la ficha técnica de tu producto. Las capas horizontales y verticales se cuentan por separado.'},
    'stucco': {'unit': 'kg', 'mode': 'consumption', 'rate_label': 'Consumo (kg/m² por capa)', 'coats_label': 'Capas', 'package_label': 'Kilogramos por saco', 'package_name': 'sacos', 'formula': 'Área × capas × consumo.', 'note': 'Ingresa el consumo correspondiente al producto y al espesor que vas a aplicar.'},
    'painting': {'unit': 'L', 'mode': 'coverage', 'rate_label': 'Rendimiento (m²/L por mano)', 'coats_label': 'Manos de pintura', 'formula': 'Área × manos ÷ rendimiento.', 'note': 'Usa el rendimiento por mano indicado para tu pintura y las condiciones de la pared.'},
    'baseboard': {'unit': 'm', 'mode': 'consumption', 'package_label': 'Longitud de cada pieza (m)', 'package_name': 'piezas', 'formula': 'Suma de longitudes de pared − anchos donde no se instala zócalo.', 'note': 'Descuenta puertas u otros tramos sin zócalo. Una ventana no se descuenta si debajo se instalará zócalo.'},
}
PAINT_PRESENTATIONS = [
    {'key': 'gallons', 'label': 'galones', 'liters_thousandths': 3785},
    {'key': 'buckets', 'label': 'cuñetes', 'liters_thousandths': 18925},
]
RULES['painting']['presentations'] = PAINT_PRESENTATIONS
RULES['painting']['note'] += ' 1 galón = 3,785 L. 1 cuñete = 5 galones = 18,925 L. Las equivalencias incluyen el 5 % adicional.'
STEP = Decimal('0.001')


def rounded(value):
    return value.quantize(STEP, rounding=ROUND_HALF_UP)


def paint_equivalents(liters):
    """Convert the exact paint total using the user's presentation sizes."""
    return {item['key']: Fraction(liters) * 1000 / item['liters_thousandths']
            for item in PAINT_PRESENTATIONS}


def plaster_breakdown(area, parameters):
    """Document formulas, using exact bultos also for all sand conversions."""
    area = Fraction(parameters['area_exact']) if parameters.get('scope') == 'partial' else Fraction(area)
    thickness = Fraction(parameters['thickness'])
    yield_per_sack = Fraction(parameters['yield_per_sack'])
    bucket_liters = Fraction(parameters['bucket_liters'])
    dosage = parameters['dosage']
    if dosage not in ('1:3', '1:4') or min(area, thickness, yield_per_sack, bucket_liters) <= 0:
        raise ValidationError('Los parámetros de pañete no son válidos.')
    base = area * thickness
    total = base * Fraction(105, 100)
    sacks = total / yield_per_sack
    cans = sacks * (3 if dosage == '1:3' else 4)
    buckets = cans * 2
    return {'area': area, 'thickness': thickness, 'dosage': dosage,
        'yield_per_sack': yield_per_sack, 'bucket_liters': bucket_liters,
        'base': base, 'waste': total - base, 'total': total,
        'exact_total': total, 'raw_total': total, 'packages': None,
        'base_sacks': base / yield_per_sack, 'sacks': sacks,
        'cans': cans, 'buckets': buckets, 'sand_volume': buckets * bucket_liters / 1000}


def fraction_decimal(value):
    with localcontext() as context:
        context.prec = 60
        ratio = Fraction(value)
        return Decimal(ratio.numerator) / Decimal(ratio.denominator)


def drywall_breakdown(area, parameters):
    """Divide the saved ceiling area by the saved sheet size without rounding."""
    width = Fraction(parameters.get('sheet_width', RULES['drywall']['sheet_width']))
    length = Fraction(parameters.get('sheet_length', RULES['drywall']['sheet_length']))
    area = Fraction(area)
    if min(area, width, length) <= 0:
        raise ValidationError('El área del cielo raso y las medidas de la lámina deben ser positivas.')
    sheet_area = width * length
    total = area / sheet_area
    return {'base': total, 'waste': Fraction(0), 'total': total,
        'exact_total': total, 'raw_total': total, 'packages': None,
        'sheet_width': width, 'sheet_length': length, 'sheet_area': sheet_area}


def positive(value, label='medida'):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0 or result > Decimal('999999999'):
            raise ValueError
        if result.as_tuple().exponent < -4:
            raise ValueError
        return result
    except (ValueError, TypeError, ArithmeticError):
        raise ValidationError(f'Ingresa una {label} válida, mayor que cero y con hasta cuatro decimales.')


def precise_quantity(value, decimal_separator=','):
    """Render finite decimals fully; show periodic values as truncated decimals."""
    if value is None:
        return ''
    ratio = Fraction(value)
    numerator, denominator = ratio.numerator, ratio.denominator
    rest, twos, fives = denominator, 0, 0
    while rest % 2 == 0:
        rest //= 2
        twos += 1
    while rest % 5 == 0:
        rest //= 5
        fives += 1
    if rest != 1:
        return decimal_quantity(ratio).replace(',', decimal_separator)
    places = max(twos, fives)
    if not places:
        return str(numerator)
    scaled = abs(numerator) * 2 ** (places - twos) * 5 ** (places - fives)
    digits = str(scaled).rjust(places + 1, '0')
    return ('-' if numerator < 0 else '') + digits[:-places] + decimal_separator + digits[-places:].rstrip('0')


MEASURE_UNITS = ('m', 'm²', 'm³', 'm2', 'm3')


def quantity_places(unit):
    """Measures show up to three decimals; material quantities and counts, up to two."""
    return 3 if str(unit).strip().lower() in MEASURE_UNITS else 2


def decimal_quantity(value, places=3):
    """Display at most `places` decimal digits, truncating without changing the calculation."""
    if value is None:
        return ''
    ratio = Fraction(value)
    scaled = abs(ratio.numerator) * 10 ** places // ratio.denominator
    digits = str(scaled).rjust(places + 1, '0')
    decimals = digits[-places:].rstrip('0')
    return ('-' if ratio < 0 and scaled else '') + digits[:-places] + (',' + decimals if decimals else '')


def material_breakdown(quantity, mode, rate, coats=1, waste_percent=5, package_size=None):
    with localcontext() as context:
        context.prec = 60
        q, r = Decimal(quantity), positive(rate, 'rendimiento o consumo')
        base_raw = q * coats / r if mode == 'coverage' else q * coats * r
        total_raw = base_raw * (1 + Decimal(waste_percent) / 100)
        base_exact = Fraction(q) * coats / Fraction(r) if mode == 'coverage' else Fraction(q) * coats * Fraction(r)
        total_exact = base_exact * (1 + Fraction(Decimal(waste_percent)) / 100)
        base, total = rounded(base_raw), rounded(total_raw)
        return {'base': base, 'waste': total - base, 'total': total, 'raw_total': total_raw, 'exact_total': total_exact,
                'packages': total_exact / Fraction(package_size) if package_size else None}


def wall_length(surface):
    if surface.measurement_method == 'length':
        return surface.length, 'length'
    if surface.measurement_method in ('surface', 'area'):
        return surface.width, 'width'
    return None, 'manual'


def work_quantity(kind, surface, data, net=None):
    net = surface.net_quantity if net is None else net
    if kind in ('scraping', 'plaster') and data.get('scope') == 'partial':
        zones = data.get('zones', [])
        if not isinstance(zones, list) or not 1 <= len(zones) <= 100:
            raise ValidationError('Agrega entre una y cien zonas de trabajo.')
        total = Decimal('0')
        for zone in zones:
            if not isinstance(zone, dict) or not str(zone.get('name', '')).strip() or len(str(zone['name'])) > 140:
                raise ValidationError('Escribe el nombre de cada zona (máximo 140 caracteres).')
            width, height = positive(zone.get('width'), 'anchura'), positive(zone.get('height'), 'altura')
            if surface.width and width > surface.width or surface.height and height > surface.height:
                raise ValidationError('Una zona supera las dimensiones de la pared.')
            total += width * height
        if total > net:
            raise ValidationError('Las zonas superan el área neta de la pared.')
        if kind == 'plaster':
            data['area_exact'] = str(total)
        quantity = total if kind == 'plaster' else rounded(total)
    elif kind == 'vinyl':
        data.update(floor_parts=surface.floor_parts, floor_layout=surface.floor_layout)
        quantity = net
    elif kind == 'baseboard':
        source_length, source = wall_length(surface)
        length = positive(source_length if source_length else data.get('length'), 'longitud de pared')
        openings = data.get('openings', [])
        if not isinstance(openings, list) or len(openings) > 100:
            raise ValidationError('Puedes registrar hasta cien tramos sin zócalo por pared.')
        deduction = Decimal('0')
        for opening in openings:
            if not isinstance(opening, dict) or not str(opening.get('name', '')).strip() or len(str(opening['name'])) > 140:
                raise ValidationError('Escribe el nombre de cada tramo sin zócalo (máximo 140 caracteres).')
            deduction += positive(opening.get('width'), 'anchura del tramo')
        if deduction >= length:
            raise ValidationError('Los anchos sin zócalo deben sumar menos que la longitud de la pared.')
        data.update(length=str(length), length_source=source if source_length else 'manual')
        quantity = rounded(length - deduction)
    else:
        quantity = net
    if quantity is None or quantity <= 0:
        raise ValidationError('La cantidad de trabajo debe ser mayor que cero.')
    return quantity
