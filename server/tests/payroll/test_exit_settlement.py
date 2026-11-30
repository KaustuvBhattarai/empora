"""
The settlement review on the exit (EV-6) and the retirement settlement sheet (PR-8), through the JSON API, as RigoHR's
Separation Process runs them: cut a leave type's days with a note and the run pays only those; split a loan 60/40 and
the run deducts 60 while 40 is recovered outside payroll, closing the loan; set a head and the statement shows default,
calculated and final with the note; other recoveries go through the run and payables outside it; a review changed
after the calculation stops the lock; the exit completes only once the settlement run is locked, unless it is "Without
settlement". The settlement sheet lists the locked settlement with leave encashment and each loan scheme in columns.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from .helpers import attendance_for, execute, get, hku_encashment, line, master_data, one, post, rows
from .test_separation_flags import LWD, P6, lc, lock


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00'}), (demo['ram'], {'BASIC': '30000.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    attendance_for(demo['ram'], P6[2], LWD)
    pid = post(hr.token, '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    cid = demo['company_id']
    hku_encashment(cid)
    home = str(one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [cid])['id'])
    sick = str(one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'SICK'", [cid])['id'])
    for t, days in ((home, 12), (sick, 5)):
        execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
                   VALUES (%s, %s, '2026-09-20', %s, 'allocation')""", [demo['ram'], t, days])
    loan = str(one("""INSERT INTO loan (employee_id, kind, principal, emi, start_bs_year, start_bs_month, installments)
                      VALUES (%s, 'loan', 10000, 1000, 2083, 1, 10) RETURNING id""", [demo['ram']])['id'])
    st, b = lc(hr.token, 'post', '/exits', {'employeeId': demo['ram'], 'kind': 'retirement', 'lastWorkingDay': LWD})
    assert st == 201, b
    return {'demo': demo, 'hr': hr.token, 'hr2': hr2.token, 'pid': pid, 'home': home, 'sick': sick, 'loan': loan, 'exit': b['id']}


def settlement_run(w) -> str:
    fs = post(w['hr'], '/runs', {'periodId': w['pid'], 'runType': 'final_settlement', 'employeeIds': [w['demo']['ram']]})
    assert fs.status == 201, fs
    assert post(w['hr'], f"/runs/{fs.body['id']}/compute").status == 200
    return fs.body['id']


def payslip(w, run_id) -> dict:
    sid = get(w['hr'], f'/runs/{run_id}').body['payslips'][0]['id']
    return get(w['hr'], f'/payslips/{sid}').body


def review(w) -> dict:
    st, b = lc(w['hr'], 'get', f"/exits/{w['exit']}/settlement")
    assert st == 200, b
    return b['settlement']


