from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MeasurementMigrationTests(TransactionTestCase):
    def test_drywall_addition_preserves_existing_catalog_and_measurements(self):
        before = [('core', '0020_vinyl_floor_measurements')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps = executor.loader.project_state(before).apps
            Project = apps.get_model('core', 'Project')
            Space = apps.get_model('core', 'Space')
            Surface = apps.get_model('core', 'Surface')
            Activity = apps.get_model('core', 'Activity')
            Material = apps.get_model('core', 'Material')
            project = Project.objects.create(name='Obra conservada')
            space = Space.objects.create(project_id=project.pk, name='Salón conservado')
            surface = Surface.objects.create(space_id=space.pk, name='Techo conservado',
                surface_type='ceiling', measurement_method='area', width=4, length=5)
            material = Material.objects.create(name='Producto anterior de techo', unit='m²')
            activity = Activity.objects.create(name='Actividad anterior de techo', material_id=material.pk,
                method='manual', quantity_unit='m²', calculation_kind='generic', allowed_surface_types=['ceiling'])
            estimate = apps.get_model('core', 'Estimate').objects.create(space_id=space.pk, surface_id=surface.pk,
                activity_id=activity.pk, method='manual', quantity_unit='m²', quantity_snapshot=20,
                calculation_kind='generic', status='completed')
            kept = {name: list(apps.get_model('core', name).objects.values().order_by('pk'))
                for name in ('Project', 'Space', 'Surface', 'Activity', 'Material', 'Estimate')}
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            new = executor.loader.project_state(executor.loader.graph.leaf_nodes()).apps
            for name, rows in kept.items():
                self.assertEqual(list(new.get_model('core', name).objects.filter(pk__in=[row['id'] for row in rows]).values().order_by('pk')), rows)
            added = new.get_model('core', 'Activity').objects.get(calculation_kind='drywall')
            self.assertEqual(added.allowed_surface_types, ['ceiling'])
            self.assertEqual(added.material.unit, 'láminas')
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_vinyl_rename_keeps_old_floor_estimate_product_formula_and_consumption(self):
        before = [('core', '0019_plaster_material_consumptions')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps = executor.loader.project_state(before).apps
            Activity = apps.get_model('core', 'Activity')
            Material = apps.get_model('core', 'Material')
            material, _ = Material.objects.get_or_create(name='Baldosa', defaults={'unit': 'caja'})
            Activity.objects.filter(name='Piso vinílico').update(name='Enchape de piso', calculation_kind='generic', material_id=material.pk)
            activity, _ = Activity.objects.get_or_create(name='Enchape de piso', defaults={
                'method': 'area', 'quantity_unit': 'm²', 'allowed_surface_types': ['floor'], 'material_id': material.pk})
            project = apps.get_model('core', 'Project').objects.create(name='Obra con piso anterior')
            space = apps.get_model('core', 'Space').objects.create(project_id=project.pk, name='Sala')
            floor = apps.get_model('core', 'Surface').objects.create(space_id=space.pk, name='Piso',
                surface_type='floor', measurement_method='area', length=5, width=2)
            estimate = apps.get_model('core', 'Estimate').objects.create(activity_id=activity.pk,
                space_id=space.pk, surface_id=floor.pk, method='manual', quantity_unit='m²',
                quantity_snapshot=10, calculation_kind='generic', status='completed')
            line = apps.get_model('core', 'EstimateMaterial').objects.create(estimate_id=estimate.pk,
                material_id=material.pk, rate_mode='consumption', rate='.5', coats=1, waste_percent=10)
            entry = apps.get_model('core', 'Consumption').objects.create(line_id=line.pk, quantity=4, date='2026-11-13')
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            from .models import Activity, Consumption, Estimate, EstimateMaterial, Surface
            renamed = Activity.objects.get(pk=activity.pk)
            self.assertEqual(renamed.name, 'Piso vinílico')
            self.assertEqual(renamed.calculation_kind, 'vinyl')
            self.assertEqual(renamed.material.unit, 'm²')
            self.assertEqual(Estimate.objects.get(pk=estimate.pk).calculation_kind, 'generic')
            saved_line = EstimateMaterial.objects.get(pk=line.pk)
            self.assertEqual(saved_line.material_id, material.pk)
            self.assertEqual(saved_line.estimated_quantity, Decimal('5.5'))
            self.assertEqual(saved_line.unit, 'caja')
            self.assertEqual(Consumption.objects.get(pk=entry.pk).quantity, 4)
            saved_floor = Surface.objects.get(pk=floor.pk)
            self.assertEqual(saved_floor.floor_layout, 'single')
            self.assertIsNone(saved_floor.length_second)
            self.assertEqual(saved_floor.gross_quantity, 10)
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_plaster_formula_keeps_legacy_kg_calculations_and_consumptions(self):
        before = [('core', '0016_activity_material')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps = executor.loader.project_state(before).apps
            Activity = apps.get_model('core', 'Activity')
            Material = apps.get_model('core', 'Material')
            material, _ = Material.objects.get_or_create(name='Pañete', defaults={'unit': 'kg'})
            activity, _ = Activity.objects.get_or_create(name='Pañete de paredes', defaults={
                'calculation_kind': 'generic', 'material_id': material.pk, 'method': 'manual',
                'quantity_unit': 'm²', 'allowed_surface_types': ['wall']})
            activity.calculation_kind = 'generic'; activity.save()
            project = apps.get_model('core', 'Project').objects.create(name='Obra anterior al nuevo pañete')
            space = apps.get_model('core', 'Space').objects.create(project_id=project.pk, name='Sala')
            surface = apps.get_model('core', 'Surface').objects.create(space_id=space.pk, name='Pared',
                surface_type='wall', width=5, height=2)
            estimate = apps.get_model('core', 'Estimate').objects.create(activity_id=activity.pk, space_id=space.pk,
                surface_id=surface.pk, quantity_snapshot=10, method='manual', quantity_unit='m²', status='completed')
            line = apps.get_model('core', 'EstimateMaterial').objects.create(estimate_id=estimate.pk,
                material_id=material.pk, rate_mode='consumption', rate=2, coats=1, waste_percent=5)
            entry = apps.get_model('core', 'Consumption').objects.create(line_id=line.pk, quantity=20, date='2026-11-08')
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            from .models import Activity, Consumption, Estimate, EstimateMaterial
            new_activity = Activity.objects.get(pk=activity.pk)
            self.assertEqual(new_activity.calculation_kind, 'plaster')
            self.assertIsNone(new_activity.plaster_yield_13)
            self.assertEqual(new_activity.plaster_yield_14, Decimal('.08'))
            self.assertIsNone(new_activity.plaster_bucket_liters)
            self.assertEqual(Estimate.objects.get(pk=estimate.pk).calculation_kind, 'generic')
            saved_line = EstimateMaterial.objects.get(pk=line.pk)
            self.assertEqual(saved_line.estimated_quantity, Decimal('21'))
            self.assertEqual(saved_line.unit, 'kg')
            self.assertEqual(Consumption.objects.get(pk=entry.pk).quantity, Decimal('20'))
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_wall_sanding_removal_preserves_other_activities_estimates_and_consumptions(self):
        before = [('core', '0014_wall_finishing_catalog')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            old = executor.loader.project_state(before).apps
            Activity = old.get_model('core', 'Activity')
            Material = old.get_model('core', 'Material')
            project = old.get_model('core', 'Project').objects.create(name='Obra que conserva sus actividades')
            space = old.get_model('core', 'Space').objects.create(project_id=project.pk, name='Sala')
            surface = old.get_model('core', 'Surface').objects.create(space_id=space.pk, name='Pared',
                surface_type='wall', width=7, height=5)
            activity, _ = Activity.objects.get_or_create(name='Pintura de paredes', defaults={
                'calculation_kind': 'painting', 'method': 'manual', 'quantity_unit': 'm²',
                'allowed_surface_types': ['wall']})
            material, _ = Material.objects.get_or_create(name='Pintura', defaults={'unit': 'L'})
            estimate = old.get_model('core', 'Estimate').objects.create(space_id=space.pk, surface_id=surface.pk,
                activity_id=activity.pk, method='manual', quantity_unit='m²', quantity_snapshot=35,
                calculation_kind='painting', status='completed')
            line = old.get_model('core', 'EstimateMaterial').objects.create(estimate_id=estimate.pk,
                material_id=material.pk, rate_mode='coverage', rate=10,
                coats=2, waste_percent=5)
            consumption = old.get_model('core', 'Consumption').objects.create(line_id=line.pk, quantity=4, date='2026-11-03')
            kept_activities = list(Activity.objects.exclude(calculation_kind='sanding').values().order_by('pk'))
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            from .models import Activity, Consumption, Estimate, EstimateMaterial, Material
            self.assertFalse(Activity.objects.filter(calculation_kind='sanding').exists())
            self.assertFalse(Activity.objects.filter(name='Lijado de paredes').exists())
            self.assertFalse(Material.objects.filter(name='Lija').exists())
            self.assertEqual(list(Activity.objects.filter(pk__in=[row['id'] for row in kept_activities]).values(*kept_activities[0].keys()).order_by('pk')), kept_activities)
            self.assertEqual(Estimate.objects.get(pk=estimate.pk).quantity_snapshot, Decimal('35'))
            self.assertEqual(EstimateMaterial.objects.get(pk=line.pk).estimated_quantity, Decimal('7.35'))
            self.assertEqual(Consumption.objects.get(pk=consumption.pk).quantity, Decimal('4'))
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_new_wall_catalog_keeps_historical_paint_parameters(self):
        before = [('core', '0012_simplify_measurement_options')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            old = executor.loader.project_state(before).apps
            project = old.get_model('core', 'Project').objects.create(name='Obra histórica de pintura')
            space = old.get_model('core', 'Space').objects.create(project_id=project.pk, name='Sala')
            surface = old.get_model('core', 'Surface').objects.create(space_id=space.pk, name='Pared', surface_type='wall', width=7, height=5)
            activity, _ = old.get_model('core', 'Activity').objects.get_or_create(name='Pintura de paredes',
                defaults={'method': 'manual', 'quantity_unit': 'm²', 'allowed_surface_types': ['wall']})
            material, _ = old.get_model('core', 'Material').objects.get_or_create(name='Pintura', defaults={'unit': 'L'})
            estimate = old.get_model('core', 'Estimate').objects.create(space_id=space.pk, surface_id=surface.pk,
                activity_id=activity.pk, method='manual', quantity_unit='m²', quantity_snapshot=35, status='completed')
            line = old.get_model('core', 'EstimateMaterial').objects.create(estimate_id=estimate.pk, material_id=material.pk,
                rate_mode='coverage', rate=10, coats=2, waste_percent=10)
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            from .models import Estimate, EstimateMaterial, Activity
            kept = Estimate.objects.get(pk=estimate.pk)
            self.assertEqual(kept.calculation_kind, 'generic')
            self.assertEqual(kept.measured_quantity, Decimal('35'))
            self.assertEqual(EstimateMaterial.objects.get(pk=line.pk).estimated_quantity, Decimal('7.7'))
            self.assertEqual(Activity.objects.filter(calculation_kind='painting').count(), 1)
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_surface_classification_preserves_dimensions_and_historical_estimates(self):
        before = [('core', '0008_remove_space_direct_quantity_remove_space_height_and_more')]
        after = [('core', '0010_configure_surface_compatibility')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            old = executor.loader.project_state(before).apps
            project = old.get_model('core', 'Project').objects.create(name='Obra de tipos')
            space = old.get_model('core', 'Space').objects.create(project_id=project.pk, name='Sala')
            surfaces = []
            for name, method in [('Pared 1', 'surface'), ('Piso', 'surface'), ('Cielo raso', 'area'), ('Nombre libre', 'manual')]:
                surfaces.append(old.get_model('core', 'Surface').objects.create(space_id=space.pk,
                    name=name, measurement_method=method, width=5, height=3, length=4,
                    direct_quantity=12, quantity_unit='m²'))
            activity = old.get_model('core', 'Activity').objects.create(name='Pintura de paredes', method='walls', quantity_unit='m²')
            estimate = old.get_model('core', 'Estimate').objects.create(space_id=space.pk, surface_id=surfaces[0].pk,
                activity_id=activity.pk, method='manual', quantity_unit='m²', quantity_snapshot=12, status='completed')
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            new = executor.loader.project_state(after).apps
            for old_surface, expected in zip(surfaces, ['wall', 'floor', 'ceiling', 'other']):
                kept = new.get_model('core', 'Surface').objects.get(pk=old_surface.pk)
                self.assertEqual(kept.surface_type, expected)
                self.assertEqual(kept.width, Decimal('5'))
                self.assertEqual(kept.height, Decimal('3'))
                self.assertEqual(kept.measurement_method, old_surface.measurement_method)
                self.assertEqual(kept.direct_quantity, Decimal('12'))
            self.assertEqual(new.get_model('core', 'Activity').objects.get(pk=activity.pk).allowed_surface_types, ['wall'])
            kept = new.get_model('core', 'Estimate').objects.get(pk=estimate.pk)
            self.assertEqual(kept.quantity_snapshot, Decimal('12'))
            self.assertEqual(kept.status, 'completed')
            self.assertEqual(kept.surface_id, surfaces[0].pk)
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_current_spaces_deductions_and_estimates_move_to_surfaces(self):
        before = [('core', '0005_preserve_existing_measurements')]
        after = [('core', '0008_remove_space_direct_quantity_remove_space_height_and_more')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            old = executor.loader.project_state(before).apps
            project = old.get_model('core', 'Project').objects.create(name='Obra con descuentos')
            space = old.get_model('core', 'Space').objects.create(project_id=project.pk,
                name='Oficina', level='Tercer piso', width=5, height=3, notes='Medición existente', needs_measurement_review=False)
            old.get_model('core', 'SpaceDeduction').objects.create(space_id=space.pk, name='Acceso registrado', width=1, height=2)
            activity = old.get_model('core', 'Activity').objects.create(name='Acabado registrado', method='manual', quantity_unit='m²')
            estimate = old.get_model('core', 'Estimate').objects.create(space_id=space.pk,
                activity_id=activity.pk, method='manual', quantity_unit='m²', quantity_snapshot=13, follows_space=True)
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            new = executor.loader.project_state(after).apps
            parent = new.get_model('core', 'Space').objects.get(pk=space.pk)
            self.assertEqual(parent.name, 'Oficina')
            self.assertEqual(parent.level, 'Tercer piso')
            surface = new.get_model('core', 'Surface').objects.get(space_id=parent.pk)
            self.assertEqual(surface.name, 'Oficina')
            self.assertEqual(surface.width, Decimal('5'))
            self.assertEqual(surface.height, Decimal('3'))
            self.assertFalse(surface.needs_measurement_review)
            discount = new.get_model('core', 'SurfaceDeduction').objects.get(surface_id=surface.pk)
            self.assertEqual(discount.name, 'Acceso registrado')
            self.assertEqual(discount.width * discount.height, Decimal('2'))
            kept = new.get_model('core', 'Estimate').objects.get(pk=estimate.pk)
            self.assertEqual(kept.space_id, parent.pk)
            self.assertEqual(kept.surface_id, surface.pk)
            self.assertEqual(kept.quantity_snapshot, Decimal('13'))
            self.assertTrue(kept.follows_space)
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())

    def test_old_estimate_and_consumption_survive_migration(self):
        executor = MigrationExecutor(connection)
        before = [('core', '0003_alter_activity_quantity_unit_and_more')]
        after = [('core', '0008_remove_space_direct_quantity_remove_space_height_and_more')]
        executor.migrate(before)
        try:
            old = executor.loader.project_state(before).apps
            project = old.get_model('core', 'Project').objects.create(name='Obra anterior')
            space = old.get_model('core', 'Space').objects.create(project_id=project.pk, name='Espacio anterior', length=8, width=6, height=3)
            activity = old.get_model('core', 'Activity').objects.create(name='Actividad anterior', method='walls', quantity_unit='m²')
            material = old.get_model('core', 'Material').objects.create(name='Material anterior', unit='L')
            estimate = old.get_model('core', 'Estimate').objects.create(
                space_id=space.pk, activity_id=activity.pk, method='walls', quantity_unit='m²',
                length=8, width=6, height=3, deductions=4, repetitions=1, status='completed')
            line = old.get_model('core', 'EstimateMaterial').objects.create(
                estimate_id=estimate.pk, material_id=material.pk, rate_mode='coverage', rate=10, coats=2, waste_percent=10)
            old.get_model('core', 'Consumption').objects.create(line_id=line.pk, quantity=20, date='2026-10-25')
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            new = executor.loader.project_state(after).apps
            kept_estimate = new.get_model('core', 'Estimate').objects.get(pk=estimate.pk)
            self.assertEqual(kept_estimate.quantity_snapshot, Decimal('80.000'))
            self.assertEqual(kept_estimate.deductions, Decimal('4.000'))
            self.assertFalse(kept_estimate.follows_space)
            self.assertEqual(kept_estimate.status, 'completed')
            kept_space = new.get_model('core', 'Surface').objects.get(space_id=space.pk)
            self.assertTrue(kept_space.needs_measurement_review)
            self.assertEqual(kept_space.width, Decimal('6.000'))
            self.assertEqual(new.get_model('core', 'Consumption').objects.get(line_id=line.pk).quantity, Decimal('20.000'))
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())
