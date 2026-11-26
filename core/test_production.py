import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings


@override_settings(
    ROOT_URLCONF='obra_control.urls_production', REQUIRE_WORKSPACE_LOGIN=True,
    LOGIN_URL='/ingresar/', LOGIN_REDIRECT_URL='/', LOGOUT_REDIRECT_URL='/ingresar/',
    MIDDLEWARE=[*settings.MIDDLEWARE, 'obra_control.middleware.PrivateWorkspaceMiddleware'],
)
class PrivateDeploymentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='owner', password='Test-owner-password-123!')

    def test_anonymous_users_cannot_read_reports_or_change_records(self):
        for url in ('/', '/obras/', '/reportes/', '/reportes/excel/'):
            self.assertRedirects(self.client.get(url), f'/ingresar/?next={url}', fetch_redirect_response=False)
        response = self.client.post('/obras/nueva/', {'name': 'Must not be saved'})
        self.assertEqual(response.status_code, 302)
        from .models import Project
        self.assertFalse(Project.objects.exists())

    def test_owner_can_login_view_app_and_logout(self):
        response = self.client.post('/ingresar/', {'username': 'owner', 'password': 'Test-owner-password-123!', 'next': '/reportes/'})
        self.assertRedirects(response, '/reportes/')
        self.assertContains(self.client.get('/'), 'ObraControl')
        self.assertEqual(self.client.get('/reportes/excel/').status_code, 200)
        self.assertRedirects(self.client.post('/salir/'), '/ingresar/')
        self.assertEqual(self.client.get('/').status_code, 302)

    def test_login_rejects_external_redirects_and_wrong_password(self):
        response = self.client.post('/ingresar/', {'username': 'owner', 'password': 'wrong'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Revisa tu usuario')
        response = self.client.post('/ingresar/', {'username': 'owner', 'password': 'Test-owner-password-123!', 'next': 'https://example.invalid/'})
        self.assertRedirects(response, '/')

    def test_login_requires_csrf_and_health_does_not_disclose_records(self):
        client = Client(enforce_csrf_checks=True)
        client.get('/ingresar/')
        self.assertEqual(client.post('/ingresar/', {'username': 'owner', 'password': 'Test-owner-password-123!'}).status_code, 403)
        response = client.get('/salud/')
        self.assertEqual(response.json(), {'status': 'ok'})

    @override_settings(REQUIRE_WORKSPACE_LOGIN=False)
    def test_local_application_still_opens_without_login(self):
        self.assertContains(self.client.get('/'), 'ObraControl')


class ProductionStartupTests(SimpleTestCase):
    def test_persistent_data_and_owner_password_survive_reinitialization(self):
        with TemporaryDirectory(prefix='obracontrol-production-') as directory:
            env = os.environ.copy()
            for key in list(env):
                if key.startswith('RAILWAY_'):
                    env.pop(key)
            env.update({
                'DJANGO_SETTINGS_MODULE': 'obra_control.settings_production',
                'OBRACONTROL_DATA_DIR': directory,
                'OBRACONTROL_SECRET_KEY': 'test-only-production-secret-key-with-at-least-fifty-characters-123',
                'DJANGO_SUPERUSER_USERNAME': 'owner', 'DJANGO_SUPERUSER_EMAIL': 'test@example.invalid',
                'DJANGO_SUPERUSER_PASSWORD': 'Temporary-test-password-123!',
            })
            program = """
from deployment.start import initialize
initialize()
from core.models import Project
from django.contrib.auth import get_user_model
Project.objects.create(name='Persistent project')
owner = get_user_model().objects.get(username='owner')
owner.set_password('Changed-test-password-456!')
owner.save()
initialize()
assert Project.objects.filter(name='Persistent project').exists()
assert get_user_model().objects.get(username='owner').check_password('Changed-test-password-456!')
"""
            result = subprocess.run([sys.executable, '-c', program], env=env,
                cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(list((Path(directory) / 'backups').glob('*.sqlite3')))

    def test_runtime_refuses_ephemeral_storage_when_railway_volume_is_missing(self):
        env = os.environ.copy()
        env.pop('RAILWAY_VOLUME_MOUNT_PATH', None)
        env['RAILWAY_ENVIRONMENT_ID'] = 'test-environment'
        result = subprocess.run([sys.executable, '-c', 'from deployment.start import initialize; initialize()'],
            env=env, cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('volumen persistente', result.stderr)
