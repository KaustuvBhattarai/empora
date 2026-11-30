"""
Year-end leave encashment paid through the pay run (LV-3), as RigoHR does it at HKU: the year end takes the paid days
off the balance and leaves a pending line; a regular run pays the waiting lines when HR includes them on its Inputs
step, a final settlement always pays them; Leave Encashment = days × basic ÷ 30 ("Fixed 30 days"); the lock marks
the lines paid (no second debit) and refuses a run calculated with other lines; cancelling a run gives its lines back.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from empora.db.models import AuditLog, LeaveEncashment, LeaveLedger
from empora.leave.service import ledger_balance
from empora.leave.year_end import apply_year_end

from .helpers import attendance_for, execute, get, hku_encashment, line, master_data, one, post

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083, 31 days


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00'}), (demo['ram'], {'BASIC': '30000.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2025-07-17',
                                                'baseAmounts': base}).status == 201
    cid = demo['company_id']
    hku_encashment(cid)
    home = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [cid])['id']
    # Ram ends FY 2082/83 with 100 days of annual leave: 90 carried, 10 paid.
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, '2026-03-01', 100, 'accrual')""", [demo['ram'], home])
    apply_year_end(cid, date(2026, 8, 1))
    for emp in (demo['sita'], demo['ram']):
        attendance_for(emp, P6[2], P6[3])
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    return {'demo': demo, 'cid': cid, 'hr': hr.token, 'hr2': hr2.token, 'home': home, 'period': pid,
            'sita_login': login_as(['employee'], demo['sita']).token}


def slip(w, run, emp):
    s = next(p for p in get(w['hr'], f'/runs/{run}').body['payslips'] if str(p['employee_id']) == emp)
    return {**get(w['hr'], f"/payslips/{s['id']}").body, 'id': str(s['id'])}


def regular(w):
    r = post(w['hr'], '/runs', {'periodId': w['period'], 'runType': 'regular'})
    assert r.status == 201, r
    return r.body['id']


def test_a_regular_run_pays_the_waiting_lines_only_when_hr_includes_them(w):
    ram = w['demo']['ram']
    ln = LeaveEncashment.objects.get()
    assert (str(ln.employee_id), ln.days, ln.status, ln.pay_run_id) == (ram, Decimal('10.000'), 'pending', None)
    assert ledger_balance(ram, w['home']) == 90
    run = regular(w)

    view = get(w['hr'], f'/runs/{run}/leave-encashment').body
    assert (view['applies'], view['included'], view['people'], view['days']) == (True, False, 1, '10.000')
    assert view['lines'][0]['empCode'] == 'E002' and view['lines'][0]['code'] == 'HOME'
    pf = post(w['hr'], f'/runs/{run}/preflight').body
    assert next(x for x in pf['warnings'] if x['code'] == 'leave_encashment_pending')['count'] == 1
    assert get(w['sita_login'], f'/runs/{run}/leave-encashment').status == 403

    # Not included: nothing paid, nothing held.
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    assert line(slip(w, run, ram)['lines'], 'LEAVE_ENCASH') is None
    assert LeaveEncashment.objects.get().pay_run_id is None

    # Included on a calculated run: it must be calculated again, and the lock refuses it until then.
    assert post(w['hr'], f'/runs/{run}/leave-encashment', {'include': 'yes'}).status == 400
    on = post(w['hr'], f'/runs/{run}/leave-encashment', {'include': True}).body
    assert (on['included'], on['recalculate']) == (True, True)
    assert AuditLog.objects.filter(table_name='payroll_run', action='leave_encashment', row_id=run).count() == 1
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    refused = post(w['hr'], f'/runs/{run}/lock')
    assert refused.status == 409 and 'calculate it again' in refused.body['error']
    assert post(w['hr'], f'/runs/{run}/reopen', {'reason': 'pay the year-end leave'}).status == 200
    assert post(w['hr'], f'/runs/{run}/leave-encashment', {'include': True}).body['recalculate'] is False   # no change

    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    d = slip(w, run, ram)
    assert line(d['lines'], 'LEAVE_ENCASH') == '10000.00'                  # 10 days × 30,000 ÷ 30 in a 31-day month
    assert str(LeaveEncashment.objects.get().pay_run_id) == run
    assert line(slip(w, run, w['demo']['sita'])['lines'], 'LEAVE_ENCASH') is None
    pf = post(w['hr'], f'/runs/{run}/preflight').body
    assert any(x['code'] == 'leave_encashment' for x in pf['warnings'])

    # Calculating again holds the same line once.
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    assert line(slip(w, run, ram)['lines'], 'LEAVE_ENCASH') == '10000.00'
    # A line held by the run can still be cancelled while it is open; HR does it in the leave area, not here.
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    lock = post(w['hr'], f'/runs/{run}/lock')
    assert lock.status == 200, lock
    ln = LeaveEncashment.objects.get()
    paid_slip = slip(w, run, ram)                                            # calculating again made new payslips
    assert (ln.status, str(ln.pay_run_id), str(ln.payslip_id), ln.paid_at is not None) == ('paid', run, paid_slip['id'], True)
    assert ledger_balance(ram, w['home']) == 90                             # taken off at the year end, not again
    assert LeaveLedger.objects.filter(employee_id=ram, reason='encashment').count() == 1
    a = AuditLog.objects.filter(table_name='payroll_run', action='lock', row_id=run).latest('id')
    assert a.after['yearEndEncashmentLines'] == 1

    enc = get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 6}).body
    [row] = enc['rows']
    assert (row['kind'], row['yearEnd'], row['leaveDays'], row['encashedDays'], row['amount'], row['divisor']) == (
        'year_end', '2026-07-16', '100.000', '10.000', '10000.00', 30)
    assert enc['total'] == '10000.00'


