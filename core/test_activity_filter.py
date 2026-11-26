from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from .forms import ActivityForm, SurfaceForm
from .models import Activity, Estimate, Material, Project, Space, Surface


class ActivityCompatibilityTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(name='Obra de filtro')
        self.space = Space.objects.create(project=self.project, name='Salón')
        self.wall = Surface.objects.create(space=self.space, name='Nombre libre A', surface_type='wall', width=5, height=3)
        self.wall2 = Surface.objects.create(space=self.space, name='Nombre libre B', surface_type='wall', width=4, height=3)
        self.floor = Surface.objects.create(space=self.space, name='Nombre libre C', surface_type='floor', width=5, height=6)
        self.ceiling = Surface.objects.create(space=self.space, name='Nombre libre D', surface_type='ceiling', width=5, height=6)
        self.wall_activity = Activity.objects.create(name='Solo pared', method='manual', quantity_unit='m²', allowed_surface_types=['wall'])
        self.floor_activity = Activity.objects.create(name='Solo piso', method='manual', quantity_unit='m²', allowed_surface_types=['floor'])
        self.common_activity = Activity.objects.create(name='Pared y techo', method='manual', quantity_unit='m²', allowed_surface_types=['wall', 'ceiling'])
        self.material = Material.objects.create(name='Material de filtro', unit='L')
        Activity.objects.filter(pk__in=[self.wall_activity.pk, self.floor_activity.pk, self.common_activity.pk]).update(material=self.material)

    def payload(self, surfaces, activity):
        return {'estimate-space': self.space.pk, 'estimate-surfaces': [surface.pk for surface in surfaces],
            'estimate-activity': activity.pk, 'material-material': self.material.pk,
            'material-rate_mode': 'coverage', 'material-rate': '10', 'material-coats': '1', 'material-waste_percent': '0'}

    def test_type_and_unit_must_both_match_even_with_free_names(self):
        for surfaces, activity in [([self.wall], self.floor_activity), ([self.floor], self.wall_activity), ([self.ceiling], self.wall_activity)]:
            with self.subTest(activity=activity.name, surface=surfaces[0].name):
                response = self.client.post(reverse('core:estimate_new'), self.payload(surfaces, activity))
                self.assertEqual(response.status_code, 200)
                self.assertIn('activity', response.context['form'].errors)
                self.assertEqual(Estimate.objects.count(), 0)
        response = self.client.post(reverse('core:estimate_new'), self.payload([self.wall], self.wall_activity))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.wall.estimates.get().measured_quantity, Decimal('15'))

    def test_multiple_surfaces_are_rejected_even_with_a_shared_activity(self):
        bad = self.client.post(reverse('core:estimate_new'), self.payload([self.wall, self.ceiling], self.wall_activity))
        self.assertEqual(bad.status_code, 200)
        self.assertIn('surfaces', bad.context['form'].errors)
        allowed = list(bad.context['form'].fields['activity'].queryset.values_list('pk', flat=True))
        self.assertEqual(allowed, [self.common_activity.pk])
        self.assertEqual(Estimate.objects.count(), 0)
        compatible = self.client.post(reverse('core:estimate_new'), self.payload([self.wall, self.ceiling], self.common_activity))
        self.assertEqual(compatible.status_code, 200)
        self.assertContains(compatible, 'Selecciona una sola superficie por estimación.')
        self.assertIn('surfaces', compatible.context['form'].errors)
        self.assertEqual(Estimate.objects.count(), 0)

    def test_unknown_activity_configuration_does_not_show_everywhere(self):
        unconfigured = Activity.objects.create(name='Pendiente', quantity_unit='m²', method='manual')
        response = self.client.post(reverse('core:estimate_new'), self.payload([self.wall], unconfigured))
        self.assertEqual(response.status_code, 200)
        self.assertIn('activity', response.context['form'].errors)
        self.assertFalse(Estimate.objects.exists())

    def test_no_surface_no_activity_and_no_estimate(self):
        response = self.client.get(reverse('core:estimate_new'))
        self.assertEqual(response.context['form'].fields['activity'].queryset.count(), 0)
        self.assertTrue(response.context['form'].fields['activity'].widget.attrs['disabled'])
        response = self.client.post(reverse('core:estimate_new'), self.payload([], self.wall_activity))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Estimate.objects.exists())

    def test_surface_link_renders_compatible_activities_before_javascript_runs(self):
        response = self.client.get(reverse('core:estimate_new'), {'surface': self.wall.pk})
        form = response.context['form']
        self.assertEqual(form.initial['space'], self.space.pk)
        self.assertEqual(form.initial['surfaces'], [self.wall.pk])
        self.assertFalse(form.fields['activity'].widget.attrs.get('disabled', False))
        allowed = set(form.fields['activity'].queryset.values_list('pk', flat=True))
        self.assertIn(self.wall_activity.pk, allowed)
        self.assertIn(self.common_activity.pk, allowed)
        self.assertNotIn(self.floor_activity.pk, allowed)
        self.assertNotContains(response, 'data-activity-link')
        self.assertContains(response, '/static/core/estimations.js?v=')

    def test_completed_history_remains_editable_after_config_change(self):
        estimate = Estimate.objects.create(space=self.space, surface=self.wall, activity=self.floor_activity,
            method='manual', quantity_unit='m²', quantity_snapshot=12, status='completed')
        response = self.client.post(reverse('core:estimate_edit', args=[estimate.pk]), {
            'space': self.space.pk, 'surfaces': [self.wall.pk], 'activity': self.floor_activity.pk, 'notes': 'Nota histórica'})
        self.assertEqual(response.status_code, 302)
        estimate.refresh_from_db()
        self.assertEqual(estimate.quantity_snapshot, Decimal('12'))
        self.assertEqual(estimate.activity_id, self.floor_activity.pk)

    def test_surface_requires_explicit_type(self):
        self.assertEqual(list(SurfaceForm().fields['surface_type'].choices), [
            ('', 'Selecciona el tipo de superficie'), ('wall', 'Pared'), ('floor', 'Piso'), ('ceiling', 'Cielo raso')])
        self.assertEqual(SurfaceForm().initial['surface_type'], '')
        data = {'name': 'Superficie nueva', 'measurement_method': 'surface', 'width': '5', 'height': '3'}
        form = SurfaceForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('surface_type', form.errors)
        for surface_type in ('wall', 'floor', 'ceiling'):
            data['surface_type'] = surface_type
            form = SurfaceForm(data=data)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.gross_quantity, Decimal('15'))
        data['surface_type'] = 'other'
        form = SurfaceForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('surface_type', form.errors)

    def test_editing_legacy_type_requires_explicit_choice_without_changing_saved_data(self):
        legacy = Surface.objects.create(space=self.space, name='Registro anterior', width=5, height=3)
        response = self.client.get(reverse('core:surface_edit', args=[legacy.pk]))
        self.assertEqual(response.context['form'].initial['surface_type'], '')
        self.assertNotContains(response, '<option value="other"')
        self.assertContains(response, 'Selecciona Pared, Piso o Cielo raso')
        legacy.refresh_from_db()
        self.assertEqual(legacy.surface_type, 'other')
        self.assertEqual(legacy.net_quantity, Decimal('15'))


