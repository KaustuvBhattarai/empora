"""SEC-B-23 (Phase 7 live gateway retest): the web app and the gateway are served by waitress, which strips every proxy
header (Forwarded, X-Forwarded-For, -Proto, -Host, -Port, -By) unless it trusts the peer itself. Empora decides which
peers' headers count (TRUSTED_PROXIES, TrustedProxyMiddleware), so waitress must pass them through; otherwise, behind
the bundled Caddy, every client shares the proxy's address and an HTTPS-only install redirects forever."""
import threading
import urllib.request
from pathlib import Path

import pytest
from waitress.adjustments import Adjustments
from waitress.server import create_server

from hajiri.core.net import WAITRESS_PROXY_ARGS, WAITRESS_PROXY_OPTIONS

ROOT = Path(__file__).resolve().parents[3]
LAUNCHERS = [ROOT / 'infra' / 'docker' / 'entrypoint.sh', ROOT / 'scripts' / 'lib.sh']


def waitress_command(path: Path) -> list[str]:
    """The arguments of the one waitress command in a launcher script (continuation lines joined)."""
    lines = [line for line in path.read_text().replace('\\\n', ' ').splitlines() if '-m waitress' in line]
    assert len(lines) == 1, f'{path.name}: expected one waitress command'
    return lines[0].split('-m waitress', 1)[1].split()


@pytest.mark.parametrize('path', LAUNCHERS, ids=lambda p: p.name)
def test_every_web_launcher_lets_proxy_headers_reach_the_app(path):
    args = waitress_command(path)
    assert set(WAITRESS_PROXY_ARGS) <= set(args)
    kw, _ = Adjustments.parse_args(list(WAITRESS_PROXY_ARGS) + ['config.wsgi:application'])
    options = Adjustments(**{k: v for k, v in kw.items() if k not in ('help', 'call')})
    assert options.clear_untrusted_proxy_headers is False


def _echo(environ, start_response):
    body = '|'.join(environ.get(k, '-') for k in ('HTTP_X_FORWARDED_FOR', 'HTTP_X_FORWARDED_PROTO')).encode()
    start_response('200 OK', [('Content-Type', 'text/plain'), ('Content-Length', str(len(body)))])
    return [body]


def through_waitress(**options) -> str:
    """What a WSGI app sees of a proxy's headers when waitress serves it with these options."""
    srv = create_server(_echo, host='127.0.0.1', port=0, threads=1, **options)

    def serve():
        try:
            srv.run()
        except (OSError, ValueError):   # closed below
            pass

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{srv.effective_port}/',
                                     headers={'X-Forwarded-For': '203.0.113.7', 'X-Forwarded-Proto': 'https'})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode()
    finally:
        srv.task_dispatcher.shutdown()
        srv.close()
        t.join(5)


def test_with_hajiris_options_the_proxy_headers_reach_the_app():
    assert through_waitress(**WAITRESS_PROXY_OPTIONS) == '203.0.113.7|https'


def test_waitress_on_its_own_strips_them():
    """Why the option exists: if a waitress upgrade changes this default, the option is still right."""
    assert through_waitress() == '-|-'
