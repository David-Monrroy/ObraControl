from django.db import migrations


def configure(apps, schema_editor):
    Activity = apps.get_model('core', 'Activity')
    Material = apps.get_model('core', 'Material')
    activities = [
        ('Raspado de paredes', 'scraping', 'm²'),
        ('Aplicación de Sika mortero', 'mortar', 'm²'),
        ('Estuco de paredes', 'stucco', 'm²'),
        ('Lijado de paredes', 'sanding', 'm²'),
        ('Pintura de paredes', 'painting', 'm²'),
        ('Instalación de zócalos en PVC', 'baseboard', 'm'),
    ]
    for name, kind, unit in activities:
        obj, created = Activity.objects.get_or_create(name=name, defaults={
            'method': 'manual', 'quantity_unit': unit, 'allowed_surface_types': ['wall']})
        obj.calculation_kind = kind
        obj.allowed_surface_types = ['wall']
        obj.save(update_fields=['calculation_kind', 'allowed_surface_types'])
    for name, unit in [('Sika mortero', 'kg'), ('Estuco', 'kg'), ('Lija', 'hoja'), ('Pintura', 'L'), ('Zócalo en PVC', 'm')]:
        # Existing products and their units remain untouched.
        Material.objects.get_or_create(name=name, defaults={'unit': unit})


class Migration(migrations.Migration):
    dependencies = [('core', '0013_wall_activity_formulas')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
