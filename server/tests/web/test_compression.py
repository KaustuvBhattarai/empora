"""Compressed answers (UX-010): the build's own .br/.gz copies where `vite build` wrote them, gzip on the fly for other
text, and nothing for images or for a part of a file."""
from __future__ import annotations

import gzip
import json

import pytest
from django.test import Client, override_settings

from tests.web.factories import make_company, signed_in_client

SCRIPT = ('export function hajiri(){return "attendance, leave and payroll";}\n' * 400).encode()


@pytest.fixture
def build(tmp_path):
    (tmp_path / 'assets').mkdir()
    (tmp_path / 'index.html').write_text('<!doctype html><div id="root"></div>')
    (tmp_path / 'assets' / 'index-AbCd1234.js').write_bytes(SCRIPT)
    (tmp_path / 'assets' / 'Leave-Zz9_8765.js').write_bytes(SCRIPT)
    (tmp_path / 'assets' / 'Leave-Zz9_8765.js.br').write_bytes(b'brotli bytes made by vite build')
    (tmp_path / 'assets' / 'Leave-Zz9_8765.js.gz').write_bytes(gzip.compress(SCRIPT))
    (tmp_path / 'icon-512.png').write_bytes(b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 8)
    with override_settings(FRONTEND_BUILD_DIR=tmp_path, WHITENOISE_ROOT=tmp_path):
        yield tmp_path


def body(r) -> bytes:
    return b''.join(r.streaming_content) if r.streaming else r.content


def test_a_script_is_gzipped_for_a_browser_that_accepts_it(db, build):
    r = Client().get('/assets/index-AbCd1234.js', HTTP_ACCEPT_ENCODING='gzip, deflate, br')
    assert r.status_code == 200
    assert r['Content-Encoding'] == 'gzip'
    assert 'Accept-Encoding' in r['Vary']
    raw = body(r)
    assert gzip.decompress(raw) == SCRIPT
    assert len(raw) < len(SCRIPT) / 5
    assert 'immutable' in r['Cache-Control']


def test_the_builds_own_compressed_copy_is_sent_as_it_is(db, build):
    r = Client().get('/assets/Leave-Zz9_8765.js', HTTP_ACCEPT_ENCODING='gzip, deflate, br')
    assert r.status_code == 200
    assert r['Content-Encoding'] == 'br'
    assert body(r) == b'brotli bytes made by vite build'
    g = Client().get('/assets/Leave-Zz9_8765.js', HTTP_ACCEPT_ENCODING='gzip')
    assert g['Content-Encoding'] == 'gzip' and gzip.decompress(body(g)) == SCRIPT


def test_nothing_is_compressed_for_a_browser_that_does_not_ask(db, build):
    r = Client().get('/assets/index-AbCd1234.js')
    assert not r.has_header('Content-Encoding')
    assert body(r) == SCRIPT


def test_images_and_parts_of_files_are_left_alone(db, build):
    png = Client().get('/icon-512.png', HTTP_ACCEPT_ENCODING='gzip')
    assert png.status_code == 200 and not png.has_header('Content-Encoding')
    part = Client().get('/assets/index-AbCd1234.js', HTTP_ACCEPT_ENCODING='gzip', HTTP_RANGE='bytes=0-99')
    assert part.status_code == 206
    assert not part.has_header('Content-Encoding')
    assert body(part) == SCRIPT[:100]


def test_a_long_api_answer_is_gzipped(db):
    acme = make_company('ACME', 'Acme')
    c, _ = signed_in_client(acme, roles=['hr'])
    plain = c.get('/api/v1/auth/me')
    packed = c.get('/api/v1/auth/me', HTTP_ACCEPT_ENCODING='gzip')
    assert plain.status_code == packed.status_code == 200
    if len(plain.content) < 200:
        pytest.skip('the answer is too short to compress')
    assert packed['Content-Encoding'] == 'gzip'
    assert json.loads(gzip.decompress(packed.content)) == plain.json()
