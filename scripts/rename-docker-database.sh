#!/usr/bin/env bash
# One-time step for a Docker install made before the rename to Empora. It renames the PostgreSQL database and roles
# (hajiri, hajiri_app, hajiri_gateway become empora, empora_app, empora_gateway) and the HAJIRI_* keys of
# infra/docker/.env (they become EMPORA_*). The data, the passwords and the volumes stay as they are.
#
# Run it once after pulling the renamed code, before starting the app again:
#   ./scripts/rename-docker-database.sh && ./scripts/deploy-vm.sh      (or: docker compose ... up -d)
# It stops the app's containers while it renames (PostgreSQL keeps running). Running it again changes nothing.
#
# Options through the environment: ENV_FILE (default infra/docker/.env); PG_CONTAINER, the name of a PostgreSQL
# container to use directly instead of the compose service (then no app container is stopped); OLD_NAME / NEW_NAME
# (default hajiri / empora).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ENV_FILE="${ENV_FILE:-infra/docker/.env}"
OLD="${OLD_NAME:-hajiri}"; NEW="${NEW_NAME:-empora}"
OLD_UP="$(printf '%s' "$OLD" | tr '[:lower:]' '[:upper:]')"; NEW_UP="$(printf '%s' "$NEW" | tr '[:lower:]' '[:upper:]')"
[[ "$OLD$NEW" =~ ^[a-z_]+$ ]] || { echo "ERROR: OLD_NAME and NEW_NAME must be lower-case letters and _" >&2; exit 1; }
[ -f "$ENV_FILE" ] || { echo "ERROR: $ENV_FILE not found" >&2; exit 1; }

# 1. The settings file: HAJIRI_* keys become EMPORA_* (a copy of the old file is kept next to it, private).
if grep -q "^${OLD_UP}_" "$ENV_FILE"; then
  cp -p "$ENV_FILE" "$ENV_FILE.before-rename"; chmod 600 "$ENV_FILE.before-rename"
  sed -i "s/^${OLD_UP}_/${NEW_UP}_/" "$ENV_FILE"
  echo "ok  $ENV_FILE: ${OLD_UP}_* keys renamed to ${NEW_UP}_* (the old file is $ENV_FILE.before-rename)"
else
  echo "ok  $ENV_FILE has no ${OLD_UP}_* keys"
fi

# 2. The database. Inside the PostgreSQL container the local socket needs no password.
if [ -n "${PG_CONTAINER:-}" ]; then
  PG=(docker exec -i "$PG_CONTAINER")
else
  COMPOSE=(docker compose -f infra/docker-compose.yml --env-file "$ENV_FILE")
  "${COMPOSE[@]}" up -d postgres >/dev/null
  PG=("${COMPOSE[@]}" exec -T postgres)
fi
psql_as() { local user="$1"; shift; "${PG[@]}" psql -v ON_ERROR_STOP=1 -X -Atq -U "$user" -d postgres "$@"; }

for _ in $(seq 1 30); do "${PG[@]}" pg_isready -q 2>/dev/null && break; sleep 1; done
if ! psql_as "$OLD" -c 'SELECT 1' >/dev/null 2>&1; then
  if psql_as "$NEW" -c 'SELECT 1' >/dev/null 2>&1; then
    echo "ok  the database already uses the name $NEW"; exit 0
  fi
  echo "ERROR: neither the role $OLD nor $NEW can sign in to PostgreSQL; nothing changed in the database" >&2; exit 1
fi
# A role whose password is stored as MD5 loses it when renamed (MD5 uses the name as salt); SCRAM keeps it.
MD5="$(psql_as "$OLD" -c "SELECT string_agg(rolname, ', ') FROM pg_authid WHERE rolname IN ('$OLD', '${OLD}_app', '${OLD}_gateway') AND rolpassword LIKE 'md5%'")"
if [ -n "$MD5" ]; then
  echo "ERROR: the passwords of $MD5 are stored as MD5 and would be lost by the rename; nothing changed." >&2
  echo "       Set them again with SCRAM (SET password_encryption = 'scram-sha-256'; ALTER ROLE ... PASSWORD ...) first." >&2
  exit 1
fi

if [ -z "${PG_CONTAINER:-}" ]; then
  "${COMPOSE[@]}" --profile tls --profile gateway stop web worker scheduler tasks gateway caddy >/dev/null 2>&1 || true
  echo "ok  app containers stopped"
fi

# The role a session signs in as cannot be renamed, so a temporary superuser does it and is dropped afterwards.
TMP="${NEW}_rename_$$"
psql_as "$OLD" -c "CREATE ROLE $TMP SUPERUSER LOGIN"
psql_as "$TMP" <<SQL
DO \$\$
BEGIN
  PERFORM pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$OLD' AND pid <> pg_backend_pid();
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname = '$OLD') THEN
    EXECUTE 'ALTER DATABASE $OLD RENAME TO $NEW';
  END IF;
  EXECUTE 'ALTER ROLE $OLD RENAME TO $NEW';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${OLD}_app') THEN
    EXECUTE 'ALTER ROLE ${OLD}_app RENAME TO ${NEW}_app';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${OLD}_gateway') THEN
    EXECUTE 'ALTER ROLE ${OLD}_gateway RENAME TO ${NEW}_gateway';
  END IF;
END \$\$;
SQL
psql_as "$NEW" -c "DROP ROLE $TMP"
echo "ok  database and roles renamed: $OLD -> $NEW (${OLD}_app, ${OLD}_gateway likewise where they exist)"
echo "Start the app again (./scripts/deploy-vm.sh, or docker compose ... up -d). Its first start moves the migration log"
echo "to the new app label by itself."
