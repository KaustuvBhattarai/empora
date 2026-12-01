"""
Attendance reports, the ad-hoc report builder and saved reports (port of apps/api/src/modules/reports/routes.ts and
the builder half of catalog.ts). HR sees the active company, a manager the people they manage and themselves;
salary-based and device reports, and the builder, are HR only. Each report returns a Table (send_report / send_table
turn it into CSV for `?format=csv`). The people-based attendance reports take the People reports' branch and
department filters (placed_in); the device report takes a branch.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import (
    BooleanField, Count, Exists, ExpressionWrapper, F, IntegerField, OuterRef, Q, Subquery, Sum, TextField, Value,
)
from django.db.models.fields.json import KT
from django.db.models.functions import Coalesce, Now
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds

from empora.attendance.daily import day_details
from empora.attendance.repo import latest_days
from empora.company_settings.fields import JsonBool, JsonString, StrictSerializer
from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_manages, company_id_of, has_module, has_role, manages
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import (
    AttendanceDay, BsCalendar, Device, Employee, EmployeeAssignment, LeaveLedger, LeaveRequest, LeaveType,
    PunchEvent, SalaryAssignment, SavedReport,
)

from . import attendance_deduction, attendance_summary, leave_ledger, workday_summary
from . import overtime
from .adhoc import (ADHOC_DATASETS, AdhocDefinitionIn, build_adhoc_query, column_options, datasets as adhoc_datasets,
                    parse_definition, plain_dict)
from .attendance_deduction import deduction_fields
from .attendance_summary import summary_fields
from .csv import Table, to_fixed, cols, hours, npt_hhmm, table_response
from .summary import summarise


def query_serializer(name: str, fields: dict) -> type[serializers.Serializer]:
    """A query-string serializer with `format` (json|csv); field names may be Python keywords such as `from`."""
    return type(name, (serializers.Serializer,), {'format': serializers.ChoiceField(('json', 'csv'), required=False), **fields})


def _placement_fields() -> dict:
    """?branchId= and ?orgUnitId= (a department with the units below it), as the People reports take them."""
    return {'branchId': serializers.UUIDField(required=False), 'orgUnitId': serializers.UUIDField(required=False)}


FormatQuery = query_serializer('FormatQuery', {})
PlacedQuery = query_serializer('PlacedQuery', _placement_fields())
RangeQuery = query_serializer('RangeQuery', {'from': IsoDateField(), 'to': IsoDateField(), **_placement_fields()})
DateQuery = query_serializer('DateQuery', {'date': IsoDateField(), **_placement_fields()})
DevicesQuery = query_serializer('DevicesQuery', {'branchId': serializers.UUIDField(required=False)})
RegisterQuery = query_serializer('RegisterQuery', {'bsYear': serializers.IntegerField(),
                                                   'bsMonth': serializers.IntegerField(min_value=1, max_value=12),
                                                   'employeeId': serializers.UUIDField(required=False),
                                                   **_placement_fields()})
SummaryQuery = query_serializer('SummaryQuery', summary_fields(_placement_fields()))
DeductionQuery = query_serializer('DeductionQuery', deduction_fields(_placement_fields()))
LeaveMonthlyQuery = query_serializer('LeaveMonthlyQuery', leave_ledger.monthly_fields(_placement_fields()))
LeaveAnnualQuery = query_serializer('LeaveAnnualQuery', leave_ledger.annual_fields(_placement_fields()))
LeaveRangeQuery = query_serializer('LeaveRangeQuery', leave_ledger.range_fields(_placement_fields()))
WorkdayQuery = query_serializer('WorkdayQuery', workday_summary.workday_fields(_placement_fields()))
PunchAuditQuery = query_serializer('PunchAuditQuery', {'from': IsoDateField(), 'to': IsoDateField(),
                                                       'employeeId': serializers.UUIDField()})


def _q(serializer, query) -> dict:
    return plain(validate(serializer, query))


def _require(user: AuthUser, *roles: str) -> None:
    if not has_role(user, *roles):
        raise ForbiddenError(f'requires role {" or ".join(roles)}')


def team(user: AuthUser, employee: str = 'employee_id', on_date=None) -> Q:
    """HR sees everyone; otherwise the viewer and the people they manage (today, Nepal date)."""
    if has_role(user, 'hr'):
        return Q()
    return Q(**{employee: user.employee_id}) | Q(manages(user.employee_id, F(employee), on_date or npt_today()))


def placement(on_date, path: str, ref: str = 'pk') -> Subquery:
    """A value of the employee's placement on a date (branch, department, manager, employment type)."""
    on = date.fromisoformat(on_date) if isinstance(on_date, str) else on_date
    return Subquery(EmployeeAssignment.objects.filter(employee=OuterRef(ref), valid__contains=on).values(path)[:1])


