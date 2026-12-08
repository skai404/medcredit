#!/bin/sh
set -e

if [ "$DB_ENGINE" = "postgresql" ]; then
    echo "Ожидание запуска PostgreSQL ($DB_HOST:$DB_PORT)..."
    python -c "
import os, socket, time
host = os.environ.get('DB_HOST', 'db')
port = int(os.environ.get('DB_PORT', '5432'))
for _ in range(30):
    try:
        with socket.create_connection((host, port), timeout=2):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit('PostgreSQL недоступен')
"
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"
