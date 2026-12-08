#!/bin/sh
set -e

if [ -n "$DATABASE_URL" ] || [ "$DB_ENGINE" = "postgresql" ]; then
    echo "Ожидание запуска PostgreSQL..."
    python -c "
import os, socket, time
from urllib.parse import urlparse

db_url = os.environ.get('DATABASE_URL')
if db_url:
    p = urlparse(db_url)
    host = p.hostname or 'localhost'
    port = int(p.port or 5432)
else:
    host = os.environ.get('DB_HOST', 'db')
    port = int(os.environ.get('DB_PORT', '5432'))

for _ in range(30):
    try:
        with socket.create_connection((host, port), timeout=2):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit(f'PostgreSQL недоступен ({host}:{port})')
"
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

if [ "$AUTO_SEED" = "true" ] || [ "$AUTO_SEED" = "True" ] || [ "$AUTO_SEED" = "1" ]; then
    python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'medcredit_project.settings')
django.setup()
from django.contrib.auth import get_user_model
from django.core.management import call_command
User = get_user_model()
if not User.objects.exists():
    call_command('seed_data')
"
fi

exec "$@"
