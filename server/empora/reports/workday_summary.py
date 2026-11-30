"""
RigoHR's Workday Summary (LV-14), as the `workday-summary` attendance report: per employee over a period, the total
days, weekly offs, public holidays, absent days, days on travel, days worked, the percentage worked (days worked divided
by the total days), paid leave and unpaid leave. The `leavewise` view adds one column per leave type.

Each day is shared out the way the attendance summary and payroll share it (attendance.summary.day_code): a half day
of leave beside a half day worked counts 0.5 in each. A day nothing else claims is a weekly off or a public holiday by
its status, and anything left (a day not calculated yet, an unscheduled day, before the joining date) is "Other days",
so the categories always add up to the total days. Hourly leave counts as a fraction of a day (its days), paid or unpaid
by the type, and comes out of the day worked.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Sum
from rest_framework import serializers

from empora.attendance.summary import ZERO, day_code, days_of, leave_codes, number
from empora.core.auth import AuthUser
from empora.db.models import AttendanceDay, LeaveRequest, LeaveType

from .attendance_summary import _people, _period, _stored
from .csv import Table, cols

S = AttendanceDay.Status
ONE = Decimal(1)
PARTS = ('weekly_offs', 'public_holidays', 'absent', 'travel', 'worked', 'paid_leave', 'unpaid_leave', 'other')


def workday_fields(placement_fields: dict) -> dict:
    from empora.core.validation import IsoDateField
    return {'from': IsoDateField(), 'to': IsoDateField(), 'employeeId': serializers.UUIDField(required=False),
            'view': serializers.ChoiceField(('summary', 'leavewise'), required=False), **placement_fields}


def report(cid, user: AuthUser, q: dict, days, *, team, placed_in) -> Table:
    from .service import placement
    start, end = _period(q)
    leavewise = q.get('view') == 'leavewise'
    people = _people(cid, user, q, start, end, team=team, placed_in=placed_in)
    ids = [e['id'] for e in people]
    stored = _stored(days, ids, start, end)
    codes = leave_codes(cid, ids, start, end)
    period = list(days_of(start, end))
    types = list(LeaveType.objects.for_company(cid).order_by('sort_order', 'code').values('id', 'code', 'name_en', 'paid'))
    from empora.db.models import Employee
    places = {str(r['id']): r for r in (Employee.objects.for_company(cid).filter(pk__in=ids)
                                        .annotate(branch_name=placement(end, 'branch__name_en'),
                                                  department=placement(end, 'org_unit__name_en'))
                                        .values('id', 'branch_name', 'department', 'designation'))}
    # Leave taken by the hour: days as a fraction, by the type's code, paid or not.
    hourly: dict = {}
    for r in (LeaveRequest.objects.for_company(cid).filter(employee_id__in=ids, status=LeaveRequest.Status.APPROVED,
                                                         from_time__isnull=False, from_date__range=(start, end))
              .values('employee_id', 'leave_type__code', 'leave_type__paid').annotate(n=Sum('days_requested'))):
        hourly.setdefault(str(r['employee_id']), []).append((r['leave_type__code'], r['leave_type__paid'], Decimal(r['n'])))

    out = []
    for e in people:
        eid = str(e['id'])
        t = dict.fromkeys(PARTS, ZERO)
        by_type: dict[str, Decimal] = {}
        for d in period:
            v = stored.get((eid, d))
            code = codes.get((eid, d))
            _, shares = day_code(v, code)
            t['absent'] += shares['absent']
            t['travel'] += shares['travel']
            t['worked'] += shares['present']
            t['paid_leave'] += shares['leave']
            t['unpaid_leave'] += shares['upl']
            for k in ('leave', 'upl'):
                if shares[k] > 0:
                    name = code or ('UPL' if k == 'upl' else 'L')
                    by_type[name] = by_type.get(name, ZERO) + shares[k]
            rest = ONE - sum(shares.values())
            # A half day worked beside half-day leave shares one day between present and leave; nothing is left.
            rest = max(ZERO, rest)
            if rest > 0:
                status = (v or {}).get('status')
                if status == S.WEEKLY_OFF:
                    t['weekly_offs'] += rest
                elif status == S.HOLIDAY:
                    t['public_holidays'] += rest
                else:
                    t['other'] += rest
        for name, paid, n in hourly.get(eid, []):
            t['paid_leave' if paid else 'unpaid_leave'] += n
            t['worked'] = max(ZERO, t['worked'] - n)        # the hours of leave come out of the day worked
            by_type[name] = by_type.get(name, ZERO) + n
        total = Decimal(len(period))
        pct = (t['worked'] / total * 100).quantize(Decimal('0.1')) if total else Decimal('0.0')
        place = places.get(eid, {})
        row = {'employee_id': eid, 'emp_code': e['emp_code'], 'name_en': e['name_en'], 'designation': place.get('designation') or '',
               'branch': place.get('branch_name') or '', 'department': place.get('department') or '',
               'total_days': len(period), **{k: number(t[k]) for k in PARTS}, 'percentage': str(pct)}
        if leavewise:
            row.update({f"lt_{x['code']}": number(by_type[x['code']]) if x['code'] in by_type else '0' for x in types})
        out.append(row)
    base = [('emp_code', 'Emp code'), ('name_en', 'Name'), ('designation', 'Job title'), ('branch', 'Branch'),
            ('department', 'Department'), ('total_days', 'Total days'), ('weekly_offs', 'Weekly holidays'),
            ('public_holidays', 'Public holidays'), ('absent', 'Absent days'), ('travel', 'On travel'),
            ('worked', 'Total days worked'), ('percentage', 'Percentage'), ('paid_leave', 'Paid leaves'),
            ('unpaid_leave', 'Unpaid leaves'), ('other', 'Other days')]
    if leavewise:
        base += [(f"lt_{x['code']}", x['name_en']) for x in types]
    return Table(cols(*base), out, f'workday-summary-{start}_{end}' + ('-leavewise' if leavewise else ''),
                 extra={'view': 'leavewise' if leavewise else 'summary'})
