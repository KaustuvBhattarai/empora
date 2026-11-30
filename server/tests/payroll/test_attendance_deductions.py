"""PR-18 (docs/rigo-parity/09-payroll-reports.md): Rigo's Attendance Deduction Amount, the pay a month's payslips lost
to absence and leave without pay, read from the payslip lines."""
from __future__ import annotations

from datetime import date

import pytest

from engines.payroll.numeric import D

from empora.db.models import Payslip, PayslipLine
from empora.payroll import attendance_deductions
from empora.payroll.lop import split_days

from .helpers import attendance_for, execute, get, master_data, post
from .test_report_placement import lock

MONTH = {'bsYear': 2083, 'bsMonth': 5}


@pytest.fixture
def absences(demo, login_as):
    """Bhadra 2083 (2026-08-17 to 2026-09-16), locked: Sita absent on two days and on unpaid leave for one; Ram present."""
    hr = login_as(['hr']).token
    master_data(demo)
    version = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for key, amount in (('sita', '60000.00'), ('ram', '30000.00')):
        post(hr, '/assignments', {'employeeId': demo[key], 'structureVersionId': version, 'from': '2026-01-01',
                                  'baseAmounts': {'BASIC': amount}})
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, locked_at, flags)
               VALUES (%s, '2026-08-25', 1, 'OnLeave', 0, 'h', now(), '[{"kind": "UnpaidLeave"}]'::jsonb)""", [demo['sita']])
    attendance_for(demo['sita'], '2026-08-17', '2026-09-16', absent=('2026-08-20', '2026-08-21'))
    attendance_for(demo['ram'], '2026-08-17', '2026-09-16')
    p = post(hr, '/periods', MONTH)
    run = post(hr, '/runs', {'periodId': p.body['period']['id']}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    lock(hr, run)
    return {'demo': demo, 'hr': hr, 'run': run}


def test_each_deduction_is_what_the_payslip_lines_lost(absences):
    demo, hr = absences['demo'], absences['hr']
    r = get(hr, '/reports/attendance-deductions', MONTH)
    assert r.status == 200, r
    a = r.body
    assert a['title'] == 'Attendance Deduction Amount'
    assert [c['header'] for c in a['columns']] == [
        'Employee name', 'EID', 'Level', 'Job Title', 'Branch', 'Department', 'ABS CM', 'ABS PM', 'ABS Details', 'LWP CM', 'LWP PM',
        'LWP Details', 'Total Deduction Days', 'Salary for Deduction', 'Deduction Amount']
    assert [x['employeeId'] for x in a['rows']] == [demo['sita']]
    row = a['rows'][0]
    # Absent and unpaid-leave days apart, each with its BS dates (Bhadra 4 and 5; Bhadra 9); nothing carried in.
    assert (row['absCm'], row['absPm'], row['absDetails']) == ('2', '0', '5/4, 5/5')
    assert (row['lwpCm'], row['lwpPm'], row['lwpDetails']) == ('1', '0', '5/9')
    assert row['days'] == '3'
    slip = Payslip.objects.get(run_id=absences['run'], employee_id=demo['sita'])
    assert D(slip.lop_days) == 3 and slip.inputs_snapshot['lop']['unpaidLeave'] == [['2026-08-25', '1.00']]
    lines = list(PayslipLine.objects.filter(payslip=slip).values('amount', 'basis'))
    prorated = [ln for ln in lines if (ln['basis'] or {}).get('prorated')]
    assert prorated
    assert D(row['salary']) == sum(D(ln['basis']['prorated']['from']) for ln in prorated)
    assert D(row['deduction']) == sum(D(ln['basis']['prorated']['from']) - D(ln['amount']) for ln in prorated)
    # Rigo's arithmetic: salary for deduction / days in the month x days.
    assert abs(D(row['deduction']) - D(row['salary']) * 3 / slip.bs_days_in_month) < 1
    # A payslip calculated before the run kept the split: the same split from attendance.
    old = {'lop': None, 'employee_id': demo['sita'], 'start_ad': date(2026, 8, 17), 'end_ad': date(2026, 9, 16), 'join_date': None,
           'exit_date': None, 'days': None, 'bs_year': 2083, 'bs_month': 5}
    assert split_days(attendance_deductions._detail(old)) == split_days(slip.inputs_snapshot['lop'])
    # The filters, and the file.
    assert get(hr, '/reports/attendance-deductions', {**MONTH, 'employeeId': demo['ram']}).body['rows'] == []
    csv = get(hr, '/reports/attendance-deductions', {**MONTH, 'format': 'csv'})
    assert 'attendance-deduction-amount-2083-05.csv' in csv.headers['Content-Disposition']
    assert csv.text.lstrip('﻿').startswith('Employee name,EID,Level,Job Title,Branch,Department,ABS CM,ABS PM,ABS Details')