def test_the_lock_refuses_lines_that_changed_and_cancelling_the_run_gives_them_back(w):
    ram, sita = w['demo']['ram'], w['demo']['sita']
    run = regular(w)
    post(w['hr'], f'/runs/{run}/leave-encashment', {'include': True})
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    # Sita's year end is applied after the run was calculated: her new line is not in it.
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, '2026-03-01', 95.5, 'accrual')""", [sita, w['home']])
    apply_year_end(w['cid'], date(2026, 8, 1))
    assert LeaveEncashment.objects.filter(employee_id=sita).get().days == Decimal('5.500')
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    assert post(w['hr'], f'/runs/{run}/lock').status == 409
    # Ram's line is held by an approved run: the leave area cannot cancel it.
    held = LeaveEncashment.objects.get(employee_id=ram)
    from tests.leave.helpers import Api
    leave_hr = Api(w['hr'])
    assert leave_hr.post(f'/api/v1/leave/encashments/{held.pk}/cancel', {'reason': 'not this month'}).status_code == 409

    assert post(w['hr'], f'/runs/{run}/cancel', {'reason': 'recalculate next week'}).status == 200
    assert set(LeaveEncashment.objects.values_list('status', 'pay_run_id')) == {('pending', None)}
    assert leave_hr.post(f'/api/v1/leave/encashments/{held.pk}/cancel', {'reason': 'Ram keeps the days'}).status_code == 200
    assert ledger_balance(ram, w['home']) == 100


def test_a_final_settlement_always_pays_the_waiting_lines_with_the_exit_days(w):
    ram = w['demo']['ram']
    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [ram])
    fs = post(w['hr'], '/runs', {'periodId': w['period'], 'runType': 'final_settlement', 'employeeIds': [ram]}).body['id']
    view = get(w['hr'], f'/runs/{fs}/leave-encashment').body
    assert (view['included'], view['days']) == (True, '10.000')
    assert post(w['hr'], f'/runs/{fs}/leave-encashment', {'include': False}).status == 409       # not a choice here
    assert post(w['hr'], f'/runs/{fs}/compute').status == 200
    d = slip(w, fs, ram)
    assert line(d['lines'], 'LEAVE_ENCASH') == '100000.00'                # (90 on leaving + 10 from the year end) × 30,000 ÷ 30
    assert post(w['hr'], f'/runs/{fs}/review').status == 200
    assert post(w['hr2'], f'/runs/{fs}/approve').status == 200
    assert post(w['hr'], f'/runs/{fs}/lock').status == 200
    assert LeaveEncashment.objects.get().status == 'paid'
    assert ledger_balance(ram, w['home']) == 0
    enc = get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 6}).body
    got = sorted((r['kind'], r['encashedDays'], r['amount']) for r in enc['rows'])
    assert got == [('separation', '90.000', '90000.00'), ('year_end', '10.000', '10000.00')]
    assert enc['total'] == '100000.00'
    only = get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 6, 'leaveTypeId': str(w['home'])}).body
    assert sorted(r['amount'] for r in only['rows']) == ['10000.00', '90000.00']
