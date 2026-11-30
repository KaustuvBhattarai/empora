"""
Acting and deputation (CH-9), as RigoHR's Acting Employees and Employees on Deputation: the form's reason, acting level,
letter number and file, and commute days for a deputation; filters by kind, branch, department and level; the list
as a download; and, when the company has an approval flow for the kind, an appointment (or ending one early) waits
for approval and can be changed while it waits.
"""
from __future__ import annotations

import csv
import io

from empora.core.clock import npt_today
from empora.db.models import CareerEvent, EmployeeTempAssignment
from empora.workflow import service as wf
from tests.support.sql import execute, one

from .conftest import PDF_DATA_URL
from .test_api_relations import Api


def _inst(object_type: str, object_id: str) -> str:
    r = one('SELECT id FROM workflow_instance WHERE object_type = %s AND object_id = %s', [object_type, object_id])
    assert r, f'no {object_type} approval for {object_id}'
    return str(r['id'])


def test_the_form_filters_and_download(world):
    from empora.files.service import upload
    w = world
    t = npt_today().isoformat()
    ram, sita = str(w.ram_e.id), str(w.sita_e.id)
    f = upload(w.hr, {'purpose': 'career_event', 'filename': 'letter.pdf', 'dataUrl': PDF_DATA_URL})
    r = Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'acting', 'designation': 'Head of Operations',
                                        'startDate': t, 'endDate': t, 'reason': 'Head on leave', 'jobLevel': 'Officer',
                                        'letterNo': 'HR/77', 'fileId': f['id']})
    assert r.status_code == 201 and set(r.json()) == {'id'}
    aid = r.json()['id']
    d = Api(w.hr).post('/assignments', {'employeeId': sita, 'kind': 'deputation', 'branchId': w.branch, 'startDate': t,
                                        'endDate': t, 'commuteDays': 12})
    assert d.status_code == 201
    rows = {x['id']: x for x in Api(w.hr).get('/assignments').json()['assignments']}
    a = rows[aid]
    assert (a['reason'], a['job_level'], a['letter_no'], a['file']['filename']) == ('Head on leave', 'Officer', 'HR/77', 'letter.pdf')
    assert a['end_request'] is None and rows[d.json()['id']]['commute_days'] == 12
    # The career timeline keeps the reason, level and letter.
    ev = CareerEvent.objects.filter(employee_id=ram, kind='acting').values('details').first()
    assert ev['details']['jobLevel'] == 'Officer' and ev['details']['letterNumber'] == 'HR/77'
    # RigoHR's filters.
    assert [x['id'] for x in Api(w.hr).get('/assignments', kind='acting').json()['assignments']] == [aid]
    assert [x['id'] for x in Api(w.hr).get('/assignments', level='officer').json()['assignments']] == [aid]
    assert len(Api(w.hr).get('/assignments', branchId=w.branch).json()['assignments']) == 2
    assert Api(w.hr).get('/assignments', status='pending').json()['assignments'] == []
    # The letter, for HR of this company only.
    assert Api(w.hr).get(f'/assignments/{aid}/file').status_code == 200
    assert Api(w.other_hr).get(f'/assignments/{aid}/file').status_code == 404
    assert Api(w.ram).get(f'/assignments/{aid}/file').status_code == 403
    # The download.
    got = Api(w.hr).get('/assignments.csv', kind='acting')
    assert got.status_code == 200 and got['Content-Type'].startswith('text/csv')
    table = list(csv.reader(io.StringIO(got.content.decode('utf-8-sig'))))
    assert table[0][:6] == ['EIN', 'Employee', 'Type', 'Letter', 'Acting level', 'Acting title or deputed to']
    assert table[1][2:6] == ['Acting', 'HR/77', 'Officer', 'Head of Operations'] and len(table) == 2
    assert Api(w.ram).get('/assignments.csv').status_code == 403
    # Only one waiting for approval can be changed.
    assert Api(w.hr).patch(f'/assignments/{aid}', {'reason': 'x'}).status_code == 409
    # A deputation's commute days stay within a year.
    assert Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'deputation', 'branchId': w.branch, 'startDate': t,
                                           'endDate': t, 'commuteDays': 400}).status_code == 400


