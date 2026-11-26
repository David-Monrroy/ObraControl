from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from django.core.exceptions import ValidationError

from .finishing import paint_equivalents, fraction_decimal


THREE = Decimal('0.001')


def decimal_or_zero(value):
    return Decimal(str(value)) if value is not None else Decimal('0')


def calculate_quantity(method, length=None, width=None, height=None,
                       deductions=0, repetitions=1, direct_quantity=None):
    length, width, height = map(decimal_or_zero, (length, width, height))
    deductions = decimal_or_zero(deductions)
    repetitions = repetitions or 1
    if method == 'walls':
        base = Decimal('2') * (length + width) * height - deductions
    elif method == 'surface':
        base = width * height - deductions
    elif method == 'area':
        base = length * width - deductions
    elif method == 'length':
        base = length
    elif method == 'volume':
        base = length * width * height
    elif method == 'units':
        base = decimal_or_zero(direct_quantity)
    elif method == 'manual':
        base = decimal_or_zero(direct_quantity)
    else:
        raise ValidationError('La forma de medir no es válida.')
    if base <= 0:
        raise ValidationError('La cantidad de obra debe ser mayor que cero. Revisa las medidas y descuentos.')
    return (base * repetitions).quantize(THREE, rounding=ROUND_HALF_UP)


def calculate_material(quantity, rate_mode, rate, coats=1, waste_percent=0):
    rate = decimal_or_zero(rate)
    waste_percent = decimal_or_zero(waste_percent)
    if rate <= 0 or coats < 1 or waste_percent < 0:
        raise ValidationError('El rendimiento, las aplicaciones y el adicional deben ser válidos.')
    if rate_mode == 'coverage':
        base = quantity * coats / rate
    elif rate_mode == 'consumption':
        base = quantity * coats * rate
    else:
        raise ValidationError('El tipo de rendimiento no es válido.')
    return (base * (Decimal('1') + waste_percent / Decimal('100'))).quantize(
        THREE, rounding=ROUND_HALF_UP)


def calculate_floor_area(length, width, length_second=None, width_second=None):
    dimensions = (length, width) if length_second is None and width_second is None else (
        length, width, length_second, width_second)
    values = [decimal_or_zero(value) for value in dimensions]
    if any(not value.is_finite() or value <= 0 for value in values):
        raise ValidationError('Ingresa el ancho y el largo de cada parte con valores mayores que cero.')
    total = values[0] * values[1]
    if len(values) == 4:
        total += values[2] * values[3]
    return total.quantize(THREE, rounding=ROUND_HALF_UP)


def summarize_surface_measurements(surfaces):
    """Sum each measured surface within its own type and unit, never its activities."""
    labels = {'wall': 'Paredes', 'floor': 'Pisos', 'ceiling': 'Cielos rasos', 'other': 'Otros elementos'}
    order = {kind: index for index, kind in enumerate(labels)}
    totals = {}
    for surface in surfaces:
        if surface.needs_measurement_review:
            continue
        key = (surface.surface_type, surface.quantity_unit)
        row = totals.setdefault(key, {
            'surface_type': surface.surface_type,
            'type_label': labels.get(surface.surface_type, surface.get_surface_type_display()),
            'unit': surface.quantity_unit, 'gross': Decimal('0'),
            'deducted': Decimal('0'), 'net': Decimal('0'), 'count': 0,
        })
        row['gross'] += surface.gross_quantity
        row['deducted'] += surface.deducted_quantity
        row['net'] += surface.net_quantity
        row['count'] += 1
    return sorted(totals.values(), key=lambda row: (
        order.get(row['surface_type'], len(order)), row['surface_type'], row['unit']))


