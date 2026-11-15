#!/usr/bin/env bash
# Least-privileged database roles for an existing install (SEC-B-13; docs/security/DATABASE_ROLES.md). Run it in a
# maintenance window, after ./scripts/update.sh (so `migrate` has run), with the services stopped:
#
#   ./scripts/provision-db-roles.sh [--owner hajiri] [--runtime hajiri_app] [--gateway hajiri_gateway] [--write-env]
#
# It needs a PostgreSQL superuser: PROVISION_DATABASE_URL=postgres://postgres:...@host:port/<hajiri database>, or, when
# that is unset and PostgreSQL runs on this machine, `sudo -u postgres psql`. It runs infra/db/provision-roles.sql
# (creates the runtime and gateway roles, grants, default privileges, ownership, DDL alerts), then sets the two roles'
# passwords over stdin: HAJIRI_APP_DB_PASSWORD / HAJIRI_GATEWAY_DB_PASSWORD if set, otherwise new random hex values.
# Nothing existing changes: the owner role keeps its password and attributes, and no key or pepper is touched.
#
# --write-env then updates server/.env (a copy is kept as server/.env.before-roles): MIGRATE_DATABASE_URL = the
# current DATABASE_URL (the owner), DATABASE_URL = the runtime role, GATEWAY_DATABASE_URL = the gateway role. Without
# it, the lines to add are printed with the passwords left out. Restart everything afterwards (./scripts/start.sh or
# the services). To undo: restore server/.env.before-roles and restart; the roles can stay.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
cd "$ROOT"

OWNER=""; RUNTIME="hajiri_app"; GATEWAY="hajiri_gateway"; WRITE_ENV=0
while [ $# -gt 0 ]; do
  case "$1" in
    --owner) OWNER="$2"; shift 2 ;;
    --runtime) RUNTIME="$2"; shift 2 ;;
    --gateway) GATEWAY="$2"; shift 2 ;;
    --no-gateway) GATEWAY=""; shift ;;
    --write-env) WRITE_ENV=1; shift ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) fail "unknown option $1" ;;
  esac
done