def test_with_an_approval_flow_it_waits_for_approval(world):
    w = world
    t = npt_today().isoformat()
    ram = str(w.ram_e.id)
    execute("INSERT INTO workflow_definition (company_id, object_type, steps) VALUES (%s, 'acting', %s)",
            [w.co.id, '[{"kind": "role", "role": "hr"}]'])
    r = Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'acting', 'designation': 'Head of Operations',
                                        'startDate': t, 'endDate': t})
    assert r.status_code == 202 and r.json()['pending'] is True
    aid = r.json()['id']
    waiting = Api(w.hr).get('/assignments', status='pending').json()['assignments']
    assert [x['id'] for x in waiting] == [aid] and waiting[0]['workflow_instance_id']
    # Nothing is on the career timeline yet; it can be changed while it waits (not by another company).
    assert not CareerEvent.objects.filter(employee_id=ram, kind='acting').exists()
    assert Api(w.hr).patch(f'/assignments/{aid}', {'reason': 'Head on leave', 'jobLevel': 'Officer'}).json() == {'ok': True}
    assert Api(w.other_hr).patch(f'/assignments/{aid}', {'reason': 'x'}).status_code == 404
    # A second one for the same dates overlaps the one waiting.
    assert Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'acting', 'designation': 'CEO', 'startDate': t,
                                           'endDate': t}).status_code == 409
    # The maker cannot approve it; another HR user does, and it starts.
    inst = _inst('acting', aid)
    assert inst not in [i['instanceId'] for i in wf.inbox_for(w.hr)]
    assert wf.decide(w.hr2, inst, 'approve') == 'approved'
    a = EmployeeTempAssignment.objects.get(pk=aid)
    assert a.status == 'active' and a.reason == 'Head on leave' and a.job_level == 'Officer'
    assert CareerEvent.objects.filter(employee_id=ram, kind='acting').exists()
    # Ending it early waits too, then applies.
    e = Api(w.hr).post(f'/assignments/{aid}/end', {'cancel': True})
    assert e.status_code == 202 and e.json() == {'ok': True, 'pending': True}
    row = Api(w.hr).get('/assignments').json()['assignments'][0]
    assert row['status'] == 'active' and row['end_request']['cancel'] is True
    assert Api(w.hr).post(f'/assignments/{aid}/end', {}).status_code == 409
    req_id = EmployeeTempAssignment.objects.get(pk=aid).end_request['id']
    assert wf.decide(w.hr2, _inst('acting', req_id), 'approve') == 'approved'
    a.refresh_from_db()
    assert a.status == 'cancelled' and a.end_request is None

    # Declined by the approver; withdrawn by HR.
    b = Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'acting', 'designation': 'CEO', 'startDate': t, 'endDate': t})
    assert wf.decide(w.hr2, _inst('acting', b.json()['id']), 'reject', reason='Not needed') == 'rejected'
    assert EmployeeTempAssignment.objects.get(pk=b.json()['id']).status == 'declined'
    c = Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'acting', 'designation': 'CEO', 'startDate': t, 'endDate': t})
    assert Api(w.hr).post(f"/assignments/{c.json()['id']}/end", {}).json() == {'ok': True}
    assert EmployeeTempAssignment.objects.get(pk=c.json()['id']).status == 'cancelled'
    assert one("SELECT state FROM workflow_instance WHERE object_id = %s", [c.json()['id']])['state'] != 'pending'
    # A deputation has no flow here: recorded directly.
    assert Api(w.hr).post('/assignments', {'employeeId': ram, 'kind': 'deputation', 'branchId': w.branch, 'startDate': t,
                                           'endDate': t}).status_code == 201
