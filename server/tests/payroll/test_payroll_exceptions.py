"""
Payroll exceptions (audit 05 §4.6, minimum set; docs/payroll-corrections.md), one scenario per exception, through the
JSON API:

1. one settlement per exit; a settled leaver is not paid again by the regular run, nor the other way round; a
   settlement created after the exit month still pays the exit month;
2. leave encashed by a locked settlement leaves the ledger, once;
3. dated arrears: prorated by the effective date, negative when pay went down, with statutory contributions, over
   several locked months;
4. one-time inputs corrected or removed before approval; runs rejected, reopened and cancelled before lock, audited;
5. negative (reversal) lines reduce taxable pay; OT, FESTIVAL and LEAVE_ENCASH inputs are paid;
6. overtime approved late is paid by the next run and posted only when paid;
plus the audited paid/filed marks.
"""
from __future__ import annotations

import pytest
from django.test import Client

from engines.payroll.numeric import D

from empora.payroll.settlement import debit_encashment

from .helpers import attendance_for, delete, execute, get, line, master_data, one, patch, post, rows, set_policy

P5 = (2083, 5, '2026-08-17', '2026-09-16')   # Bhadra 2083, 31 days
P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083, 31 days
P7 = (2083, 7, '2026-10-18', '2026-11-16')   # Kartik 2083


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    return {'demo': demo, 'hr': hr.token, 'hr_id': hr.user_id, 'hr2': hr2.token, 'hr2_id': hr2.user_id, 'std': std}


def period(w, p) -> str:
    return post(w['hr'], '/periods', {'bsYear': p[0], 'bsMonth': p[1]}).body['period']['id']


def computed(w, body, expect_payslips=None) -> str:
    r = post(w['hr'], '/runs', body)
    assert r.status == 201, r
    c = post(w['hr'], f"/runs/{r.body['id']}/compute")
    assert c.status == 200, c
    if expect_payslips is not None:
        assert c.body['payslips'] == expect_payslips
    return r.body['id']


def locked(w, run_id):
    assert post(w['hr'], f'/runs/{run_id}/review').status == 200
    assert post(w['hr2'], f'/runs/{run_id}/approve').status == 200
    res = post(w['hr'], f'/runs/{run_id}/lock')
    assert res.status == 200, res
    return run_id


def regular(w, p, absent=()) -> str:
    """A locked regular run for the period with full attendance for both employees."""
    attendance_for(w['demo']['sita'], p[2], p[3], absent)
    attendance_for(w['demo']['ram'], p[2], p[3])
    return locked(w, computed(w, {'periodId': period(w, p)}))


def slip(w, run_id, emp) -> dict:
    s = next(x for x in get(w['hr'], f'/runs/{run_id}').body['payslips'] if x['employee_id'] == emp)
    return get(w['hr'], f"/payslips/{s['id']}").body


def leaver(w, exit_='2026-10-10'):
    execute('UPDATE employee SET exit_date = %s WHERE id = %s', [exit_, w['demo']['ram']])


# ---------------------------------------------------------------- 1. one settlement per exit

