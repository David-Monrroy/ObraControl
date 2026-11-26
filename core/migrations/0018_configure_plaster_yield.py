from decimal import Decimal

from django.db import migrations


def configure_yield(apps, schema_editor):
    # Supplied by the project owner for new 1:4 estimates. Saved estimates
    # retain their own engineering parameters and are never recalculated here.
    apps.get_model('core', 'Activity').objects.using(schema_editor.connection.alias).filter(
        name__iexact='Pañete de paredes', calculation_kind='plaster',
    ).update(plaster_yield_14=Decimal('0.08'))


class Migration(migrations.Migration):
    dependencies = [('core', '0017_plaster_document_formula')]

    operations = [migrations.RunPython(configure_yield, migrations.RunPython.noop)]
