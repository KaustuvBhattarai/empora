"""
RigoHR's Attendance Deduction (AT-5), as the `attendance-deduction` attendance report: per employee for a BS month, the
days of loss of pay a regular run deducts, split as RigoHR splits them:

- ABS CM / LWP CM: absences and leave without pay of this month, up to its attendance cut-off (AT-4);
- ABS PM / LWP PM: the previous month's days after its cut-off, carried to this month's run;
- the late-arrival penalty days the penalty module stored for the month (they are loss of pay in the run too).

Someone whose attendance rules say No Absent Deduction (attendance_tools/rules.py) has no ABS days, as in the run.

Each column carries the BS dates ("06/05, 06/12/2"; "/2" a half day) and the total days. Half days count 0.5. The shares
are payroll's (attendance.summary follows payroll/runs.LOSS_OF_PAY), so the total equals the run's loss of pay.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds
from empora.attendance.summary import ZERO, day_code, days_of, number
from empora.db.models import AttendanceCarry, BsCalendar, Employee, LeaveRequest, PayrollPeriod

from .csv import Table, cols

PARTS = ('abs_cm', 'abs_pm', 'lwp_cm', 'lwp_pm')


def deduction_fields(placement_fields: dict) -> dict:
    return {'bsYear': serializers.IntegerField(), 'bsMonth': serializers.IntegerField(min_value=1, max_value=12),
            'level': serializers.CharField(required=False, max_length=60), 'employeeId': serializers.UUIDField(required=False),
            **placement_fields}


def _bs_md(bs: dict, d: date, share: Decimal) -> str:
    md = str(bs.get(d) or d.isoformat())[5:].replace('-', '/')
    return md if share >= 1 else f'{md}/2'


def report(cid, user, q: dict, days, *, team, placed_in) -> Table:
    from empora.attendance_tools.rules import ids_with
    from empora.attendance_tools.services import penalty_unpaid_days
    no_absent = ids_with(cid, 'no_absent_deduction')
    b = bs_month_bounds(q['bsYear'], q['bsMonth'])
    start, end = date.fromisoformat(b['startAd']), date.fromisoformat(b['endAd'])
    period = (PayrollPeriod.objects.for_company(cid).filter(bs_year=q['bsYear'], bs_month=q['bsMonth'])
              .values('id', 'attendance_cutoff').first())
    cutoff = (period or {}).get('attendance_cutoff') or end
    people = (Employee.objects.for_company(cid).filter(Q(join_date__isnull=True) | Q(join_date__lte=end))
              .filter(Q(exit_date__isnull=True) | Q(exit_date__gte=start)).filter(team(user, 'id'))
              .filter(placed_in(cid, q, ref='pk', period=(start, end))))
    if q.get('level'):
        people = people.filter(job_level=q['level'])
    if q.get('employeeId'):
        people = people.filter(pk=q['employeeId'])
    people = list(people.order_by('emp_code').values('id', 'emp_code', 'name_en', 'join_date', 'exit_date'))
    ids = [e['id'] for e in people]

    # This month's days up to the cut-off, and the earlier days carried into this month's run.
    carried = (AttendanceCarry.objects.for_company(cid).filter(employee_id__in=ids, local_date__lt=start)
               .filter(Q(settled_run__period_id=period['id']) if period else Q(pk__in=[]))
               | AttendanceCarry.objects.for_company(cid).filter(employee_id__in=ids, local_date__lt=start,
                                                                  settled_run__isnull=True))
    carried_days = {(str(c['employee_id']), c['local_date']) for c in carried.values('employee_id', 'local_date')}
    pm_dates = {d for _, d in carried_days}
    stored = {(str(r['employee_id']), r['local_date']): r for r in days.filter(employee_id__in=ids).filter(
        Q(local_date__range=(start, cutoff)) | Q(local_date__in=pm_dates)).values('employee_id', 'local_date', 'status', 'flags',
                                                                                 'first_in')}
    bs = dict(BsCalendar.objects.filter(Q(ad_date__range=(start, end)) | Q(ad_date__in=pm_dates)).values_list('ad_date', 'bs_date'))
    # Unpaid leave taken by the hour is loss of pay too (payroll/runs._attendance): it joins LWP CM on its day.
    hourly = {}
    for r in (LeaveRequest.objects.for_company(cid).filter(employee_id__in=ids, status=LeaveRequest.Status.APPROVED,
                                                         from_time__isnull=False, leave_type__paid=False,
                                                         from_date__range=(start, end))
              .values('employee_id', 'from_date').annotate(n=Sum('days_requested'))):
        hourly.setdefault(str(r['employee_id']), []).append((r['from_date'], Decimal(r['n'])))

    out = []
    for e in people:
        eid = str(e['id'])
        lo = max(start, e['join_date']) if e['join_date'] else start
        hi = min(cutoff, e['exit_date']) if e['exit_date'] else cutoff
        sums = dict.fromkeys(PARTS, ZERO)
        dates: dict[str, list[str]] = {k: [] for k in PARTS}

        def add(d, v, when):
            _, shares = day_code(v)
            absent = ZERO if eid in no_absent else shares['absent']
            for part, share in ((f'abs_{when}', absent), (f'lwp_{when}', shares['upl'])):
                if share > 0:
                    sums[part] += share
                    dates[part].append(_bs_md(bs, d, share))

        for d in days_of(lo, hi) if lo <= hi else ():
            add(d, stored.get((eid, d)), 'cm')
        for d, n in hourly.get(eid, []):
            sums['lwp_cm'] += n
            dates['lwp_cm'].append(f"{str(bs.get(d) or d.isoformat())[5:].replace('-', '/')} ({number(n)} d)")
        for d in sorted(d for (who, d) in carried_days if who == eid):
            add(d, stored.get((eid, d)), 'pm')
        penalty = Decimal(str(penalty_unpaid_days(eid, q['bsYear'], q['bsMonth']) or 0))
        total = sum(sums.values(), ZERO) + penalty
        out.append({'employee_id': eid, 'emp_code': e['emp_code'], 'name_en': e['name_en'],
                    **{k: number(sums[k]) for k in PARTS}, **{f'{k}_dates': ', '.join(dates[k]) for k in PARTS},
                    'penalty_days': number(penalty), 'total_days': number(total)})
    return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'),
                      ('abs_cm_dates', 'ABS CM dates'), ('abs_cm', 'ABS CM'), ('abs_pm_dates', 'ABS PM dates'), ('abs_pm', 'ABS PM'),
                      ('lwp_cm_dates', 'LWP CM dates'), ('lwp_cm', 'LWP CM'), ('lwp_pm_dates', 'LWP PM dates'), ('lwp_pm', 'LWP PM'),
                      ('penalty_days', 'Late penalty'), ('total_days', 'Total days')),
                 out, f"attendance-deduction-{q['bsYear']}-{q['bsMonth']:02d}",
                 extra={'cutoff': cutoff.isoformat() if isinstance(cutoff, date) else str(cutoff)})
