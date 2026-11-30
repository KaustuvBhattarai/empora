"""
The pay run's Leave & Absence and Allowance & OT lists (docs/rigo-parity/07-payroll-processing.md PP-9; Rigo: Salary
Processing step 2 and step 3), from the same sources the calculation uses (runs._compute):

- Unpaid days per employee: Absent (absences, half days, and working days with no schedule where the company made
  them unpaid), Unpaid leave (unpaid leave days and half days, the weekly offs and holidays an unpaid leave charged, and
  unpaid leave by the hour), the applied late-arrival Penalty, and Total, which is the payslip's unpaid days.
- Pending: everyone with leave, a time correction or hand-entered attendance still waiting in the period, each linked to
  its request in Approvals.
- The day-by-day sheet of one employee adds up to their Total.
- Overtime: Posted (marked paid when the run was locked), To be paid (approved hours the next calculation pays) and
  Waiting approval (detected, not yet approved).
- The cut-off line: when attendance was locked and by whom, the last device contact, and days processed out of total.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Max

from empora.attendance.repo import latest_days
from empora.core.bsdate import bs_label
from empora.db.models import (AppUser, AttendanceChangeRequest, AuditLog, Device, EmployeeAssignment, LatePenalty, LeaveRequest, OtSlip,
                              Payslip, RegularisationRequest)

from . import completeness, settlement
from . import runs as svc
from .numbers import iso, iso_ms

Day = svc.Day
ZERO, HALF, ONE = Decimal('0'), Decimal('0.5'), Decimal('1')
SALARY_RUNS = (svc.RunType.REGULAR, svc.RunType.FINAL_SETTLEMENT)


def _fx(v: Decimal) -> str:
    return f'{v:.2f}'


def day_cut(status: str, flags) -> tuple[Decimal, Decimal, str | None]:
    """(absent, unpaid leave, event) for one attendance day, as runs.LOSS_OF_PAY counts it."""
    kinds = {f.get('kind') for f in flags or [] if isinstance(f, dict)}
    unpaid = 'UnpaidLeave' in kinds
    if status == Day.ABSENT and 'HalfDayLeave' in kinds:
        return (HALF, HALF, 'Half day absent, half day unpaid leave') if unpaid else (HALF, ZERO, 'Half day absent')
    if status == Day.ABSENT:
        return ONE, ZERO, 'Absent'
    if status == Day.HALF_DAY:
        return HALF, ZERO, 'Half day'
    if status == Day.ON_LEAVE and unpaid:
        return ZERO, ONE, 'Unpaid leave'
    if status == Day.HALF_DAY_LEAVE and unpaid:
        return ZERO, HALF, 'Half day unpaid leave'
    if status in (Day.WEEKLY_OFF, Day.HOLIDAY) and 'UnpaidDayOff' in kinds:
        return ZERO, ONE, f"{'Weekly off' if status == Day.WEEKLY_OFF else 'Holiday'} inside unpaid leave"
    return ZERO, ZERO, None


def _context(cid: str, run: dict) -> dict:
    """The pay period, the people the run pays (with their employment window and branch) and the unscheduled-day rule."""
    pp = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    emps = [e for e in svc.active_employees(cid, pp, run) if e['assignment']]
    end = date.fromisoformat(pp['end_ad'])
    ids = [e['id'] for e in emps]
    branch = {str(e): b for e, b in EmployeeAssignment.objects.for_company(cid).filter(employee_id__in=ids, valid__contains=end)
              .values_list('employee_id', 'branch__name_en')}
    is_final = run['run_type'] == svc.RunType.FINAL_SETTLEMENT
    people = []
    for e in emps:
        from_ = e['join_date'] if e['join_date'] and e['join_date'] > pp['start_ad'] else pp['start_ad']
        to = e['exit_date'] if e['exit_date'] and e['exit_date'] < pp['end_ad'] else pp['end_ad']
        paid_by = settlement.regular_payslip(cid, e['id'], pp['id']) if is_final else None
        people.append({'employeeId': e['id'], 'empCode': e['emp_code'], 'name': e.get('name_en'), 'branch': branch.get(e['id']),
                       'from': from_, 'to': to, 'carriesSalary': run['run_type'] == svc.RunType.REGULAR or (is_final and not paid_by),
                       'otEligible': bool(e['ot_eligible'])})
    people.sort(key=lambda p: p['empCode'] or '')
    return {'pp': pp, 'people': people, 'unscheduledUnpaid': svc.payroll_policy(cid)['unscheduledDays'] == 'unpaid'}


def _days(cid: str, ctx: dict, only: str | None = None) -> dict[str, list[dict]]:
    """Each employee's unpaid days, one entry per day or penalty: {date, bs, event, kind, days}."""
    people = [p for p in ctx['people'] if not only or p['employeeId'] == only]
    window = {p['employeeId']: p for p in people}
    out: dict[str, list[dict]] = {p['employeeId']: [] for p in people}
    pp = ctx['pp']
    for eid, d, status, flags in (latest_days().for_company(cid)
                                  .filter(employee_id__in=list(window), local_date__range=(pp['start_ad'], pp['end_ad']))
                                  .order_by('local_date').values_list('employee_id', 'local_date', 'status', 'flags')):
        p = window[str(eid)]
        day = iso(d)
        if not p['from'] <= day <= p['to']:
            continue
        absent, unpaid, event = day_cut(status, flags)
        if status == Day.UNSCHEDULED and p['carriesSalary'] and ctx['unscheduledUnpaid']:
            absent, event = ONE, 'Working day with no schedule (unpaid by company policy)'
        if event:
            for kind, n in (('absent', absent), ('unpaidLeave', unpaid)):
                if n:
                    out[p['employeeId']].append({'date': day, 'bs': bs_label(day), 'event': event, 'kind': kind, 'days': n})
    # Unpaid leave taken by the hour (runs._attendance): its fraction of a day.
    for eid, d, n in (LeaveRequest.objects.for_company(cid)
                      .filter(employee_id__in=list(window), status=LeaveRequest.Status.APPROVED, from_time__isnull=False,
                              leave_type__paid=False, from_date__range=(pp['start_ad'], pp['end_ad']))
                      .values_list('employee_id', 'from_date', 'days_requested')):
        p, day = window[str(eid)], iso(d)
        if p['from'] <= day <= p['to'] and n:
            out[p['employeeId']].append({'date': day, 'bs': bs_label(day), 'event': 'Unpaid leave by the hour', 'kind': 'unpaidLeave',
                                         'days': Decimal(n)})
    # Applied late-arrival penalties of the BS month, on the run that carries the salary.
    for eid, n, late in (LatePenalty.objects.for_company(cid)
                         .filter(employee_id__in=[e for e, p in window.items() if p['carriesSalary']], bs_year=pp['bs_year'],
                                 bs_month=pp['bs_month'], status=LatePenalty.Status.APPLIED, unpaid_days__gt=0)
                         .values_list('employee_id', 'unpaid_days', 'late_days')):
        out[str(eid)].append({'date': None, 'bs': None, 'event': f'Late arrival penalty ({late} late {"day" if late == 1 else "days"})',
                              'kind': 'penalty', 'days': Decimal(n)})
    return out


