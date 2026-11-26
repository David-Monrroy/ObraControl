"""Railway settings; local development continues to use settings.py."""
import os
from copy import deepcopy
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


DEBUG = False
SECRET_KEY = os.environ.get('OBRACONTROL_SECRET_KEY', '')
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured('Configura OBRACONTROL_SECRET_KEY para producción.')

ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'healthcheck.railway.app']
ALLOWED_HOSTS += [host.strip() for host in os.environ.get('OBRACONTROL_ALLOWED_HOSTS', '').split(',') if host.strip()]
if os.environ.get('RAILWAY_PUBLIC_DOMAIN'):
    ALLOWED_HOSTS.append(os.environ['RAILWAY_PUBLIC_DOMAIN'])
CSRF_TRUSTED_ORIGINS = [f'https://{host}' for host in ALLOWED_HOSTS if host not in ('localhost', '127.0.0.1', 'healthcheck.railway.app')]

DATA_DIR = Path(os.environ.get('RAILWAY_VOLUME_MOUNT_PATH') or os.environ.get('OBRACONTROL_DATA_DIR', BASE_DIR / 'data'))
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3', 'NAME': DATA_DIR / 'db.sqlite3',
    'OPTIONS': {'timeout': 30, 'transaction_mode': 'IMMEDIATE'},
}}

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    *MIDDLEWARE[1:],
    'obra_control.middleware.PrivateWorkspaceMiddleware',
]
TEMPLATES = deepcopy(TEMPLATES)
TEMPLATES[0]['OPTIONS']['context_processors'] = [
    *TEMPLATES[0]['OPTIONS']['context_processors'],
    'obra_control.middleware.deployment_context',
]
ROOT_URLCONF = 'obra_control.urls_production'
REQUIRE_WORKSPACE_LOGIN = True
LOGIN_URL = '/ingresar/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/ingresar/'
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r'^salud/$']
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 8 * 60 * 60
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
