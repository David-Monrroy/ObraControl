import re
import unicodedata

from django.db import migrations


def normalize(value):
    return ''.join(char for char in unicodedata.normalize('NFKD', value.lower()) if not unicodedata.combining(char))


def classify(name, method):
    name = normalize(name)
    if re.search(r'\b(techo|cielo|cielorraso|cubierta)\b', name):
        return 'ceiling'
    if re.search(r'\b(piso|suelo|pavimento)\b', name):
        return 'floor'
    if re.search(r'\b(pared|paredes|muro|muros|fachada)\b', name) or method == 'walls':
        return 'wall'
    return 'other'


def configure(apps, schema_editor):
    Surface = apps.get_model('core', 'Surface')
    Activity = apps.get_model('core', 'Activity')
    for surface in Surface.objects.all().iterator():
        surface.surface_type = classify(surface.name, surface.measurement_method)
        surface.save(update_fields=['surface_type'])
    for activity in Activity.objects.all().iterator():
        category = classify(activity.name, activity.method)
        # Generic activities require deliberate configuration by the programmer.
        activity.allowed_surface_types = [category] if category != 'other' or activity.method in ('length', 'volume', 'units') else []
        activity.save(update_fields=['allowed_surface_types'])


class Migration(migrations.Migration):
    dependencies = [('core', '0009_activity_allowed_surface_types_surface_surface_type')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