def summarize_materials(lines):
    """Add each independent estimate line once, keeping materials and units apart."""
    totals = {}
    for line in lines:
        if line.is_drywall:
            key = ('drywall', line.material_id, line.unit)
            row = totals.setdefault(key, {
                'name': line.material.name, 'unit': line.unit, 'exact_quantity': True,
                'estimated': Fraction(0), 'actual': Fraction(0), 'base': Fraction(0), 'waste': Fraction(0),
                'all_completed': True, 'count': 0, 'finishing': False, 'is_plaster': False,
                'purchase_groups': {}, 'plaster_groups': {}, 'paint_liters': Fraction(0), 'has_paint': False,
            })
            row['estimated'] += line.estimated_quantity
            row['base'] += line.estimated_quantity
            row['actual'] += Fraction(line.actual_quantity)
            row['all_completed'] = row['all_completed'] and line.estimate.status == 'completed'
            row['count'] += 1
            continue
        if line.is_plaster:
            for part in line.comparison_rows:
                key = ('plaster', part['component'])
                row = totals.setdefault(key, {
                    'name': f"{part['name']} (pañete)", 'unit': part['unit'],
                    'estimated': Fraction(0), 'actual': Fraction(0), 'base': Fraction(0), 'waste': Fraction(0),
                    'all_completed': True, 'count': 0, 'finishing': False, 'is_plaster': True,
                    'purchase_groups': {}, 'plaster_groups': {}, 'paint_liters': Fraction(0), 'has_paint': False,
                })
                for name in ('estimated', 'actual', 'base', 'waste'):
                    row[name] += part[name]
                row['all_completed'] = row['all_completed'] and line.estimate.status == 'completed'
                row['count'] += 1
            continue
        key = (line.material_id, line.unit)
        row = totals.setdefault(key, {
            'name': line.material.name, 'unit': line.unit,
            'estimated': Decimal('0'), 'actual': Decimal('0'),
            'all_completed': True, 'count': 0,
            'base': Decimal('0'), 'waste': Decimal('0'), 'purchase_groups': {}, 'finishing': False,
            'paint_liters': Fraction(0), 'has_paint': False,
            'is_plaster': line.is_plaster, 'plaster_groups': {},
        })
        row['finishing'] = row['finishing'] or line.estimate.is_finishing
        breakdown = line.breakdown
        if line.estimate.calculation_kind == 'painting' and line.material.unit == 'L':
            row['paint_liters'] += breakdown['exact_total']
            row['has_paint'] = True
        row['base'] += fraction_decimal(breakdown['base']) if line.is_plaster else breakdown['base']
        row['waste'] += fraction_decimal(breakdown['waste']) if line.is_plaster else breakdown['waste']
        if line.is_plaster:
            group_key = (breakdown['dosage'], breakdown['yield_per_sack'], breakdown['bucket_liters'])
            group = row['plaster_groups'].setdefault(group_key, {
                'dosage': breakdown['dosage'], 'yield_per_sack': breakdown['yield_per_sack'],
                'bucket_liters': breakdown['bucket_liters'],
                **{name: Fraction(0) for name in ('area', 'base', 'waste', 'total', 'base_sacks', 'sacks', 'cans', 'buckets', 'sand_volume')}})
            for name in ('area', 'base', 'waste', 'total', 'base_sacks', 'sacks', 'cans', 'buckets', 'sand_volume'):
                group[name] += breakdown[name]
        if line.package_size:
            package_key = (line.package_size, line.package_display_label)
            row['purchase_groups'][package_key] = row['purchase_groups'].get(package_key, Fraction(0)) + breakdown['exact_total']
        row['estimated'] += line.estimated_quantity
        row['actual'] += line.actual_quantity
        row['all_completed'] = row['all_completed'] and line.estimate.status == 'completed'
        row['count'] += 1
    for row in totals.values():
        row['plaster_totals'] = list(row.pop('plaster_groups').values())
        paint_liters = row.pop('paint_liters')
        row['paint_equivalents'] = paint_equivalents(paint_liters) if row.pop('has_paint') else None
        row['difference'] = row['actual'] - row['estimated']
        row['purchases'] = [{'size': size, 'label': label,
            'count': quantity / Fraction(size)}
            for (size, label), quantity in row.pop('purchase_groups').items()]
    return list(totals.values())