def _totals(entries: list[dict]) -> dict:
    t = {'absent': ZERO, 'unpaidLeave': ZERO, 'penalty': ZERO}
    for x in entries:
        t[x['kind']] += x['days']
    return {**{k: _fx(v) for k, v in t.items()}, 'total': _fx(sum(t.values(), ZERO))}


def _pending(cid: str, ctx: dict) -> list[dict]:
    """Leave, time corrections and hand-entered attendance still waiting in the period, per employee."""
    pp = ctx['pp']
    by_id = {p['employeeId']: p for p in ctx['people']}
    items: dict[str, list[dict]] = {}

    def add(eid, item):
        items.setdefault(str(eid), []).append(item)
    for rid, eid, f, t, n, name in (LeaveRequest.objects.for_company(cid)
                                    .filter(employee_id__in=list(by_id), status=LeaveRequest.Status.PENDING,
                                            from_date__lte=pp['end_ad'], to_date__gte=pp['start_ad'])
                                    .order_by('from_date')
                                    .values_list('id', 'employee_id', 'from_date', 'to_date', 'days_requested', 'leave_type__name_en')):
        add(eid, {'kind': 'leave', 'id': str(rid), 'what': f'{name} leave', 'from': iso(f), 'until': iso(t), 'days': _fx(Decimal(n)),
                  'link': '/approvals?kind=leave_request'})
    for rid, eid, d, kind in (RegularisationRequest.objects.for_company(cid)
                              .filter(employee_id__in=list(by_id), status=RegularisationRequest.Status.PENDING,
                                      local_date__range=(pp['start_ad'], pp['end_ad']))
                              .order_by('local_date').values_list('id', 'employee_id', 'local_date', 'kind')):
        add(eid, {'kind': 'time', 'id': str(rid), 'what': f"Time correction ({str(kind).replace('_', ' ')})", 'from': iso(d),
                  'until': iso(d), 'days': None, 'link': '/approvals?kind=regularisation_request'})
    lo, hi = str(pp['start_ad']), str(pp['end_ad'])
    for rid, summary in (AttendanceChangeRequest.objects.for_company(cid)
                         .filter(status=AttendanceChangeRequest.Status.PENDING).values_list('id', 'summary')):
        summary = summary if isinstance(summary, dict) else {}
        dates = sorted(str(d) for d in summary.get('dates') or [] if lo <= str(d) <= hi)
        for eid in {str(e) for e in summary.get('employeeIds') or []} & set(by_id):
            if dates:
                add(eid, {'kind': 'attendance', 'id': str(rid), 'what': 'Attendance entered by hand', 'from': dates[0],
                          'until': dates[-1], 'days': None, 'link': '/approvals?kind=attendance_change_request'})
    out = []
    for eid, xs in items.items():
        p = by_id[eid]
        out.append({k: p[k] for k in ('employeeId', 'empCode', 'name', 'branch')} | {'requests': xs})
    out.sort(key=lambda r: r['empCode'] or '')
    return out