def placed_in(cid: str, q: dict, *, ref: str = 'employee_id', on=None, on_ref: str | None = None, period=None) -> Q:
    """Rows whose employee works in the chosen branch and department (with the units below it): on a fixed date
    (`on`), on each row's own date (`on_ref`, so a transfer splits the rows at the day it happened) or at any time in
    a period. No filter chosen: every row. A branch or department of another company matches nobody."""
    if not (q.get('branchId') or q.get('orgUnitId')):
        return Q()
    from django.db.backends.postgresql.psycopg_any import DateRange
    from .people import _subtree
    a = EmployeeAssignment.objects.filter(employee=OuterRef(ref))
    if on_ref:
        a = a.filter(valid__contains=OuterRef(on_ref))
    elif period:
        a = a.filter(valid__overlap=DateRange(period[0], period[1], '[]'))
    else:
        a = a.filter(valid__contains=date.fromisoformat(on) if isinstance(on, str) else on)
    if q.get('branchId'):
        a = a.filter(branch_id=q['branchId'])
    if q.get('orgUnitId'):
        a = a.filter(org_unit_id__in=_subtree(cid, q['orgUnitId']))
    return Q(Exists(a))


DAY_FIELDS = ('status', 'first_in', 'last_out', 'worked_min', 'late_min', 'early_min', 'ot_min', 'flags')
# RigoHR's names for the day type and the attendance source (Daily Attendance, AT-7).
DAY_TYPE_LABEL = {'working': 'Working Day', 'weekly_off': 'Weekly Off', 'holiday': 'Holiday'}
SOURCE_LABEL = {'device': 'Device', 'web': 'Web', 'mobile': 'Mobile', 'kiosk': 'Kiosk', 'field': 'Out Attendance',
                'time_request': 'Time Request'}


def _flag(kind: str) -> Q:
    return Q(flags__contains=[{'kind': kind}])


def _skipped_in_reports(cid: str) -> list[str]:
    """People whose attendance rules say Skip in Att Report (attendance_tools/rules.py): left out of the daily, late and
    early (Rigo's Periodic Attendance Summary) and exceptions reports; the register and payroll still count them."""
    from empora.attendance_tools.rules import ids_with
    return sorted(ids_with(cid, 'skip_in_reports'))


