"""LV-9 to LV-14: HR assigns leave (approved at once), editing an approved request, compensatory leave claims, the
current balances grid and the leave ledger reports, the workday summary and the 5 MB leave document."""
from __future__ import annotations

import csv
import io
from decimal import Decimal

import pytest

from engines.bs_calendar import ad_to_bs
from empora.core.errors import BadRequestError
from empora.db.models import LeaveLedger, LeaveRequest
from empora.files import store
from empora.files.service import max_bytes_for
from tests.support.sql import execute, one, rows

from .helpers import attendance, instance_of, world  # noqa: F401 (fixture)

L = '/api/v1/leave'
DAY = '2026-09-21'


def _give(w, code='HOME', days=10, emp=None, on='2026-09-01'):
    r = w.hr.post(f'{L}/adjust', {'employeeId': emp or w.demo['sita'], 'leaveTypeId': w.t(code), 'deltaDays': days,
                                  'reason': 'opening balance', 'kind': 'allocation', 'effectiveDate': on})
    assert r.status_code == 201, r.json()


def _balance(emp, type_id) -> Decimal:
    return Decimal(str(one('SELECT COALESCE(SUM(delta_days), 0) AS n FROM leave_ledger WHERE employee_id = %s AND leave_type_id = %s',
                           [emp, type_id])['n']))


def _assign(w, **kw):
    body = {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY, 'reason': 'assigned by HR'}
    return w.hr.post(f'{L}/requests/assign', {**body, **kw})


# ---------------------------------------------------------------- LV-9 assign leave

def test_assign_approves_at_once_with_hr_as_the_decider(world):
    w = world
    _give(w)
    r = _assign(w)
    assert r.status_code == 201, r.json()
    lr = one('SELECT status, assigned, kind, decided_at, workflow_instance_id FROM leave_request WHERE id = %s', [r.json()['id']])
    assert lr['status'] == 'approved' and lr['assigned'] and lr['kind'] == 'take' and lr['decided_at']
    assert _balance(w.demo['sita'], w.t('HOME')) == Decimal('9')
    act = one('SELECT decision, reason, signature FROM approval_action WHERE instance_id = %s', [lr['workflow_instance_id']])
    assert act['decision'] == 'approve' and act['reason'] == 'assigned by HR' and act['signature']
    inst = one('SELECT state FROM workflow_instance WHERE id = %s', [lr['workflow_instance_id']])
    assert inst['state'] == 'approved'


def test_assign_send_for_approval_follows_the_chain(world):
    w = world
    _give(w)
    r = _assign(w, approveNow=False)
    assert r.status_code == 201, r.json()
    lr = one('SELECT status, assigned FROM leave_request WHERE id = %s', [r.json()['id']])
    assert lr['status'] == 'pending' and not lr['assigned']
    assert _balance(w.demo['sita'], w.t('HOME')) == Decimal('10')
    assert w.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {}).json()['state'] == 'approved'
    assert _balance(w.demo['sita'], w.t('HOME')) == Decimal('9')


def test_assign_needs_hr_and_a_reason_and_refuses_a_locked_month(world):
    w = world
    _give(w)
    assert w.sita.post(f'{L}/requests/assign', {'employeeId': w.demo['ram'], 'leaveTypeId': w.t('HOME'), 'from': DAY, 'to': DAY,
                                                 'reason': 'x'}).status_code == 403
    assert _assign(w, reason='').status_code == 400
    attendance(w.demo['sita'], DAY, 'Absent', locked=True)
    r = _assign(w)
    assert r.status_code == 409, r.json()
    assert one('SELECT count(*) AS n FROM leave_request')['n'] == 0


def test_a_five_megabyte_document_is_taken_for_leave_only():
    gif = b'GIF89a' + b'\x00' * (4_500_000)
    assert store.check_file('image/gif', gif, max_bytes=max_bytes_for('leave_certificate')).mime == 'image/gif'
    with pytest.raises(BadRequestError, match='too large'):
        store.check_file('image/gif', gif)                       # any other purpose keeps 4 MB
    with pytest.raises(BadRequestError, match='too large'):
        store.check_file('image/gif', b'GIF89a' + b'\x00' * 6_000_000, max_bytes=5 * 1024 * 1024)


