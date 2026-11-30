"""
Uploads are made safe before they are stored (WP6 part 1, files.store.sanitise): images lose their metadata (GPS
position, camera) and anything hidden after them, PDFs must be complete and free of active content, names end in the
extension of the real type, and an optional ClamAV daemon (CLAMAV_URL) scans every file, refusing when it cannot
answer. The scanner here is a fake clamd on a local socket: nothing is installed. Synthetic files only.
"""
import base64
import io
import json
import socket
import struct
import threading

import pytest
from django.test import Client
from PIL import Image

from tests.core.fixtures import bearer
from tests.support.images import jpeg_with_gps, png_bytes
from tests.support.sql import one

PDF = b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n%%EOF'


def data_url(mime, data):
    return f'data:{mime};base64,' + base64.b64encode(data).decode()


def post(token, purpose, filename, mime, data):
    body = {'purpose': purpose, 'filename': filename, 'dataUrl': data_url(mime, data)}
    return Client().post('/api/v1/files', json.dumps(body), content_type='application/json', **bearer(token))


def stored(file_id):
    from empora.files.store import read_file
    row = one('SELECT company_id FROM stored_file WHERE id = %s', [file_id])
    return read_file(str(row['company_id']), file_id)


@pytest.fixture
def emp(demo, login_as):
    return login_as(['employee'], demo['ram'])


def test_an_uploaded_photo_loses_its_gps_position_and_camera(emp):
    original = jpeg_with_gps()
    assert b'PhoneCam' in original
    r = post(emp.token, 'expense_receipt', 'receipt.jpg', 'image/jpeg', original)
    assert r.status_code == 201
    f = stored(r.json()['file']['id'])
    assert b'PhoneCam' not in f['data'] and b'Exif' not in f['data']
    img = Image.open(io.BytesIO(f['data']))
    assert img.format == 'JPEG' and img.size == (16, 12) and not dict(img.getexif())
    assert r.json()['file']['bytes'] == len(f['data'])


def test_bytes_hidden_after_an_image_do_not_survive(emp):
    polyglot = png_bytes() + b'<html><script>alert(document.cookie)</script></html>'
    r = post(emp.token, 'helpdesk_attachment', 'pic.png', 'image/png', polyglot)
    assert r.status_code == 201
    assert b'<script>' not in stored(r.json()['file']['id'])['data']
    # Something that only starts like an image is refused.
    fake = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
    bad = post(emp.token, 'helpdesk_attachment', 'pic.png', 'image/png', fake)
    assert bad.status_code == 400 and 'could not be read' in bad.json()['error']


@pytest.mark.parametrize('pdf, message', [
    (b'%PDF-1.4\n1 0 obj<</Type/Catalog/OpenAction<</S/JavaScript/JS(app.alert(1))>>>>endobj\n%%EOF', 'active content'),
    (b'%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R/Encrypt 9 0 R>>\n%%EOF', 'password-protected'),
    (b'%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n', 'incomplete or damaged'),
])
def test_pdfs_with_active_content_encryption_or_no_end_are_refused(emp, pdf, message):
    r = post(emp.token, 'employee_document', 'doc.pdf', 'application/pdf', pdf)
    assert r.status_code == 400 and message in r.json()['error']


def test_the_name_ends_in_the_extension_of_the_real_type(emp, demo):
    r = post(emp.token, 'employee_document', 'invoice.html', 'application/pdf', PDF)
    assert r.status_code == 201 and r.json()['file']['filename'] == 'invoice.html.pdf'
    assert post(emp.token, 'employee_document', 'Scan.PDF', 'application/pdf', PDF).json()['file']['filename'] == 'Scan.PDF'
    assert post(emp.token, 'expense_receipt', 'photo.jpeg', 'image/jpeg', jpeg_with_gps()).json()['file']['filename'] == 'photo.jpeg'
    # A file stored before the rule is served with the extension.
    from empora.db.models import StoredFile
    StoredFile.objects.filter(pk=r.json()['file']['id']).update(filename='old.html')
    got = Client().get(f"/api/v1/files/{r.json()['file']['id']}", **bearer(emp.token))
    assert got.status_code == 200 and 'filename="old.html.pdf"' in got['Content-Disposition']


class FakeClamd:
    """Answers INSTREAM like clamd: FOUND when the stream holds the marker, OK otherwise."""

    def __init__(self, marker=b'EICAR-LIKE-MARKER'):
        self.sock = socket.socket()
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(4)
        self.marker = marker
        self.scanned = 0
        threading.Thread(target=self._serve, daemon=True).start()

    @property
    def url(self):
        return f'tcp://127.0.0.1:{self.sock.getsockname()[1]}'

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                buf = b''
                while not buf.endswith(b'\0'):
                    buf += conn.recv(1)
                assert buf == b'zINSTREAM\0'
                data = b''
                while True:
                    (n,) = struct.unpack('!I', self._read(conn, 4))
                    if n == 0:
                        break
                    data += self._read(conn, n)
                self.scanned += 1
                conn.sendall(b'stream: Test-Signature FOUND\0' if self.marker in data else b'stream: OK\0')

    @staticmethod
    def _read(conn, n):
        out = b''
        while len(out) < n:
            out += conn.recv(n - len(out))
        return out

    def close(self):
        # shutdown() wakes the thread blocked in accept(); close() alone would leave the port listening.
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def test_a_configured_virus_scanner_checks_every_upload_and_refuses_when_unreachable(emp, settings):
    clamd = FakeClamd()
    try:
        settings.CLAMAV_URL = clamd.url
        assert post(emp.token, 'employee_document', 'doc.pdf', 'application/pdf', PDF).status_code == 201
        infected = PDF.replace(b'endobj', b'endobj\n% EICAR-LIKE-MARKER')
        r = post(emp.token, 'employee_document', 'doc.pdf', 'application/pdf', infected)
        assert r.status_code == 400 and r.json()['error'] == 'This file was refused by the virus scanner.'
        assert clamd.scanned == 2
    finally:
        clamd.close()
    # Configured but not answering: refused (fail closed).
    down = post(emp.token, 'employee_document', 'doc.pdf', 'application/pdf', PDF)
    assert down.status_code == 400 and 'could not be checked for viruses' in down.json()['error']
    settings.CLAMAV_URL = ''
    assert post(emp.token, 'employee_document', 'doc.pdf', 'application/pdf', PDF).status_code == 201
