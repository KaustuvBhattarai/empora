"""
AT-5: RigoHR's Attendance Deduction. ABS and LWP of this month up to its attendance cut-off (CM), and the previous
month's days after its cut-off that this month's run deducts (PM), with their BS dates; the total is the run's loss of
pay. Uses the pay runs of test_salary_attendance (Bhadra 2083 cut off on 2026-09-10, then Ashwin).
"""
from __future__ import annotations

from decimal import Decimal

from .helpers import attendance_for, post
from .test_salary_attendance import CUTOFF, P6, _slip, close, w  # noqa: F401  (w is the fixture)


def test_the_attendance_deduction_report_splits_this_and_the_previous_month(w, login_as):  # noqa: F811
    """AT-5: ABS/LWP CM up to the cut-off, PM the previous month's carried days; the total is the run's loss of pay."""
    from empora.reports import service as reports
    demo = w['demo']
    hr = login_as(['hr']).user
    assert post(w['hr'], f"/runs/{w['run']}/lock-attendance", {'cutoff': CUTOFF}).status == 200
    assert post(w['hr'], f"/runs/{w['run']}/compute").status == 200
    may = {r['emp_code']: r for r in reports.attendance_report(hr, 'attendance-deduction', {'bsYear': '2083', 'bsMonth': '5'}).rows}
    assert (may['E002']['abs_cm'], may['E002']['abs_cm_dates'], may['E002']['total_days']) == ('1', '05/16', '1')
    assert may['E001']['total_days'] == '0'                                     # her absence is after the cut-off
    for code, emp in (('E001', demo['sita']), ('E002', demo['ram'])):
        assert Decimal(may[code]['total_days']) == Decimal(_slip(w, w['run'], emp)['lop_days'])

    close(w, w['run'])                       # months close in order (PP-2)
    pid6 = post(w['hr'], '/periods', {'bsYear': P6[0], 'bsMonth': P6[1]}).body['period']['id']
    attendance_for(demo['sita'], P6[2], P6[3], locked=False)
    attendance_for(demo['ram'], P6[2], P6[3], absent=('2026-09-22',), locked=False)
    run6 = post(w['hr'], '/runs', {'periodId': pid6}).body['id']
    assert post(w['hr'], f'/runs/{run6}/lock-attendance').status == 200
    assert post(w['hr'], f'/runs/{run6}/compute').status == 200
    t = reports.attendance_report(hr, 'attendance-deduction', {'bsYear': '2083', 'bsMonth': '6'})
    june = {r['emp_code']: r for r in t.rows}
    assert (june['E001']['abs_pm'], june['E001']['abs_pm_dates'], june['E001']['abs_cm']) == ('1', '05/29', '0')
    assert (june['E002']['abs_cm'], june['E002']['abs_pm']) == ('1', '0')
    for code, emp in (('E001', demo['sita']), ('E002', demo['ram'])):
        assert Decimal(june[code]['total_days']) == Decimal(_slip(w, run6, emp)['lop_days'])
    assert [c.header for c in t.columns][2:10:2] == ['ABS CM dates', 'ABS PM dates', 'LWP CM dates', 'LWP PM dates']
