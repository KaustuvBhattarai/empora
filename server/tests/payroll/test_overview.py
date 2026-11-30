"""
Payroll overview (docs/rigo-parity/07-payroll-processing.md PP-6), as Rigo's Payroll Management dashboard: each count is
the number of rows on the page its link opens.
"""
from __future__ import annotations

import pytest

from empora.payroll import pay_changes

from .helpers import attendance_for, get, master_data, post
from tests.punch.api import get as api_get
from tests.support.sql import execute

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083


@pytest.fixture
def w(demo, login_as):
    hr, hr2 = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    # A raise for Sita inside Ashwin; Ram joined inside it.
    assert post(hr.token, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-10-01',
                                           'baseAmounts': {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'}}).status == 201
    execute('UPDATE employee SET join_date = %s WHERE id = %s', ['2026-09-20', demo['ram']])
    for emp in (demo['sita'], demo['ram']):
        attendance_for(emp, P6[2], P6[3])
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    rid = post(hr.token, '/runs', {'periodId': pid}).body['id']
    for who, step in ((hr, 'compute'), (hr, 'review'), (hr2, 'approve'), (hr, 'lock')):
        assert post(who.token, f'/runs/{rid}/{step}').status == 200, step
    emp = login_as(['employee'], employee_id=demo['ram'])
    return {'demo': demo, 'hr': hr.token, 'emp': emp.token, 'run': rid}


def test_the_overview_counts_match_the_pages_they_open(w):
    demo = w['demo']
    assert post(w['hr'], '/pay-stops', {'employeeId': demo['sita'], 'category': 'suspension', 'reason': 'Inquiry',
                                        'from': '2026-11-20'}).status == 201
    o = get(w['hr'], '/overview')
    assert o.status == 200, o
    c = o.body['current']
    assert (c['label'], c['run']['id'], c['run']['status'], c['canStartNext'], c['next']['label']) == (
        'Ashwin 2083', w['run'], 'locked', True, 'Kartik 2083')
    # Changes: Sita's raise (one head) and Ram's joining.
    ch = o.body['changes']
    rows = pay_changes.approved_rows(demo['company_id'], from_=P6[2], to=P6[3])
    assert ch['payChanges']['count'] == len(rows) == 1
    assert (rows[0]['code'], rows[0]['before'], rows[0]['after'], rows[0]['postingMonth']['label']) == ('BASIC', '40000.00', '45000.00',
                                                                                                         'Ashwin 2083')
    assert [p['empCode'] for p in ch['joiners']] == ['E002'] and ch['leavers'] == []
    # Attendance check: the same numbers as the issues page for the period.
    att = api_get(w['hr'], '/attendance-tools/issues', {'from': P6[2], 'to': P6[3]}).body['summary']
    assert {k: o.body['attendance'][k] for k in att} == att
    # Alerts: the stops in force today, as the Stopped view counts them.
    assert o.body['alerts']['stopped']['count'] == get(w['hr'], '/pay-stops').body['activeNow'] == 1
    assert o.body['alerts']['held']['count'] == 0
    assert {r['type']: r['count'] for r in o.body['employeeRequests']}['leave_request'] == 0
    assert get(w['emp'], '/overview').status == 403
