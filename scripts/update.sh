#!/usr/bin/env bash
# Update Empora to the latest version from GitHub: new Python dependencies, migrations and the BS calendar. The web
# app's build comes with the code (server/frontend_build/); it is rebuilt here only when Node.js is installed and the
# pulled commits changed frontend/ without a matching build.
# Services installed with install-service.sh (or started with start.sh --daemon) are
# restarted; otherwise restart start.sh yourself.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
cd "$ROOT"
setup_path
require_venv

step "Pulling latest code"
# A local rebuild (below, on an earlier update) leaves server/frontend_build/ changed; it is build output only, so
# it is reset to the committed build before pulling.
if ! git diff --quiet -- server/frontend_build || [ -n "$(git ls-files --others --exclude-standard -- server/frontend_build)" ]; then
  git checkout -- server/frontend_build
  git clean -fdq -- server/frontend_build
  ok "local web app build reset to the committed one"
fi
OLD_HEAD="$(git rev-parse HEAD)"
# Signed releases (SEC-B-19): with UPDATE_VERIFY_SIGNATURES=true (environment or server/.env) the pulled commit must be
# signed by a key you trust (in your GPG or SSH allowed-signers setup), or nothing is updated.
VERIFY="${UPDATE_VERIFY_SIGNATURES:-$(env_get "$WEB_ENV" UPDATE_VERIFY_SIGNATURES)}"
case "$(printf '%s' "$VERIFY" | tr '[:upper:]' '[:lower:]')" in
  true|1|yes|on) git pull --ff-only --verify-signatures || fail "the update is not signed by a trusted key; nothing was changed" ;;
  *) git pull --ff-only ;;
esac
ok "$(git log -1 --format='%h %s')"

step "Web app"
if git diff --quiet "$OLD_HEAD" HEAD -- frontend; then
  ok "unchanged"
elif ! git diff --quiet "$OLD_HEAD" HEAD -- server/frontend_build; then
  ok "new build pulled with the code"
elif node_ok; then
  "$ROOT/scripts/build-frontend.sh"
else
  warn "frontend/ changed without a new build and Node.js is not installed: the previous build is served (install Node.js 22 and run ./scripts/build-frontend.sh)"
fi
check_frontend_build

step "Python dependencies"
# The locked versions and hashes (server/requirements.lock); an install with the test tools keeps using
# requirements-dev.txt.
PIP_LOG="$(tmp_log pip)"
if "$VENV_PY" -c 'import pytest' 2>/dev/null; then PIP_ARGS=(-r "$SERVER/requirements-dev.txt"); else PIP_ARGS=(--require-hashes -r "$SERVER/requirements.lock"); fi
if ! "$VENV_PY" -m pip install -q "${PIP_ARGS[@]}" >"$PIP_LOG" 2>&1; then
  tail -20 "$PIP_LOG"
  fail "pip install failed (full log: $PIP_LOG)"
fi
rm -f "$PIP_LOG"
ok "server/.venv ready"

step "Migrations"
wait_for_django_db || { pg_service_start; wait_for_django_db || fail "PostgreSQL not reachable"; }
manage migrate --noinput
manage seed_bs_calendar >/dev/null
ok "schema up to date"

if env_has_value "$WEB_ENV" MIGRATE_DATABASE_URL; then
  step "Database role grants"
  # Least-privileged roles (docs/security/DATABASE_ROLES.md): tables this update added already work for the runtime
  # role (the owner's default privileges); re-applying the grants as the owner narrows those that must be narrower
  # (empora/db/privileges.py). The DDL alerts need a superuser and stay as scripts/provision-db-roles.sh made them.
  if manage provision_db_roles >/dev/null; then ok "grants re-applied"
  else warn "could not re-apply the database role grants: run ./scripts/provision-db-roles.sh"; fi
fi

step "Gateway signing key"
# The gateway no longer starts without one (SEC-B-16). setup.sh writes it; a server/gateway.env made by hand without one
# gets a key here (until now that gateway signed with a throwaway key at each start). An existing key is never replaced.
if ensure_gateway_signing_key; then ok "GATEWAY_SIGNING_KEY added to server/gateway.env"; else ok "present"; fi

step "Restarting services"
any_empora_unit() {
  local f
  for f in "$HOME/Library/LaunchAgents"/com.empora.*.plist /etc/systemd/system/empora-*.service \
           "$HOME/Library/LaunchAgents"/com.hajiri.*.plist /etc/systemd/system/hajiri-*.service; do
    [ -f "$f" ] && return 0
  done
  return 1
}
if [ "$OS" = mac ] && [ -f "$HOME/Library/LaunchAgents/com.empora.web.plist" ]; then
  for s in $DJANGO_SERVICES; do launchctl kickstart -k "gui/$(id -u)/com.empora.$s"; done
  ok "launchd services restarted"
elif [ "$OS" = linux ] && systemctl list-unit-files 2>/dev/null | grep -q '^empora-web.service'; then
  units=(); for s in $DJANGO_SERVICES; do units+=("empora-$s"); done
  sudo systemctl restart "${units[@]}"
  ok "systemd services restarted"
elif any_empora_unit; then
  # Units under an older name (from before the rename to Empora: com.hajiri.*, hajiri-*; com.empora.django-*,
  # empora-django-*; or the TypeScript api/gateway units).
  "$ROOT/scripts/install-service.sh"
  ok "services reinstalled under their current names"
elif [ -f "$RUN_DIR/web.pid" ] || [ -f "$RUN_DIR/django-web.pid" ]; then
  "$ROOT/scripts/stop.sh" && "$ROOT/scripts/start.sh" --daemon
else
  warn "no managed services found; start with ./scripts/start.sh"
fi