def attendance_report(user: AuthUser, name: str, query: dict) -> Table:
    _require(user, 'hr', 'manager')
    cid = company_id_of(user)
    today = npt_today()
    days = latest_days().for_company(cid)

    if name == 'daily':
        q = _q(DateQuery, query)
        d = q['date']
        people = list(Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE).filter(team(user, 'id'))
                      .exclude(pk__in=_skipped_in_reports(cid))
                      .filter(placed_in(cid, q, ref='pk', on=d))
                      .annotate(branch_name=placement(d, 'branch__name_en'), department=placement(d, 'org_unit__name_en'))
                      .order_by('emp_code').values('id', 'emp_code', 'name_en', 'name_ne', 'branch_name', 'department',
                                                   'designation'))
        on_day = {r.pop('employee_id'): r for r in days.filter(local_date=d).values('employee_id', *DAY_FIELDS, 'shift_id')}
        # RigoHR Daily Attendance columns (AT-7): shift and office time, day type, leave, early in / late out, breaks and
        # where each check-in and check-out came from.
        details = day_details(cid, d, {e['id']: on_day.get(e['id']) or {} for e in people})
        out = []
        for e in people:
            v = on_day.get(e['id']) or dict.fromkeys((*DAY_FIELDS, 'shift_id'))
            v.pop('shift_id', None)
            x = details.get(e['id'], {})
            out.append({'emp_code': e['emp_code'], 'name_en': e['name_en'], 'name_ne': e['name_ne'], 'branch': e['branch_name'],
                        'department': e['department'], 'designation': e['designation'],
                        **v, 'status': v['status'] or 'NotComputed', 'arrival': npt_hhmm(v['first_in']),
                        'departure': npt_hhmm(v['last_out']), 'worked_hours': hours(v['worked_min']),
                        'ot_hours': hours(v['ot_min']),
                        'flags': json.dumps(v['flags'] if v['flags'] is not None else [], separators=(',', ':'), ensure_ascii=False),
                        'shift': x.get('shift_name') or x.get('shift_code'), 'office_time': x.get('office_time'),
                        'day_type': DAY_TYPE_LABEL.get(x.get('day_type')), 'event': x.get('leave_type'),
                        'early_in_min': x.get('early_in_min') or 0, 'late_out_min': x.get('late_out_min') or 0,
                        'break_out': npt_hhmm(x.get('break_out')), 'break_in': npt_hhmm(x.get('break_in')),
                        'in_source': SOURCE_LABEL.get(x.get('in_source')), 'out_source': SOURCE_LABEL.get(x.get('out_source')),
                        'in_place': x.get('in_place'), 'out_place': x.get('out_place'),
                        'in_note': x.get('in_note'), 'out_note': x.get('out_note')})
        return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('branch', 'Branch'), ('status', 'Status'),
                          ('arrival', 'Arrival'), ('departure', 'Departure'), ('worked_hours', 'Worked (h)'),
                          ('late_min', 'Late (min)'), ('early_min', 'Early out (min)'), ('ot_hours', 'OT (h)'), ('flags', 'Flags'),
                          ('department', 'Department'), ('designation', 'Job title'), ('shift', 'Shift'),
                          ('office_time', 'Office time'), ('day_type', 'Day type'), ('event', 'Event'),
                          ('early_in_min', 'Early in (min)'), ('late_out_min', 'Late out (min)'), ('break_out', 'Break out'),
                          ('break_in', 'Break in'), ('in_source', 'Check-in source'), ('out_source', 'Check-out source'),
                          ('in_place', 'In location/IP'), ('out_place', 'Out location/IP'), ('in_note', 'Check-in note'),
                          ('out_note', 'Check-out note')),
                     out, f"daily-{q['date']}", day=q['date'])

    if name == 'register':
        # Monthly attendance register, inspector-ready: one row per employee per calendar day of the BS month.
        q = _q(RegisterQuery, query)
        if q.get('employeeId'):
            assert_manages(user, q['employeeId'])
        bounds = bs_month_bounds(q['bsYear'], q['bsMonth'])
        start, end = date.fromisoformat(bounds['startAd']), date.fromisoformat(bounds['endAd'])
        people = (Employee.objects.for_company(cid).filter(Q(join_date__isnull=True) | Q(join_date__lte=end))
                  .filter(Q(exit_date__isnull=True) | Q(exit_date__gte=start)).filter(team(user, 'id'))
                  .filter(placed_in(cid, q, ref='pk', period=(start, end))))
        if q.get('employeeId'):
            people = people.filter(pk=q['employeeId'])
        people = list(people.order_by('emp_code').values('id', 'emp_code', 'name_en', 'name_ne'))
        ids = [e['id'] for e in people]
        calendar = dict(BsCalendar.objects.filter(ad_date__range=(start, end)).values_list('ad_date', 'bs_date'))
        stored = {(r['employee_id'], r['local_date']): r for r in days.filter(employee_id__in=ids, local_date__range=(start, end))
                  .values('employee_id', 'local_date', 'status', 'first_in', 'last_out', 'worked_min', 'break_min', 'ot_min',
                          'late_min')}
        leave_of: dict = {}            # per employee, so each row looks only at that person's leave (PERF-004)
        for lv in LeaveRequest.objects.filter(employee_id__in=ids, status=LeaveRequest.Status.APPROVED, from_date__lte=end,
                                              to_date__gte=start).values('employee_id', 'from_date', 'to_date', 'leave_type__code'):
            leave_of.setdefault(lv['employee_id'], []).append(lv)
        out = []
        for e in people:
            mine = leave_of.get(e['id'], [])
            d = start
            while d <= end:
                v = stored.get((e['id'], d)) or {}
                code = next((lv['leave_type__code'] for lv in mine if lv['from_date'] <= d <= lv['to_date']), None)
                out.append({'emp_code': e['emp_code'], 'name_en': e['name_en'], 'name_ne': e['name_ne'], 'bs_date': calendar.get(d),
                            'ad_date': d.isoformat(), 'arrival': npt_hhmm(v.get('first_in')), 'departure': npt_hhmm(v.get('last_out')),
                            'worked_hours': hours(v.get('worked_min')), 'ot_hours': hours(v.get('ot_min')),
                            'break_min': v.get('break_min') or 0, 'late_min': v.get('late_min') or 0, 'leave': code or '',
                            'status': v.get('status') or ''})
                d += timedelta(days=1)
        return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('bs_date', 'Date (BS)'), ('ad_date', 'Date (AD)'),
                          ('arrival', 'Arrival'), ('departure', 'Departure'), ('worked_hours', 'Worked (h)'),
                          ('break_min', 'Break (min)'), ('ot_hours', 'OT (h)'), ('late_min', 'Late (min)'), ('leave', 'Leave'),
                          ('status', 'Status')), out, f"register-{q['bsYear']}-{q['bsMonth']:02d}")

    if name == 'ot':
        # Rigo's Overtime Details (PP-24): by OT date or payroll period, posted or not, with the amount for HR.
        return overtime.details(user, cid, query, team(user))

    if name == 'ot-summary':
        # Rigo's Overtime Summary (PP-24): by month, branch and department.
        return overtime.summary(user, cid, query, team(user))

    if name == 'late-early':
        q = _q(RangeQuery, query)
        found = list(days.filter(local_date__range=(q['from'], q['to'])).filter(team(user))
                     .exclude(employee_id__in=_skipped_in_reports(cid))
                     .filter(placed_in(cid, q, on_ref='local_date'))
                     .values('employee_id').annotate(
                         emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                         late_days=Count('id', filter=Q(late_min__gt=0)), late_min=Coalesce(Sum('late_min'), 0),
                         early_days=Count('id', filter=Q(early_min__gt=0)), early_min=Coalesce(Sum('early_min'), 0),
                         absent_days=Count('id', filter=Q(status=AttendanceDay.Status.ABSENT)),
                         half_days=Count('id', filter=Q(status=AttendanceDay.Status.HALF_DAY)))
                     .order_by('-late_days', 'employee__emp_code'))
        out = [{k: x[k] for k in ('emp_code', 'name_en', 'late_days', 'late_min', 'early_days', 'early_min', 'absent_days',
                                  'half_days')} for x in found]
        return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('late_days', 'Late days'), ('late_min', 'Late (min)'),
                          ('early_days', 'Early-out days'), ('early_min', 'Early (min)'), ('absent_days', 'Absent'),
                          ('half_days', 'Half days')), out, f"late-early-{q['from']}_{q['to']}")

    if name == 'leave-balances':
        # Balance per employee and type; liability = what leaving today would pay for it, by the one encashment rule of
        # the final settlement and the payroll liability (PR-6, B23): the days the type's separation cap allows x
        # basic / the company's encashment divisor.
        from engines.payroll.encashment import encashment_amount
        from empora.leave.encashment import CAP_FIELDS, caps, exit_days
        from empora.payroll.leave_reports import divisor_on
        _require(user, 'hr')
        q = _q(PlacedQuery, query)
        people = list(Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
                      .filter(placed_in(cid, q, ref='pk', on=today)).order_by('emp_code')
                      .values('id', 'emp_code', 'name_en'))
        types = list(LeaveType.objects.for_company(cid).filter(active=True).exclude(accrual_basis=LeaveType.AccrualBasis.NONE)
                     .order_by('sort_order', 'code').values('id', 'code', *CAP_FIELDS))
        balance = {(r['employee_id'], r['leave_type_id']): r['n'] for r in LeaveLedger.objects.for_company(cid)
                   .values('employee_id', 'leave_type_id').annotate(n=Sum('delta_days'))}
        basic = dict(SalaryAssignment.objects.for_company(cid).filter(valid__contains=today)
                     .annotate(basic=KT('base_amounts__BASIC')).values_list('employee_id', 'basic'))
        divisor = divisor_on(cid, today.isoformat())
        out = []
        for e in people:
            pay = basic.get(e['id']) or None
            for t in types:
                raw = Decimal(balance.get((e['id'], t['id'])) or 0)
                b = raw.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                days = exit_days(raw, caps(t))
                liability = to_fixed(encashment_amount(days, pay, divisor), 2) if days is not None and pay is not None else ''
                out.append({'emp_code': e['emp_code'], 'name_en': e['name_en'], 'leave_type': t['code'], 'balance': str(b),
                            'encashable': t['encashable'], 'liability_npr': liability})
        return Table(cols(('emp_code', 'Emp code'), ('name_en', 'Name'), ('leave_type', 'Leave type'), ('balance', 'Balance (days)'),
                          ('encashable', 'Encashable'), ('liability_npr', 'Liability (NPR)')), out, 'leave-balances')

    if name == 'headcount':
        # A manager counts the people they manage, like every other report here, not the company (SEC-A-27 note 6).
        _q(FormatQuery, query)
        found = list(Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE).filter(team(user, 'id'))
                     .annotate(branch_name=Coalesce(placement(today, 'branch__name_en'), Value('(no branch)'), output_field=TextField()),
                               unit_name=Coalesce(placement(today, 'org_unit__name_en'), Value('(no unit)'), output_field=TextField()),
                               employment=placement(today, 'employment_type'))
                     .values('branch_name', 'unit_name', 'employment')
                     .annotate(headcount=Count('id'), female=Count('id', filter=Q(gender=Employee.Gender.FEMALE)),
                               male=Count('id', filter=Q(gender=Employee.Gender.MALE)))
                     .order_by('branch_name', 'unit_name', 'employment'))
        out = [{'branch': x['branch_name'], 'org_unit': x['unit_name'], 'employment_type': x['employment'],
                'headcount': x['headcount'], 'female': x['female'], 'male': x['male']} for x in found]
        return Table(cols(('branch', 'Branch'), ('org_unit', 'Unit'), ('employment_type', 'Type'), ('headcount', 'Headcount'),
                          ('female', 'Female'), ('male', 'Male')), out, 'headcount')

    if name == 'exceptions-summary':
        q = _q(RangeQuery, query)
        found = list(days.filter(local_date__range=(q['from'], q['to'])).filter(team(user))
                     .exclude(employee_id__in=_skipped_in_reports(cid))
                     .filter(placed_in(cid, q, on_ref='local_date'))
                     .values('local_date').annotate(
                         incomplete=Count('id', filter=Q(status=AttendanceDay.Status.INCOMPLETE)),
                         absent=Count('id', filter=Q(status=AttendanceDay.Status.ABSENT)),
                         ot_unapproved=Count('id', filter=_flag('OTPreapprovalMissing')),
                         ot_cap=Count('id', filter=_flag('OTCapExceeded')),
                         late=Count('id', filter=Q(late_min__gt=0)))
                     .order_by('local_date'))
        return Table(cols(('local_date', 'Date'), ('incomplete', 'Incomplete'), ('absent', 'Absent'), ('late', 'Late'),
                          ('ot_unapproved', 'OT without approval'), ('ot_cap', 'OT cap exceeded')),
                     found, f"exceptions-{q['from']}_{q['to']}")

    if name == 'devices':
        _require(user, 'hr')
        q = _q(DevicesQuery, query)
        punches_today = (PunchEvent.objects.filter(device=OuterRef('pk'), local_date=today).values('device')
                         .annotate(n=Count('*')).values('n')[:1])
        unattended = (Device.Vendor.MOBILE, Device.Vendor.KIOSK, Device.Vendor.MANUAL)
        found = list(Device.objects.for_company(cid).filter(**({'branch_id': q['branchId']} if q.get('branchId') else {}))
                     .annotate(offline=ExpressionWrapper(
                                   Q(status=Device.Status.ACTIVE) & ~Q(vendor__in=unattended)
                                   & (Q(last_seen_at__isnull=True) | Q(last_seen_at__lt=Now() - timedelta(seconds=120))),
                                   output_field=BooleanField()),
                               punches_today=Coalesce(Subquery(punches_today, output_field=IntegerField()), 0))
                     .order_by('status', 'serial_no')
                     .values('serial_no', 'name', 'vendor', 'status', 'fw_version', 'last_handshake_at', 'last_seen_at', 'offline',
                             'punches_today'))
        return Table(cols(('serial_no', 'Serial'), ('name', 'Name'), ('vendor', 'Vendor'), ('status', 'Status'),
                          ('fw_version', 'Firmware'), ('last_seen_at', 'Last seen'), ('offline', 'Offline'),
                          ('punches_today', 'Punches today')), found, 'device-health')

    if name == 'punch-audit':
        q = _q(PunchAuditQuery, query)
        assert_manages(user, q['employeeId'])
        found = (PunchEvent.objects.for_company(cid).filter(employee_id=q['employeeId'], local_date__range=(q['from'], q['to']))
                 .annotate(superseded=Exists(PunchEvent.objects.filter(supersedes_id=OuterRef('id'))),
                           reason=KT('raw__reason'))
                 .order_by('punched_at')
                 .values('id', 'local_date', 'punched_at', 'direction', 'verify_mode', 'source', 'device_sn', 'ingested_at',
                         'supersedes_id', 'superseded', 'reason', 'vendor', 'device_user_pin', 'device_local_time',
                         'idempotency_key', 'gateway_signature', 'signing_key_id'))
        # Each punch's gateway signature is checked as it is exported (SEC-B-16, empora.devices.signatures).
        from empora.devices.signatures import punch_signature_statuses
        found = list(found)
        signed = punch_signature_statuses(found)
        keep = ('id', 'local_date', 'punched_at', 'direction', 'verify_mode', 'source', 'device_sn', 'ingested_at',
                'supersedes_id', 'superseded', 'reason')
        out = [{**{k: x[k] for k in keep}, 'time': npt_hhmm(x['punched_at']), 'signature': signed[str(x['id'])]}
               for x in found]
        return Table(cols(('local_date', 'Date'), ('time', 'Time'), ('direction', 'Direction'), ('verify_mode', 'Verify'),
                          ('source', 'Source'), ('device_sn', 'Device'), ('superseded', 'Superseded'), ('reason', 'Reason'),
                          ('signature', 'Signature')),
                     out, f"punches-{q['employeeId']}")

    if name in ('attendance-matrix', 'attendance-periodic'):
        # RigoHR's Attendance Summary and Periodic Attendance Summary (AT-9).
        q = _q(SummaryQuery, query)
        build = attendance_summary.matrix if name == 'attendance-matrix' else attendance_summary.periodic
        return build(cid, user, q, days, team=team, placed_in=placed_in)

    if name == 'attendance-deduction':
        # RigoHR's Attendance Deduction (AT-5): ABS and LWP of this month (CM) and carried from the last (PM).
        _require(user, 'hr')
        return attendance_deduction.report(cid, user, _q(DeductionQuery, query), days, team=team, placed_in=placed_in)

    if name in ('leave-monthly', 'leave-annual', 'leave-adjustments', 'leave-log'):
        # RigoHR's Monthly and Annual Leave Balances, Leave Adjustment Report and Leave Logs (LV-13), from the ledger.
        _require(user, 'hr')
        serializer, build = {'leave-monthly': (LeaveMonthlyQuery, leave_ledger.monthly),
                             'leave-annual': (LeaveAnnualQuery, leave_ledger.annual),
                             'leave-adjustments': (LeaveRangeQuery, leave_ledger.adjustments),
                             'leave-log': (LeaveRangeQuery, leave_ledger.log)}[name]
        return build(cid, user, _q(serializer, query), placed_in=placed_in)

    if name == 'workday-summary':
        # RigoHR's Workday Summary and its Leavewise Detail (LV-14).
        return workday_summary.report(cid, user, _q(WorkdayQuery, query), days, team=team, placed_in=placed_in)

    raise NotFoundError('not found')