# ---------------------------------------------------------------- LV-10 edit an approved request

def test_edit_replaces_an_approved_request_in_one_step(world):
    w = world
    _give(w)
    old = _assign(w).json()['id']
    assert _balance(w.demo['sita'], w.t('HOME')) == Decimal('9')
    r = w.hr.post(f'{L}/requests/{old}/edit', {'from': '2026-09-22', 'to': '2026-09-22', 'reason': 'wrong day'})
    assert r.status_code == 201, r.json()
    new = r.json()['id']
    assert one('SELECT status FROM leave_request WHERE id = %s', [old])['status'] == 'cancelled'
    n = one('SELECT status, replaces_id, assigned, from_date::text AS d FROM leave_request WHERE id = %s', [new])
    assert n['status'] == 'approved' and str(n['replaces_id']) == old and n['d'] == '2026-09-22'
    assert _balance(w.demo['sita'], w.t('HOME')) == Decimal('9')            # one day out, not two
    active = rows("SELECT id FROM leave_request WHERE employee_id = %s AND status = 'approved'", [w.demo['sita']])
    assert len(active) == 1
    # A pending request cannot be edited; HR cancels it and files again.
    pending = _assign(w, approveNow=False, **{'from': '2026-09-24', 'to': '2026-09-24'}).json()['id']
    assert w.hr.post(f'{L}/requests/{pending}/edit', {'from': '2026-09-25', 'to': '2026-09-25', 'reason': 'x'}).status_code == 409


def test_edit_is_closed_after_the_window(world):
    w = world
    _give(w)
    old = _assign(w).json()['id']
    execute("UPDATE leave_request SET to_date = '2020-01-01', from_date = '2020-01-01' WHERE id = %s", [old])
    r = w.hr.post(f'{L}/requests/{old}/edit', {'from': '2026-09-22', 'to': '2026-09-22', 'reason': 'late'})
    assert r.status_code == 409


# ---------------------------------------------------------------- LV-11 compensatory leave

def _claim(w, day='2026-09-19', half=None, emp=None, api=None, reason='worked the Saturday'):
    body = {'leaveTypeId': w.t('SUBSTITUTE'), 'from': day, 'to': day, 'reason': reason, 'kind': 'add',
            **({'halfDay': half} if half else {})}
    if emp:
        body['employeeId'] = emp
    return (api or w.sita).post(f'{L}/requests', body)


def _comp(w):
    return _balance(w.demo['sita'], w.t('SUBSTITUTE'))


def test_a_full_day_worked_credits_one_day_after_approval_and_a_half_day_half(world):
    w = world
    attendance(w.demo['sita'], '2026-09-19', 'Present')
    attendance(w.demo['sita'], '2026-09-26', 'Present')
    r = _claim(w)
    assert r.status_code == 201, r.json()
    assert r.json()['days'] == 1
    assert _comp(w) == 0                                      # nothing until it is approved
    assert one('SELECT kind, status FROM leave_request WHERE id = %s', [r.json()['id']]) == {'kind': 'add', 'status': 'pending'}
    assert w.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {}).json()['state'] == 'approved'
    assert _comp(w) == 1
    half = _claim(w, '2026-09-26', half='first_half')
    assert half.status_code == 201, half.json()
    w.ram.post(f"/api/v1/workflow/{instance_of(half.json()['id'])}/approve", {})
    assert _comp(w) == Decimal('1.5')
    row = one("SELECT reason, ref_type FROM leave_ledger WHERE employee_id = %s AND reason = 'comp_off' LIMIT 1", [w.demo['sita']])
    assert row['ref_type'] == 'leave_claim'


def test_a_claim_is_not_leave_on_the_day(world):
    w = world
    attendance(w.demo['sita'], '2026-09-19', 'Present')
    r = _claim(w)
    w.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {})
    assert LeaveRequest.objects.filter(employee_id=w.demo['sita']).count() == 0
    assert LeaveRequest.all_kinds.filter(employee_id=w.demo['sita']).count() == 1
    # The list HR reads shows it with its kind.
    lst = w.hr.get(f'{L}/requests', {'scope': 'all', 'page': 1, 'stage': 'approved'}).json()['requests']
    assert [x['kind'] for x in lst] == ['add']
    # The person's data export still has the claim.
    from empora.devices.biometrics import _requests
    assert len([x for x in _requests(w.demo['sita']) if x['kind'] == 'leave']) == 1


