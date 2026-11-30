"""
AT-4: RigoHR's Salary Attendance. The cut-off ("Check for ABS / UPL till") locks attendance up to a day; later days are
paid as worked and carried, and the next regular run deducts their loss of pay as the previous period's. One employee
can be re-opened while the run is not locked. Bhadra 2083 is 2026-08-17 to 2026-09-16 (31 days); Ashwin follows.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from empora.attendance.service import is_attendance_locked, recompute_day

from .helpers import attendance_for, execute, get, master_data, one, post

P5 = (2083, 5, '2026-08-17', '2026-09-16')
P6 = (2083, 6, '2026-09-17', '2026-10-17')
CUTOFF = '2026-09-10'
AFTER = '2026-09-14'       # a Monday after the cut-off
BEFORE = '2026-09-01'      # a Tuesday before it


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    pid = post(hr.token, '/periods', {'bsYear': P5[0], 'bsMonth': P5[1]}).body['period']['id']
    # Sita is absent after the cut-off, Ram before it.
    attendance_for(demo['sita'], P5[2], P5[3], absent=(AFTER,), locked=False)
    attendance_for(demo['ram'], P5[2], P5[3], absent=(BEFORE,), locked=False)
    run = post(hr.token, '/runs', {'periodId': pid}).body['id']
    return {'demo': demo, 'hr': hr.token, 'pid': pid, 'run': run}


def close(w, run_id):
    """Compute (when not yet), review, approve and lock a run: months close in order (PP-2), so the next month's
    regular run starts once this one is locked."""
    if not one('SELECT computed_at FROM payroll_run WHERE id = %s', [run_id])['computed_at']:
        assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    assert post(w['hr'], f'/runs/{run_id}/review', {}).status == 200
    assert post(w['hr'], f'/runs/{run_id}/approve').status == 200
    assert post(w['hr'], f'/runs/{run_id}/lock').status == 200


def _locked(emp, d):
    return one('SELECT locked_at FROM attendance_day WHERE employee_id = %s AND local_date = %s ORDER BY version DESC LIMIT 1',
               [emp, d])['locked_at'] is not None


def _slip(w, run_id, emp):
    s = next(x for x in get(w['hr'], f'/runs/{run_id}').body['payslips'] if x['employee_id'] == emp)
    return get(w['hr'], f"/payslips/{s['id']}").body['payslip']


def _snap(run_id, emp):
    return one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run_id, emp])['inputs_snapshot']


def _grid(w, run_id=None):
    return {r['emp_code']: r for r in get(w['hr'], f"/runs/{run_id or w['run']}/attendance-grid").body['rows']}


def test_the_cut_off_locks_up_to_it_and_carries_the_rest(w):
    demo = w['demo']
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': '2026-09-30'}).status == 400   # not in the period
    lock = post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF})
    assert lock.status == 200 and lock.body['cutoff'] == CUTOFF and lock.body['carried'] == 12     # 6 days x 2 people
    assert _locked(demo['sita'], CUTOFF) and not _locked(demo['sita'], AFTER)
    # The days after the cut-off stay open for corrections; the days before are frozen.
    assert not is_attendance_locked(demo['sita'], AFTER) and is_attendance_locked(demo['sita'], CUTOFF)
    assert one('SELECT count(*) AS n FROM attendance_carry WHERE from_period_id = %s', [w['pid']])['n'] == 12

    assert post(w['hr'], f"/runs/{w['run']}/preflight").body['ok']
    assert post(w['hr'], f"/runs/{w['run']}/compute").status == 200
    sita, ram = _slip(w, w['run'], demo['sita']), _slip(w, w['run'], demo['ram'])
    assert (sita['paid_days'], sita['lop_days']) == ('31.00', '0.00')            # the absence after the cut-off is paid
    assert (ram['paid_days'], ram['lop_days']) == ('30.00', '1.00')
    assert AFTER in _snap(w['run'], demo['sita'])['carry']['carriedOut']

    # Grid totals equal the run's paid and loss-of-pay days; carried days are marked.
    g = _grid(w)
    for code, slip in (('E001', sita), ('E002', ram)):
        assert Decimal(g[code]['paid_days']) == Decimal(slip['paid_days']) and Decimal(g[code]['lop_days']) == Decimal(slip['lop_days'])
    assert g['E001']['days'][AFTER] == {'code': 'ABS', 'carried': True} and g['E001']['absent'] == '0'
    assert g['E002']['days'][BEFORE] == {'code': 'ABS', 'carried': False} and g['E002']['absent'] == '1'
    assert g['E001']['status'] == 'locked' and AFTER in g['E001']['carried']
    csv = get(w['hr'], f"/runs/{w['run']}/attendance-grid", {'format': 'csv'})
    assert csv.status == 200


def test_an_absence_after_the_cut_off_is_deducted_by_the_next_run(w):
    demo = w['demo']
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF}).status == 200
    close(w, w['run'])
    pid6 = post(w['hr'], '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    attendance_for(demo['sita'], P6[2], P6[3], locked=False)
    attendance_for(demo['ram'], P6[2], P6[3], locked=False)
    run6 = post(w['hr'], '/runs', {'periodId': pid6}).body['id']
    lock = post(w['hr'], f'/runs/{run6}/lock-attendance')
    assert lock.status == 200 and lock.body['previousSettled'] == 12 and lock.body['cutoff'] == P6[3]
    assert _locked(demo['sita'], AFTER)                                         # the carried day is locked by this run
    assert post(w['hr'], f'/runs/{run6}/compute').status == 200
    sita = _slip(w, run6, demo['sita'])
    assert sita['lop_days'] == '1.00' and _snap(run6, demo['sita'])['carry']['previousDates'][0] == '2026-09-11'
    assert any(e['code'] == 'LOP_PREV' and AFTER in e['text'] for e in sita['explain'])
    assert _slip(w, run6, demo['ram'])['lop_days'] == '0.00'
    assert one('SELECT count(*) AS n FROM attendance_carry WHERE settled_run_id = %s', [run6])['n'] == 12


def test_reopening_one_employee(w):
    demo = w['demo']
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF}).status == 200
    assert post(w['hr'], f"/runs/{w['run']}/compute").status == 200
    url = f"/runs/{w['run']}/attendance/{demo['sita']}/reopen"
    assert post(w['hr'], url, {'reason': 'x'}).status == 400
    r = post(w['hr'], url, {'reason': 'Approved time request for 1 Sep'})
    assert r.status == 200 and r.body['unlocked'] == 25                          # 17 Aug to 10 Sep
    assert post(w['hr'], url, {'reason': 'Again'}).status == 409
    # Sita's days can change again (an approved time request recalculates them); Ram's stay frozen.
    assert not is_attendance_locked(demo['sita'], BEFORE) and is_attendance_locked(demo['ram'], BEFORE)
    assert recompute_day(demo['sita'], BEFORE).locked is False
    assert 'attendance_reopened' in _slip(w, w['run'], demo['sita'])['flags']
    assert one("""SELECT count(*)::int AS n FROM audit_log WHERE action = 'reopen_attendance' AND row_id = %s""", [w['run']])['n'] == 1
    assert _grid(w)['E001']['status'] == 'reopened'
    # Locking attendance again locks her up to the cut-off.
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF}).status == 200
    assert _locked(demo['sita'], BEFORE) and _grid(w)['E001']['status'] == 'locked'


def test_a_locked_or_approved_run_refuses_reopening(w):
    demo = w['demo']
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF}).status == 200
    execute("UPDATE payroll_run SET status = 'approved' WHERE id = %s", [w['run']])
    r = post(w['hr'], f"/runs/{w['run']}/attendance/{demo['sita']}/reopen", {'reason': 'Late correction'})
    assert r.status == 409 and 're-open the pay run first' in r.body['error']
    execute("UPDATE payroll_run SET status = 'locked', locked_at = now() WHERE id = %s", [w['run']])
    r = post(w['hr'], f"/runs/{w['run']}/attendance/{demo['sita']}/reopen", {'reason': 'Late correction'})
    assert r.status == 409 and 'locked' in r.body['error']


def test_without_a_cut_off_the_whole_period_locks_as_before(w):
    lock = post(w['hr'], f"/runs/{w['run']}/lock-attendance")
    assert lock.status == 200 and lock.body['locked'] == 62 and lock.body['carried'] == 0 and lock.body['cutoff'] == P5[3]
    assert _locked(w['demo']['sita'], AFTER)

