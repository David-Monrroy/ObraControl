from django.db import migrations


def add_starter_catalog(apps, schema_editor):
    Activity = apps.get_model('core', 'Activity')
    Material = apps.get_model('core', 'Material')
    for name, method, unit, description in [
        ('Pintura de paredes', 'walls', 'm²', 'Área de paredes de un espacio rectangular.'),
        ('Enchape de piso', 'area', 'm²', 'Área rectangular del piso.'),
        ('Pañete de paredes', 'walls', 'm²', 'Área de paredes de un espacio rectangular.'),
        ('Instalación de tubería', 'length', 'm', 'Longitud instalada.'),
        ('Vaciado de concreto', 'volume', 'm³', 'Volumen rectangular.'),
    ]:
        Activity.objects.get_or_create(name=name, defaults={
            'method': method, 'quantity_unit': unit, 'description': description,
        })
    for name, unit in [
        ('Pintura', 'L'), ('Baldosa', 'caja'), ('Mortero', 'kg'),
        ('Tubería', 'm'), ('Concreto', 'm³'),
    ]:
        Material.objects.get_or_create(name=name, defaults={'unit': unit})


class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]
    operations = [migrations.RunPython(add_starter_catalog, migrations.RunPython.noop)]