def cutoff(cid: str, ctx: dict) -> dict:
    """When attendance was locked and by whom, the last contact from a device, and days processed out of total."""
    pp = ctx['pp']
    by = None
    if pp.get('attendance_locked_at'):
        actor = (AuditLog.objects.filter(table_name='payroll_period', row_id=str(pp['id']), action='lock_attendance')
                 .order_by('occurred_at').values_list('actor_id', flat=True).first())
        by = AppUser.objects.for_company(cid).filter(pk=actor).values_list('name', flat=True).first() if actor else None
    last_device = Device.objects.for_company(cid).aggregate(t=Max('last_seen_at'))['t']
    today = completeness.today()
    expected = 0
    for p in ctx['people']:
        hi = min(p['to'], today)
        if p['from'] <= hi:
            expected += (date.fromisoformat(hi) - date.fromisoformat(p['from'])).days + 1
    done = (latest_days().for_company(cid).filter(employee_id__in=[p['employeeId'] for p in ctx['people']],
                                                  local_date__range=(pp['start_ad'], min(pp['end_ad'], today))).count()
            if expected else 0)
    return {'attendanceLockedAt': iso_ms(pp['attendance_locked_at']) if pp.get('attendance_locked_at') else None,
            'attendanceLockedBy': by, 'lastDeviceSync': iso_ms(last_device) if last_device else None,
            'daysProcessed': min(done, expected), 'daysExpected': expected}


