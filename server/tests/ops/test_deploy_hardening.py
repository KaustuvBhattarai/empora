"""
Phase 2 WP5 regression tests for the deployment files (SEC-B-11, SEC-B-19): what Compose publishes, the bundled Caddy,
pinned images and hash-locked packages, and the install scripts. Static checks: nothing here runs Docker or touches a
running stack. Each test fails on the Phase 1 files.
"""
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / 'scripts'
COMPOSE = REPO / 'infra' / 'docker-compose.yml'
DOCKERFILE = REPO / 'infra' / 'docker' / 'Dockerfile'


def interpolate(value: str, env: dict) -> str:
    """Compose's ${VAR}, ${VAR:-default} and ${VAR:?error} (the forms the file uses). A missing required value raises."""
    def one(m):
        name, op, arg = m.group(1), m.group(2), m.group(3)
        got = env.get(name, '')
        if op == ':-':
            return got or arg
        if op == ':?':
            if not got:
                raise LookupError(arg)
            return got
        return got
    return re.sub(r'\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:-|:\?)([^}]*))?\}', one, value)


def compose():
    return yaml.safe_load(COMPOSE.read_text())


def published(service: str, env: dict) -> list[str]:
    """The host addresses a service's ports are published on, with this .env."""
    out = []
    for p in compose()['services'][service].get('ports', []):
        parts = interpolate(p, env).split(':')
        out.append(parts[0] if len(parts) == 3 else '0.0.0.0')
    return out


def test_web_and_gateway_are_not_published_on_every_interface_by_default():
    assert published('web', {}) == ['127.0.0.1']
    with pytest.raises(LookupError, match='EMPORA_GATEWAY_BIND'):
        published('gateway', {})                     # no silent default: the device interface must be chosen
    assert published('gateway', {'EMPORA_GATEWAY_BIND': '192.168.10.5'}) == ['192.168.10.5']
    assert published('web', {'EMPORA_WEB_BIND': '0.0.0.0'}) == ['0.0.0.0']     # only when asked for
    services = compose()['services']
    assert not any('ports' in services[s] for s in ('postgres', 'worker', 'scheduler', 'tasks'))


def test_the_tls_profile_puts_caddy_in_front_and_the_web_app_trusts_only_it():
    c = compose()
    caddy, web = c['services']['caddy'], c['services']['web']
    assert caddy['profiles'] == ['tls'] and re.fullmatch(r'caddy:[\d.]+-alpine@sha256:[0-9a-f]{64}', caddy['image'])
    assert './docker/Caddyfile:/etc/caddy/Caddyfile:ro' in caddy['volumes']
    caddy_ip = caddy['networks']['edge']['ipv4_address']
    assert interpolate(web['environment']['TRUSTED_PROXIES'], {}) == caddy_ip
    import ipaddress
    subnet = interpolate(c['networks']['edge']['ipam']['config'][0]['subnet'], {})
    assert ipaddress.ip_address(caddy_ip) in ipaddress.ip_network(subnet)
    assert set(web['networks']) == {'default', 'edge'} and set(caddy['networks']) == {'edge'}
    assert interpolate(web['environment']['HTTPS_ONLY'], {}) == 'false'
    assert interpolate(web['environment']['COOKIE_SECURE'], {}) == ''      # blank: follows HTTPS_ONLY
    caddyfile = (REPO / 'infra' / 'docker' / 'Caddyfile').read_text()
    assert '{$EMPORA_SITE_ADDRESS} {' in caddyfile and 'tls {$EMPORA_TLS}' in caddyfile and 'reverse_proxy web:3000' in caddyfile


def test_every_container_gets_the_webhook_secrets():
    env = compose()['x-env']
    for var in ('SMS_WEBHOOK_SECRET', 'EMAIL_WEBHOOK_SECRET', 'PUSH_WEBHOOK_SECRET', 'WEBHOOK_SECRET', 'WEBHOOK_ALLOW_HTTP_HOSTS', 'SMTP_URL'):
        assert var in env


