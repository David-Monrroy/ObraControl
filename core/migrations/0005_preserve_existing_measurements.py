from decimal import Decimal, ROUND_HALF_UP

from django.db import migrations


def preserve_measurements(apps, schema_editor):
    Space = apps.get_model('core', 'Space')
    Estimate = apps.get_model('core', 'Estimate')
    for space in Space.objects.all().iterator():
        # Previous spaces were reference dimensions, not confirmed measurements.
        if space.length and space.width and space.height:
            space.measurement_method = 'walls'
        elif space.length and space.width:
            space.measurement_method = 'area'
        elif space.width and space.height:
            space.measurement_method = 'surface'
        elif space.length:
            space.measurement_method = 'length'
            space.quantity_unit = 'm'
        else:
            space.measurement_method = 'manual'
        space.needs_measurement_review = True
        space.save(update_fields=['measurement_method', 'quantity_unit', 'needs_measurement_review'])

    zero = Decimal('0')
    for estimate in Estimate.objects.all().iterator():
        length, width, height = (estimate.length or zero, estimate.width or zero, estimate.height or zero)
        if estimate.method == 'walls':
            base = 2 * (length + width) * height - estimate.deductions
        elif estimate.method == 'area':
            base = length * width - estimate.deductions
        elif estimate.method == 'length':
            base = length
        elif estimate.method == 'volume':
            base = length * width * height
        else:
            base = estimate.direct_quantity or zero
        estimate.quantity_snapshot = (base * (estimate.repetitions or 1)).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
        estimate.follows_space = False
        estimate.save(update_fields=['quantity_snapshot', 'follows_space'])


class Migration(migrations.Migration):
    dependencies = [('core', '0004_estimate_follows_space_estimate_quantity_snapshot_and_more')]
    operations = [migrations.RunPython(preserve_measurements, migrations.RunPython.noop)]