def absence(cid: str, run: dict, state: str) -> dict:
    """GET /payroll/runs/:id/absence?state=settled|pending."""
    ctx = _context(cid, run)
    head = {'state': state, 'cutoff': cutoff(cid, ctx), 'period': {'from': ctx['pp']['start_ad'], 'to': ctx['pp']['end_ad']}}
    if state == 'pending':
        rows = _pending(cid, ctx)
        return {**head, 'rows': rows, 'counts': {'pending': len(rows)}}
    days = _days(cid, ctx)
    rows = []
    for p in ctx['people']:
        t = _totals(days[p['employeeId']])
        if Decimal(t['total']):
            rows.append({k: p[k] for k in ('employeeId', 'empCode', 'name', 'branch')} | t)
    total = sum((Decimal(r['total']) for r in rows), ZERO)
    return {**head, 'rows': rows, 'counts': {'settled': len(rows), 'pending': len(_pending(cid, ctx)), 'days': _fx(total)}}


def absence_days(cid: str, run: dict, employee_id: str) -> dict:
    """GET /payroll/runs/:id/absence/:employeeId: the day-by-day sheet; its days add up to Total."""
    ctx = _context(cid, run)
    p = next((x for x in ctx['people'] if x['employeeId'] == employee_id), None)
    if p is None:
        from empora.core.errors import NotFoundError
        raise NotFoundError('this run does not pay this employee')
    entries = _days(cid, ctx, employee_id)[employee_id]
    return {k: p[k] for k in ('employeeId', 'empCode', 'name', 'branch')} | {
        'days': [{**x, 'days': _fx(x['days'])} for x in entries], **_totals(entries)}


def _hours(minutes: int) -> str:
    return _fx(Decimal(minutes) / Decimal(60))


def overtime(cid: str, run: dict, state: str) -> dict:
    """GET /payroll/runs/:id/overtime?state=posted|to_pay|waiting, with the counts of all three."""
    ctx = _context(cid, run)
    pp = ctx['pp']
    by_id = {p['employeeId']: p for p in ctx['people']}
    groups: dict[str, dict[str, list]] = {'posted': {}, 'to_pay': {}, 'waiting': {}}
    if run['run_type'] in SALARY_RUNS:
        # Posted: the slips this run's lock marked paid.
        slips = Payslip.objects.for_company(cid).filter(run_id=run['id']).values('id')
        for eid, d, m in (OtSlip.objects.for_company(cid).filter(status=OtSlip.Status.POSTED, posted_payslip_id__in=slips)
                          .values_list('employee_id', 'local_date', 'approved_min')):
            groups['posted'].setdefault(str(eid), []).append((iso(d), m or 0))
        if not run['locked_at']:
            night = svc.night_premium_on(cid)
            for p in ctx['people']:
                if p['otEligible']:
                    for s in svc.payable_ot_slips(p['employeeId'], p['from'], p['to'], True, night=night):
                        groups['to_pay'].setdefault(p['employeeId'], []).append((s['date'], s['min']))
    for eid, d, m in (OtSlip.objects.for_company(cid).filter(employee_id__in=list(by_id), status=OtSlip.Status.DETECTED,
                                                                local_date__range=(pp['start_ad'], pp['end_ad']))
                      .values_list('employee_id', 'local_date', 'detected_min')):
        groups['waiting'].setdefault(str(eid), []).append((iso(d), m or 0))

    def summary(g):
        return {'employees': len(g), 'slips': sum(len(v) for v in g.values()), 'hours': _hours(sum(m for v in g.values() for _, m in v))}
    rows = []
    for eid, xs in groups[state].items():
        p = by_id.get(eid) or {'employeeId': eid, 'empCode': None, 'name': None, 'branch': None}
        rows.append({k: p[k] for k in ('employeeId', 'empCode', 'name', 'branch')}
                    | {'slips': len(xs), 'hours': _hours(sum(m for _, m in xs)), 'dates': sorted(d for d, _ in xs)})
    rows.sort(key=lambda r: r['empCode'] or '')
    return {'state': state, 'rows': rows, 'counts': {k: summary(v) for k, v in groups.items()}, 'locked': bool(run['locked_at'])}
