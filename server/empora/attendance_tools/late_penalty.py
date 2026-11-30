"""
The stored late penalty calculation (AT-3) for Rigo's Progressive and Direct Cut-Off penalty policies, its review by HR
and the explicit Send to Payroll (docs/rigo-parity/04-attendance-time.md; Rigo's Late Attendance Penalty and Direct
Cut-Off reports).

Flow, as in Rigo: Run calculation (or Recalculate) for a BS month -> HR reviews each person's In and Out minutes by
day, the totals and the penalty days, and may Edit total penalty days with a note -> Send to Payroll. Sending writes a
late_penalty row per person (no leave is taken: Rigo deducts the days in payroll), and the pay run reduces every income
head by those penalty days pro rata (payroll/runs.py, engines/payroll/compute.py). Recalculate replaces the lines not
sent yet (an edited total is kept); a sent line stays until its penalty is reversed, and is then calculated afresh
without its edited total. Everything is refused once the month’s regular pay run is locked.

The days come from the stored attendance days (attendance_day, newest version), never from the attendance engine
itself: a check-in's minutes late are the day's late_min plus the shift's grace (late_min counts after the shift's
grace), and the same for check-outs. Only working days with a check-in count: leave, work from home, approved travel,
holidays, weekly offs and absences are left out. People with Skip Penalty in their attendance rules (rules.py) get no
line; their own day and month grace minutes replace the policy's.

Public interface: calculate(user, body), report(user, query), edit_line(user, line_id, body), send(user, body),
export_csv(user, query), mine(company_id, employee_id, y, m), mark_reversed(company_id, penalty_id),
payroll_penalty_days(company_id, employee_id, y, m), preflight_warnings(company_id, y, m).
"""
from __future__ import annotations

import csv as csv_module
import io
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, OuterRef, Subquery, Sum
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.attendance.repo import latest_days
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module, has_role
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (
    AttendanceDay, EmployeeAssignment, LatePenalty, LatePenaltyLine, LatePenaltyRun, TravelRequest,
)

from . import penalty_calc
from .rules import rules_by_employee

Day = AttendanceDay.Status
Line = LatePenaltyLine.Status
STYLES = ('progressive', 'cutoff')
STYLE_NAME = dict(LatePenaltyRun.Style.choices)
COUNTED = (Day.PRESENT, Day.HALF_DAY, Day.HALF_DAY_LEAVE, Day.INCOMPLETE)
HALF = (Day.HALF_DAY, Day.HALF_DAY_LEAVE)
TRAVELLING = (TravelRequest.Status.APPROVED, TravelRequest.Status.SETTLING, TravelRequest.Status.SETTLED)
PAYROLL_TAG = 'penalty_days'            # late_penalty.rule.payroll for days the pay run takes pro rata from every head


class MonthIn(serializers.Serializer):
    bsYear = serializers.IntegerField(min_value=2000, max_value=2100)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)


# `from` is a Python keyword, so this serializer is built with type() (DRF collects the fields from the dict).
CalculateIn = type('CalculateIn', (MonthIn,), {
    'from': serializers.DateField(required=False, input_formats=['iso-8601']),
    'to': serializers.DateField(required=False, input_formats=['iso-8601']),
})
MAX_PERIOD_DAYS = 62


class ReportIn(MonthIn):
    branchId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)
    onlyWithPenalty = serializers.BooleanField(required=False, default=False)


class EditLineIn(serializers.Serializer):
    """Rigo "Edit total penalty days": a new total (null puts the calculated one back) and a note."""
    overrideDays = serializers.FloatField(min_value=0, max_value=31, allow_null=True)
    note = serializers.CharField(min_length=3, max_length=300, required=False, allow_blank=True)

    def validate_overrideDays(self, v):
        if v is not None and abs(v * 4 - round(v * 4)) >= 1e-9:
            raise serializers.ValidationError('Invalid number: must be a multiple of 0.25')
        return v


class SendIn(MonthIn):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), max_length=2000, required=False)


