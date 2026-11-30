"""
Profile change requests and the company-wide change history (EV-8), as RigoHR's Data Change Request: General and
Critical (bank, ID and HR changes), filters by date, employee, section, action and initiated by, paging past the old
300-row cap, and every recorded change of every employee with a CSV.
"""
import csv
import io
from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from empora.db.models import AuditLog, ProfileChangeRequest
from empora.people import service as ppl
from empora.people.history import change, record_field_changes
from empora.workflow import services as wf
from tests.people.conftest import Api, build_world
from tests.support.sql import one
from tests.web.factories import set_safeguards

REQ = '/people/change-requests'
HIST = '/people/field-history'


def plus(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


@pytest.fixture
def w(db):
    w = build_world(join_days_ago=400)
    w.designation = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'SUP', 'Supervisor') RETURNING id",
                            [w.company.id])['id'])
    return w


def _requests(w):
    """Sita asks for a phone (general, self, add) and a bank account (critical, self); HR raises Ram's promotion
    (critical, admin); Peer's phone is approved."""
    phone = ppl.request_change(w.sita, {'section': 'contact', 'value': {'personalPhone': '+977 9800000001'}})
    bank = ppl.request_change(w.sita, {'section': 'bank', 'value': {'bankCode': 'NABIL', 'bankAccount': '0123456789012'}})
    peer = ppl.request_change(w.peer, {'section': 'contact', 'value': {'personalPhone': '+977 9800000002'}})
    inst = one('SELECT id FROM workflow_instance WHERE object_id = %s', [peer['id']])['id']
    assert wf.decide(w.hr, inst, 'approve') == 'approved'
    set_safeguards(w.company, maker_checker=True)
    r = Api(w.hr).post(f'/people/{w.ram_id}/career', {'kind': 'promotion', 'effectiveDate': plus(0),
                                                      'details': {'designationId': w.designation}, 'reason': 'Good year'})
    assert r.status_code == 202, r.content
    career = r.json()['requestId'] if 'requestId' in r.json() else r.json()['request']['id']
    return {'phone': phone['id'], 'bank': bank['id'], 'peer': peer['id'], 'career': career}


def _ids(api, **q):
    return {x['id'] for x in api.get(REQ, **q).json()['requests']}


def test_requests_by_view_status_and_filters(w):
    r = _requests(w)
    hr = Api(w.hr)
    d = hr.get(REQ, view='general').json()
    assert {x['id'] for x in d['requests']} == {r['phone']}
    assert d['counts'] == {'general': 1, 'critical': 2} and d['statuses']['pending'] == 1 and d['statuses']['approved'] == 1
    assert d['total'] == 1 and d['page'] == 1 and {'value': 'contact', 'label': 'Contact and address'} in d['sections']
    row = d['requests'][0]
    assert (row['action'], row['initiatedBy'], row['critical']) == ('add', 'self', False)
    assert row['employee_name'] == 'Sita Sharma' and row['instance_id']
    crit = hr.get(REQ, view='critical').json()['requests']
    assert {x['id'] for x in crit} == {r['bank'], r['career']}
    assert next(x for x in crit if x['id'] == r['career'])['initiatedBy'] == 'admin'
    assert _ids(hr) == {r['phone'], r['bank'], r['career']}                         # no view: both, pending by default
    assert _ids(hr, initiatedBy='admin') == {r['career']}
    assert _ids(hr, initiatedBy='self') == {r['phone'], r['bank']}
    assert _ids(hr, action='add', section='contact') == {r['phone']}
    assert _ids(hr, employeeId=w.ram_id) == {r['career']}
    assert _ids(hr, section='bank') == {r['bank']}
    assert _ids(hr, **{'from': plus(1)}) == set() and _ids(hr, **{'from': plus(0), 'to': plus(0)}) == _ids(hr)
    assert _ids(hr, status='approved') == {r['peer']}
    assert _ids(hr, status='all', view='general') == {r['phone'], r['peer']}
    assert hr.get(REQ, view='nope').status_code == 400
    assert Api(w.sita).get(REQ).status_code == 403
    assert Api(w.foreign_hr).get(REQ).json()['requests'] == []


