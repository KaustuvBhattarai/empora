"""SEC-A-13: a medical certificate is a file the requester uploaded for it (POST /files, purpose leave_certificate),
attached to one request only, and the approvers can open it; free text no longer passes as a certificate."""
from __future__ import annotations

import base64

from hajiri.db.models import AuditLog, Employee, StoredFile

from .helpers import Api

L = '/api/v1/leave'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF'
PDF_URL = 'data:application/pdf;base64,' + base64.b64encode(PDF).decode()
SICK_SPAN = {'from': '2026-12-14', 'to': '2026-12-17'}        # four working days: above SICK's three-day threshold


def upload(api: Api, purpose='leave_certificate') -> str:
    r = api.post('/api/v1/files', {'purpose': purpose, 'filename': 'certificate.pdf', 'dataUrl': PDF_URL})
    assert r.status_code in (200, 201), r.content
    return r.json()['file']['id']


def sick(world, api: Api, key: str | None, span=SICK_SPAN):
    body = {'leaveTypeId': world.t('SICK'), **span, 'reason': 'flu'}
    if key is not None:
        body['attachmentKey'] = key
    return api.post(f'{L}/requests', body)


def test_the_certificate_must_be_an_upload_of_the_requester(world):
    from hajiri.db.models import LeaveLedger
    LeaveLedger.objects.create(employee_id=world.demo['sita'], leave_type_id=world.t('SICK'), effective_date='2026-11-01',
                               delta_days=12, reason='adjustment')
    missing = sick(world, world.sita, None)
    assert missing.status_code == 400 and 'medical certificate is required' in missing.json()['error']
    text = sick(world, world.sita, 'doctor note on file')
    assert text.status_code == 400
    assert text.json()['error'] == 'Upload the certificate as a file; attachmentKey is the id the upload returned.'
    # Someone else's upload, or one made for another purpose, is refused.
    other = upload(world.ram)
    r = sick(world, world.sita, other)
    assert r.status_code == 403 and r.json()['error'] == 'You can only attach files you uploaded.'
    receipt = upload(world.sita, 'expense_receipt')
    r = sick(world, world.sita, receipt)
    assert r.status_code == 400 and r.json()['error'] == 'This file was uploaded for something else. Upload it again.'

    key = upload(world.sita)
    ok = sick(world, world.sita, key)
    assert ok.status_code == 201, ok.content
    rid = ok.json()['id']
    f = StoredFile.objects.get(pk=key)
    assert f.attached_to == f'leave_request:{rid}' and f.attached_at is not None
    # Attached once: the same file cannot certify a second request.
    again = sick(world, world.sita, key, {'from': '2026-12-21', 'to': '2026-12-24'})
    assert again.status_code == 400 and again.json()['error'] == 'This file is already attached to another record.'


def test_approvers_open_the_certificate_and_others_cannot(world):
    from hajiri.db.models import LeaveLedger
    LeaveLedger.objects.create(employee_id=world.demo['sita'], leave_type_id=world.t('SICK'), effective_date='2026-11-01',
                               delta_days=12, reason='adjustment')
    rid = sick(world, world.sita, upload(world.sita)).json()['id']
    for api in (world.ram, world.hr, world.sita):          # the manager who approves, HR, the employee
        r = api.get(f'{L}/requests/{rid}/attachment')
        assert r.status_code == 200 and r['Content-Type'] == 'application/pdf' and r.content == PDF
    assert AuditLog.objects.filter(table_name='leave_request', row_id=rid, action='view_attachment').count() == 3
    stranger = Employee.objects.create(company_id=world.company, emp_code='E910', name_en='Not Related')
    outsider = Api(world.login_as(['employee'], str(stranger.id)).token)
    assert outsider.get(f'{L}/requests/{rid}/attachment').status_code == 403
    # A request without a file (or with an old reference text) has nothing to open.
    plain = world.sita.post(f'{L}/requests', {'leaveTypeId': world.t('SICK'), 'from': '2026-12-21', 'to': '2026-12-21'}).json()['id']
    r = world.sita.get(f'{L}/requests/{plain}/attachment')
    assert r.status_code == 404 and r.json()['error'] == 'this request has no certificate file'
