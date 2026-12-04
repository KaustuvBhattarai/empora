#!/bin/sh
# Container entrypoint:  web | worker | scheduler | tasks | gateway | manage <args...>
#   web:       wait for PostgreSQL, apply migrations and idempotent seeds, create the first admin if EMPORA_ADMIN_EMAIL
#              and EMPORA_ADMIN_PASSWORD are set and no such user exists, then serve the web app with waitress.
#              It never loads demo data (SEC-B-09); for a trial install, load it on purpose:
#                docker compose ... run --rm web manage seed_demo --database-name empora --yes
#   worker:    background jobs: the scheduler and a task worker in one process (start it after web has migrated).
#   scheduler: only the scheduler; it enqueues the due jobs as tasks (the split deployment; run exactly one).
#   tasks:     a task worker (django_tasks_db db_worker) that runs queued tasks; run as many as needed.
#   gateway:   device gateway on GATEWAY_PORT (default 8080).
set -eu
cd "${EMPORA_SERVER_DIR:-/app/server}"
svc="${1:-web}"; [ $# -gt 0 ] && shift
export EMPORA_SERVICE="$svc"
# Compose passes settings left blank in .env as empty strings. Django refuses an empty SECRET_KEY (the settings fall
# back to PASSWORD_PEPPER only when DJANGO_SECRET_KEY is unset), and an empty ALLOWED_HOSTS refuses every request.
[ -n "${DJANGO_SECRET_KEY:-}" ] || unset DJANGO_SECRET_KEY
[ -n "${ALLOWED_HOSTS:-}" ] || unset ALLOWED_HOSTS
# SEC-B-13, least-privileged database roles (docs/security/DATABASE_ROLES.md): with EMPORA_APP_DB_PASSWORD set, the
# web container migrates as the owner (the compose DATABASE_URL) and provisions the runtime and gateway roles, and every
# process serves as the runtime role; the gateway connects as its own role when EMPORA_GATEWAY_DB_PASSWORD is set. The
# owner's URL stays only in the web container's migrate step.
if [ -n "${EMPORA_APP_DB_PASSWORD:-}" ] && [ -n "${EMPORA_RUNTIME_DATABASE_URL:-}" ]; then
  export MIGRATE_DATABASE_URL="${MIGRATE_DATABASE_URL:-${DATABASE_URL:-}}"
  export DATABASE_URL="$EMPORA_RUNTIME_DATABASE_URL"
fi
if [ -n "${EMPORA_GATEWAY_DB_PASSWORD:-}" ] && [ -n "${EMPORA_GATEWAY_DATABASE_URL:-}" ]; then
  export GATEWAY_DATABASE_URL="$EMPORA_GATEWAY_DATABASE_URL"
fi
unset EMPORA_APP_DB_PASSWORD EMPORA_GATEWAY_DB_PASSWORD EMPORA_RUNTIME_DATABASE_URL EMPORA_GATEWAY_DATABASE_URL
case "$svc" in
  web|manage) ;;
  gateway) unset MIGRATE_DATABASE_URL
           # Even the wait for the database uses the gateway's role.
           [ -z "${GATEWAY_DATABASE_URL:-}" ] || export DATABASE_URL="$GATEWAY_DATABASE_URL" ;;
  *) unset MIGRATE_DATABASE_URL GATEWAY_DATABASE_URL ;;
esac

# The web container waits as the owner when it migrates as the owner: on a new install the runtime role is created
# only after the migrations (provision_db_roles below), so waiting as that role would never succeed.
wait_db() {
  DATABASE_URL="${MIGRATE_DATABASE_URL:-${DATABASE_URL:-}}" python /app/scripts/django_ops.py wait-db 120 \
    || { echo "database not reachable"; exit 1; }
}