def test_images_are_pinned_by_digest_and_packages_by_hash():
    docker = DOCKERFILE.read_text()
    froms = re.findall(r'^FROM (\S+)', docker, re.M)
    assert froms and all(re.search(r'@sha256:[0-9a-f]{64}$', f) for f in froms), froms
    assert re.search(r'image: postgres:18@sha256:[0-9a-f]{64}', COMPOSE.read_text())
    assert 'npm ci --ignore-scripts' in docker
    assert 'pip install --require-hashes --no-deps -r server/requirements.lock' in docker
    assert 'requirements.txt' not in re.findall(r'^RUN pip install.*$', docker, re.M)[0]


def test_the_lock_pins_every_requirement_with_hashes():
    reqs = dict(line.split('==') for line in (REPO / 'server' / 'requirements.txt').read_text().split()
                if '==' in line)
    lock = (REPO / 'server' / 'requirements.lock').read_text()
    entries = re.findall(r'^([A-Za-z0-9_.\[\]-]+)==(\S+) \\\n((?:    --hash=sha256:[0-9a-f]{64}(?: \\)?\n)+)', lock, re.M)
    pinned = {re.sub(r'[-_.]+', '-', n).lower(): v for n, v, _ in entries}
    for name, version in reqs.items():
        assert pinned.get(re.sub(r'\[.*\]', '', re.sub(r'[-_.]+', '-', name)).lower()) == version, name
    assert len(entries) == lock.count('==') and all(h.count('--hash=') >= 1 for _, _, h in entries)


def test_scripts_use_private_logs_and_never_pipe_downloads_into_a_shell():
    for path in SCRIPTS.glob('*.sh'):
        text = path.read_text()
        assert '/tmp/empora-' not in text, path.name
        assert not re.search(r'curl[^\n|]*\|\s*(ba)?sh|bash -c "\$\(curl', text), path.name
    setup = (SCRIPTS / 'setup.sh').read_text()
    assert not re.search(r"psql[^\n]*-q?c \"CREATE ROLE[^\n]*PASSWORD", setup)      # not on a command line
    assert "PASSWORD '%s'" in setup and '| sudo -u postgres psql' in setup
    assert '--ignore-scripts' in (SCRIPTS / 'build-frontend.sh').read_text()
    assert '--verify-signatures' in (SCRIPTS / 'update.sh').read_text()
    assert '--require-hashes -r "$SERVER/requirements.lock"' in setup


def test_systemd_units_are_sandboxed():
    text = (SCRIPTS / 'install-service.sh').read_text()
    for line in ('NoNewPrivileges=yes', 'PrivateTmp=yes', 'UMask=0077', 'ProtectSystem=full', 'CapabilityBoundingSet='):
        assert f'\n{line}\n' in text, line
    assert '<key>Umask</key><integer>63</integer>' in text            # launchd: 0077


@pytest.mark.parametrize('host, https, warned', [('0.0.0.0', '', True), ('192.168.1.20', 'false', True),
                                                 ('127.0.0.1', '', False), ('0.0.0.0', 'true', False)])
def test_start_up_warns_about_plain_http_on_a_network_interface(tmp_path, host, https, warned):
    env_file = tmp_path / 'web.env'
    env_file.write_text(f'HTTPS_ONLY={https}\n' if https else '')
    script = f'source "{SCRIPTS / "lib.sh"}"; WEB_ENV="{env_file}"; warn_plain_http "{host}"'
    r = subprocess.run(['bash', '-c', script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert ('plain HTTP' in r.stderr) is warned


def test_the_container_warns_about_plain_http_unless_https_only():
    text = (REPO / 'infra' / 'docker' / 'entrypoint.sh').read_text()
    assert 'WARNING: the web app serves plain HTTP' in text and 'HTTPS_ONLY' in text


def test_the_gateway_bind_address_comes_from_the_environment(tmp_path):
    script = f'''source "{SCRIPTS / 'lib.sh'}"; GW_ENV="{tmp_path}/gw.env"; WEB_ENV="{tmp_path}/web.env"
echo "$(gateway_host) $(web_host)"; printf 'EMPORA_GATEWAY_HOST=192.168.10.5\\n' > "$GW_ENV"; echo "$(gateway_host)"'''
    r = subprocess.run(['bash', '-c', script], capture_output=True, text=True, timeout=30,
                       env={k: v for k, v in os.environ.items() if k not in ('EMPORA_HOST', 'EMPORA_GATEWAY_HOST')})
    assert r.stdout.split() == ['0.0.0.0', '0.0.0.0', '192.168.10.5']