def test_the_monthly_cap_the_per_request_limit_and_attendance_are_enforced(world):
    w = world
    for d in ('2026-09-19', '2026-09-20', '2026-09-26'):
        attendance(w.demo['sita'], d, 'Present')
    assert w.hr.patch(f"{L}/types/{w.t('SUBSTITUTE')}", {'compMonthlyCap': 1.5, 'compMaxPerRequest': 1}).status_code == 200
    assert _claim(w, '2026-09-19').status_code == 201
    assert _claim(w, '2026-09-19').status_code == 409          # the same day twice
    assert _claim(w, '2026-09-20').status_code == 400          # 2 > 1.5 in the month
    assert _claim(w, '2026-09-26', half='first_half').status_code == 201   # 1.5 fits
    # No attendance, no claim, unless the type allows it.
    assert _claim(w, '2026-10-05').status_code == 400
    assert w.hr.patch(f"{L}/types/{w.t('SUBSTITUTE')}", {'compWithoutAttendance': True, 'compMonthlyCap': None}).status_code == 200
    assert _claim(w, '2026-10-05').status_code == 201
    bad = w.sita.post(f'{L}/requests', {'leaveTypeId': w.t('HOME'), 'from': '2026-09-19', 'to': '2026-09-19', 'reason': 'x', 'kind': 'add'})
    assert bad.status_code == 400                               # only compensatory leave is added for days worked


def test_cancelling_an_approved_claim_takes_the_days_back_unless_used(world):
    w = world
    attendance(w.demo['sita'], '2026-09-19', 'Present')
    r = _claim(w)
    w.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {})
    assert _comp(w) == 1
    assert w.hr.post(f"{L}/requests/{r.json()['id']}/cancel", {'reason': 'mistake'}).status_code == 200
    assert _comp(w) == 0
    # A claim whose days were already taken cannot be cancelled.
    attendance(w.demo['sita'], '2026-09-20', 'Present')
    r2 = _claim(w, '2026-09-20')
    w.ram.post(f"/api/v1/workflow/{instance_of(r2.json()['id'])}/approve", {})
    LeaveLedger.objects.create(employee_id=w.demo['sita'], leave_type_id=w.t('SUBSTITUTE'), effective_date='2026-10-01',
                               delta_days=Decimal('-1'), reason='usage')
    assert w.hr.post(f"{L}/requests/{r2.json()['id']}/cancel", {}).status_code == 409


def test_claim_preview_gives_the_credit_or_the_reason(world):
    w = world
    attendance(w.demo['sita'], '2026-09-19', 'Present')
    ok = w.sita.get(f'{L}/preview', {'leaveTypeId': w.t('SUBSTITUTE'), 'from': '2026-09-19', 'to': '2026-09-19', 'kind': 'add'})
    assert ok.status_code == 200 and ok.json()['days'] == 1
    no = w.sita.get(f'{L}/preview', {'leaveTypeId': w.t('SUBSTITUTE'), 'from': '2026-09-23', 'to': '2026-09-23', 'kind': 'add'})
    assert no.status_code == 400
    types = w.hr.get(f'{L}/types').json()['types']
    assert {t['code'] for t in types if t['comp_claims']} == {'SUBSTITUTE'}


# ---------------------------------------------------------------- LV-12 balances page