def test_more_than_300_requests_page(w):
    ProfileChangeRequest.objects.bulk_create([
        ProfileChangeRequest(company_id=w.company.id, employee_id=w.peer_id, requested_by_id=w.peer.id, section='skills',
                             payload_enc=b'', summary={'changes': [{'field': 'skills', 'label': 'Skills', 'from': None, 'to': f'S{i}'}]})
        for i in range(320)])
    hr = Api(w.hr)
    d = hr.get(REQ, pageSize=100, page=4).json()
    assert d['total'] == 320 and len(d['requests']) == 20
    seen = set()
    for page in range(1, 5):
        seen |= {x['id'] for x in hr.get(REQ, pageSize=100, page=page).json()['requests']}
    assert len(seen) == 320


def test_change_history_of_every_employee(w):
    r = _requests(w)
    cid = str(w.company.id)
    record_field_changes(company_id=cid, employee_id=w.sita_id, source='hr_edit', actor_id=w.hr.id,
                         changes=[change('bank_account_last4', 'Bank account', '1234', '5678'),
                                  change('work_location', 'Work location', 'Kathmandu', None)])
    record_field_changes(company_id=cid, employee_id=w.ram_id, source='career_event', actor_id=w.hr.id,
                         changes=[change('designation', 'Designation', None, 'Supervisor')])
    hr = Api(w.hr)
    d = hr.get(HIST).json()
    rows = d['history']
    peer = [x for x in rows if x['employeeId'] == w.peer_id]
    assert peer and all((x['section'], x['initiatedBy'], x['action']) == ('contact', 'self', 'add') for x in peer)
    assert peer[0]['sectionLabel'] == 'Contact and address' and peer[0]['changedBy']
    bank = next(x for x in rows if x['field'] == 'Bank account')
    assert (bank['section'], bank['action'], bank['initiatedBy'], bank['from'], bank['to']) == ('bank', 'edit', 'admin', '1234', '5678')
    assert next(x for x in rows if x['field'] == 'Work location')['action'] == 'delete'
    assert next(x for x in rows if x['field'] == 'Designation')['section'] == 'career'
    assert d['counts']['critical'] == 2 and d['counts']['general'] == len(rows) - 2
    crit = hr.get(HIST, view='critical').json()['history']
    assert {x['field'] for x in crit} == {'Bank account', 'Designation'}
    assert {x['employeeId'] for x in hr.get(HIST, initiatedBy='self').json()['history']} == {w.peer_id}
    assert {x['field'] for x in hr.get(HIST, action='delete').json()['history']} == {'Work location'}
    assert {x['employeeId'] for x in hr.get(HIST, section='contact').json()['history']} == {w.peer_id}
    assert {x['employeeId'] for x in hr.get(HIST, employeeId=w.ram_id).json()['history']} == {w.ram_id}
    assert hr.get(HIST, **{'from': plus(1)}).json()['total'] == 0
    p = hr.get(HIST, pageSize=1, page=2).json()
    assert p['total'] == len(rows) and len(p['history']) == 1

    c = hr.get(f'{HIST}.csv', view='critical')
    assert c.status_code == 200 and 'change-history-critical' in c['Content-Disposition']
    table = list(csv.reader(io.StringIO(c.content.decode('utf-8-sig'))))
    # The date in BS and in AD, as every table download writes a date (reports/csv.py dual_dates).
    assert table[0] == ['Date (BS)', 'Date (AD)', 'Time', 'Employee code', 'Employee', 'Section', 'Information', 'Before', 'After',
                        'Action', 'Changed by', 'Self or Admin']
    assert len(table) == 3 and {t[6] for t in table[1:]} == {'Bank account', 'Designation'}
    assert AuditLog.objects.filter(action='export', table_name='employee_field_history').exists()
    assert Api(w.sita).get(HIST).status_code == 403
    assert Api(w.foreign_hr).get(HIST).json()['history'] == []
    assert r['career']