valid_role() { [[ "$1" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; }
url="$(env_get "$WEB_ENV" MIGRATE_DATABASE_URL)"; [ -n "$url" ] || url="$(django_database_url)"
[ -n "$url" ] || fail "DATABASE_URL missing from server/.env"
[ -n "$OWNER" ] || OWNER="$(python3 -c 'import sys,urllib.parse as u; print(u.unquote(u.urlparse(sys.argv[1]).username or ""))' "$url")"
DB="$(python3 -c 'import sys,urllib.parse as u; print(u.urlparse(sys.argv[1]).path.lstrip("/"))' "$url")"
for r in "$OWNER" "$RUNTIME" ${GATEWAY:+"$GATEWAY"}; do valid_role "$r" || fail "invalid role name: $r"; done
if [ "$WRITE_ENV" = 0 ] && { [ -z "${HAJIRI_APP_DB_PASSWORD:-}" ] || { [ -n "$GATEWAY" ] && [ -z "${HAJIRI_GATEWAY_DB_PASSWORD:-}" ]; }; }; then
  fail "give the passwords (HAJIRI_APP_DB_PASSWORD, HAJIRI_GATEWAY_DB_PASSWORD; e.g. openssl rand -hex 24) or use --write-env"
fi

if [ -n "${PROVISION_DATABASE_URL:-}" ]; then
  PSQL=(psql "$PROVISION_DATABASE_URL" -X -q -v ON_ERROR_STOP=1)
else
  command -v sudo >/dev/null || fail "set PROVISION_DATABASE_URL to a superuser connection to the $DB database"
  PSQL=(sudo -u postgres psql -d "$DB" -X -q -v ON_ERROR_STOP=1)
fi

step "Provisioning roles in $DB: owner $OWNER, runtime $RUNTIME${GATEWAY:+, gateway $GATEWAY}"
PGOPTIONS="-c hajiri.owner_role=$OWNER -c hajiri.runtime_role=$RUNTIME${GATEWAY:+ -c hajiri.gateway_role=$GATEWAY}" \
  "${PSQL[@]}" -f "$ROOT/infra/db/provision-roles.sql"
ok "roles, grants and DDL alerts in place"

new_password() { python3 -c 'import secrets; print(secrets.token_hex(24))'; }
APP_PW="${HAJIRI_APP_DB_PASSWORD:-$(new_password)}"
GW_PW="${HAJIRI_GATEWAY_DB_PASSWORD:-$(new_password)}"
verifier() {   # the SCRAM-SHA-256 verifier PostgreSQL stores, so the password never reaches the server or its logs
  python3 -c 'import base64,hashlib,hmac,os,sys
pw=sys.stdin.read().encode(); salt=os.urandom(16); k=hashlib.pbkdf2_hmac("sha256",pw,salt,4096)
c=hmac.new(k,b"Client Key",hashlib.sha256).digest(); s=hmac.new(k,b"Server Key",hashlib.sha256).digest(); b=lambda x: base64.b64encode(x).decode()
print("SCRAM-SHA-256$4096:%s$%s:%s" % (b(salt), b(hashlib.sha256(c).digest()), b(s)))'
}
{
  printf 'ALTER ROLE "%s" PASSWORD '"'"'%s'"'"';\n' "$RUNTIME" "$(printf '%s' "$APP_PW" | verifier)"
  [ -z "$GATEWAY" ] || printf 'ALTER ROLE "%s" PASSWORD '"'"'%s'"'"';\n' "$GATEWAY" "$(printf '%s' "$GW_PW" | verifier)"
} | "${PSQL[@]}" -f -
ok "passwords set (as SCRAM verifiers, over stdin)"

role_url() {   # role_url <user> <password>: the owner URL with another user and password (percent-encoded)
  python3 - "$url" "$1" "$2" <<'PY'
import sys, urllib.parse as u
base, user, pw = sys.argv[1:]
p = u.urlparse(base)
host = p.hostname or 'localhost'
host = f'[{host}]' if ':' in host else host
netloc = f"{u.quote(user, safe='')}:{u.quote(pw, safe='')}@{host}" + (f':{p.port}' if p.port else '')
print(u.urlunparse(p._replace(netloc=netloc)))
PY
}

if [ "$WRITE_ENV" = 1 ]; then
  [ -f "$WEB_ENV" ] || fail "server/.env missing"
  cp -p "$WEB_ENV" "$WEB_ENV.before-roles"
  [ -n "$(env_get "$WEB_ENV" MIGRATE_DATABASE_URL)" ] || env_set "$WEB_ENV" MIGRATE_DATABASE_URL "$url"
  env_set "$WEB_ENV" DATABASE_URL "$(role_url "$RUNTIME" "$APP_PW")"
  [ -z "$GATEWAY" ] || env_set "$WEB_ENV" GATEWAY_DATABASE_URL "$(role_url "$GATEWAY" "$GW_PW")"
  chmod 600 "$WEB_ENV"
  ok "server/.env updated (previous copy: server/.env.before-roles); restart the services"
else
  echo
  echo "Add to server/.env (passwords as set above; keep them only there), then restart:"
  echo "  MIGRATE_DATABASE_URL=<the current DATABASE_URL, the owner $OWNER>"
  echo "  DATABASE_URL=postgres://$RUNTIME:<password>@<host>:<port>/$DB"
  [ -z "$GATEWAY" ] || echo "  GATEWAY_DATABASE_URL=postgres://$GATEWAY:<password>@<host>:<port>/$DB"
  echo "Docker installs: set HAJIRI_APP_DB_PASSWORD and HAJIRI_GATEWAY_DB_PASSWORD in infra/docker/.env instead."
fi