def _num(v) -> float | int:
    f = float(v)
    return int(f) if f.is_integer() else f


def _policy(company_id: str) -> dict:
    from .services import extras_policy
    return extras_policy(company_id)['latePenalty']


def _locked(company_id: str, y: int, m: int) -> bool:
    from .services import month_locked
    return month_locked(company_id, y, m)


def _require_hr(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _require_staff(user: AuthUser) -> tuple[str, str | None]:
    """HR (everyone) or a manager (their team: their own employee id)."""
    if has_module(user, 'attendance'):
        return company_id_of(user), None
    if not has_role(user, 'manager'):
        raise ForbiddenError('requires role hr, attendance_admin or manager')
    return company_id_of(user), str(user.employee_id or '00000000-0000-0000-0000-000000000000')


# ---------------------------------------------------------------- the days

def _grace(style: str, block: dict, own: dict) -> dict:
    """The person's grace (their attendance rules) or the policy's."""
    def pick(k, default):
        return own[k] if own.get(k) is not None else default
    if style == 'progressive':
        return {'dayIn': pick('dayGraceInMin', block['checkIn']['dailyGraceMin']),
                'dayOut': pick('dayGraceOutMin', block['checkOut']['dailyGraceMin']),
                'monthIn': pick('monthGraceInMin', block['checkIn']['monthlyGraceMin']),
                'monthOut': pick('monthGraceOutMin', block['checkOut']['monthlyGraceMin'])}
    return {'dayIn': pick('dayGraceInMin', block['checkIn']['graceMin']),
            'dayOut': pick('dayGraceOutMin', block['checkOut']['graceMin']), 'monthIn': 0, 'monthOut': 0}


def _span(start, end, break_min) -> int:
    if start is None or end is None:
        return 0
    a, b = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    return max(0, (b - a if b > a else b + 1440 - a) - (break_min or 0))


def _travel_days(company_id: str, ids, start: date, till: date) -> set[tuple[str, date]]:
    out = set()
    for emp, a, b in (TravelRequest.objects.for_company(company_id)
                      .filter(employee_id__in=ids, status__in=TRAVELLING, from_date__lte=till, to_date__gte=start)
                      .values_list('employee_id', 'from_date', 'to_date')):
        d = max(a, start)
        while d <= min(b, till):
            out.add((str(emp), d))
            d += timedelta(days=1)
    return out


def _facts(company_id: str, start: date, till: date) -> dict[str, dict]:
    """Per employee: the counted working days of the period as day facts, and the totals the report shows."""
    rows = (latest_days().for_company(company_id).filter(local_date__range=(start, till), status__in=COUNTED,
                                                         first_in__isnull=False)
            .order_by('employee_id', 'local_date')
            .values('employee_id', 'local_date', 'status', 'last_out', 'late_min', 'early_min', 'worked_min',
                    grace_in=F('shift__grace_in_min'), grace_out=F('shift__grace_out_min'), start=F('shift__start_time'),
                    end=F('shift__end_time'), brk=F('shift__break_minutes')))
    rows = list(rows)
    travel = _travel_days(company_id, {r['employee_id'] for r in rows}, start, till)
    out: dict[str, dict] = {}
    for r in rows:
        emp = str(r['employee_id'])
        if (emp, r['local_date']) in travel:
            continue
        o = out.setdefault(emp, {'days': [], 'present': Decimal(0), 'worked': 0, 'expected': 0})
        half = r['status'] in HALF
        late = r['late_min'] + (r['grace_in'] or 0) if r['late_min'] > 0 else 0
        early = r['early_min'] + (r['grace_out'] or 0) if r['early_min'] > 0 else 0
        o['days'].append({'date': r['local_date'].isoformat(), 'late': int(late), 'early': int(early), 'hasIn': True,
                          'hasOut': r['last_out'] is not None})
        o['present'] += Decimal('0.5') if half else Decimal(1)
        o['worked'] += r['worked_min'] or 0
        span = _span(r['start'], r['end'], r['brk'])
        o['expected'] += span // 2 if half else span
    return out


# ---------------------------------------------------------------- calculate

def _month(y: int, m: int) -> tuple[date, date]:
    b = bs_month_bounds(y, m)
    return date.fromisoformat(b['startAd']), date.fromisoformat(b['endAd'])


def _period_of(company_id: str, y: int, m: int, start: date | None, end: date | None) -> tuple[date, date]:
    """The days a calculation for the payroll month counts: the dates asked for, else the period stored with the month's
    run, else the BS month. A period is at most 62 days and never overlaps another month's, so a day counts once."""
    run = (LatePenaltyRun.objects.for_company(company_id).filter(bs_year=y, bs_month=m)
           .values('period_from', 'period_to').first())
    month_start, month_end = _month(y, m)
    if start is None and end is None and run and run['period_from'] and run['period_to']:
        start, end = run['period_from'], run['period_to']
    start, end = start or month_start, end or month_end
    if start > end:
        raise BadRequestError('the period must end on or after its first day', {'fields': {'to': 'before from'}})
    if (end - start).days + 1 > MAX_PERIOD_DAYS:
        raise BadRequestError(f'a period can be at most {MAX_PERIOD_DAYS} days', {'fields': {'to': 'too long'}})
    for o in (LatePenaltyRun.objects.for_company(company_id).exclude(bs_year=y, bs_month=m)
              .values('bs_year', 'bs_month', 'period_from', 'period_to')):
        a, b = (o['period_from'], o['period_to']) if o['period_from'] and o['period_to'] else _month(o['bs_year'], o['bs_month'])
        if a <= end and start <= b:
            raise ConflictError(f"the period overlaps the one calculated for {bs_month_name(o['bs_year'], o['bs_month'])} "
                                f'({a.isoformat()} to {b.isoformat()}); a day is counted once')
    return start, end


def calculate_month(company_id: str, y: int, m: int, actor_id: str, start: date | None = None,
                    end: date | None = None) -> dict:
    """Run calculation (or Recalculate) for the payroll month's period up to yesterday ("calculated till"). The period
    is the BS month, or a custom date range (AT-18)."""
    rule = _policy(company_id)
    style = rule['style']
    if style not in STYLES:
        raise ConflictError('the late penalty policy is the count of late days; choose the Progressive or the Direct '
                            'Cut-Off penalty policy to calculate penalty days')
    if not rule['enabled']:
        raise ConflictError('turn the late-arrival penalty on first')
    if _locked(company_id, y, m):
        raise ConflictError(f'{bs_month_name(y, m)} payroll is locked; penalties can no longer change')
    start, end = _period_of(company_id, y, m, start, end)
    till = min(end, npt_today() - timedelta(days=1))
    if till < start:
        raise ConflictError(f'{bs_month_name(y, m)} has no finished day to calculate yet')
    block = rule[style]
    with transaction.atomic():
        run, _ = LatePenaltyRun.objects.for_company(company_id).select_for_update().get_or_create(
            company_id=company_id, bs_year=y, bs_month=m,
            defaults={'style': style, 'rule': block, 'calculated_till': till, 'calculated_by_id': actor_id,
                      'period_from': start, 'period_to': end})
        LatePenaltyRun.objects.for_company(company_id).filter(pk=run.pk).update(
            style=style, rule=block, calculated_till=till, calculated_at=Now(), calculated_by_id=actor_id,
            period_from=start, period_to=end)
        old = LatePenaltyLine.objects.for_company(company_id).filter(run_id=run.pk)
        sent = {str(e) for e in old.filter(status=Line.SENT).values_list('employee_id', flat=True)}
        kept = {str(r['employee_id']): r for r in old.filter(status=Line.NOT_SENT, override_days__isnull=False)
                .values('employee_id', 'override_days', 'override_note', 'override_by_id', 'override_at')}
        old.exclude(status=Line.SENT).delete()
        facts = _facts(company_id, start, till)
        exempt = {str(x) for x in rule.get('exemptEmployeeIds') or []}
        own = rules_by_employee(company_id, list(facts))
        made = []
        for emp, f in facts.items():
            if emp in sent or emp in exempt or own[emp]['skipLatePenalty']:
                continue
            g = _grace(style, block, own[emp])
            res = (penalty_calc.progressive if style == 'progressive' else penalty_calc.cutoff)(f['days'], block, g)
            k = kept.get(emp) or {}
            made.append(LatePenaltyLine(
                run_id=run.pk, employee_id=emp, day_minutes=res['grid'], present_days=f['present'], worked_min=f['worked'],
                expected_min=f['expected'], total_late=res['totalLate'], total_early=res['totalEarly'],
                grace_in=res['graceIn'], grace_out=res['graceOut'], net_late=res['netLate'], net_early=res['netEarly'],
                in_days=res['inDays'], out_days=res['outDays'], breakdown=res['breakdown'], calculated_days=res['days'],
                override_days=k.get('override_days'), override_note=k.get('override_note'),
                override_by_id=k.get('override_by_id'), override_at=k.get('override_at')))
        LatePenaltyLine.objects.bulk_create(made)
        audit('calculate_late_penalty', 'late_penalty_run', actor_id=actor_id, row_id=str(run.pk),
              after={'bsYear': y, 'bsMonth': m, 'style': style, 'from': start.isoformat(), 'to': end.isoformat(),
                     'calculatedTill': till.isoformat(), 'lines': len(made),
                     'withPenalty': sum(1 for x in made if x.calculated_days > 0), 'keptSent': len(sent)})
    return {'lines': len(made), 'sent': len(sent), 'calculatedTill': till.isoformat(), 'from': start.isoformat(),
            'to': end.isoformat()}


def calculate(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/penalties/calculate {bsYear, bsMonth, from?, to?}: the payroll month the penalty days go
    to, and the period counted (the BS month unless from and to say otherwise; a recalculation keeps the period)."""
    company_id = _require_hr(user)
    q = validate(CalculateIn, body)
    return calculate_month(company_id, q['bsYear'], q['bsMonth'], user.id, q.get('from'), q.get('to'))


# ---------------------------------------------------------------- the report

def _final(line: dict) -> Decimal:
    return line['override_days'] if line['override_days'] is not None else line['calculated_days']


LINE_FIELDS = ('id', 'employee_id', 'day_minutes', 'present_days', 'worked_min', 'expected_min', 'total_late',
               'total_early', 'grace_in', 'grace_out', 'net_late', 'net_early', 'in_days', 'out_days', 'breakdown',
               'calculated_days', 'override_days', 'override_note', 'override_at', 'status', 'late_penalty_id', 'sent_at')


def _line_out(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r['emp_code'], 'name': r['name_en'],
            'branch': r.get('branch_name'), 'days': r['day_minutes'], 'presentDays': _num(r['present_days']),
            'workedMin': r['worked_min'], 'expectedMin': r['expected_min'], 'totalLate': r['total_late'],
            'totalEarly': r['total_early'], 'graceIn': r['grace_in'], 'graceOut': r['grace_out'], 'netLate': r['net_late'],
            'netEarly': r['net_early'], 'inDays': _num(r['in_days']), 'outDays': _num(r['out_days']),
            'breakdown': r['breakdown'], 'calculatedDays': _num(r['calculated_days']),
            'overrideDays': None if r['override_days'] is None else _num(r['override_days']),
            'overrideNote': r['override_note'], 'overrideBy': r.get('override_by_name'),
            'overrideAt': r['override_at'], 'penaltyDays': _num(_final(r)), 'status': r['status'],
            'statusLabel': Line(r['status']).label, 'penaltyId': str(r['late_penalty_id']) if r['late_penalty_id'] else None,
            'sentAt': r['sent_at']}


def _lines(company_id: str, run: LatePenaltyRun, q: dict, manager_employee_id: str | None = None) -> list[dict]:
    on = run.calculated_till
    placed = (EmployeeAssignment.objects.for_company(company_id)
              .filter(employee_id=OuterRef('employee_id'), valid__contains=on))
    qs = (LatePenaltyLine.objects.for_company(company_id).filter(run_id=run.pk)
          .annotate(branch_id=Subquery(placed.values('branch_id')[:1]),
                    branch_name=Subquery(placed.values('branch__name_en')[:1])))
    if manager_employee_id is not None:
        from empora.core.auth import manages
        qs = qs.filter(manages(manager_employee_id, F('employee_id')))
    if q.get('branchId'):
        qs = qs.filter(branch_id=q['branchId'])
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    rows = [_line_out(r) for r in qs.values(*LINE_FIELDS, 'branch_name', emp_code=F('employee__emp_code'),
                                            name_en=F('employee__name_en'), override_by_name=F('override_by__name'))]
    if q.get('onlyWithPenalty'):
        rows = [r for r in rows if r['penaltyDays'] > 0]
    rows.sort(key=lambda r: (-(r['penaltyDays']), collate_key(r['empCode'])))
    return rows


def _run_out(company_id: str, run: LatePenaltyRun | None) -> dict | None:
    if not run:
        return None
    r = (LatePenaltyRun.objects.for_company(company_id).filter(pk=run.pk)
         .values('id', 'style', 'rule', 'calculated_till', 'calculated_at', 'sent_at', 'period_from', 'period_to',
                 calculated_by_name=F('calculated_by__name'), sent_by_name=F('sent_by__name')).get())
    start, end = _month(run.bs_year, run.bs_month)
    return {'id': str(r['id']), 'style': r['style'], 'styleName': STYLE_NAME[r['style']], 'rule': r['rule'],
            'from': (r['period_from'] or start).isoformat(), 'to': (r['period_to'] or end).isoformat(),
            'calculatedTill': r['calculated_till'].isoformat(), 'calculatedAt': r['calculated_at'],
            'calculatedBy': r['calculated_by_name'], 'sentAt': r['sent_at'], 'sentBy': r['sent_by_name']}


def _dates(start: date, till: date) -> list[dict]:
    out, d = [], start
    while d <= till:
        out.append({'date': d.isoformat(), 'bsDay': ad_to_bs(d).day})
        d += timedelta(days=1)
    return out


def report_for(company_id: str, y: int, m: int, q: dict, manager_employee_id: str | None = None) -> dict:
    run = LatePenaltyRun.objects.for_company(company_id).filter(bs_year=y, bs_month=m).first()
    month_start, month_end = _month(y, m)
    start = (run.period_from if run and run.period_from else month_start)
    end = (run.period_to if run and run.period_to else month_end)
    lines = _lines(company_id, run, q, manager_employee_id) if run else []
    return {'run': plain(_run_out(company_id, run)), 'lines': plain(lines),
            'period': {'from': start.isoformat(), 'to': end.isoformat(), 'monthStart': month_start.isoformat(),
                       'monthEnd': month_end.isoformat()},
            'dates': _dates(start, run.calculated_till if run else end),
            'totals': {'people': len(lines), 'withPenalty': sum(1 for x in lines if x['penaltyDays'] > 0),
                       'notSent': sum(1 for x in lines if x['status'] != Line.SENT and x['penaltyDays'] > 0),
                       'sent': sum(1 for x in lines if x['status'] == Line.SENT),
                       'penaltyDays': _num(sum(Decimal(str(x['penaltyDays'])) for x in lines))}}


def report(user: AuthUser, query: dict) -> dict:
    """GET /attendance-tools/penalties for the Progressive and Direct Cut-Off policies: the stored calculation."""
    from .services import month_locked
    company_id, manager = _require_staff(user)
    q = plain(validate(ReportIn, query))
    rule = _policy(company_id)
    return {'rule': rule, 'style': rule['style'], 'locked': month_locked(company_id, q['bsYear'], q['bsMonth']),
            **report_for(company_id, q['bsYear'], q['bsMonth'], q, manager)}


# ---------------------------------------------------------------- edit total, send, reverse

def edit_line(user: AuthUser, line_id: str, body: dict) -> dict:
    """PATCH /attendance-tools/penalties/lines/<id>: Edit total penalty days with a note (or put the calculated total
    back with overrideDays null). Only a line not sent yet; never your own."""
    company_id = _require_hr(user)
    b = plain(validate(EditLineIn, body))
    with transaction.atomic():
        ln = (LatePenaltyLine.objects.for_company(company_id).select_for_update().select_related('run')
              .filter(pk=parse_uuid(line_id)).first())
        if not ln:
            raise NotFoundError('penalty line not found')
        if user.employee_id and str(ln.employee_id) == str(user.employee_id):
            raise ForbiddenError('someone else must edit your own late penalty')
        if ln.status == Line.SENT:
            raise ConflictError('this penalty was sent to payroll; reverse it first')
        if _locked(company_id, ln.run.bs_year, ln.run.bs_month):
            raise ConflictError('the payroll for this month is locked; penalties can no longer change')
        note = (b.get('note') or '').strip()
        if b['overrideDays'] is not None and len(note) < 3:
            raise BadRequestError('add a note saying why the total penalty days are changed')
        before = {'overrideDays': None if ln.override_days is None else _num(ln.override_days), 'note': ln.override_note}
        mine = LatePenaltyLine.objects.for_company(company_id).filter(pk=ln.pk)
        if b['overrideDays'] is None:
            mine.update(override_days=None, override_note=None, override_by_id=None, override_at=None)
        else:
            mine.update(override_days=Decimal(str(b['overrideDays'])), override_note=note, override_by_id=user.id,
                        override_at=Now())
        audit('edit_late_penalty', 'late_penalty_line', actor_id=user.id, row_id=str(ln.pk), before=before,
              after={'overrideDays': b['overrideDays'], 'note': note or None, 'calculatedDays': _num(ln.calculated_days),
                     'employeeId': str(ln.employee_id)})
    return {'ok': True}


def send_month(company_id: str, y: int, m: int, employee_ids: list[str] | None, actor_id: str,
               actor_employee_id: str | None) -> dict:
    """Send to Payroll: each line not sent yet becomes a late_penalty row with its penalty days (the edited total when
    there is one) for the pay run; a line of 0 days is marked sent with nothing for payroll."""
    from empora.notifications.service import notify, user_id_for_employee
    if _locked(company_id, y, m):
        raise ConflictError(f'{bs_month_name(y, m)} payroll is locked; penalties can no longer change')
    run = LatePenaltyRun.objects.for_company(company_id).select_for_update().filter(bs_year=y, bs_month=m).first()
    if not run:
        raise ConflictError(f'run the calculation for {bs_month_name(y, m)} first')
    label = bs_month_name(y, m)
    lines = (LatePenaltyLine.objects.for_company(company_id).select_for_update(of=('self',))
             .filter(run_id=run.pk).exclude(status=Line.SENT))
    if employee_ids is not None:
        lines = lines.filter(employee_id__in=employee_ids)
    sent = skipped = 0
    days_sent = Decimal(0)
    for ln in lines.order_by('employee_id'):
        emp = str(ln.employee_id)
        if actor_employee_id and emp == str(actor_employee_id):
            skipped += 1
            continue
        days = ln.override_days if ln.override_days is not None else ln.calculated_days
        penalty_id = None
        if days > 0:
            b = ln.breakdown or {}
            fields = dict(late_days=int(b.get('irregularDays') or b.get('lateDays') or 0),
                          late_minutes=ln.total_late, penalty_days=days, leave_days=0, leave_type_id=None, unpaid_days=days,
                          rule={'style': run.style, 'payroll': PAYROLL_TAG, 'lineId': str(ln.pk), 'runId': str(run.pk),
                                'calculatedDays': _num(ln.calculated_days),
                                **({'overrideNote': ln.override_note} if ln.override_days is not None else {})},
                          applied_by_id=actor_id)
            p = (LatePenalty.objects.for_company(company_id).select_for_update()
                 .filter(employee_id=emp, bs_year=y, bs_month=m).first())
            if p and p.status == LatePenalty.Status.APPLIED:
                skipped += 1        # an earlier penalty of this month is in payroll already: reverse it first
                continue
            if p:
                LatePenalty.objects.for_company(company_id).filter(pk=p.pk).update(
                    **fields, status=LatePenalty.Status.APPLIED, applied_at=Now(), reversed_by_id=None, reversed_at=None,
                    reverse_reason=None)
                penalty_id = str(p.pk)
            else:
                penalty_id = str(LatePenalty.objects.create(company_id=company_id, employee_id=emp, bs_year=y, bs_month=m,
                                                            **fields).pk)
            notify(company_id=company_id, user_id=user_id_for_employee(emp), employee_id=emp,
                   template='attendance.late_penalty', title='Late attendance penalty',
                   body=f'{_num(days)} penalty day(s) for late attendance in {label} were sent to payroll. They are '
                        'deducted from this month’s pay.', payload={'penaltyId': penalty_id})
            days_sent += days
        LatePenaltyLine.objects.for_company(company_id).filter(pk=ln.pk).update(
            status=Line.SENT, late_penalty_id=penalty_id, sent_at=Now(), sent_by_id=actor_id)
        audit('send_late_penalty', 'late_penalty_line', actor_id=actor_id, row_id=str(ln.pk),
              after={'employeeId': emp, 'bsYear': y, 'bsMonth': m, 'style': run.style, 'penaltyDays': _num(days),
                     'calculatedDays': _num(ln.calculated_days), 'penaltyId': penalty_id,
                     **({'overrideNote': ln.override_note} if ln.override_days is not None else {})})
        sent += 1
    if sent:
        LatePenaltyRun.objects.for_company(company_id).filter(pk=run.pk).update(sent_at=Now(), sent_by_id=actor_id)
    return {'sent': sent, 'skipped': skipped, 'penaltyDays': _num(days_sent)}


def send(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/penalties/apply for the Progressive and Direct Cut-Off policies (Rigo "Send to
    Payroll")."""
    company_id = _require_hr(user)
    b = plain(validate(SendIn, body))
    rule = _policy(company_id)
    if not rule['enabled']:
        raise ConflictError('turn the late-arrival penalty on first')
    me = str(user.employee_id) if user.employee_id else None
    if b.get('employeeIds') is not None and me and me in b['employeeIds']:
        raise ForbiddenError('someone else must apply your own late penalty')
    with transaction.atomic():
        out = send_month(company_id, b['bsYear'], b['bsMonth'], b.get('employeeIds'), user.id, me)
    return {**out, 'applied': out['sent']}


def mark_reversed(company_id: str, penalty_id: str) -> None:
    """A sent penalty was reversed: its line can be recalculated and sent again."""
    LatePenaltyLine.objects.for_company(company_id).filter(late_penalty_id=penalty_id, status=Line.SENT).update(
        status=Line.REVERSED)


# ---------------------------------------------------------------- payroll, self-service, CSV

def payroll_penalty_days(company_id: str, employee_id: str, y: int, m: int) -> float:
    """Penalty days HR sent to payroll for the month (applied penalties of the Progressive or Direct Cut-Off policy)."""
    total = (LatePenalty.objects.for_company(company_id)
             .filter(employee_id=employee_id, bs_year=y, bs_month=m, status=LatePenalty.Status.APPLIED,
                     rule__contains={'payroll': PAYROLL_TAG}).aggregate(d=Sum('unpaid_days'))['d'])
    return _num(total or 0)


def preflight_warnings(company_id: str, y: int, m: int) -> list[dict]:
    """Pay run pre-flight: the month was never calculated, or calculated penalty days were not sent to payroll."""
    run = LatePenaltyRun.objects.for_company(company_id).filter(bs_year=y, bs_month=m).first()
    if not run:
        return [{'code': 'late_penalties_not_calculated', 'count': 0,
                 'message': 'Late penalty days for this month have not been calculated (Late Attendance Penalty)'}]
    due = [r for r in LatePenaltyLine.objects.for_company(company_id).filter(run_id=run.pk).exclude(status=Line.SENT)
           .values('calculated_days', 'override_days', emp_code=F('employee__emp_code')) if _final(r) > 0]
    if not due:
        return []
    return [{'code': 'late_penalties_pending', 'count': len(due),
             'message': 'Late penalty days for this month are calculated but not sent to payroll',
             'employees': [f"{r['emp_code']}: {_num(_final(r))} day(s)" for r in due]}]


def mine(company_id: str, employee_id: str, y: int, m: int) -> dict | None:
    """The employee's own line of the month (My attendance), or None when not calculated."""
    run = LatePenaltyRun.objects.for_company(company_id).filter(bs_year=y, bs_month=m).first()
    if not run:
        return None
    r = (LatePenaltyLine.objects.for_company(company_id).filter(run_id=run.pk, employee_id=employee_id)
         .values('calculated_days', 'override_days', 'status', 'breakdown', 'total_late', 'total_early').first())
    if not r:
        return None
    return {'calculatedTill': run.calculated_till.isoformat(), 'penaltyDays': _num(_final(r)), 'status': r['status'],
            'statusLabel': Line(r['status']).label, 'breakdown': r['breakdown'], 'totalLate': r['total_late'],
            'totalEarly': r['total_early']}


def export_csv(user: AuthUser, query: dict) -> tuple[str, str]:
    """GET /attendance-tools/penalties/export: the month's report as CSV (one In and one Out row per person, a column per
    day, then the totals)."""
    company_id, manager = _require_staff(user)
    q = plain(validate(ReportIn, query))
    out = report_for(company_id, q['bsYear'], q['bsMonth'], q, manager)
    if not out['run']:
        raise NotFoundError('this month has not been calculated')
    dates = out['dates']
    buf = io.StringIO()
    w = csv_module.writer(buf, lineterminator='\r\n')
    w.writerow(['EID', 'Name', 'Branch', 'Row', *[f"{d['bsDay']} ({d['date']})" for d in dates], 'Total minutes',
                'Present days', 'Late check-ins', 'Very late check-ins (C/O)', 'Early check-outs',
                'Very early check-outs (C/O)', 'No check-out', 'Irregular days', 'Penalty slab', 'Slab days',
                'Cut-off days check-in', 'Cut-off days check-out', 'Incomplete attendance days', 'Grace', 'Net minutes',
                'Penalty days (in/out)', 'Calculated penalty days', 'Edited total', 'Note', 'Total penalty days', 'Status'])
    for ln in out['lines']:
        by_date = {d['date']: d for d in ln['days']}
        b = ln['breakdown'] or {}
        for side, key in (('In', 'in'), ('Out', 'out')):
            first = side == 'In'
            extra = ([ln['presentDays'], b.get('lateCheckIns', b.get('lateDays', '')), b.get('veryLateCheckIns', ''),
                      b.get('earlyCheckOuts', b.get('earlyDays', '')), b.get('veryEarlyCheckOuts', ''),
                      b.get('incomplete', ''), b.get('irregularDays', ''), b.get('slabReached') or '',
                      b.get('slabDays', ''), b.get('cutoffInDays', ''), b.get('cutoffOutDays', ''),
                      b.get('incompleteDays', '')] if first else [''] * 12)
            w.writerow([ln['empCode'], ln['name'], ln['branch'] or '', side,
                        *[by_date.get(d['date'], {}).get(key, '') or '' for d in dates],
                        ln['totalLate'] if first else ln['totalEarly'], *extra,
                        ln['graceIn'] if first else ln['graceOut'], ln['netLate'] if first else ln['netEarly'],
                        ln['inDays'] if first else ln['outDays'],
                        *([ln['calculatedDays'], '' if ln['overrideDays'] is None else ln['overrideDays'],
                           ln['overrideNote'] or '', ln['penaltyDays'], ln['statusLabel']] if first else [''] * 5)])
    return f"late-penalty-{q['bsYear']}-{q['bsMonth']:02d}.csv", buf.getvalue()

