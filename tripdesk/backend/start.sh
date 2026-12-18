#!/bin/sh
# All-in-one container start-up (single-host platforms such as Render).
set -e
python manage.py bootstrap $( [ "${SEED_DEMO:-0}" = "1" ] && echo --seed )

# Free unpaid fare holds every minute (the docker-compose "scheduler" service, in-process here).
( while true; do python manage.py expire_holds >/dev/null 2>&1 || true; sleep 60; done ) &

exec gunicorn config.wsgi:application \
  -b "0.0.0.0:${PORT:-8000}" \
  -w "${WEB_CONCURRENCY:-2}" --timeout 60 --access-logfile -
