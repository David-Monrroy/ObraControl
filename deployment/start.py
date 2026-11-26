"""Initialize a persistent workspace once, then run the production server."""
import os
from pathlib import Path
import sqlite3
import sys
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'obra_control.settings_production')


def copy_database(source, destination):
    with sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True) as original:
        with sqlite3.connect(destination) as target:
            original.backup(target)


def initialize():
    mount = os.environ.get('RAILWAY_VOLUME_MOUNT_PATH')
    if os.environ.get('RAILWAY_ENVIRONMENT_ID') and not mount:
        raise RuntimeError('Falta conectar el volumen persistente de Railway.')
    data = Path(mount or os.environ.get('OBRACONTROL_DATA_DIR', ROOT / 'data'))
    data.mkdir(parents=True, exist_ok=True)
    database = data / 'db.sqlite3'
    seed = ROOT / 'deployment' / 'seed.sqlite3'
    if not database.exists() and seed.exists():
        copy_database(seed, database)
        print('Datos iniciales restaurados en el volumen persistente.', flush=True)
    if database.exists():
        backups = data / 'backups'
        backups.mkdir(exist_ok=True)
        snapshot = backups / (datetime.now(timezone.utc).strftime('%Y-%m-%d') + '.sqlite3')
        if not snapshot.exists():
            copy_database(database, snapshot)
        for old in sorted(backups.glob('*.sqlite3'))[:-7]:
            old.unlink()

    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.contrib.auth.password_validation import validate_password
    from django.core.management import call_command
    if Path(settings.DATABASES['default']['NAME']).resolve() != database.resolve():
        raise RuntimeError('La configuración de base de datos no coincide con el volumen.')
    call_command('migrate', interactive=False)
    User = get_user_model()
    if not User.objects.filter(is_active=True, is_superuser=True).exists():
        username = os.environ.get('DJANGO_SUPERUSER_USERNAME', '')
        password = os.environ.get('DJANGO_SUPERUSER_PASSWORD', '')
        email = os.environ.get('DJANGO_SUPERUSER_EMAIL', '')
        if not username or not email or not password:
            raise RuntimeError('Falta configurar el acceso inicial del propietario.')
        owner = User(username=username, email=email)
        validate_password(password, owner)
        User.objects.create_superuser(username=username, email=email, password=password)
        print('Acceso del propietario configurado.', flush=True)


if __name__ == '__main__':
    initialize()
    os.execvp('gunicorn', ['gunicorn', 'obra_control.wsgi:application',
        '--bind', f"0.0.0.0:{os.environ.get('PORT', '8000')}",
        '--workers', '1', '--threads', '2', '--timeout', '120',
        '--access-logfile', '-', '--error-logfile', '-'])
