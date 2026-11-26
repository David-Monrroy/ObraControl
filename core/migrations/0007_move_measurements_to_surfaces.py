from django.db import migrations


def move_measurements(apps, schema_editor):
    Space = apps.get_model('core', 'Space')
    Surface = apps.get_model('core', 'Surface')
    OldDeduction = apps.get_model('core', 'SpaceDeduction')
    Deduction = apps.get_model('core', 'SurfaceDeduction')
    Estimate = apps.get_model('core', 'Estimate')
    fields = ['measurement_method', 'quantity_unit', 'direct_quantity', 'needs_measurement_review', 'length', 'width', 'height', 'notes']
    for space in Space.objects.all().iterator():
        surface = Surface.objects.create(space_id=space.pk, name=space.name,
            **{field: getattr(space, field) for field in fields})
        for entry in OldDeduction.objects.filter(space_id=space.pk).iterator():
            Deduction.objects.create(surface_id=surface.pk, name=entry.name, width=entry.width, height=entry.height)
        # Existing quantity snapshots, rates, statuses and consumption are untouched.
        Estimate.objects.filter(space_id=space.pk).update(surface_id=surface.pk)


class Migration(migrations.Migration):
    dependencies = [('core', '0006_surface_estimate_surface_surfacededuction')]
    operations = [migrations.RunPython(move_measurements, migrations.RunPython.noop)]