def test_balance_grid_separates_today_from_booked_and_matches_the_ledger(world):
    w = world
    _give(w, days=10, on='2026-01-05')
    _assign(w, **{'from': '2099-01-05', 'to': '2099-01-05'})        # approved leave in the future
    g = w.hr.get(f'{L}/balances/grid', {'asOf': '2026-09-01'})
    assert g.status_code == 200, g.json()
    body = g.json()
    home = next(t for t in body['types'] if t['code'] == 'HOME')
    sita = next(r for r in body['rows'] if r['employee_id'] == w.demo['sita'])
    assert sita['c_HOME'] == 9 and sita['today_HOME'] == 10 and sita['booked_HOME'] == 1
    assert home['name']
    # The leave service and the report builder give the same balance.
    bal = w.hr.get(f'{L}/balances', {'employeeId': w.demo['sita']}).json()['balances']
    assert next(b for b in bal if b['code'] == 'HOME')['balance'] == 9
    csv_r = w.hr.get(f'{L}/balances/grid', {'format': 'csv'})
    assert csv_r.status_code == 200 and 'Emp code' in csv_r.content.decode('utf-8-sig')
    assert w.sita.get(f'{L}/balances/grid').status_code == 403


def test_year_summary_and_the_log_with_a_running_balance(world):
    w = world
    _give(w, days=10, on='2026-01-05')                             # leave year 2082/83 (before Shrawan 2083)
    _give(w, days=5, on='2026-06-01')
    _assign(w)
    ys = w.hr.get(f'{L}/balances/year', {'employeeId': w.demo['sita'], 'leaveYear': 2083}).json()
    home = next(t for t in ys['types'] if t['code'] == 'HOME')
    assert home['lastYear'] == 10 + 5 and home['taken'] == 1 and home['closing'] == 14
    assert ys['label'] == '2083/84'
    prev = w.hr.get(f'{L}/balances/year', {'employeeId': w.demo['sita'], 'leaveYear': 2082}).json()
    assert next(t for t in prev['types'] if t['code'] == 'HOME')['added'] == 15
    log = w.hr.get(f'{L}/ledger', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'page': 1}).json()
    assert log['total'] >= 3
    bal = Decimal(str(w.hr.get(f'{L}/balances', {'employeeId': w.demo['sita']}).json()['balances'][0]['balance']))
    home_bal = next(b for b in w.hr.get(f'{L}/balances', {'employeeId': w.demo['sita']}).json()['balances'] if b['code'] == 'HOME')
    assert log['ledger'][-1]['balance'] == home_bal['balance'] and bal is not None
    year_log = w.hr.get(f'{L}/ledger', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'leaveYear': 2082}).json()
    assert [r['balance'] for r in year_log['ledger']][-1] == 15


# ---------------------------------------------------------------- LV-13 ledger reports

def _report(w, name, **q):
    r = w.hr.get(f'/api/v1/reports/{name}', q)
    assert r.status_code == 200, r.content[:500]
    return r.json()


def _row(rep, code, emp_code=None):
    return next(r for r in rep['rows'] if r['leave_type'] == code and (emp_code is None or r['emp_code'] == emp_code))


def test_monthly_closing_is_the_next_months_opening_and_the_annual_closing_the_last(world):
    w = world
    _give(w, days=10, on='2026-09-20')
    w.hr.post(f'{L}/adjust', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'deltaDays': -2, 'reason': 'fix',
                              'effectiveDate': '2026-10-25'})
    _assign(w, **{'from': '2026-12-10', 'to': '2026-12-10'})
    b1, b2 = ad_to_bs('2026-09-20'), ad_to_bs('2026-10-25')
    emp = one('SELECT emp_code FROM employee WHERE id = %s', [w.demo['sita']])['emp_code']
    m1 = _row(_report(w, 'leave-monthly', bsYear=b1.year, bsMonth=b1.month), 'HOME', emp)
    m2 = _row(_report(w, 'leave-monthly', bsYear=b2.year, bsMonth=b2.month), 'HOME', emp)
    assert (m1['opening'], m1['added'], m1['closing']) == (0, 10, 10)
    assert m2['opening'] == m1['closing'] and m2['adjusted'] == -2 and m2['closing'] == 8
    b3 = ad_to_bs('2026-12-10')
    m3 = _row(_report(w, 'leave-monthly', bsYear=b3.year, bsMonth=b3.month), 'HOME', emp)
    assert m3['opening'] == m2['closing'] and m3['used'] == 1
    # The annual closing equals the last month's closing, and the last row is a total.
    rep = _report(w, 'leave-annual', leaveYear=2083)
    a = _row(rep, 'HOME', emp)
    assert a['opening'] == 0 and a['closing'] == a['carry_forward'] == 7
    assert rep['rows'][-1]['emp_code'] == 'Total' and rep['rows'][-1]['closing'] >= 7
    # Every row's closing is its opening plus the movements.
    for r in rep['rows'][:-1]:
        assert r['closing'] == pytest.approx(r['opening'] + r['added'] + r['carry'] - r['used'] + r['adjusted'] - r['lapsed'] - r['encashed'])
    csv_rows = list(csv.reader(io.StringIO(w.hr.get('/api/v1/reports/leave-annual', {'leaveYear': 2083, 'format': 'csv'}).content.decode('utf-8-sig'))))
    assert len(csv_rows) == len(rep['rows']) + 1