def test_settlement_after_the_locked_regular_run_pays_the_settlement_items_only(w):
    demo = w['demo']
    leaver(w)
    attendance_for(demo['sita'], P6[2], P6[3])
    attendance_for(demo['ram'], P6[2], '2026-10-10')
    reg = locked(w, computed(w, {'periodId': period(w, P6)}, expect_payslips=2))
    assert slip(w, reg, demo['ram'])['payslip']['paid_days'] == '24.00'

    home = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [demo['company_id']])['id']
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, '2026-09-20', 12, 'allocation')""", [demo['ram'], home])
    fs = post(w['hr'], '/runs', {'periodId': period(w, P6), 'runType': 'final_settlement', 'employeeIds': [demo['ram']],
                                 'noticePay': '-3000.00'})
    pf = post(w['hr'], f"/runs/{fs.body['id']}/preflight").body
    assert 'salary_paid_by_regular_run' in [x['code'] for x in pf['warnings']]
    assert post(w['hr'], f"/runs/{fs.body['id']}/compute").status == 200
    d = slip(w, fs.body['id'], demo['ram'])
    codes = [x['code'] for x in d['lines']]
    # No salary for the 24 days a second time, and no second festival allowance (the Ashwin regular run paid it);
    # the settlement items are still paid, on the monthly basic.
    assert 'BASIC' not in codes and 'DA' not in codes and 'FESTIVAL' not in codes
    assert line(slip(w, reg, demo['ram'])['lines'], 'FESTIVAL') == '7500.00'
    assert line(d['lines'], 'LEAVE_ENCASH') == '11612.90'   # 12 days x 30,000 / 31
    assert line(d['lines'], 'NOTICE_DEDUCTION') == '3000.00'
    assert d['payslip']['paid_days'] == '0.00'
    assert 'SettlementItemsOnly' in d['payslip']['flags']
    assert any(e['code'] == 'SETTLEMENT' and 'already paid' in e['text'] for e in d['payslip']['explain'])


def test_a_settled_leaver_is_left_out_of_the_regular_run(w):
    demo = w['demo']
    leaver(w)
    attendance_for(demo['sita'], P6[2], P6[3])
    attendance_for(demo['ram'], P6[2], '2026-10-10')
    pid = period(w, P6)
    # The regular run was calculated before the settlement existed: it included Ram.
    reg = computed(w, {'periodId': pid}, expect_payslips=2)
    fs = computed(w, {'periodId': pid, 'runType': 'final_settlement', 'employeeIds': [demo['ram']]}, expect_payslips=1)
    assert slip(w, fs, demo['ram'])['payslip']['paid_days'] == '24.00'
    assert line(slip(w, fs, demo['ram'])['lines'], 'BASIC') is not None
    # Locking the regular run as calculated would pay Ram twice: refused until it is calculated again.
    assert post(w['hr'], f'/runs/{reg}/review').status == 200
    assert post(w['hr2'], f'/runs/{reg}/approve').status == 200
    res = post(w['hr'], f'/runs/{reg}/lock')
    assert res.status == 409 and 'final settlement' in res.body['error']
    assert post(w['hr'], f'/runs/{reg}/reopen', {'reason': 'leave out the settled leaver'}).status == 200
    c = post(w['hr'], f'/runs/{reg}/compute')
    assert c.status == 200 and c.body['payslips'] == 1
    pf = post(w['hr'], f'/runs/{reg}/preflight').body
    assert next(x for x in pf['warnings'] if x['code'] == 'settled_leavers')['employees'] == ['E002']
    locked(w, reg)
    # The settlement still pays the salary, as no regular run paid it.
    locked(w, fs)
    assert one('SELECT count(*)::int AS n FROM payslip WHERE employee_id = %s', [demo['ram']])['n'] == 1


def test_a_settlement_in_a_later_period_pays_the_exit_month(w):
    demo = w['demo']
    leaver(w)
    attendance_for(demo['ram'], P6[2], '2026-10-10')
    period(w, P6)
    fs = post(w['hr'], '/runs', {'periodId': period(w, P7), 'runType': 'final_settlement', 'employeeIds': [demo['ram']]})
    assert fs.status == 201
    pf = post(w['hr'], f"/runs/{fs.body['id']}/preflight").body
    assert 'settles_earlier_period' in [x['code'] for x in pf['warnings']]
    c = post(w['hr'], f"/runs/{fs.body['id']}/compute")
    assert c.status == 200 and c.body['payslips'] == 1
    d = slip(w, fs.body['id'], demo['ram'])
    # 17 Sep to 10 Oct of Ashwin (31 days): 24 days of salary.
    assert d['payslip']['paid_days'] == '24.00' and d['payslip']['bs_days_in_month'] == 31
    assert line(d['lines'], 'BASIC') == '23225.81'   # 30,000 x 24/31
    assert any(e['code'] == 'SETTLEMENT' for e in d['payslip']['explain'])
    # Locking locks Ram's attendance of the days paid.
    locked(w, fs.body['id'])
    assert one("""SELECT count(*)::int AS n FROM attendance_day WHERE employee_id = %s AND local_date BETWEEN '2026-09-17' AND '2026-10-10'
                  AND locked_at IS NULL""", [demo['ram']])['n'] == 0


def test_one_settlement_per_exit(w):
    demo = w['demo']
    leaver(w)
    attendance_for(demo['ram'], P6[2], '2026-10-10')
    pid = period(w, P6)
    body = {'periodId': pid, 'runType': 'final_settlement', 'employeeIds': [demo['ram']]}
    first = post(w['hr'], '/runs', body)
    assert first.status == 201
    again = post(w['hr'], '/runs', body)
    assert again.status == 409 and 'in progress' in again.body['error']
    assert post(w['hr'], f"/runs/{first.body['id']}/cancel", {'reason': 'wrong notice amount'}).status == 200
    second = computed(w, body)
    locked(w, second)
    later = post(w['hr'], '/runs', {**body, 'periodId': period(w, P7)})
    assert later.status == 409 and 'already settled' in later.body['error']


# ---------------------------------------------------------------- 2. encashment leaves the ledger

def test_a_locked_settlement_debits_the_encashed_leave_once(w):
    demo = w['demo']
    leaver(w)
    attendance_for(demo['ram'], P6[2], '2026-10-10')
    home = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [demo['company_id']])['id']
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, '2026-09-20', 12, 'allocation')""", [demo['ram'], home])
    fs = computed(w, {'periodId': period(w, P6), 'runType': 'final_settlement', 'employeeIds': [demo['ram']]})
    d = slip(w, fs, demo['ram'])
    assert line(d['lines'], 'LEAVE_ENCASH') == '11612.90'   # 12 days x 30,000 / 31
    # Leave taken after the calculation: the pay and the ledger would disagree, so the lock is refused.
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, '2026-10-01', -1, 'adjustment')""", [demo['ram'], home])
    assert post(w['hr'], f'/runs/{fs}/review').status == 200
    assert post(w['hr2'], f'/runs/{fs}/approve').status == 200
    res = post(w['hr'], f'/runs/{fs}/lock')
    assert res.status == 409 and 'leave balance changed' in res.body['error']
    assert post(w['hr'], f'/runs/{fs}/reopen', {'reason': 'balance changed'}).status == 200
    assert post(w['hr'], f'/runs/{fs}/compute').status == 200
    assert line(slip(w, fs, demo['ram'])['lines'], 'LEAVE_ENCASH') == '10645.16'   # 11 days now
    locked(w, fs)
    enc = rows("SELECT delta_days, ref_type FROM leave_ledger WHERE employee_id = %s AND reason = 'encashment'", [demo['ram']])
    assert [(str(r['delta_days']), r['ref_type']) for r in enc] == [('-11.000', 'payslip')]
    assert one('SELECT sum(delta_days) AS s FROM leave_ledger WHERE employee_id = %s AND leave_type_id = %s', [demo['ram'], home])['s'] == 0
    assert debit_encashment(fs, None) == 0   # idempotent


# ---------------------------------------------------------------- 3. dated arrears

def _revise(w, emp, base, from_='2026-09-01'):
    # Backdated into locked pay: a second HR user approves it even with maker-checker off (SEC-C-04).
    r = post(w['hr'], '/assignments', {'employeeId': emp, 'structureVersionId': w['std'], 'from': from_, 'baseAmounts': base})
    assert r.status == 202 and r.body['backdated'] is True, r
    inst = one("SELECT id FROM workflow_instance WHERE object_type = 'profile_change' AND object_id = %s", [r.body['requestId']])['id']
    ok = Client().post(f'/api/v1/workflow/{inst}/approve', '{}', content_type='application/json',
                       HTTP_AUTHORIZATION=f"Bearer {w['hr2']}")
    assert ok.status_code == 200, ok.content


def test_arrears_follow_the_effective_date_go_negative_and_carry_contributions(w):
    demo = w['demo']
    run5 = regular(w, P5)
    # Raise for Sita and a cut for Ram, both effective 1 Sep 2026 (day 16 of Bhadra's 31 days).
    _revise(w, demo['sita'], {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'})
    _revise(w, demo['ram'], {'BASIC': '27000.00', 'DA': '7380.00'})
    ar = computed(w, {'periodId': period(w, P6), 'runType': 'arrears', 'referencesRunId': run5}, expect_payslips=2)
    sita = slip(w, ar, demo['sita'])
    # 5,000 x 16/31 = 2,580.65, not the full 5,000.
    assert line(sita['lines'], 'ARREARS') == '2580.65'
    assert line(sita['lines'], 'SSF_EE') == '284.00'      # 11% of the basic inside the arrears
    assert line(sita['lines'], 'SSF_ER') == '516.00'      # 20%
    assert any(e['code'] == 'ARREARS' and 'Bhadra 2083' in e['text'] for e in sita['payslip']['explain'])
    # A company that shows the employer's SSF inside gross, as Rigo does (PS-12): SSF Contribution 516 is an earning,
    # the SSF Deduction is 31% (800), and the run's list shows the payslip's gross; net is unchanged.
    set_policy(demo['company_id'], ssfPresentation='in_gross')
    shown = slip(w, ar, demo['sita'])
    assert [(ln['type'], ln['amount']) for ln in shown['lines'] if ln['code'] == 'SSF_ER'] == [('earning', '516.00')]
    assert [ln['amount'] for ln in shown['lines'] if ln['code'] == 'SSF_EE'] == ['800.00']
    listed = next(x for x in get(w['hr'], f'/runs/{ar}').body['payslips'] if x['employee_id'] == demo['sita'])
    assert listed['gross'] == shown['payslip']['gross'] and shown['payslip']['net'] == sita['payslip']['net']
    set_policy(demo['company_id'], ssfPresentation='employer_outside')
    ram = slip(w, ar, demo['ram'])
    # 3,000 less for 16 days: -1,548.39 recovered, and taxable pay goes down by as much.
    assert line(ram['lines'], 'ARREARS') == '-1548.39'
    assert D(ram['payslip']['taxable']) < 0
    assert 'NegativeNet' in ram['payslip']['flags']


def test_arrears_over_several_locked_months(w):
    demo = w['demo']
    run5 = regular(w, P5)
    run6 = regular(w, P6)
    _revise(w, demo['sita'], {'BASIC': '45000.00', 'ALLOWANCE': '20000.00'})
    ar = post(w['hr'], '/runs', {'periodId': period(w, P7), 'runType': 'arrears', 'referencesRunIds': [run5, run6],
                                 'employeeIds': [demo['sita']]})
    assert ar.status == 201
    assert get(w['hr'], f"/runs/{ar.body['id']}").body['run']['params']['referencesRunIds'] == [run5, run6]
    assert post(w['hr'], f"/runs/{ar.body['id']}/compute").status == 200
    d = slip(w, ar.body['id'], demo['sita'])
    # 2,580.65 for Bhadra; for Ashwin 5,000 of basic plus 5,000 more festival allowance (one month's basic, paid in
    # Ashwin, now on the raised basic).
    assert line(d['lines'], 'ARREARS') == '12580.65'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE id = %s', [d['payslip']['id']])['inputs_snapshot']
    assert [x['difference'] for x in snap['arrears']] == ['2580.65', '10000.00']
    bad = post(w['hr'], '/runs', {'periodId': period(w, P7), 'runType': 'arrears', 'referencesRunIds': [ar.body['id']]})
    assert bad.status == 400


# ---------------------------------------------------------------- 4 and 5. inputs, reversals, reject, reopen, cancel

def test_inputs_are_corrected_removed_and_paid_including_built_in_codes(w):
    demo = w['demo']
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    run = post(w['hr'], '/runs', {'periodId': period(w, P5)}).body['id']
    sita = demo['sita']
    add = post(w['hr'], f'/runs/{run}/inputs', {'inputs': [
        {'employeeId': sita, 'componentCode': 'OT', 'amount': '2000.00', 'note': 'night shift cover'},
        {'employeeId': sita, 'componentCode': 'FESTIVAL', 'amount': '1500.00'},
        {'employeeId': sita, 'componentCode': 'ARREARS', 'amount': '-700.00', 'note': 'overpaid allowance in Shrawan'},
        {'employeeId': sita, 'componentCode': 'BONUS', 'amount': '999.00'}]})
    assert add.status == 201, add
    # Only earnings marked for reversals take negative amounts.
    bad = post(w['hr'], f'/runs/{run}/inputs', {'inputs': [{'employeeId': sita, 'componentCode': 'BONUS', 'amount': '-10.00'}]})
    assert bad.status == 400 and 'does not allow negative' in bad.body['error']
    inputs = get(w['hr'], f'/runs/{run}/inputs').body['inputs']
    bonus = next(i for i in inputs if i['component_code'] == 'BONUS')
    assert patch(w['hr'], f"/runs/{run}/inputs/{bonus['id']}", {'amount': '1000.00'}).status == 200
    typo = next(i for i in inputs if i['component_code'] == 'FESTIVAL')
    assert delete(w['hr'], f"/runs/{run}/inputs/{typo['id']}").status == 200
    assert delete(w['hr'], f"/runs/{run}/inputs/{typo['id']}").status == 404
    changes = rows("SELECT before, after FROM audit_log WHERE table_name = 'payroll_run' AND row_id = %s AND action = 'inputs' ORDER BY id", [run])
    assert changes[1]['before']['input']['amount'] == '999.00' and changes[1]['after']['amount'] == '1000.00'
    assert changes[2]['after'] == {'deleted': typo['id']}

    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    d = slip(w, run, sita)
    assert line(d['lines'], 'OT') == '2000.00'            # a manual OT input is no longer dropped
    assert line(d['lines'], 'ARREARS') == '-700.00'
    assert line(d['lines'], 'FESTIVAL') is None
    # taxable = 40,000 + 20,000 + 2,000 + 1,000 - 700 + employer SSF 8,000
    assert d['payslip']['taxable'] == '70300.00'

    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    res = patch(w['hr'], f"/runs/{run}/inputs/{bonus['id']}", {'amount': '5.00'})
    assert res.status == 409 and 'reopen it first' in res.body['error']


def test_reject_reopen_and_cancel_before_lock(w):
    demo = w['demo']
    set_policy(demo['company_id'], separateApprover=True)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    pid = period(w, P5)
    run = computed(w, {'periodId': pid})
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    # The preparer cannot reject (that is the approver's call); the approver needs a reason.
    assert post(w['hr'], f'/runs/{run}/reject', {'reason': 'check the OT'}).status == 403
    assert post(w['hr2'], f'/runs/{run}/reject', {}).status == 400
    rj = post(w['hr2'], f'/runs/{run}/reject', {'reason': 'Ram OT looks high'})
    assert rj.status == 200 and rj.body['status'] == 'computed'
    assert get(w['hr'], f'/runs/{run}').body['run']['params']['rejection']['reason'] == 'Ram OT looks high'
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    assert post(w['hr2'], f'/runs/{run}/approve').status == 200
    # Reopening withdraws the approval; whoever reopened it cannot approve it again.
    ro = post(w['hr2'], f'/runs/{run}/reopen', {'reason': 'late bonus to add'})
    assert ro.status == 200
    r = get(w['hr'], f'/runs/{run}').body['run']
    assert r['status'] == 'computed' and r['approval_signature'] is None and r['checker_id'] is None
    assert post(w['hr'], f'/runs/{run}/review').status == 200
    res = post(w['hr2'], f'/runs/{run}/approve')
    assert res.status == 409 and 'nobody else can approve' in res.body['error']   # both HR users prepared it now
    # Cancelling removes the payslips; another regular run can then be created for the period.
    cx = post(w['hr'], f'/runs/{run}/cancel', {'reason': 'redo with the new structure'})
    assert cx.status == 200 and cx.body['payslipsRemoved'] == 2
    assert get(w['hr'], f'/runs/{run}').body['run']['status'] == 'cancelled'
    assert post(w['hr'], f'/runs/{run}/compute').status == 409
    actions = [x['action'] for x in rows("SELECT action FROM audit_log WHERE table_name = 'payroll_run' AND row_id = %s ORDER BY id", [run])]
    assert {'reject', 'reopen', 'cancel'} <= set(actions)
    set_policy(demo['company_id'], separateApprover=False)
    again = locked(w, computed(w, {'periodId': pid}))
    res = post(w['hr'], f'/runs/{again}/cancel', {'reason': 'too late for this'})
    assert res.status == 409 and 'supplementary or arrears' in res.body['error']
    assert post(w['hr'], f'/runs/{again}/reopen', {'reason': 'too late for this'}).status == 409


# ---------------------------------------------------------------- 6. late overtime

def _ot(emp, day, minutes=120, status='approved'):
    execute("""INSERT INTO ot_slip (employee_id, local_date, detected_min, approved_min, status, day_type)
               VALUES (%s, %s, %s, %s, %s, 'working')""", [emp, day, minutes, minutes if status != 'detected' else None, status])


def test_overtime_approved_late_is_paid_by_the_next_run(w):
    demo = w['demo']
    ram = demo['ram']
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(ram, P5[2], P5[3])
    _ot(ram, '2026-08-20')                       # approved before the calculation
    _ot(ram, '2026-08-21', status='detected')
    run5 = computed(w, {'periodId': period(w, P5)})
    execute("UPDATE ot_slip SET status = 'approved', approved_min = 180 WHERE employee_id = %s AND local_date = '2026-08-21'", [ram])
    locked(w, run5)
    st = {str(r['local_date']): r['status'] for r in rows('SELECT local_date, status FROM ot_slip WHERE employee_id = %s', [ram])}
    # Only the slip the payslip paid is posted; the one approved after the calculation waits for the next run.
    assert st == {'2026-08-20': 'posted', '2026-08-21': 'approved'}
    assert slip(w, run5, ram)['payslip']['ot_hours'] == '2.00'

    attendance_for(demo['sita'], P6[2], P6[3])
    attendance_for(ram, P6[2], P6[3])
    run6 = post(w['hr'], '/runs', {'periodId': period(w, P6)}).body['id']
    pf = post(w['hr'], f'/runs/{run6}/preflight').body
    assert next(x for x in pf['warnings'] if x['code'] == 'ot_late_approved')['employees'] == ['E002: 3.00 h']
    assert post(w['hr'], f'/runs/{run6}/compute').status == 200
    d = slip(w, run6, ram)
    assert d['payslip']['ot_hours'] == '3.00' and 'LateOvertime' in d['payslip']['flags']
    assert line(d['lines'], 'OT') == '649.00'      # 3 h x 30,000/208 x 1.5
    # A slip changed between the calculation and the lock: the run must be calculated again.
    execute("UPDATE ot_slip SET approved_min = 240 WHERE employee_id = %s AND local_date = '2026-08-21'", [ram])
    assert post(w['hr'], f'/runs/{run6}/review').status == 200
    assert post(w['hr2'], f'/runs/{run6}/approve').status == 200
    res = post(w['hr'], f'/runs/{run6}/lock')
    assert res.status == 409 and 'overtime' in res.body['error']
    assert post(w['hr'], f'/runs/{run6}/reopen', {'reason': 'overtime corrected'}).status == 200
    assert post(w['hr'], f'/runs/{run6}/compute').status == 200
    locked(w, run6)
    assert one("SELECT status FROM ot_slip WHERE employee_id = %s AND local_date = '2026-08-21'", [ram])['status'] == 'posted'


# ---------------------------------------------------------------- paid and filed marks

def test_paid_and_filed_are_audited_marks_after_lock(w):
    demo = w['demo']
    run = regular(w, P5)
    assert post(w['hr'], f'/runs/{run}/mark-filed').status == 409
    set_policy(demo['company_id'], separateApprover=True)
    assert post(w['hr'], f'/runs/{run}/mark-disbursed', {'reference': 'NMB batch 77'}).status == 403   # prepared it
    ok = post(w['hr2'], f'/runs/{run}/mark-disbursed', {'reference': 'NMB batch 77'})
    assert ok.status == 200 and ok.body['status'] == 'disbursed'
    assert post(w['hr2'], f'/runs/{run}/mark-disbursed').status == 409
    assert post(w['hr2'], f'/runs/{run}/mark-filed', {'reference': 'IRD 2083-05'}).status == 200
    r = one('SELECT status, disbursed_at, filed_at, locked_at FROM payroll_run WHERE id = %s', [run])
    assert r['status'] == 'filed' and r['disbursed_at'] and r['filed_at'] and r['locked_at']
    marks = rows("SELECT action, after FROM audit_log WHERE table_name = 'payroll_run' AND row_id = %s AND action LIKE 'mark_%%' ORDER BY id", [run])
    assert [(m['action'], m['after'].get('reference')) for m in marks] == [('mark_disbursed', 'NMB batch 77'), ('mark_filed', 'IRD 2083-05')]
    for path in ('disburse', 'file'):
        assert post(w['hr'], f'/runs/{run}/{path}').status == 404
