"""The manual attendance record (AT-21) in the pay run: someone on manual attendance with 2 Deducted days loses 2 days
of pay whatever the punches say; a manual employee with no record is named in pre-flight."""
from __future__ import annotations

from decimal import Decimal

from empora.db.models import EmployeeAttendanceRule, ManualAttendanceMonth

from .helpers import attendance_for, post
from .test_payroll_exceptions import P5, period, slip, w  # noqa: F401  (w is the fixture)


def codes(run_id, w) -> dict:
    return {x['code']: x for x in post(w['hr'], f'/runs/{run_id}/preflight').body['warnings']}


def test_deducted_days_replace_attendance_for_manual_employees(w):
    demo = w['demo']
    attendance_for(demo['sita'], P5[2], P5[3], absent=('2026-08-20', '2026-08-21', '2026-08-24'))
    attendance_for(demo['ram'], P5[2], P5[3], absent=('2026-08-20',))
    EmployeeAttendanceRule.objects.create(employee_id=demo['sita'], attendance_mode='manual')

    pid = period(w, P5)
    run = post(w['hr'], '/runs', {'periodId': pid}).body['id']
    warn = codes(run, w)['manual_attendance_missing']
    assert warn['employees'] == ['E001'] and warn['count'] == 1

    ManualAttendanceMonth.objects.create(employee_id=demo['sita'], bs_year=P5[0], bs_month=P5[1],
                                         deducted_days=Decimal('2'), present_days=Decimal('29'))
    assert 'manual_attendance_missing' not in codes(run, w)
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    sita = slip(w, run, demo['sita'])
    # 3 absent days in her punches, but the record says 2 deducted days.
    assert sita['payslip']['lop_days'] == '2.00' and sita['payslip']['paid_days'] == '29.00'
    # Ram is not on manual attendance: his absent day is loss of pay as before.
    assert slip(w, run, demo['ram'])['payslip']['lop_days'] == '1.00'

    # Back on Auto, the record is ignored and her attendance counts again.
    EmployeeAttendanceRule.objects.filter(employee_id=demo['sita']).update(attendance_mode='auto')
    assert post(w['hr'], f'/runs/{run}/compute').status == 200
    assert slip(w, run, demo['sita'])['payslip']['lop_days'] == '3.00'