ATTENDANCE_REPORTS = ('daily', 'register', 'ot', 'ot-summary', 'late-early', 'leave-balances', 'headcount', 'exceptions-summary',
                      'devices', 'punch-audit', 'attendance-matrix', 'attendance-periodic', 'attendance-deduction',
                      'leave-monthly', 'leave-annual', 'leave-adjustments', 'leave-log', 'workday-summary')


# ---------------------------------------------------------------- ad-hoc report builder (HR)

# Who may use the builder at all; each dataset then names its own roles (HR only, but for Pay master, RP-1).
BUILDER_ROLES = ('hr', 'payroll_admin')


def _may_run(user: AuthUser, dataset: str) -> None:
    ds = ADHOC_DATASETS.get(dataset)
    if ds is not None and not has_role(user, *ds.roles):
        raise ForbiddenError(f'requires role {" or ".join(ds.roles)}')


def builder_datasets(user: AuthUser) -> dict:
    _require(user, *BUILDER_ROLES)
    return adhoc_datasets(lambda module: has_module(user, module), company_id_of(user), npt_today(),
                          may=lambda ds: has_role(user, *ds.roles))


def builder_options(user: AuthUser, query: dict) -> dict:
    """The pick list of a builder column (RigoHR's filter dropdowns), from the active company only, for a dataset the
    user may run."""
    _require(user, *BUILDER_ROLES)
    dataset = str(query.get('dataset') or '')
    _may_run(user, dataset)
    ds = ADHOC_DATASETS.get(dataset)
    if ds is not None and ds.module and not has_module(user, ds.module):
        raise ForbiddenError(f'{ds.label} needs the {ds.module} module')
    return {'values': column_options(str(query.get('dataset') or ''), str(query.get('column') or ''), company_id_of(user),
                                     npt_today())}


