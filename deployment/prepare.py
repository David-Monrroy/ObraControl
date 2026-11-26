"""Create a sanitized upload and a consistent snapshot without modifying local data."""
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3


def prepare(root):
    root = Path(root).resolve()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
    package = root / 'backups' / f'railway-package-{stamp}'
    package.mkdir(parents=True, exist_ok=False)
    for directory in ('core', 'obra_control', 'templates', 'deployment'):
        shutil.copytree(root / directory, package / directory,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.sqlite3'))
    for name in ('manage.py', 'requirements.txt', 'Dockerfile', '.dockerignore'):
        shutil.copy2(root / name, package / name)
    with sqlite3.connect((root / 'db.sqlite3').as_uri() + '?mode=ro', uri=True) as original:
        with sqlite3.connect(package / 'deployment' / 'seed.sqlite3') as target:
            original.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('La copia de base de datos no superó la validación.')
    return package


if __name__ == '__main__':
    print(prepare(Path(__file__).resolve().parent.parent))
