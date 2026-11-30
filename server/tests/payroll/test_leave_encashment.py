"""
One leave encashment rule (PR-6), as RigoHR applies it at HKU: days × basic ÷ 30 ("Fixed 30 days"); Annual (home) leave
carries forward up to 90, pays up to 20 at year end and up to 90 on leaving, carry forward first. The final settlement,
the payroll leave liability and the HR leave-balances report give the same amount; overdrawn balances stay as negative
rows; a type paid only on leaving shows a dash at year end; Leave encashed lists what a locked settlement paid.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from engines.payroll.encashment import encashment_amount, encashment_divisor
from empora.leave.encashment import caps, exit_days, exit_split, year_end_days

from .helpers import attendance_for, execute, get, hku_encashment, line, master_data, one, post, rows

P6 = (2083, 6, '2026-09-17', '2026-10-17')   # Ashwin 2083, 31 days
HKU_HOME = {'encashable': True, 'carry_forward': True, 'max_balance': 90, 'carry_forward_cap': 90, 'year_end_encash_cap': 20,
            'separation_encash_cap': 90, 'year_end_order': 'carry_first'}


# ---------------------------------------------------------------- the rule

def test_fixed_30_divides_by_30_in_any_month():
    assert encashment_divisor('fixed_30', 31) == 30 and encashment_divisor('fixed_30', 29) == 30
    assert encashment_divisor('bs_days', 31) == 31 and encashment_divisor(None, 32) == 32
    assert encashment_amount(12, '30000', 30) == Decimal('12000.00')
    assert encashment_amount('-3', '40000', 30) == Decimal('-4000.00')
    assert encashment_amount('1', '10000', 30) == Decimal('333.33')


def test_hku_annual_leave_carries_90_then_pays_20_at_year_end_and_90_on_leaving():
    c = caps(HKU_HOME)
    assert year_end_days(100, c) == Decimal(10)      # 90 carried, 10 paid
    assert year_end_days(115, c) == Decimal(20)      # 90 carried, 20 paid, 5 lapse
    assert year_end_days(60, c) == Decimal(0)        # all carried
    assert exit_days(115, c) == Decimal(90) and exit_days(40, c) == Decimal(40)
    assert exit_split(115, c) == {'days': Decimal(90), 'regular': Decimal(20), 'retirement': Decimal(70)}
    assert year_end_days(-3, c) == Decimal(-3) and exit_days(-3, c) == Decimal(-3)   # overdrawn: recovered
    first = caps({**HKU_HOME, 'year_end_order': 'encash_first'})
    assert year_end_days(100, first) == Decimal(20)
    only_on_exit = caps({**HKU_HOME, 'year_end_encash_cap': 0})
    assert year_end_days(50, only_on_exit) is None and exit_days(50, only_on_exit) == Decimal(50)
    assert exit_days(10, caps({**HKU_HOME, 'encashable': False})) is None


# ---------------------------------------------------------------- through the API

@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    hr2 = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00'}), (demo['ram'], {'BASIC': '30000.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    cid = demo['company_id']
    hku_encashment(cid)
    home = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [cid])['id']
    sick = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'SICK'", [cid])['id']
    return {'demo': demo, 'hr': hr.token, 'hr_user': hr.user, 'hr2': hr2.token, 'home': home, 'sick': sick}


def allocate(emp, type_id, days, on='2026-09-20', reason='allocation'):
    execute("""INSERT INTO leave_ledger (employee_id, leave_type_id, effective_date, delta_days, reason)
               VALUES (%s, %s, %s, %s, %s)""", [emp, type_id, on, days, reason])


def test_the_settlement_the_liability_and_the_leave_balances_agree(w, demo):
    from empora.reports import service as reports
    ram, sita = demo['ram'], demo['sita']
    t = one("""SELECT carry_forward_cap, year_end_encash_cap, separation_encash_cap, year_end_order FROM leave_type
               WHERE id = %s""", [w['home']])
    assert (t['carry_forward_cap'], t['year_end_encash_cap'], t['separation_encash_cap'], t['year_end_order']) == (90, 20, 90, 'carry_first')
    # Sick leave paid only on leaving; Sita has overdrawn her home leave.
    execute('UPDATE leave_type SET year_end_encash_cap = 0 WHERE id = %s', [w['sick']])
    allocate(ram, w['home'], 12)
    allocate(ram, w['sick'], 5)
    allocate(sita, w['home'], -3, reason='adjustment')

    lia = get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01'}).body
    assert lia['divisor'] == 30
    by = {(r['empCode'], r['leaveType']): r for r in lia['rows']}
    home = by[('E002', 'Home leave')]
    assert (home['salary'], home['balance'], home['exitDays'], home['exitAmount']) == ('30000.00', '12.000', '12.000', '12000.00')
    assert (home['yearEndDays'], home['yearEndAmount']) == ('0.000', '0.00')     # all 12 days carry forward at year end
    sick = next(r for (code, _), r in by.items() if code == 'E002' and r['leaveTypeId'] == str(w['sick']))
    assert (sick['yearEndDays'], sick['yearEndAmount'], sick['exitAmount']) == ('', '', '5000.00')
    over = by[('E001', 'Home leave')]
    assert (over['balance'], over['exitAmount'], over['yearEndAmount']) == ('-3.000', '-4000.00', '-4000.00')
    assert lia['total'] == '13000.00'                                            # 12,000 + 5,000 − 4,000
    csv = get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01', 'format': 'csv'})
    assert 'Estimated pay (on exit)' in csv.text and 'Encashable days (year end)' in csv.text
    only_home = get(w['hr'], '/reports/leave-liability', {'asOf': '2026-10-01', 'leaveTypeId': str(w['home'])}).body
    assert {r['leaveType'] for r in only_home['rows']} == {'Home leave'}

    lb = {(r['emp_code'], r['leave_type']): r for r in reports.attendance_report(w['hr_user'], 'leave-balances', {}).rows}
    assert lb[('E002', 'HOME')]['liability_npr'] == '12000.00'
    assert lb[('E002', 'SICK')]['liability_npr'] == '5000.00'
    assert lb[('E001', 'HOME')]['liability_npr'] == '-4000.00'

    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [ram])
    attendance_for(ram, P6[2], '2026-10-10')
    pid = post(w['hr'], '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    fs = post(w['hr'], '/runs', {'periodId': pid, 'runType': 'final_settlement', 'employeeIds': [ram]}).body['id']
    assert post(w['hr'], f'/runs/{fs}/compute').status == 200
    sid = get(w['hr'], f'/runs/{fs}').body['payslips'][0]['id']
    d = get(w['hr'], f'/payslips/{sid}').body
    assert line(d['lines'], 'LEAVE_ENCASH') == '17000.00'                       # 17 days × 30,000 ÷ 30 in a 31-day month
    assert post(w['hr'], f'/runs/{fs}/review').status == 200
    assert post(w['hr2'], f'/runs/{fs}/approve').status == 200
    assert post(w['hr'], f'/runs/{fs}/lock').status == 200

    enc = get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 6}).body
    got = {r['leaveType']: (r['leaveDays'], r['encashedDays'], r['amount'], r['salary'], r['paymentMonth']) for r in enc['rows']}
    assert got['Home leave'] == ('12.000', '12.000', '12000.00', '30000.00', 'Ashwin 2083')
    assert [v[2] for k, v in got.items() if k != 'Home leave'] == ['5000.00']
    assert enc['total'] == '17000.00' == line(d['lines'], 'LEAVE_ENCASH')
    assert get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083}).body['total'] == '17000.00'      # the fiscal year
    assert get(w['hr'], '/reports/leave-encashments', {'bsYear': 2083, 'bsMonth': 7}).body['rows'] == []


def test_days_over_the_limit_on_leaving_are_not_paid_and_lapse(w, demo):
    ram = demo['ram']
    allocate(ram, w['home'], 100)
    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [ram])
    attendance_for(ram, P6[2], '2026-10-10')
    pid = post(w['hr'], '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    fs = post(w['hr'], '/runs', {'periodId': pid, 'runType': 'final_settlement', 'employeeIds': [ram]}).body['id']
    assert post(w['hr'], f'/runs/{fs}/compute').status == 200
    sid = get(w['hr'], f'/runs/{fs}').body['payslips'][0]['id']
    assert line(get(w['hr'], f'/payslips/{sid}').body['lines'], 'LEAVE_ENCASH') == '90000.00'   # 90 of 100 days
    assert post(w['hr'], f'/runs/{fs}/review').status == 200
    assert post(w['hr2'], f'/runs/{fs}/approve').status == 200
    assert post(w['hr'], f'/runs/{fs}/lock').status == 200
    posted = rows("""SELECT reason, delta_days FROM leave_ledger WHERE employee_id = %s AND ref_type IS NOT NULL
                     ORDER BY reason""", [ram])
    assert [(r['reason'], r['delta_days']) for r in posted] == [('encashment', Decimal('-90.000')), ('expiry', Decimal('-10.000'))]
    assert one('SELECT sum(delta_days) AS n FROM leave_ledger WHERE employee_id = %s', [ram])['n'] == 0