case "$svc" in
  web)
    wait_db
    python manage.py migrate --noinput
    if [ -n "${MIGRATE_DATABASE_URL:-}" ]; then
      python manage.py provision_db_roles --create-roles
    fi
    unset MIGRATE_DATABASE_URL GATEWAY_DATABASE_URL
    python manage.py seed_bs_calendar
    COMPANY_CODE="${COMPANY_CODE:-DEMO}"
    # COMPANY_CODE=none: an install whose companies are all set up already. No company is created or re-seeded at
    # start-up and no first admin is made (seeding defaults again would add default leave types to a configured company).
    if [ "$COMPANY_CODE" != "none" ]; then
    # The company to sign in to (kept when it exists). No demo people or terminals: a published demo serial would be a
    # terminal anyone on the network could push punches for.
    python /app/scripts/django_ops.py ensure-company "$COMPANY_CODE" "${COMPANY_NAME:-$COMPANY_CODE}" >/dev/null
    python manage.py seed_defaults --company "$COMPANY_CODE" || true
    if [ -n "${EMPORA_ADMIN_EMAIL:-}" ] && [ -n "${EMPORA_ADMIN_PASSWORD:-}" ] && ! python /app/scripts/django_ops.py has-user "$EMPORA_ADMIN_EMAIL"; then
      # The password stays in the environment (EMPORA_PASSWORD), never on a command line.
      EMPORA_PASSWORD="$EMPORA_ADMIN_PASSWORD" python manage.py create_admin --email "$EMPORA_ADMIN_EMAIL" --company "$COMPANY_CODE" || true
    fi
    fi
    # The owner (support) account: created or re-provisioned from EMPORA_OWNER_EMAIL/EMPORA_OWNER_PASSWORD on every
    # start, so it cannot be removed through the app and its password can be rotated by changing the secret and
    # redeploying. It reaches every company; `manage.py list_owners` shows who holds it (docs/security/OWNER_ACCESS.md).
    if [ -n "${EMPORA_OWNER_EMAIL:-}" ] && [ -n "${EMPORA_OWNER_PASSWORD:-}" ]; then
      python manage.py seed_owner --email "$EMPORA_OWNER_EMAIL" || true
    fi
    # SEC-B-11: this port speaks plain HTTP. The compose file publishes it on 127.0.0.1 only, for Caddy (--profile
    # tls) or another HTTPS proxy; HTTPS_ONLY=true says such a proxy is in front.
    case "$(printf '%s' "${HTTPS_ONLY:-}" | tr '[:upper:]' '[:lower:]')" in
      true|1|yes|on) ;;
      *) echo "WARNING: the web app serves plain HTTP on port ${PORT:-3000}. Keep EMPORA_WEB_BIND=127.0.0.1 and use the bundled Caddy (--profile tls) or your own HTTPS proxy, then set HTTPS_ONLY=true. Published on a network interface, sign-in passwords and sessions can be read on the wire." >&2 ;;
    esac
    # Proxy headers reach the app, which believes them only from TRUSTED_PROXIES (SEC-B-23; empora.core.net).
    exec python -m waitress --host=0.0.0.0 --port="${PORT:-3000}" --threads="${WEB_THREADS:-8}" --ident=empora --channel-timeout=120 \
      --no-clear-untrusted-proxy-headers config.wsgi:application
    ;;
  worker)
    wait_db
    exec python manage.py run_worker
    ;;
  scheduler)
    wait_db
    exec python manage.py run_scheduler
    ;;
  tasks)
    wait_db
    exec python manage.py db_worker --queue-name default --interval "${TASK_POLL_SECONDS:-1}"
    ;;
  gateway)
    wait_db
    # PORT belongs to the web app; the gateway listens on GATEWAY_PORT. Once templates are sealed to a public key the
    # gateway needs no data key, so it starts without one (SEC-C-08).
    if [ -n "${TEMPLATE_SEALING_PUBLIC_KEY:-}" ]; then
      exec env -u PORT -u DATA_ENCRYPTION_KEY -u DATA_ENCRYPTION_KEYS -u DATA_ENCRYPTION_KEY_ACTIVE \
        python manage.py run_gateway --port "${GATEWAY_PORT:-8080}"
    fi
    exec env -u PORT python manage.py run_gateway --port "${GATEWAY_PORT:-8080}"
    ;;
  manage)
    exec python manage.py "$@"
    ;;
  *)
    exec "$svc" "$@"
    ;;
esac
