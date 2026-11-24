#!/usr/bin/env bash
# Repository security checks a person (or CI) runs before a merge or release. Each scanner that is not installed is
# reported as NOT RUN rather than silently skipped. Exit code 1 if any check that ran found a problem.
#
#   security/scripts/security-checks.sh
#
# Install the scanners on Arch with
#   sudo pacman -S gitleaks osv-scanner trivy        (Semgrep CE: uv tool install semgrep==<pinned>, metrics off)
set -uo pipefail
repo=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)
cd "$repo"
status=0
run() { local name=$1; shift; echo "== $name"; if "$@"; then echo "   ok"; else echo "   FINDINGS"; status=1; fi; }
not_run() { echo "== $1"; echo "   NOT RUN: $2"; }

run "built-in secret scan (tracked files)" /usr/bin/python3 -I security/scripts/secret_scan.py --all
if command -v gitleaks >/dev/null; then
  run "gitleaks (full git history)" gitleaks git --redact --no-banner --log-level warn --config .gitleaks.toml .
else
  not_run "gitleaks" "not installed (sudo pacman -S gitleaks)"
fi
if command -v osv-scanner >/dev/null; then
  run "osv-scanner (dependency vulnerabilities)" osv-scanner scan source --recursive \
    --lockfile server/requirements.txt --lockfile frontend/package-lock.json .
else
  not_run "osv-scanner" "not installed (sudo pacman -S osv-scanner)"
fi
if command -v trivy >/dev/null; then
  run "trivy config (Dockerfiles, compose)" trivy config --quiet --exit-code 1 --severity HIGH,CRITICAL infra/
else
  not_run "trivy" "not installed (sudo pacman -S trivy; never the trivy-action tags)"
fi
if command -v semgrep >/dev/null; then
  run "semgrep (vendored rules, metrics off)" env SEMGREP_SEND_METRICS=off semgrep scan --metrics=off --error \
    --config security/policies/semgrep server/
else
  not_run "semgrep" "not installed (and no vendored rule set under security/policies/semgrep yet)"
fi
exit $status
