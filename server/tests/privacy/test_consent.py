"""
Biometric consent cites the server's notice, never the page's (SEC-C-07). Employees confirm for themselves with the
notice shown; HR records a signed paper form and must attach its scan, which only HR and the employee can open.
Synthetic data only.
"""
import base64
import copy

import pytest

from empora.db.models import AuditLog, ConsentRecord, StoredFile
from empora.devices import biometrics as bio
from tests.devices.jsonapi import Api
from tests.support.images import png_bytes

B = '/api/v1/biometrics'


@pytest.fixture
def sita(login_as, demo):
    return Api(login_as(['employee'], demo['sita']).token)


@pytest.fixture
def ram(login_as, demo):
    return Api(login_as(['employee'], demo['ram']).token)


@pytest.fixture
def hr(login_as):
    return Api(login_as(['hr']).token)


def upload(api, purpose='consent_form') -> str:
    data = 'data:image/png;base64,' + base64.b64encode(png_bytes()).decode()
    r = api.post('/api/v1/files', {'purpose': purpose, 'filename': 'signed-notice.png', 'dataUrl': data})
    assert r.status_code in (200, 201), r.content
    return r.json()['file']['id']


def test_the_notice_version_is_the_servers_and_follows_the_text(sita):
    t = sita.get(f'{B}/transparency').json()
    assert t['version'] == bio.NOTICE_VERSION and t['version'].startswith(f'{bio.NOTICE_DATE}.')
    assert bio.notice_version(copy.deepcopy(bio.TRANSPARENCY), bio.NOTICE_DATE) == bio.NOTICE_VERSION
    changed = copy.deepcopy(bio.TRANSPARENCY)
    changed['access']['ne'][1] += ' '
    assert bio.notice_version(changed, bio.NOTICE_DATE) != bio.NOTICE_VERSION


def test_an_employee_confirms_for_themselves_and_the_record_cites_the_current_notice(demo, sita):
    # Whatever version an old page sends, the record cites the notice the server shows now.
    r = sita.post(f'{B}/consent', {'employeeId': demo['sita'], 'modality': 'face', 'noticeVersion': '2026-10'})
    assert r.status_code == 201
    c = ConsentRecord.objects.get(pk=r.json()['consent']['id'])
    assert (c.notice_version, c.method, c.form_file_id) == (bio.NOTICE_VERSION, 'self', None)
    listed = sita.get(f'{B}/consent', {'employeeId': demo['sita']}).json()['consents'][0]
    assert (listed['method'], listed['has_form'], listed['notice_version']) == ('self', False, bio.NOTICE_VERSION)

    # A page that showed an older notice is told to read the current one, and nothing is recorded.
    stale = bio.notice_version({'stored': {'en': ['older wording']}}, '2026-10-01')
    r = sita.post(f'{B}/consent', {'employeeId': demo['sita'], 'modality': 'fingerprint', 'noticeVersion': stale})
    assert r.status_code == 409 and r.json()['error'] == bio.NOTICE_CHANGED
    assert not ConsentRecord.objects.filter(employee_id=demo['sita'], modality='fingerprint').exists()
    r = sita.post(f'{B}/consent', {'employeeId': demo['sita'], 'modality': 'fingerprint',
                                   'noticeVersion': bio.NOTICE_VERSION})
    assert r.status_code == 201


def test_hr_records_a_signed_paper_form_and_must_attach_it(demo, hr, sita, ram):
    body = {'employeeId': demo['sita'], 'modality': 'fingerprint'}
    r = hr.post(f'{B}/consent', body)
    assert r.status_code == 400 and r.json()['error'] == bio.FORM_REQUIRED
    # Only a file uploaded for this purpose, by the person recording it.
    assert hr.post(f'{B}/consent', {**body, 'formFileId': upload(hr, 'employee_document')}).status_code == 400
    assert hr.post(f'{B}/consent', {**body, 'formFileId': upload(sita)}).status_code == 403
    assert not ConsentRecord.objects.filter(employee_id=demo['sita']).exists()

    form = upload(hr)
    r = hr.post(f'{B}/consent', {**body, 'formFileId': form, 'noticeVersion': bio.NOTICE_VERSION})
    assert r.status_code == 201
    cid = r.json()['consent']['id']
    c = ConsentRecord.objects.get(pk=cid)
    assert (c.method, str(c.form_file_id), c.notice_version) == ('paper', form, bio.NOTICE_VERSION)
    assert StoredFile.objects.get(pk=form).attached_to == f'consent_record:{cid}'
    entry = AuditLog.objects.get(action='consent_granted', row_id=cid)
    assert entry.after == {'employeeId': demo['sita'], 'modality': 'fingerprint', 'noticeVersion': bio.NOTICE_VERSION,
                           'method': 'paper', 'formFileId': form}
    listed = hr.get(f'{B}/consent', {'employeeId': demo['sita']}).json()['consents'][0]
    assert (listed['method'], listed['has_form']) == ('paper', True)

    # The form opens for HR and the employee, not for a colleague, and not through the generic file endpoint.
    for api in (hr, sita):
        f = api.get(f'{B}/consent/{cid}/form')
        assert f.status_code == 200 and f['Content-Type'] == 'image/png' and f['Cache-Control'] == 'private, no-store'
    assert ram.get(f'{B}/consent/{cid}/form').status_code == 403
    assert sita.get(f'/api/v1/files/{form}').status_code == 403
    # A consent the employee gave themselves has no form to open.
    own = sita.post(f'{B}/consent', {'employeeId': demo['sita'], 'modality': 'face'}).json()['consent']['id']
    assert sita.get(f'{B}/consent/{own}/form').status_code == 404


def test_records_from_before_keep_what_they_hold_and_read_as_legacy(demo, hr):
    old = ConsentRecord.objects.create(employee_id=demo['ram'], purpose='attendance', modality='face',
                                       notice_version='2026-10')
    old.refresh_from_db()
    assert (old.method, old.notice_version, old.form_file_id) == ('legacy', '2026-10', None)
    listed = hr.get(f'{B}/consent', {'employeeId': demo['ram']}).json()['consents'][0]
    assert (listed['method'], listed['has_form']) == ('legacy', False)
