"""
Rigo's Attendance Deduction Amount (docs/rigo-parity/09-payroll-reports.md PR-18): the pay a month's locked payslips
lost to absence and leave without pay. The days count AT-5's attendance report keeps; this is the pay side, read from
the payslip lines.

Rigo's columns: Employee name | EID | Level | Job Title | Branch | Department | ABS CM | ABS PM | ABS Details | LWP CM |
LWP PM | LWP Details | Total Deduction Days | Salary for Deduction | Deduction Amount. CM is this month, PM days carried
in from an earlier month: Empora pays each month's own attendance, so PM is always 0. Details list the BS dates as
"M/D". Total Deduction Days is the payslip's loss-of-pay days; Salary for Deduction the full amounts of the heads that
lose pay for unpaid days; Deduction Amount what those heads lost (lop.deduction). Placement is the one saved with the
payslip. Only payslips that lost pay are listed; no totals row, as at Rigo.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from django.db.models import F

from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.collation import collate_key
from empora.core.validation import plain, validate
from empora.db.models import PayrollRun, PayslipLine

from .lop import deduction, lop_detail, split_days
from .pay_lines import _require
from .queries import locked_payslips
from .report_scope import scoped, slip_placements, window

SALARY_RUNS = (PayrollRun.RunType.REGULAR, PayrollRun.RunType.FINAL_SETTLEMENT)
COLUMNS = [
    {'key': 'name', 'header': 'Employee name'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'level', 'header': 'Level'},
    {'key': 'designation', 'header': 'Job Title'}, {'key': 'branch', 'header': 'Branch'}, {'key': 'department', 'header': 'Department'},
    {'key': 'absCm', 'header': 'ABS CM', 'days': True}, {'key': 'absPm', 'header': 'ABS PM', 'days': True},
    {'key': 'absDetails', 'header': 'ABS Details'}, {'key': 'lwpCm', 'header': 'LWP CM', 'days': True},
    {'key': 'lwpPm', 'header': 'LWP PM', 'days': True}, {'key': 'lwpDetails', 'header': 'LWP Details'},
    {'key': 'days', 'header': 'Total Deduction Days', 'days': True},
    {'key': 'salary', 'header': 'Salary for Deduction', 'money': True}, {'key': 'deduction', 'header': 'Deduction Amount', 'money': True},
]


def _days(v) -> str:
    return to_fixed(D(v), 2).rstrip('0').rstrip('.') or '0'


def _detail(s: dict) -> dict:
    """The payslip's stored split, or (for one calculated before the run kept it) the same split from attendance."""
    if s['lop']:
        return s['lop']
    from empora.attendance_tools.services import penalty_unpaid_days
    start, end = s['start_ad'], s['end_ad']
    from_ = max(start, s['join_date']) if s['join_date'] else start
    to = min(end, s['exit_date']) if s['exit_date'] else end
    days = s['days'] or {}
    return lop_detail(str(s['employee_id']), from_.isoformat(), to.isoformat(),
                      penalty=D(str(penalty_unpaid_days(str(s['employee_id']), s['bs_year'], s['bs_month']))),
                      unscheduled=D(days.get('unscheduledDeducted') or 0))


def attendance_deductions(user, query: dict) -> dict:
    """GET /payroll/reports/attendance-deductions?bsYear=&bsMonth=: one row per locked salary payslip of the month that
    lost pay, with the PR-11 filters."""
    from .serializers import MonthQueryIn
    company_id = _require(user)
    qy = plain(validate(MonthQueryIn, query))
    w = window(qy)
    slips = locked_payslips().filter(run__company_id=company_id, run__run_type__in=SALARY_RUNS, run__period__bs_year=qy['bsYear'],
                                     run__period__bs_month=qy['bsMonth'], lop_days__gt=0)
    if qy.get('runId'):
        slips = slips.filter(run_id=qy['runId'])
    slips = scoped(company_id, slips, qy, to_ad=w['toAd'])
    rows = list(slips.values('id', 'employee_id', 'lop_days', 'bs_days_in_month', name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                             join_date=F('employee__join_date'), exit_date=F('employee__exit_date'), designation=F('employee__designation'),
                             job_level=F('employee__job_level'), placement=F('inputs_snapshot__placement'), lop=F('inputs_snapshot__lop'),
                             days=F('inputs_snapshot__days'), attendance=F('inputs_snapshot__input__attendance'),
                             basis=F('inputs_snapshot__input__policy__prorationBasis'), start_ad=F('run__period__start_ad'),
                             end_ad=F('run__period__end_ad'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month')))
    places = slip_placements(company_id, rows)
    lines: dict[str, list[dict]] = defaultdict(list)
    for ln in PayslipLine.objects.for_company(company_id).filter(payslip_id__in=[r['id'] for r in rows]).values('payslip_id', 'amount', 'basis'):
        lines[str(ln['payslip_id'])].append(ln)
    out = []
    for s in rows:
        for k in ('start_ad', 'end_ad', 'join_date', 'exit_date'):
            if isinstance(s[k], str):
                s[k] = date.fromisoformat(s[k])
        split = split_days(_detail(s))
        employed = (s['attendance'] or {}).get('employedDays')
        salary, lost = deduction(lines[str(s['id'])], days_in_month=s['bs_days_in_month'], basis=s['basis'] or 'bs_calendar_days',
                                 employed_days=D(employed) if employed is not None else None)
        place = places[str(s['id'])]
        out.append({'employeeId': str(s['employee_id']), 'name': s['name'], 'empCode': s['emp_code'], 'level': place['jobLevel'] or '',
                    'designation': place['designation'] or '', 'branch': place['branch'] or '', 'department': place['department'] or '',
                    'absCm': _days(split['absent']), 'absPm': '0', 'absDetails': split['absentDates'],
                    'lwpCm': _days(split['leave']), 'lwpPm': '0', 'lwpDetails': split['leaveDates'],
                    'days': _days(s['lop_days']), 'salary': to_fixed(salary, 2), 'deduction': to_fixed(lost, 2)})
    out.sort(key=lambda r: (collate_key(r['empCode'] or ''), collate_key(r['name'] or '')))
    label = f"{qy['bsYear']}-{qy['bsMonth']:02d}"
    if qy['format'] == 'csv':
        audit('export', 'payroll_attendance_deductions', actor_id=user.id, after={'period': label, 'rows': len(out)})
    return {'format': qy['format'], 'filename': f'attendance-deduction-amount-{label}', 'title': 'Attendance Deduction Amount',
            'subtitle': w['label'] if w and w.get('label') else label, 'columns': COLUMNS, 'rows': out}


__all__ = ['attendance_deductions']