class InternalCatalogTests(TestCase):
    def setUp(self):
        self.activity = Activity.objects.create(name='Configuración interna', quantity_unit='m²', method='manual', allowed_surface_types=['wall'])
        self.material = Material.objects.create(name='Material interno', unit='L')

    def urls(self):
        return [reverse('core:catalog'), reverse('core:activity_new'), reverse('core:activity_edit', args=[self.activity.pk]),
            reverse('core:material_new'), reverse('core:material_edit', args=[self.material.pk]),
            reverse('core:delete', args=['actividad', self.activity.pk]), reverse('core:delete', args=['material', self.material.pk])]

    def test_anonymous_and_regular_staff_cannot_manage_catalog(self):
        for url in self.urls():
            for method in ('get', 'post'):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 302)
        staff = get_user_model().objects.create(username='staff', is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label='core'))
        self.client.force_login(staff)
        for url in self.urls():
            self.assertEqual(self.client.post(url, {'confirm_delete': 'yes'}).status_code, 302)
        self.assertEqual(self.client.get(reverse('admin:core_activity_changelist')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:core_material_changelist')).status_code, 403)
        self.assertTrue(Activity.objects.filter(pk=self.activity.pk).exists())
        self.assertTrue(Material.objects.filter(pk=self.material.pk).exists())

    def test_navigation_and_setup_have_no_catalog_links(self):
        page = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(page, 'href="/catalogo/"')
        setup = self.client.get(reverse('core:estimate_new'))
        self.assertNotContains(setup, 'href="/actividades/nueva/"')
        self.assertNotContains(setup, 'href="/materiales/nuevo/"')

    def test_programmer_can_configure_types_in_admin(self):
        programmer = get_user_model().objects.create(username='programmer', is_superuser=True, is_staff=True)
        self.client.force_login(programmer)
        self.assertEqual(self.client.get(reverse('admin:core_activity_changelist')).status_code, 200)
        response = self.client.post(reverse('admin:core_activity_add'), {
            'name': 'Acabado de paredes y techos', 'quantity_unit': 'm²', 'allowed_surface_types': ['wall', 'ceiling'],
            'material': self.material.pk, '_save': 'Guardar'})
        self.assertEqual(response.status_code, 302)
        created = Activity.objects.get(name='Acabado de paredes y techos')
        self.assertEqual(created.allowed_surface_types, ['wall', 'ceiling'])
        self.assertEqual(created.method, 'manual')

    def test_activity_requires_valid_compatible_types(self):
        form = ActivityForm(data={'name': 'Sin tipos', 'quantity_unit': 'm²'})
        self.assertFalse(form.is_valid())
        self.assertIn('allowed_surface_types', form.errors)
        form = ActivityForm(data={'name': 'Tipo inventado', 'quantity_unit': 'm²', 'allowed_surface_types': ['invalid']})
        self.assertFalse(form.is_valid())