def test_adjustment_report_before_and_after_match_the_ledger(world):
    w = world
    _give(w, days=10, on='2026-09-20')
    w.hr.post(f'{L}/adjust', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'deltaDays': -4, 'reason': 'paid out',
                              'effectiveDate': '2026-10-25'})
    rep = _report(w, 'leave-adjustments', **{'from': '2026-10-01', 'to': '2026-10-31'})
    assert len(rep['rows']) == 1
    r = rep['rows'][0]
    assert (r['before'], r['adjusted'], r['after'], r['reason']) == (10, -4, 6, 'paid out')
    assert _report(w, 'leave-adjustments', **{'from': '2026-09-01', 'to': '2026-09-30'})['rows'][0]['before'] == 0


def test_leave_log_lists_approved_leave_and_comp_off_added(world):
    w = world
    _give(w)
    _assign(w)
    attendance(w.demo['sita'], '2026-09-19', 'Present')
    c = _claim(w)
    w.ram.post(f"/api/v1/workflow/{instance_of(c.json()['id'])}/approve", {})
    rep = _report(w, 'leave-log', **{'from': '2026-09-01', 'to': '2026-09-30'})
    assert sorted((r['leave_type'], r['tag'], r['days']) for r in rep['rows']) == [('HOME', 'Deduct', 1), ('SUBSTITUTE', 'Add', 1)]
    assert w.sita.get('/api/v1/reports/leave-log', {'from': '2026-09-01', 'to': '2026-09-30'}).status_code == 403


# ---------------------------------------------------------------- LV-14 workday summary

def test_workday_summary_categories_add_up_and_percentage_is_worked_over_total(world):
    w = world
    sita = w.demo['sita']
    plan = {'2026-09-21': 'Present', '2026-09-22': 'Present', '2026-09-23': 'Absent', '2026-09-24': 'WeeklyOff',
            '2026-09-25': 'Holiday', '2026-09-26': 'Travel', '2026-09-27': 'HalfDay', '2026-09-28': 'OnLeave'}
    for d, s in plan.items():
        attendance(sita, d, s)
    r = w.hr.get('/api/v1/reports/workday-summary', {'from': '2026-09-21', 'to': '2026-09-30', 'employeeId': sita})
    assert r.status_code == 200, r.content[:500]
    row = r.json()['rows'][0]
    parts = ('weekly_offs', 'public_holidays', 'absent', 'travel', 'worked', 'paid_leave', 'unpaid_leave', 'other')
    assert Decimal(str(row['total_days'])) == sum(Decimal(str(row[k])) for k in parts) == 10
    assert Decimal(str(row['weekly_offs'])) == 1 and Decimal(str(row['public_holidays'])) == 1
    assert Decimal(str(row['absent'])) == Decimal('1.5') and Decimal(str(row['worked'])) == Decimal('2.5')
    assert Decimal(str(row['travel'])) == 1 and Decimal(str(row['paid_leave'])) == 1
    assert Decimal(row['percentage']) == Decimal('25.0')
    lw = w.hr.get('/api/v1/reports/workday-summary', {'from': '2026-09-21', 'to': '2026-09-30', 'employeeId': sita, 'view': 'leavewise'})
    cols = [c['key'] for c in lw.json()['columns']]
    assert {f'lt_{c}' for c in ('HOME', 'SICK', 'SUBSTITUTE')} <= set(cols)
    csv_r = w.hr.get('/api/v1/reports/workday-summary', {'from': '2026-09-21', 'to': '2026-09-30', 'format': 'csv'})
    assert csv_r.status_code == 200
