"""The pay run with the late penalty calculation (AT-3) and No Absent Deduction (AT-10):

- pre-flight says when the month's penalty days are not calculated, or calculated and not sent to payroll;
- penalty days HR sent reduce every income head pro rata on the regular run (not on top as loss of pay);
- someone whose attendance rules say No Absent Deduction loses no pay for Absent days.
"""
from __future__ import annotations

from decimal import Decimal

from empora.attendance_tools.late_penalty import send_month
from empora.attendance_tools.services import extras_policy, save_extras_policy
from empora.db.models import EmployeeAttendanceRule, LatePenaltyLine, LatePenaltyRun

from .helpers import attendance_for, line, post
from .test_payroll_exceptions import P5, period, slip, w  # noqa: F401  (w is the fixture)


def codes(run_id, w) -> list[str]:
    return [x['code'] for x in post(w['hr'], f'/runs/{run_id}/preflight').body['warnings']]


def test_sent_penalty_days_and_no_absent_deduction_in_the_pay_run(w):
    demo, company = w['demo'], w['demo']['company_id']
    lp = extras_policy(company)
    save_extras_policy(company, {**lp, 'latePenalty': {**lp['latePenalty'], 'enabled': True, 'style': 'cutoff'}}, None)
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3], absent=('2026-08-20', '2026-08-21'))
    EmployeeAttendanceRule.objects.create(employee_id=demo['ram'], no_absent_deduction=True)

    pid = period(w, P5)
    draft = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    assert 'late_penalties_not_calculated' in codes(draft, w)

    # A stored calculation with half a day for Sita, not sent yet.
    run = LatePenaltyRun.objects.create(company_id=company, bs_year=P5[0], bs_month=P5[1], style='cutoff', rule={},
                                        calculated_till=P5[3])
    LatePenaltyLine.objects.create(run=run, employee_id=demo['sita'], calculated_days=Decimal('0.5'),
                                   breakdown={'irregularDays': 4})
    LatePenaltyLine.objects.create(run=run, employee_id=demo['ram'], calculated_days=Decimal('0'))
    warn = next(x for x in post(w['hr'], f'/runs/{draft}/preflight').body['warnings'] if x['code'] == 'late_penalties_pending')
    assert warn['count'] == 1 and warn['employees'] == ['E001: 0.5 day(s)']

    assert send_month(company, P5[0], P5[1], None, w['hr_id'], None) == {'sent': 2, 'skipped': 0, 'penaltyDays': 0.5}
    assert not {'late_penalties_pending', 'late_penalties_not_calculated'} & set(codes(draft, w))

    reg = draft
    assert post(w['hr'], f'/runs/{reg}/compute').status == 200
    sita = slip(w, reg, demo['sita'])
    # 40000 and 20000 each less 0.5/31 of the month; no loss of pay on top.
    assert (line(sita['lines'], 'BASIC'), line(sita['lines'], 'ALLOWANCE')) == ('39354.84', '19677.42')
    assert sita['payslip']['paid_days'] == '31.00' and sita['payslip']['lop_days'] == '0.00'
    assert any(e['code'] == 'LATE_PENALTY' for e in sita['payslip']['explain'])
    ram = slip(w, reg, demo['ram'])
    assert ram['payslip']['paid_days'] == '31.00' and ram['payslip']['lop_days'] == '0.00'
    assert line(ram['lines'], 'BASIC') == '30000.00'

    # Without the rule, his two absent days are loss of pay as before.
    EmployeeAttendanceRule.objects.filter(employee_id=demo['ram']).update(no_absent_deduction=False)
    again = post(w['hr'], f'/runs/{reg}/compute')
    assert again.status == 200, again
    assert slip(w, reg, demo['ram'])['payslip']['lop_days'] == '2.00'
