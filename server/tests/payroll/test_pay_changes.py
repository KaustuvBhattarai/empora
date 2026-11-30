"""
Pay change register (docs/rigo-parity/07-payroll-processing.md PP-13), as Rigo's Pay Changes: every approved change
once per changed head with the right before and after, waiting changes with their current approver, cancellation of an
approved change before its month locks (refused after, with a hint), filters, the CSV export and the payslip's "Pay
changes this month".
"""
from __future__ import annotations

import pytest

from .helpers import attendance_for, get, master_data, post

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083
P7 = (2083, 7, '2026-10-18', '2026-11-16')   # Kartik 2083


def revise(w, emp, body):
    return post(w['hr'], f'/employees/{emp}/pay/revise', body)


@pytest.fixture
def w(demo, login_as):
    hr, hr2 = login_as(['hr']), login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    w = {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'std': std, 'sita': demo['sita'], 'ram': demo['ram']}
    # A change inside Ashwin, approved before Ashwin locks.
    assert revise(w, demo['sita'], {'code': 'ALLOWANCE', 'amount': '22000.00', 'from': '2026-09-20', 'reasonCode': 'SALARY_REVISED',
                                     'note': 'review'}).status == 200
    for emp in (demo['sita'], demo['ram']):
        attendance_for(emp, P6[2], P6[3])
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    rid = post(hr.token, '/runs', {'periodId': pid}).body['id']
    for who, step in ((hr, 'compute'), (hr, 'review'), (hr2, 'approve'), (hr, 'lock')):
        assert post(who.token, f'/runs/{rid}/{step}').status == 200, step
    return w


def rows(w, **q):
    r = get(w['hr'], '/pay-changes', q)
    assert r.status == 200, r
    return r.body['rows']


def test_approved_changes_appear_once_per_head_and_can_be_cancelled_before_lock(w):
    assert revise(w, w['sita'], {'code': 'BASIC', 'amount': '45000.00', 'from': '2026-11-01', 'reasonCode': 'PROMOTION',
                                 'note': 'promoted'}).status == 200
    assert post(w['hr'], '/assignments', {'employeeId': w['ram'], 'structureVersionId': w['std'], 'from': '2026-11-01',
                                          'baseAmounts': {'BASIC': '33000.00', 'DA': '8000.00'}}).status == 201
    kartik = rows(w, period='2083-07')
    got = sorted((r['empCode'], r['code'], r['before'], r['after'], r['difference'], r['postingMonth']['label'], r['arrearsMonths'])
                 for r in kartik)
    assert got == [('E001', 'BASIC', '40000.00', '45000.00', '5000.00', 'Kartik 2083', 0),
                   ('E002', 'BASIC', '30000.00', '33000.00', '3000.00', 'Kartik 2083', 0),
                   ('E002', 'DA', '7380.00', '8000.00', '620.00', 'Kartik 2083', 0)]
    assert next(r for r in kartik if r['empCode'] == 'E001')['reason'] == 'Promotion'
    # Filters narrow the rows, and the CSV has the same ones.
    assert [r['code'] for r in rows(w, period='2083-07', code='DA')] == ['DA']
    assert len(rows(w, period='2083-07', source='individual')) == 0
    assert len(rows(w, period='2083-07', branch=w['demo']['branch_id'])) == 3
    csv = get(w['hr'], '/pay-changes', {'period': '2083-07', 'format': 'csv'})
    assert csv.headers['Content-Type'].startswith('text/csv') and len(csv.text.strip().splitlines()) == 1 + 3
    # The sheet shows every head changed with it.
    ram = next(r for r in kartik if r['empCode'] == 'E002')
    d = get(w['hr'], f"/pay-changes/{ram['id']}").body
    assert sorted(h['code'] for h in d['heads']) == ['BASIC', 'DA']
    # Cancelling Sita's raise (Kartik is not locked) takes it out.
    sita = next(r for r in kartik if r['empCode'] == 'E001')
    assert post(w['hr'], f"/pay-changes/{sita['id']}/cancel", {'reason': 'x'}).status == 400
    c = post(w['hr'], f"/pay-changes/{sita['id']}/cancel", {'reason': 'entered by mistake'})
    assert c.status == 200, c
    assert [r['empCode'] for r in rows(w, period='2083-07')] == ['E002', 'E002']
    # Ashwin is locked: its change cannot be cancelled; the hint says what to do.
    ashwin = rows(w, period='2083-06')
    assert [(r['code'], r['before'], r['after']) for r in ashwin] == [('ALLOWANCE', '20000.00', '22000.00')]
    r = post(w['hr'], f"/pay-changes/{ashwin[0]['id']}/cancel", {'reason': 'late correction'})
    assert r.status == 409 and 'record a new change back to 20000.00' in r.body['error']


def test_a_waiting_change_shows_its_approver_and_the_payslip_lists_the_months_changes(w):
    # Backdated into locked Ashwin: it waits for another HR user.
    r = revise(w, w['ram'], {'code': 'DA', 'amount': '7500.00', 'from': '2026-10-01', 'reasonCode': 'SALARY_REVISED', 'note': 'late'})
    assert r.status == 202 and r.body['pending'], r
    waiting = rows(w, state='pending')
    assert [(x['empCode'], x['code'], x['before'], x['after'], x['arrearsMonths']) for x in waiting] == [
        ('E002', 'DA', '7380.00', '7500.00', 1)]
    assert waiting[0]['waitingOn'] and waiting[0]['state'] == 'pending'
    assert rows(w, state='requested')[0]['requestId'] == waiting[0]['requestId']
    assert rows(w, state='rejected') == []
    # Kartik's payslip lists the month's changes.
    assert revise(w, w['sita'], {'code': 'BASIC', 'amount': '41000.00', 'from': '2026-11-01', 'reasonCode': 'INCREMENT',
                                 'note': 'grade step'}).status == 200
    for emp in (w['sita'], w['ram']):
        attendance_for(emp, P7[2], P7[3])
    pid = post(w['hr'], '/periods', {'bsYear': P7[0], 'bsMonth': P7[1]}).body['period']['id']
    rid = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    # Ram's change still waits and covers Kartik too: a pre-flight blocker until decided, or overridden with a reason.
    blocked = post(w['hr'], f'/runs/{rid}/compute')
    assert blocked.status == 409 and 'pay_changes_pending' in str(blocked.body)
    assert post(w['hr'], f'/runs/{rid}/compute', {'overrideReason': "Ram's review is decided next month"}).status == 200
    slip = next(s for s in get(w['hr'], f'/runs/{rid}').body['payslips'] if s['employee_id'] == w['sita'])
    d = get(w['hr'], f"/payslips/{slip['id']}").body
    assert [(c['code'], c['before'], c['after']) for c in d['payChanges']] == [('BASIC', '40000.00', '41000.00')]
