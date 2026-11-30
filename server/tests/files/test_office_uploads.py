"""
Rigo's upload types (docs/rigo-parity CH-24): Word files (DOCX, DOC) and GIFs are accepted when they are what they say
and carry nothing that runs; a renamed executable, an installer in Word's container, macros, embedded files and
remote templates are refused. The 4 MB limit stays. Synthetic files only.
"""
import base64
import io
import json
import os
import zipfile

import pytest
from django.test import Client
from PIL import Image

from empora.files.office_scan import DOC, DOCX, OLE_MAGIC
from tests.core.fixtures import bearer

CONTENT_TYPES = (b'<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 b'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                 b'wordprocessingml.document.main+xml"/></Types>')


def docx(parts: dict | None = None, content_types: bytes = CONTENT_TYPES, stored: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', b'<Relationships/>')
        z.writestr('word/document.xml', b'<w:document><w:body><w:p><w:r><w:t>Appointment letter</w:t></w:r></w:p></w:body></w:document>')
        for name, data in (parts or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def ole(*streams: str) -> bytes:
    """An OLE2 compound file header with directory entry names (UTF-16LE), enough for the checks."""
    return OLE_MAGIC + b'\x00' * 504 + b''.join(s.encode('utf-16-le') + b'\x00' * 8 for s in streams)


def post(token, filename, mime, data, purpose='employee_document'):
    body = {'purpose': purpose, 'filename': filename, 'dataUrl': f'data:{mime};base64,' + base64.b64encode(data).decode()}
    return Client().post('/api/v1/files', json.dumps(body), content_type='application/json', **bearer(token))


@pytest.fixture
def hr(demo, login_as):
    return login_as(['hr'])


def test_a_docx_appointment_letter_uploads_and_downloads_as_a_file(hr):
    r = post(hr.token, 'Appointment letter', DOCX, docx())
    assert r.status_code == 201, r.json()
    f = r.json()['file']
    assert f['mime'] == DOCX and f['filename'] == 'Appointment letter.docx'
    got = Client().get(f"/api/v1/files/{f['id']}", **bearer(hr.token))
    assert got.status_code == 200 and got['Content-Disposition'].startswith('attachment;')


def test_word_files_that_could_run_something_are_refused(hr):
    exe = b'MZ\x90\x00\x03\x00\x00\x00' + b'\x00' * 200
    r = post(hr.token, 'letter.docx', DOCX, exe)
    assert r.status_code == 400 and r.json()['error'] == 'The file could not be read. Check that it is not damaged.'
    assert post(hr.token, 'setup.exe', 'application/x-msdownload', exe).status_code == 400
    cases = {
        'This Word file contains macros': docx({'word/vbaProject.bin': b'\x00' * 10}),
        'contains embedded files': docx({'word/embeddings/oleObject1.bin': b'\x00' * 10}),
        'loads content from elsewhere': docx({'word/_rels/settings.xml.rels': (
            b'<Relationships><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            b'relationships/attachedTemplate" Target="https://example.test/t.dotm" TargetMode="External"/></Relationships>')}),
        'This is not a Word document': _zip_without_word(),
    }
    for message, data in cases.items():
        r = post(hr.token, 'letter.docx', DOCX, data)
        assert r.status_code == 400 and message in r.json()['error'], (message, r.json())
    macro_types = docx(content_types=CONTENT_TYPES.replace(b'document.main+xml', b'document.macroEnabled.main+xml'))
    assert 'macros' in post(hr.token, 'letter.docx', DOCX, macro_types).json()['error']


def _zip_without_word() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', CONTENT_TYPES)
        z.writestr('payload.exe', b'MZ')
    return buf.getvalue()


def test_doc_files(hr):
    assert post(hr.token, 'letter.doc', DOC, ole('Root Entry', 'WordDocument', '1Table')).status_code == 201
    # An installer or a spreadsheet in the same container is not a Word document.
    r = post(hr.token, 'letter.doc', DOC, ole('Root Entry', 'Workbook'))
    assert r.status_code == 400 and 'not a Word document' in r.json()['error']
    assert 'macros' in post(hr.token, 'letter.doc', DOC, ole('Root Entry', 'WordDocument', 'Macros', '_VBA_PROJECT')).json()['error']
    assert 'embedded' in post(hr.token, 'letter.doc', DOC, ole('Root Entry', 'WordDocument', 'ObjectPool')).json()['error']


def test_a_gif_is_stored_as_its_first_frame(hr):
    buf = io.BytesIO()
    Image.new('P', (4, 4)).save(buf, format='GIF')
    r = post(hr.token, 'stamp.gif', 'image/gif', buf.getvalue())
    assert r.status_code == 201 and r.json()['file']['mime'] == 'image/gif'
    assert post(hr.token, 'me.gif', 'image/gif', buf.getvalue(), purpose='avatar').status_code == 201


def test_the_size_limit_stays(hr):
    big = docx({'word/media/image1.png': os.urandom(4 * 1024 * 1024)}, stored=True)
    r = post(hr.token, 'big.docx', DOCX, big)
    assert r.status_code == 400 and r.json()['error'] == 'The file is too large (max 4 MB).'