def run_adhoc(user: AuthUser, definition, *, csv: bool = False, name: str = 'report'):
    """Preview (at most 100 rows, with the total) or, with csv=True, a CSV download of up to 10,000 rows (audited)."""
    _require(user, *BUILDER_ROLES)
    d = parse_definition(definition)
    _may_run(user, d['dataset'])
    allowed = lambda module: has_module(user, module)  # noqa: E731
    if d.get('summary'):
        # Counts by one or two columns, split by a third, with subtotals (RP-5): the same Table on screen and in the CSV.
        table = summarise(d, company_id_of(user), npt_today().isoformat(), name, allowed)
        if csv:
            audit('export', 'adhoc_report', actor_id=user.id, after={'dataset': d['dataset'], 'summary': d['summary'],
                                                                      'rows': len(table.rows)})
            return table_response(table)
        return table.to_dict()
    built = build_adhoc_query(d, company_id_of(user), npt_today().isoformat(), 10_000 if csv else 100, allowed)
    found = built.fetch()
    if csv:
        audit('export', 'adhoc_report', actor_id=user.id, after={'dataset': d['dataset'], 'columns': d['columns'], 'rows': len(found)})
        return table_response(Table(built.columns, found, name))
    total = built.count.count()
    return {'columns': [c.to_dict() for c in built.columns], 'rows': found, 'total': total, 'limited': total > len(found)}