def test_the_review_decides_what_the_settlement_pays_and_the_exit_waits_for_it(w):
    s = review(w)
    assert s['required'] and s['status'] == 'open' and s['salary'] == '30000.00' and s['divisor'] == 30
    home = next(r for r in s['leave'] if r['leaveTypeId'] == w['home'])
    assert (home['balance'], home['defaultDays'], home['regular'], home['retirement'], home['amount']) == ('12', '12', '12', '0', '12000.00')
    ln = next(r for r in s['loans'] if r['loanId'] == w['loan'])
    assert (ln['outstanding'], ln['payroll'], ln['outside']) == ('10000.00', '10000.00', '0.00')

    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {
        'leave': [{'leaveTypeId': w['home'], 'days': '8', 'note': 'Four days taken but not recorded'}],
        'loans': [{'loanId': w['loan'], 'payroll': '6000.00', 'outside': '4000.00', 'receivedOn': '2026-10-12', 'note': 'Cheque 1182'}],
        'recoveries': [{'description': 'Laptop damage', 'amount': '1500.00'}],
        'payables': [{'description': 'Gratuity fund cheque', 'amount': '25000.00', 'note': 'Paid by the fund'}]})
    assert st == 200, b
    s = b['settlement']
    home = next(r for r in s['leave'] if r['leaveTypeId'] == w['home'])
    assert (home['defaultDays'], home['days'], home['amount'], home['changed']) == ('12', '8', '8000.00', True)
    assert s['totals'] == {'leave': '13000.00', 'loansPayroll': '6000.00', 'loansOutside': '4000.00', 'recoveries': '1500.00',
                           'payables': '25000.00'}
    # More than the loan or the balance is refused.
    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'loans': [{'loanId': w['loan'], 'payroll': '9000.00', 'outside': '4000.00'}]})
    assert st == 400 and 'outstanding' in b['error']
    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'leave': [{'leaveTypeId': w['home'], 'days': '13'}]})
    assert st == 400 and 'balance' in b['error']

    run = settlement_run(w)
    d = payslip(w, run)
    assert line(d['lines'], 'LEAVE_ENCASH') == '13000.00'          # 8 + 5 days × 30,000 ÷ 30
    assert line(d['lines'], 'LOAN') == '6000.00'
    assert line(d['lines'], 'SETTLEMENT_RECOVERY') == '1500.00'
    assert line(d['lines'], 'BASIC') == '23225.81'

    # A head set in the review: default, calculated and final, with the note.
    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'heads': [{'code': 'BASIC', 'amount': '24000.00', 'note': 'Paid to the 24th in full'}]})
    assert st == 200 and b['settlement']['stale'] is True
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    s = review(w)
    basic = next(h for h in s['heads'] if h['code'] == 'BASIC')
    assert (basic['default'], basic['calculated'], basic['final'], basic['note']) == ('30000.00', '23225.81', '24000.00', 'Paid to the 24th in full')
    assert s['stale'] is False

    # Not completed before the settlement is paid.
    st, b = lc(w['hr'], 'post', f"/exits/{w['exit']}/complete", {'skipOpenTasks': True})
    assert st == 409 and 'final settlement' in b['error']

    # A change after the calculation stops the lock until the run is calculated again.
    st, _ = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'note': 'Checked with finance'})
    assert st == 200
    res = lock(w, run)
    assert res.status == 409 and 'settlement review changed' in res.body['error']
    assert post(w['hr'], f'/runs/{run}/reopen', {'reason': 'review changed'}).status == 200
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    assert lock(w, run).status == 200

    # Paid: the loan is closed (6,000 instalment + 4,000 outside), the leave left the ledger, the review is frozen.
    assert one('SELECT status FROM loan WHERE id = %s', [w['loan']])['status'] == 'closed'
    posted = {(r['leave_type_id'], r['reason']): r['n'] for r in rows(
        """SELECT leave_type_id::text, reason, sum(delta_days) AS n FROM leave_ledger WHERE employee_id = %s
           AND reason IN ('encashment', 'expiry') GROUP BY 1, 2""", [w['demo']['ram']])}
    assert posted == {(w['home'], 'encashment'): Decimal('-8.000'), (w['home'], 'expiry'): Decimal('-4.000'),
                      (w['sick'], 'encashment'): Decimal('-5.000')}
    s = review(w)
    assert s['status'] == 'paid' and s['run']['locked'] is True
    assert next(r for r in s['leave'] if r['leaveTypeId'] == w['home'])['days'] == '8'
    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'note': 'late'})
    assert st == 409 and 'paid' in b['error']

    st, html = lc(w['hr'], 'get', f"/exits/{w['exit']}/settlement/statement")
    assert st == 200
    for text in ('Final settlement statement', 'Laptop damage', 'Gratuity fund cheque', '24,000.00', 'Paid to the 24th in full',
                 'Four days taken but not recorded', 'Cheque 1182', '4,000.00', 'Paid (run locked)'):
        assert text in html, text

    st, b = lc(w['hr'], 'post', f"/exits/{w['exit']}/complete", {'skipOpenTasks': True})
    assert st == 200, b

    # The settlement sheet (PR-8): the same leave encashment as the Leave encashed report, the loan in its scheme column.
    sheet = get(w['hr'], '/reports/settlements', {'from': '2083-06', 'to': '2083-06'}).body
    assert len(sheet['rows']) == 1
    r = sheet['rows'][0]
    enc = get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 6}).body
    assert r['e_LEAVE_ENCASH'] == '13000.00' == enc['total']
    assert (r['empCode'], r['l_loan'], r['loanLeft'], r['notRecovered']) == ('E002', '6000.00', '0.00', False)
    assert r['exitDate'] == LWD and r['exitDateBs'] and r['joinDateBs'] is not None
    assert r['d_SETTLEMENT_RECOVERY'] == '1500.00' and r['e_BASIC'] == '24000.00'
    headers = {c['key']: c['header'] for c in sheet['columns']}
    assert headers['e_LEAVE_ENCASH'] == 'Leave encashment on exit' and headers['l_loan'] == 'Loan'
    assert sheet['totals']['net'] == r['net'] and sheet['totals']['e_LEAVE_ENCASH'] == '13000.00'
    csv = get(w['hr'], '/reports/settlements', {'from': '2083-06', 'to': '2083-06', 'format': 'csv'})
    assert csv.status == 200 and 'Leave encashment on exit' in csv.text and 'Total' in csv.text
    assert get(w['hr'], '/reports/settlements', {'from': '2083-07', 'to': '2083-07'}).body['rows'] == []


def test_lines_are_added_and_removed_one_by_one(w):
    st, b = lc(w['hr'], 'post', f"/exits/{w['exit']}/settlement/lines", {'kind': 'recovery', 'description': 'Uniform', 'amount': '800.00'})
    assert st == 201, b
    assert review(w)['recoveries'] == [{'id': b['id'], 'description': 'Uniform', 'amount': '800.00', 'note': None}]
    st, _ = lc(w['hr'], 'delete', f"/exits/{w['exit']}/settlement/lines/{b['id']}")
    assert st == 200 and review(w)['recoveries'] == []
    trail = [r['action'] for r in rows("SELECT action FROM audit_log WHERE table_name = 'exit_settlement_line' ORDER BY id")]
    assert trail == ['create', 'delete']


def test_without_settlement_has_no_review_and_completes_without_a_run(w, demo):
    st, _ = lc(w['hr'], 'patch', f"/exits/{w['exit']}", {'withoutSettlement': True})
    assert st in (200, 204)
    assert review(w) == {'required': False, 'exitId': w['exit'], 'status': 'none'}
    st, b = lc(w['hr'], 'put', f"/exits/{w['exit']}/settlement", {'note': 'x'})
    assert st == 409 and 'Without settlement' in b['error']
    st, b = lc(w['hr'], 'post', f"/exits/{w['exit']}/complete", {'skipOpenTasks': True})
    assert st == 200, b


def test_only_payroll_hr_sees_the_review(w, login_as, demo):
    colleague = login_as(['employee', 'manager'], demo['sita'])
    st, _ = lc(colleague.token, 'get', f"/exits/{w['exit']}/settlement")
    assert st == 403