class SavedReportIn(StrictSerializer):
    name = JsonString(min_length=1, max_length=120, allow_blank=False, trim_whitespace=True)
    description = JsonString(max_length=500, trim_whitespace=True, required=False, allow_null=True)
    shared = JsonBool(default=False)
    definition = AdhocDefinitionIn()


SAVED_FIELDS = ('id', 'name', 'description', 'shared', 'definition', 'updated_at')


def _saved_body(body) -> dict:
    b = validate(SavedReportIn, body)
    return {**b, 'definition': plain_dict(b['definition'])}


def list_saved(user: AuthUser) -> list[dict]:
    _require(user, *BUILDER_ROLES)
    found = (SavedReport.objects.for_company(company_id_of(user)).filter(Q(created_by_id=user.id) | Q(shared=True))
             .annotate(mine=ExpressionWrapper(Q(created_by_id=user.id), output_field=BooleanField()),
                       owner_name=F('created_by__name'))
             .order_by('name')
             .values('id', 'name', 'description', 'shared', 'definition', 'mine', 'owner_name', 'updated_at'))
    # Only the reports of datasets this user may run.
    return [r for r in found if (ds := ADHOC_DATASETS.get((r['definition'] or {}).get('dataset'))) is None
            or has_role(user, *ds.roles)]


def _saved_row(report_id) -> dict:
    r = SavedReport.objects.filter(pk=report_id).values(*SAVED_FIELDS).get()
    return {**r, 'mine': True}


@transaction.atomic
def create_saved(user: AuthUser, body: dict) -> dict:
    _require(user, *BUILDER_ROLES)
    b = _saved_body(body)
    _may_run(user, b['definition']['dataset'])
    r = SavedReport.objects.create(company_id=company_id_of(user), name=b['name'], description=b.get('description'),
                                   shared=b['shared'], definition=b['definition'], created_by_id=user.id)
    audit('create', 'saved_report', actor_id=user.id, row_id=str(r.pk), after={'name': b['name'], 'dataset': b['definition']['dataset']})
    return _saved_row(r.pk)


def _own_saved(user: AuthUser, report_id: str) -> dict:
    parse_uuid(report_id)
    r = (SavedReport.objects.for_company(company_id_of(user)).filter(pk=report_id)
         .values('id', 'created_by_id', 'shared', 'definition', 'name').first())
    if not r or (str(r['created_by_id']) != user.id and not r['shared']):
        raise NotFoundError('report not found')
    return r


def run_saved(user: AuthUser, report_id: str, *, csv: bool = False):
    """Saved definitions are validated again when run."""
    _require(user, *BUILDER_ROLES)
    r = _own_saved(user, report_id)
    return run_adhoc(user, r['definition'], csv=csv, name=r['name'])


@transaction.atomic
def update_saved(user: AuthUser, report_id: str, body: dict) -> dict:
    _require(user, *BUILDER_ROLES)
    r = _own_saved(user, report_id)
    if str(r['created_by_id']) != user.id:
        raise ForbiddenError('only the person who saved this report can change it')
    b = _saved_body(body)
    _may_run(user, b['definition']['dataset'])
    SavedReport.objects.filter(pk=r['id']).update(name=b['name'], description=b.get('description'), shared=b['shared'],
                                                  definition=b['definition'], updated_at=Now())
    return _saved_row(r['id'])


@transaction.atomic
def delete_saved(user: AuthUser, report_id: str) -> None:
    _require(user, *BUILDER_ROLES)
    r = _own_saved(user, report_id)
    if str(r['created_by_id']) != user.id:
        raise ForbiddenError('only the person who saved this report can delete it')
    SavedReport.objects.filter(pk=r['id']).delete()
    audit('delete', 'saved_report', actor_id=user.id, row_id=str(r['id']), before={'name': r['name']})
