"""
Attendance corrections (port of apps/api/src/modules/regularisation/routes.ts, plan §5.4): missed punches, work from
home, on duty, half day and shift change requests, approved through the workflow engine. An approved missed punch
becomes a real, attributable punch_event row; every approval queues a recompute of the day.

Time requests (RigoHR's Time Request and Assign Time, docs/rigo-parity/04-attendance-time.md AT-6): a missed-punch
request holds one line per day, each with a check-in and a check-out (the check-out may be on the next day), a note for
each and the device check-in and check-out recorded when it was asked. Who started it is kept as RigoHR's "Initiated
By": the employee ('self'); someone filing it for them through their approval chain ('manager': a line manager, or HR
with "Send for approval instead"); or HR's Assign Time ('admin'), which is approved at once without the chain, audited,
within the same daily limits for hand-entered attendance as a manual punch (attendance_tools.second_approval).

Also the HR "Fix a punch" entry (POST /punch/manual in the TS API) and the offline clock-in flush
(lib/offlinePunch.ts), which files a missed-punch correction for a clock-in made without a connection.

Bodies use the TS camelCase shape (validated with the serializers in serializers.py), so the JSON endpoints, the pages
and the tests share one code path. Every query is scoped to the user's ACTIVE company.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from django.db import IntegrityError, transaction
from django.db.models import Exists, F, Func, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Now

from engines.attendance import NPT_OFFSET_MIN

from empora.core import clock
from empora.core.audit import audit
from empora.core.auth import MODULE_ROLES, AuthUser, company_id_of, has_module, has_role, manages, via_proxy
from empora.core.bsdate import bs_iso, bs_label
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.scoping import is_uuid
from empora.core.settings_store import get_setting
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Company, Device, Employee, EmployeeAssignment, PunchEvent, RegularisationLine,
                              RegularisationRequest, Shift, WorkflowInstance)
from empora.notifications.service import notify, user_id_for_employee
from empora.workflow.service import (DecisionContext, assert_manages, cancel_workflow, register_handler,
                                     start_workflow)

from .filters import RequestFilter
from .serializers import (AssignTimeIn, CorrectionIn, CorrectionQueryIn, HrPunchIn, OfflineClockIn, RecordedQueryIn,
                          TimeRequestIn)

Kind = RegularisationRequest.Kind
Status = RegularisationRequest.Status
InitiatedBy = RegularisationRequest.InitiatedBy
Line = RegularisationLine

KINDS = tuple(Kind.values)
STATUSES = tuple(Status.values)
OBJECT_TYPE = 'regularisation_request'
NPT = clock.NPT
# Punch local dates and device times use the fixed +05:45 offset the attendance engine uses (engines.attendance), not
# the tz database, which puts Nepal on +05:30 before 1986; the two must attribute a punch to the same day.
PUNCH_TZ = timezone(timedelta(minutes=NPT_OFFSET_MIN))
UNIQUE_VIOLATION = '23505'


def _days_between(a: str, b: str) -> int:
    """b - a in whole days for two ISO dates."""
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def kind_label(kind: str) -> str:
    """'Work from home' or the kind with its first underscore as a space ('missed punch'), as the TS text."""
    return 'Work from home' if kind == Kind.WFH else str(kind).replace('_', ' ', 1)


def npt_today() -> str:
    return clock.npt_today().isoformat()


def _parse_instant(s: str) -> datetime:
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        raise BadRequestError('punchTime must be an ISO date-time')
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _npt_date(at: datetime) -> str:
    """The Nepal calendar date of an instant."""
    return at.astimezone(PUNCH_TZ).date().isoformat()


def _device_local_time(at: datetime) -> str:
    """'YYYY-MM-DD HH:MM:SS' in Nepal time, the device_local_time column."""
    return at.astimezone(PUNCH_TZ).strftime('%Y-%m-%d %H:%M:%S')


def _hhmm(at: datetime | None) -> str:
    """'HH:MM' in Nepal time; '' for no time."""
    return at.astimezone(PUNCH_TZ).strftime('%H:%M') if at else ''


def span_label(dates) -> str:
    """'3 Mangsir 2083', or '3 Mangsir 2083 to 5 Mangsir 2083' for several days."""
    ds = sorted({str(d) for d in dates})
    if not ds:
        return ''
    return bs_label(ds[0]) if len(ds) == 1 else f'{bs_label(ds[0])} to {bs_label(ds[-1])}'


def _insert_punch(**fields) -> str | None:
    """Insert a punch_event; None when the idempotency key (with punched_at) is already there (INSERT ... ON CONFLICT
    DO NOTHING). A savepoint keeps the caller's transaction usable after the duplicate."""
    try:
        with transaction.atomic():
            return str(PunchEvent.objects.create(**fields).id)
    except IntegrityError as e:
        if getattr(e.__cause__, 'sqlstate', None) == UNIQUE_VIOLATION:
            return None
        raise


# ---------------------------------------------------------------- devices

def manual_device_id(company_id: str) -> str:
    """Device row used for HR-entered and regularised punches (one per company; vendor/protocol 'manual')."""
    code = Company.objects.filter(pk=company_id).values_list('code', flat=True).first()
    sn = f"MANUAL-{code if code else str(company_id)[:8]}"
    device, _ = Device.objects.update_or_create(
        serial_no=sn, defaults={'status': Device.Status.ACTIVE},
        create_defaults={'company_id': company_id, 'vendor': Device.Vendor.MANUAL, 'protocol': Device.Protocol.MANUAL,
                         'name': 'Manual entries', 'status': Device.Status.ACTIVE})
    return str(device.id)


# ---------------------------------------------------------------- what the device recorded

#: How a punch's source reads beside its time ("09:12 in (terminal)"). Terminal punches carry their vendor.
SOURCE_LABEL = {'web': 'web', 'mobile': 'mobile', 'kiosk': 'kiosk', 'manual': 'added by HR',
                'regularisation': 'time request', 'auto_clock_out': 'filled at shift end', 'field': 'field visit',
                'upload': 'upload'}


def source_label(source: str | None) -> str:
    return SOURCE_LABEL.get(str(source or ''), 'terminal')


def recorded_days(company_id: str, employee_id: str, dates) -> dict[str, dict]:
    """
    What was recorded on each day: {iso date: {'status', 'firstIn', 'lastOut', 'punches': [{'at', 'direction',
    'source', 'sourceLabel'}]}}. The day's punches are those its latest attendance record counted (so a night shift's
    check-out after midnight belongs to the day it started), else the punches dated that day. Device in and out are the
    record's first in and last out, else the first check-in and last check-out punched.
    """
    from empora.attendance.repo import latest_days, live_punches, local_dates_window
    ds = sorted({str(d) for d in dates})
    if not ds:
        return {}
    days = {r['local_date'].isoformat(): r for r in latest_days().for_company(company_id)
            .filter(employee_id=employee_id, local_date__in=ds)
            .values('local_date', 'status', 'first_in', 'last_out', 'punch_ids')}
    counted = {str(i) for r in days.values() for i in (r['punch_ids'] or [])}
    lo, hi = local_dates_window(ds[0], ds[-1])
    punches = list(live_punches(lo, hi).for_company(company_id).filter(employee_id=employee_id)
                   .filter(Q(local_date__in=ds) | Q(id__in=list(counted)))
                   .order_by('punched_at').values('id', 'punched_at', 'local_date', 'direction', 'source'))
    out = {}
    for d in ds:
        day = days.get(d)
        ids = {str(i) for i in (day['punch_ids'] or [])} if day else set()
        mine = ([p for p in punches if str(p['id']) in ids] if ids
                else [p for p in punches if p['local_date'].isoformat() == d])
        ins = [p['punched_at'] for p in mine if p['direction'] == PunchEvent.Direction.IN]
        outs = [p['punched_at'] for p in mine if p['direction'] == PunchEvent.Direction.OUT]
        out[d] = {'status': day['status'] if day else None,
                  'firstIn': (day and day['first_in']) or (min(ins) if ins else None),
                  'lastOut': (day and day['last_out']) or (max(outs) if outs else None),
                  'punches': [{'at': p['punched_at'], 'direction': p['direction'], 'source': p['source'],
                               'sourceLabel': source_label(p['source'])} for p in mine]}
    return out


def recorded_for(user: AuthUser, query: dict) -> dict:
    """GET /regularisation/recorded: {days: [{localDate, status, firstIn, lastOut, punches}]} for oneself, one's team
    or (HR) anyone, from `from` to `to` (at most 31 days)."""
    q = plain(validate(RecordedQueryIn, {k: v for k, v in query.items() if v not in (None, '')}))
    employee_id = str(q.get('employeeId') or user.employee_id or '')
    if not employee_id:
        raise BadRequestError('employeeId required')
    assert_employee(user, employee_id)
    assert_manages(user, employee_id, 'attendance')
    lo = date.fromisoformat(q['from'])
    hi = date.fromisoformat(q.get('to') or q['from'])
    if hi < lo or (hi - lo).days > 30:
        raise BadRequestError('choose at most 31 days, the end on or after the start')
    days = [(lo + timedelta(days=i)).isoformat() for i in range((hi - lo).days + 1)]
    rec = recorded_days(company_id_of(user), employee_id, days)
    return {'days': [{'localDate': d, **rec[d]} for d in days]}


# ---------------------------------------------------------------- time lines

def _lines_of(b: dict, *, need_notes: bool) -> list[dict]:
    """The request's days, checked and in date order: [{'date', 'in_at', 'out_at', 'in_note', 'out_note'}]. Each day
    has a check-in or a check-out (or both), the check-out after the check-in (switch on Next day for one after
    midnight), no time still to come, and, unless the request gives a reason, a note for each time."""
    today, now = npt_today(), clock.now()
    seen, out = set(), []
    for x in b['lines']:
        d = x['localDate']
        label = bs_label(d)
        if d in seen:
            raise BadRequestError(f'{label} is in the request twice; give each day once')
        seen.add(d)
        if d > today:
            raise BadRequestError(f'cannot regularise a future date ({label})')
        in_t, out_t = x.get('inTime') or None, x.get('outTime') or None
        if not in_t and not out_t:
            raise BadRequestError(f'give a check-in or a check-out time for {label}')
        day = date.fromisoformat(d)
        in_at = datetime.combine(day, time.fromisoformat(in_t), tzinfo=PUNCH_TZ) if in_t else None
        out_day = day + timedelta(days=1) if x.get('outNextDay') else day
        out_at = datetime.combine(out_day, time.fromisoformat(out_t), tzinfo=PUNCH_TZ) if out_t else None
        if in_at and out_at and out_at <= in_at:
            raise BadRequestError(f'the check-out on {label} must be after the check-in; switch on Next day for a '
                                  'check-out after midnight')
        if max(t for t in (in_at, out_at) if t) > now:
            raise BadRequestError(f'the time asked for {label} has not come yet')
        in_note, out_note = (x.get('inNote') or '').strip() or None, (x.get('outNote') or '').strip() or None
        if need_notes and in_at and not in_note:
            raise BadRequestError(f'give a note for the check-in on {label}')
        if need_notes and out_at and not out_note:
            raise BadRequestError(f'give a note for the check-out on {label}')
        out.append({'date': d, 'in_at': in_at, 'out_at': out_at, 'in_note': in_note, 'out_note': out_note})
    return sorted(out, key=lambda x: x['date'])


def _dates_of(lines: list[dict]) -> set[str]:
    """The days the lines are for and the days their punches fall on (a check-out after midnight)."""
    out = set()
    for x in lines:
        out.add(x['date'])
        out.update(_npt_date(t) for t in (x['in_at'], x['out_at']) if t)
    return out


def _reason_of(lines: list[dict]) -> str:
    """The request's reason when only the notes were given: the notes, each once."""
    notes = list(dict.fromkeys(n for x in lines for n in (x['in_note'], x['out_note']) if n))
    return ('; '.join(notes) or 'time request')[:1000]


def _single_punch(lines: list[dict]) -> dict:
    """punch_time and punch_direction for a request of one time on one day (what older screens and reports read)."""
    if len(lines) == 1 and bool(lines[0]['in_at']) != bool(lines[0]['out_at']):
        x = lines[0]
        return {'punch_time': x['in_at'] or x['out_at'], 'punch_direction': 'in' if x['in_at'] else 'out'}
    return {}


def _refuse_locked(employee_id: str, dates, *, approving: bool = False) -> None:
    """Every day payroll has locked, named in one answer (with `details.lockedDates`)."""
    from empora.attendance.service import is_attendance_locked
    locked = sorted(d for d in set(dates) if is_attendance_locked(employee_id, d))
    if not locked:
        return
    days = ', '.join(bs_label(d) for d in locked)
    one = len(locked) == 1
    if approving:
        raise ConflictError(f"{days} {'is' if one else 'are'} now locked by payroll, so the time request cannot be "
                            'applied; reject the request, and HR can correct any pay difference in a later pay run '
                            '(supplementary or arrears)', {'lockedDates': locked})
    raise ConflictError(f"{days} {'is' if one else 'are'} locked by payroll, so {'it' if one else 'they'} can no longer "
                        'be corrected; leave ' + ('it' if one else 'them') + ' out, and if pay was wrong, ask HR to '
                        'correct it in a later pay run', {'lockedDates': locked})


def _refuse_pending_overlap(company_id: str, employee_id: str, lines: list[dict]) -> None:
    """One waiting request per day and punch: a day may have its check-in and its check-out asked in one request (or
    in two), but not the same one twice."""
    by_day = {x['date']: x for x in lines}
    waiting = (Line.objects.for_company(company_id)
               .filter(request__employee_id=employee_id, request__status=Status.PENDING, request__kind=Kind.MISSED_PUNCH,
                       local_date__in=list(by_day))
               .values('local_date', 'in_time', 'out_time'))
    for w in waiting:
        x = by_day[w['local_date'].isoformat()]
        for word, mine, theirs in (('check-in', x['in_at'], w['in_time']), ('check-out', x['out_at'], w['out_time'])):
            if mine and theirs:
                raise ConflictError(f"a request waiting for approval already gives the {word} for {bs_label(x['date'])}; "
                                    'withdraw it first, or leave that time out')


def _save_lines(request_id: str, company_id: str, employee_id: str, lines: list[dict]) -> None:
    """The lines, with the device check-in and check-out recorded on each day as it is asked (RigoHR's Device in and
    Device out)."""
    rec = recorded_days(company_id, employee_id, [x['date'] for x in lines])
    Line.objects.bulk_create([
        Line(request_id=request_id, local_date=x['date'], in_time=x['in_at'], out_time=x['out_at'], in_note=x['in_note'],
             out_note=x['out_note'], device_in=rec[x['date']]['firstIn'], device_out=rec[x['date']]['lastOut'])
        for x in lines])


def _punch_specs(rr: RegularisationRequest, company_id: str) -> list[dict]:
    """The punches an approved missed-punch request writes: one per time on each line (a request from before lines
    existed: its one punch_time)."""
    specs = []
    for x in (Line.objects.for_company(company_id).filter(request_id=rr.pk).order_by('local_date')
              .values('id', 'local_date', 'in_time', 'out_time')):
        for direction, at in ((PunchEvent.Direction.IN, x['in_time']), (PunchEvent.Direction.OUT, x['out_time'])):
            if at:
                specs.append({'line': x['id'], 'date': x['local_date'].isoformat(), 'direction': str(direction), 'at': at})
    if not specs and rr.punch_time:
        specs.append({'line': None, 'date': rr.local_date.isoformat(), 'at': rr.punch_time, 'legacy': True,
                      'direction': rr.punch_direction or PunchEvent.Direction.UNKNOWN})
    return specs


def _write_punches(rr: RegularisationRequest, company_id: str, emp_code: str, specs: list[dict], raw: dict) -> set[str]:
    """The punch_event rows of an approved request (each attributable to it; repeats are skipped), linked from its
    lines. Returns the days to recalculate."""
    device = Device.objects.for_company(company_id).get(pk=manual_device_id(company_id))
    first, dates = None, {rr.local_date.isoformat()}
    for s in specs:
        key = f'regularisation|{rr.pk}' if s.get('legacy') else f"regularisation|{rr.pk}|{s['date']}|{s['direction']}"
        at = s['at']
        pid = _insert_punch(
            device=device, device_sn=device.serial_no, vendor=Device.Vendor.MANUAL, device_user_pin=emp_code,
            employee_id=rr.employee_id, punched_at=at, device_local_time=_device_local_time(at), local_date=_npt_date(at),
            direction=s['direction'], verify_mode='manual', source='regularisation', raw=raw,
            idempotency_key=hashlib.sha256(key.encode()).hexdigest())
        dates.update((s['date'], _npt_date(at)))
        if pid:
            first = first or pid
            if s['line']:
                Line.objects.for_company(company_id).filter(pk=s['line']).update(**{f"{s['direction']}_punch_id": pid})
    if first:
        RegularisationRequest.objects.for_company(company_id).filter(pk=rr.pk).update(resulting_punch_id=first)
    return dates


# ---------------------------------------------------------------- decision handler

def apply_decision(request_id: str, state: str, ctx: DecisionContext) -> None:
    """Applies an approved regularisation (plan §5.4): each requested time becomes a real, attributable punch_event."""
    from empora.attendance.service import enqueue_recompute, is_attendance_locked

    rr = (RegularisationRequest.objects.select_for_update().select_related('employee')
          .filter(pk=parse_uuid(request_id)).first())
    if rr is None:
        raise NotFoundError('regularisation request not found')
    if rr.status != Status.PENDING:
        raise ConflictError(f'request already {rr.status}')
    employee_id, company_id = str(rr.employee_id), str(rr.employee.company_id)
    local_date = rr.local_date.isoformat()
    specs = _punch_specs(rr, company_id) if rr.kind == Kind.MISSED_PUNCH else []
    if state == Status.APPROVED:
        # Payroll may have locked a day after the request was filed; a correction must not slip into a locked period.
        if specs and not specs[0].get('legacy'):
            _refuse_locked(employee_id, {d for s in specs for d in (s['date'], _npt_date(s['at']))}, approving=True)
        elif is_attendance_locked(employee_id, local_date):
            raise ConflictError('this day is now locked by payroll, so the correction cannot be applied; reject the request, '
                                'and HR can correct any pay difference in a later pay run (supplementary or arrears)')
    RegularisationRequest.objects.filter(pk=rr.pk).update(status=state, decided_at=Now())
    days = sorted({s['date'] for s in specs}) or [local_date]
    if state == Status.APPROVED:
        dates = {local_date}
        if specs:
            dates = _write_punches(rr, company_id, rr.employee.emp_code, specs,
                                   {'requestId': str(rr.pk), 'approvedBy': ctx.actor_id})
        enqueue_recompute([(employee_id, d) for d in sorted(dates)], 'regularisation_approved')
    notify(company_id=company_id, user_id=user_id_for_employee(employee_id), employee_id=employee_id,
           template=f'regularisation.{state}',
           title='Attendance correction approved' if state == Status.APPROVED else 'Attendance correction rejected',
           body=f"{kind_label(rr.kind)} for {span_label(days)} was {state}{': ' + ctx.reason if ctx.reason else ''}.",
           payload={'requestId': str(rr.pk)}, channels=('push',))


register_handler(OBJECT_TYPE, apply_decision)


def assert_employee(user: AuthUser, employee_id) -> str:
    """The employee's id when they work in the user's ACTIVE company, else NotFoundError('employee not found')."""
    if not is_uuid(employee_id) or not Employee.objects.for_company(company_id_of(user)).filter(pk=employee_id).exists():
        raise NotFoundError('employee not found')
    return str(employee_id)


# ---------------------------------------------------------------- policy

def policy(company_id: str) -> dict:
    """{'backdateDays', 'monthlyCap'} from the company's attendance.policy (defaults 30 and 5)."""
    v = get_setting(company_id, 'attendance.policy', {})
    if not isinstance(v, dict):
        v = {}

    def num(k, d):
        x = v.get(k)
        return x if isinstance(x, (int, float)) and not isinstance(x, bool) else d
    return {'backdateDays': num('regularisationBackdateDays', 30), 'monthlyCap': num('regularisationMonthlyCap', 5)}


def _check_employee_limits(company_id: str, user: AuthUser, employee_id: str, days: list[str], kind: str, pol: dict) -> None:
    """What an employee files is limited: no further back than the backdate window, and, except work from home, at
    most `monthlyCap` days of corrections they filed themself in a month (a time request counts each of its days).
    HR and manager corrections (device outages) do not count against it."""
    today = npt_today()
    for d in days:
        if _days_between(d, today) > pol['backdateDays']:
            raise BadRequestError(f"corrections can only be requested within {pol['backdateDays']} days")
    if kind == Kind.WFH:
        return
    mine = (RegularisationRequest.objects.for_company(company_id)
            .filter(employee_id=employee_id, status__in=(Status.PENDING, Status.APPROVED), created_by_id=user.id)
            .exclude(kind=Kind.WFH))
    has_lines = Exists(Line.objects.for_company(company_id).filter(request_id=OuterRef('pk')))
    for (year, month), new in Counter((int(d[:4]), int(d[5:7])) for d in days).items():
        # Each request without days of its own (every kind but a time request) counts once, on its date.
        others = (mine.filter(local_date__year=year, local_date__month=month)
                  .exclude(Q(kind=Kind.MISSED_PUNCH) & Q(has_lines)).count())
        time_days = (Line.objects.for_company(company_id)
                     .filter(request__in=mine.filter(kind=Kind.MISSED_PUNCH), local_date__year=year, local_date__month=month)
                     .count())
        if others + time_days + new > pol['monthlyCap']:
            raise BadRequestError(f"monthly limit of {pol['monthlyCap']} corrections reached; contact HR")


# ---------------------------------------------------------------- create

def _file(user: AuthUser, *, company_id: str, employee_id: str, on_behalf: bool, kind: str, local_date: str, reason: str,
          lines: list[dict] | None, fields: dict, body: str, audit_after: dict) -> dict:
    """Save a request and start the employee's approval chain."""
    with transaction.atomic():
        rr = RegularisationRequest.objects.create(
            employee_id=employee_id, local_date=local_date, kind=kind, reason=reason, created_by_id=user.id,
            initiated_by=InitiatedBy.MANAGER if on_behalf else InitiatedBy.SELF, **fields)
        rid = str(rr.pk)
        if lines:
            _save_lines(rid, company_id, employee_id, lines)
        inst = start_workflow(company_id=company_id, object_type=OBJECT_TYPE, object_id=rid, employee_id=employee_id,
                              title='Attendance correction to approve', body=body)
        RegularisationRequest.objects.filter(pk=rr.pk).update(workflow_instance_id=inst['id'])
        audit('create', 'regularisation_request', actor_id=user.id, row_id=rid,
              after={**audit_after, 'employeeId': employee_id, 'onBehalf': on_behalf,
                     **({'asProxy': True} if on_behalf and via_proxy(user, employee_id, 'attendance') else {})})
    return {'id': rid, 'status': Status.PENDING.value}


def _filer(user: AuthUser, body_employee) -> tuple[str, str, bool]:
    """(company id, employee id, on behalf): for oneself, or for someone the user may file for (a manager for their
    team, HR for anyone)."""
    employee_id = body_employee or user.employee_id
    if not employee_id:
        raise BadRequestError('employeeId required')
    employee_id = str(employee_id)
    on_behalf = employee_id != (str(user.employee_id) if user.employee_id else None)
    company_id = company_id_of(user)
    assert_employee(user, employee_id)
    if on_behalf:
        assert_manages(user, employee_id, 'attendance', scope='attendance')
    return company_id, employee_id, on_behalf


def create_request(user: AuthUser, body: dict) -> dict:
    """POST /regularisation: {'id', 'status': 'pending'}. Filed for someone else (a manager for their team, HR for
    anyone) it is a proxy request: it follows that employee's approval chain like their own. HR's Assign Time, approved
    without the chain, is assign_time()."""
    from empora.attendance.service import is_attendance_locked

    if isinstance(body, dict) and 'lines' in body:
        return _create_time_request(user, body)
    b = plain(validate(CorrectionIn, body))
    company_id, employee_id, on_behalf = _filer(user, b.get('employeeId'))
    kind = b['kind']
    if kind == Kind.MISSED_PUNCH and (not b.get('punchTime') or not b.get('punchDirection')):
        raise BadRequestError('punchTime and punchDirection are required for a missed punch')
    if kind == Kind.SHIFT_CHANGE:
        if not b.get('shiftId'):
            raise BadRequestError('shiftId is required for a shift change')
        if not Shift.objects.for_company(company_id).filter(pk=b['shiftId']).exists():
            raise NotFoundError('shift not found')
    punch_at = None
    if b.get('punchTime'):
        # Night shifts: the OUT punch may fall on the next calendar day (plan §10.1 attribution to the start date); never earlier.
        punch_at = _parse_instant(b['punchTime'])
        diff = _days_between(b['localDate'], _npt_date(punch_at))
        if diff < 0 or diff > 1:
            raise BadRequestError('punchTime must be on the attendance date or the following day')
    today = npt_today()
    days_ahead = _days_between(today, b['localDate'])
    # Work-from-home days are planned ahead (up to 60 days); every other correction is for a day that has happened.
    if (days_ahead > 60) if kind == Kind.WFH else (days_ahead > 0):
        raise BadRequestError('work from home can be requested up to 60 days ahead' if kind == Kind.WFH
                              else 'cannot regularise a future date')
    if not has_module(user, 'attendance'):
        _check_employee_limits(company_id, user, employee_id, [b['localDate']], kind, policy(company_id))
    if is_attendance_locked(employee_id, b['localDate']):
        raise ConflictError('this day is locked by payroll, so it can no longer be corrected; if your pay for it was wrong, '
                            'ask HR to correct it in a later pay run')
    lines = None
    if kind == Kind.MISSED_PUNCH:
        # One line: the day with its one time. Its check-in and check-out may each be asked once while waiting (B3).
        direction = b['punchDirection']
        lines = [{'date': b['localDate'], 'in_at': punch_at if direction == 'in' else None,
                  'out_at': punch_at if direction == 'out' else None, 'in_note': None, 'out_note': None}]
        _refuse_pending_overlap(company_id, employee_id, lines)
    elif (RegularisationRequest.objects.for_company(company_id)
          .filter(employee_id=employee_id, local_date=b['localDate'], kind=kind, status=Status.PENDING).exists()):
        raise ConflictError('a pending request of this kind already exists for that day')
    # Work from home under a remote category (AT-22): none is needed on a remote default day, and one past the weekly
    # or monthly limit is flagged for the approver.
    category_id, over_limit = None, False
    if kind == Kind.WFH:
        from empora.attendance.remote import check_request
        category_id, over_limit = check_request(company_id, employee_id, b['localDate'])
    return _file(user, company_id=company_id, employee_id=employee_id, on_behalf=on_behalf, kind=kind,
                 local_date=b['localDate'], reason=b['reason'], lines=lines,
                 fields={'punch_time': punch_at, 'punch_direction': b.get('punchDirection'), 'shift_id': b.get('shiftId'),
                         'attachment_key': b.get('attachmentKey'), 'remote_category_id': category_id,
                         'over_limit': over_limit},
                 body=f"{kind_label(kind)} on {bs_label(b['localDate'])}: {b['reason']}"
                      + (' (over the remote work limit)' if over_limit else ''), audit_after=b)


def _create_time_request(user: AuthUser, body: dict) -> dict:
    """A time request (RigoHR's Time Request): the check-in and check-out of one or more days, with a note for each."""
    b = plain(validate(TimeRequestIn, body))
    company_id, employee_id, on_behalf = _filer(user, b.get('employeeId'))
    lines = _lines_of(b, need_notes=not b.get('reason'))
    days = [x['date'] for x in lines]
    if not has_module(user, 'attendance'):
        _check_employee_limits(company_id, user, employee_id, days, Kind.MISSED_PUNCH, policy(company_id))
    _refuse_locked(employee_id, _dates_of(lines))
    _refuse_pending_overlap(company_id, employee_id, lines)
    reason = b.get('reason') or _reason_of(lines)
    return _file(user, company_id=company_id, employee_id=employee_id, on_behalf=on_behalf, kind=Kind.MISSED_PUNCH,
                 local_date=days[0], reason=reason, lines=lines, fields=_single_punch(lines),
                 body=f'Time request for {span_label(days)}: {reason}',
                 audit_after={'kind': Kind.MISSED_PUNCH.value, 'reason': reason, 'lines': b['lines']})


# ---------------------------------------------------------------- HR's Assign Time

def assign_time(user: AuthUser, body: dict) -> tuple[int, dict]:
    """
    POST /regularisation/assign (RigoHR's Assign Time): HR sets an employee's check-in and check-out on one or more
    days. It is saved approved without the approval chain, initiated by 'admin', and audited; the punches are written
    and the days recalculated at once. Past the day's limits for hand-entered attendance (SEC-C-03) it waits for a
    second HR user instead: 202 {pending, requestId, message}, and nothing changes until it is approved.
    """
    from empora.attendance.service import recompute_queued_for
    from empora.attendance_tools import second_approval as second

    if not has_module(user, 'attendance'):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['attendance'])}")
    b = plain(validate(AssignTimeIn, body))
    employee_id = str(b['employeeId'])
    # Nobody adds punches to their own attendance, administrators included (SEC-A-02, SEC-C-03).
    if employee_id == (str(user.employee_id) if user.employee_id else None):
        raise ForbiddenError('someone else must add punches to your own attendance')
    company_id = company_id_of(user)
    assert_employee(user, employee_id)
    lines = _lines_of(b, need_notes=not b.get('reason'))
    _refuse_locked(employee_id, _dates_of(lines))
    _refuse_pending_overlap(company_id, employee_id, lines)
    reason = b.get('reason') or _reason_of(lines)
    rows = sum((x['in_at'] is not None) + (x['out_at'] is not None) for x in lines)
    days = [x['date'] for x in lines]
    payload = {'employeeId': employee_id, 'reason': b.get('reason'), 'lines': b['lines']}
    with transaction.atomic():
        second.lock_maker(user.id)
        over = second.over_limit(company_id, user.id, rows, [employee_id], days)
        if over:
            name = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('name_en', flat=True).first()
            return 202, second.request(
                user=user, company_id=company_id, kind=second.Kind.TIME_REQUEST, payload=payload, reason=reason, rows=rows,
                employee_ids=[employee_id], dates=days, over=over,
                body=f"{user.name or user.email} assigned time for {name} on {span_label(days)}: {reason}")
        rid = _record_assignment(company_id=company_id, employee_id=employee_id, lines=lines, reason=reason,
                                 maker_id=user.id)
        second.record_applied(user=user, company_id=company_id, kind=second.Kind.TIME_REQUEST, payload=payload,
                              reason=reason, rows=rows, employee_ids=[employee_id], dates=days, result={'requestId': rid})
    recompute_queued_for(employee_id)
    return 201, {'id': rid, 'status': Status.APPROVED.value}


def _record_assignment(*, company_id: str, employee_id: str, lines: list[dict], reason: str, maker_id: str,
                       approver_id: str | None = None, change_request: str | None = None) -> str:
    """An assignment saved approved (inside the caller's transaction): the request, its lines, the punches and the
    recalculation queued; audited and the employee told."""
    from empora.attendance.service import enqueue_recompute
    emp_code = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('emp_code', flat=True).first()
    days = [x['date'] for x in lines]
    rr = RegularisationRequest.objects.create(
        employee_id=employee_id, local_date=days[0], kind=Kind.MISSED_PUNCH, reason=reason, created_by_id=maker_id,
        initiated_by=InitiatedBy.ADMIN, status=Status.APPROVED, decided_at=clock.now(), **_single_punch(lines))
    rid = str(rr.pk)
    _save_lines(rid, company_id, employee_id, lines)
    rr.refresh_from_db()
    second = {'approvedBy': approver_id, 'changeRequest': change_request} if approver_id else {}
    dates = _write_punches(rr, company_id, emp_code, _punch_specs(rr, company_id),
                           {'requestId': rid, 'assignedBy': maker_id, **second})
    enqueue_recompute([(employee_id, d) for d in sorted(dates)], 'regularisation_assigned')
    audit('assign', 'regularisation_request', actor_id=approver_id or maker_id, row_id=rid,
          after={'employeeId': employee_id, 'reason': reason, 'initiatedBy': InitiatedBy.ADMIN.value, 'assignedBy': maker_id,
                 **second, 'lines': [{'localDate': x['date'], 'inTime': _hhmm(x['in_at']), 'outTime': _hhmm(x['out_at']),
                                      'outNextDay': bool(x['out_at'] and _npt_date(x['out_at']) > x['date']),
                                      'inNote': x['in_note'], 'outNote': x['out_note']} for x in lines]})
    notify(company_id=company_id, user_id=user_id_for_employee(employee_id), employee_id=employee_id,
           template='regularisation.assigned', title='Time assigned by HR',
           body=f'HR set your check-in and check-out for {span_label(days)}: {reason}.', payload={'requestId': rid},
           channels=('push',))
    return rid


def apply_assignment(*, company_id: str, body: dict, maker_id: str, approver_id: str, request_id: str) -> dict:
    """An assignment a second HR user approved (inside the decision's transaction): the same checks again, then the
    request, recorded against the approver with the maker named."""
    from empora.attendance.service import recompute_queued_for
    employee_id = str(body['employeeId'])
    if not Employee.objects.for_company(company_id).filter(pk=employee_id).exists():
        raise NotFoundError('employee not found')
    lines = _lines_of(body, need_notes=False)
    _refuse_locked(employee_id, _dates_of(lines), approving=True)
    _refuse_pending_overlap(company_id, employee_id, lines)
    rid = _record_assignment(company_id=company_id, employee_id=employee_id, lines=lines,
                             reason=body.get('reason') or _reason_of(lines), maker_id=maker_id, approver_id=approver_id,
                             change_request=request_id)
    recompute_queued_for(employee_id)
    return {'requestId': rid}


# ---------------------------------------------------------------- list

LIST_FIELDS = ('id', 'employee_id', 'local_date', 'kind', 'punch_time', 'punch_direction', 'shift_id', 'reason',
               'attachment_key', 'status', 'workflow_instance_id', 'resulting_punch_id', 'created_by_id', 'created_at',
               'decided_at', 'initiated_by')


def _query_of(query: dict) -> dict:
    return plain(validate(CorrectionQueryIn, {k: v for k, v in query.items() if v not in (None, '')}))


def requests_queryset(user: AuthUser, query: dict):
    """The company's correction requests the user may list (own, team or, for the attendance area, all), filtered by
    ?employeeId=&status=&from=&to= (the days asked for, any line of a time request) and, for Time Requests, &kind=
    &initiatedBy=&branchId=&orgUnitId= (where the employee worked on the day) and &requestedFrom=&requestedTo= (the
    day it was asked, RigoHR's "Request on")."""
    q = _query_of(query)
    scope = q.get('scope') or ('all' if has_module(user, 'attendance') else 'team' if has_role(user, 'manager') else 'own')
    if scope == 'all' and not has_module(user, 'attendance'):
        raise ForbiddenError('scope all requires HR')
    company_id = company_id_of(user)
    if q.get('employeeId'):
        assert_employee(user, q['employeeId'])
        assert_manages(user, q['employeeId'], 'attendance')
    lo, hi = q.pop('from', None), q.pop('to', None)
    qs = RequestFilter(q, queryset=RegularisationRequest.objects.for_company(company_id)).qs
    if lo or hi:
        on_line = Line.objects.for_company(company_id).filter(request_id=OuterRef('pk'))
        own = Q()
        if lo:
            on_line, own = on_line.filter(local_date__gte=lo), own & Q(local_date__gte=lo)
        if hi:
            on_line, own = on_line.filter(local_date__lte=hi), own & Q(local_date__lte=hi)
        qs = qs.filter(own | Q(Exists(on_line)))
    if q.get('kind'):
        qs = qs.filter(kind=q['kind'])
    if q.get('initiatedBy'):
        qs = qs.filter(initiated_by=q['initiatedBy'])
    if q.get('requestedFrom'):
        qs = qs.filter(created_at__gte=datetime.combine(date.fromisoformat(q['requestedFrom']), time.min, tzinfo=NPT))
    if q.get('requestedTo'):
        qs = qs.filter(created_at__lt=datetime.combine(date.fromisoformat(q['requestedTo']) + timedelta(days=1), time.min,
                                                       tzinfo=NPT))
    if q.get('branchId') or q.get('orgUnitId'):
        from empora.reports.service import placed_in
        qs = qs.filter(placed_in(company_id, q, on_ref='local_date'))
    me = user.employee_id
    if scope == 'own':
        qs = qs.filter(employee_id=me) if me else qs.none()
    elif scope == 'team':
        qs = qs.filter(Q(manages(me, F('employee_id'))) | Q(employee_id=me)) if me else qs.none()
    return qs


def _stage_filter(qs, stage: str | None, company_id: str):
    """One tab of Time Requests (RigoHR's): Request (nobody has acted yet), Pending (approved at a level, waiting for
    the next), Approved, Rejected, Cancelled; All."""
    if not stage or stage == 'all':
        return qs
    if stage in ('request', 'pending'):
        moved = (WorkflowInstance.objects.for_company(company_id)
                 .filter(state='pending', object_type=OBJECT_TYPE, current_step__gt=0).values('id'))
        qs = qs.filter(status=Status.PENDING)
        return qs.filter(workflow_instance_id__in=moved) if stage == 'pending' else qs.exclude(workflow_instance_id__in=moved)
    return qs.filter(status=stage)


def _placement(company_id: str, path: str):
    """The employee's branch or department on the (first) day asked for, else their latest placement."""
    from django.db.models.functions import Coalesce
    mine = EmployeeAssignment.objects.for_company(company_id).filter(employee=OuterRef('employee_id'))
    on_day = mine.filter(valid__contains=OuterRef('local_date'))
    latest = mine.order_by('-valid')
    return Coalesce(Subquery(on_day.values(path)[:1]), Subquery(latest.values(path)[:1]))


def _wf(company_id: str, field: str):
    """A field of each request's own approval."""
    return Subquery(WorkflowInstance.objects.for_company(company_id).filter(pk=OuterRef('workflow_instance_id'))
                    .values(field)[:1])


def _stage_of(r: dict) -> str:
    if r['status'] != Status.PENDING:
        return r['status']
    return 'pending' if (r.get('step') or 0) > 0 else 'request'


def _line_rows(company_id: str, ids) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for x in (Line.objects.for_company(company_id).filter(request_id__in=list(ids)).order_by('local_date')
              .values('request_id', 'local_date', 'in_time', 'out_time', 'in_note', 'out_note', 'device_in', 'device_out')):
        d = x['local_date'].isoformat()
        out.setdefault(str(x['request_id']), []).append({
            'local_date': d, 'in_time': x['in_time'], 'out_time': x['out_time'],
            'out_next_day': bool(x['out_time'] and _npt_date(x['out_time']) > d), 'in_note': x['in_note'],
            'out_note': x['out_note'], 'device_in': x['device_in'], 'device_out': x['device_out'],
            'device_out_next_day': bool(x['device_out'] and _npt_date(x['device_out']) > d)})
    return out


def _rows(company_id: str, qs, *, rich: bool) -> list[dict]:
    extra = {}
    if rich:
        steps = Func(_wf(company_id, 'steps'), function='jsonb_array_length', output_field=IntegerField())
        extra = {'step': _wf(company_id, 'current_step'), 'total_steps': steps,
                 'branch_name': _placement(company_id, 'branch__name_en'),
                 'department_name': _placement(company_id, 'org_unit__name_en'), 'designation': F('employee__designation'),
                 'created_by_name': F('created_by__name')}
    out = list(qs.values(*LIST_FIELDS, emp_code=F('employee__emp_code'), name_en=F('employee__name_en'), **extra))
    lines = _line_rows(company_id, [r['id'] for r in out])
    for r in out:
        r['created_by'] = r.pop('created_by_id')
        r['lines'] = lines.get(str(r['id']), [])
        if rich:
            r['stage'] = _stage_of(r)
    return out


def list_requests(user: AuthUser, query: dict) -> list[dict]:
    """GET /regularisation: own, team or (attendance area) all requests, newest first, at most 500."""
    qs = requests_queryset(user, query).order_by('-created_at', '-id')[:500]
    return _rows(company_id_of(user), qs, rich=False)


def request_page(user: AuthUser, query: dict) -> dict:
    """GET /regularisation?page=… (or &stage=): HR's Time Requests. One tab, the filters and one page of requests,
    each with its days, the employee's branch and department, who initiated it and the approval level reached.
    {requests, total, page, pageSize}."""
    q = _query_of(query)
    company_id = company_id_of(user)
    qs = _stage_filter(requests_queryset(user, query), q.get('stage'), company_id).order_by('-created_at', '-id')
    size = q.get('pageSize') or 20
    total = qs.count()
    page = min(q.get('page') or 1, max(1, math.ceil(total / size)))
    start = (page - 1) * size
    return {'requests': _rows(company_id, qs[start:start + size], rich=True), 'total': total, 'page': page,
            'pageSize': size}


STAGE_LABEL = {'request': 'Request', 'pending': 'Pending', 'approved': 'Approved', 'rejected': 'Rejected',
               'cancelled': 'Cancelled'}
INITIATED_LABEL = {'self': 'Self', 'manager': 'Manager', 'admin': 'Admin'}
CSV_COLUMNS = (('name_en', 'Employee name'), ('emp_code', 'EID'), ('requested_on', 'Request on'),
               ('branch_name', 'Branch'), ('department_name', 'Department'), ('for_bs', 'Requested for (BS)'),
               ('for_ad', 'Requested for (AD)'), ('initiated', 'Initiated By'), ('device_in', 'Device in'),
               ('requested_in', 'Requested in'), ('device_out', 'Device out'), ('requested_out', 'Requested out'),
               ('in_note', 'Check-in note'), ('out_note', 'Check-out note'), ('type', 'Request type'),
               ('status_label', 'Status'))


def _clock_text(at, next_day: bool) -> str:
    return f"{_hhmm(at)}{' (next day)' if next_day else ''}" if at else ''


def csv_rows(rows: list[dict]) -> list[dict]:
    """One CSV row per day asked for, as RigoHR's Time Requests download."""
    out = []
    for r in rows:
        base = {'name_en': r['name_en'], 'emp_code': r['emp_code'],
                'requested_on': r['created_at'].astimezone(NPT).date().isoformat(), 'branch_name': r.get('branch_name'),
                'department_name': r.get('department_name'), 'initiated': INITIATED_LABEL.get(r['initiated_by'], ''),
                'type': Kind(r['kind']).label, 'status_label': STAGE_LABEL.get(r.get('stage') or r['status'], r['status'])}
        lines = r['lines'] or [{'local_date': r['local_date'].isoformat(), 'in_time': None, 'out_time': None,
                                'out_next_day': False, 'in_note': None, 'out_note': r['reason'], 'device_in': None,
                                'device_out': None, 'device_out_next_day': False}]
        for x in lines:
            out.append({**base, 'for_ad': x['local_date'], 'for_bs': bs_iso(x['local_date']),
                        'device_in': _clock_text(x['device_in'], False),
                        'requested_in': _clock_text(x['in_time'], False),
                        'device_out': _clock_text(x['device_out'], x['device_out_next_day']),
                        'requested_out': _clock_text(x['out_time'], x['out_next_day']),
                        'in_note': x['in_note'], 'out_note': x['out_note']})
    return out


def requests_csv(user: AuthUser, query: dict):
    """GET /regularisation?format=csv: every request of the tab and filters (not only the page shown), a row a day."""
    from empora.reports.csv import csv_response
    q = _query_of(query)
    company_id = company_id_of(user)
    qs = _stage_filter(requests_queryset(user, query), q.get('stage'), company_id).order_by('-created_at', '-id')
    rows = csv_rows(_rows(company_id, qs[:20000], rich=True))
    return csv_response(f"time-requests-{q.get('stage') or 'all'}", [{'key': k, 'header': h} for k, h in CSV_COLUMNS],
                        rows)


# ---------------------------------------------------------------- the approval card (SS-17)

_CARD_FIELDS = ('local_date', 'kind', 'punch_time', 'punch_direction', 'shift_id', 'reason', 'over_limit')


def card_summaries(company_id: str, ids) -> dict[str, dict]:
    """The approval inbox card of each request: what is asked and, for a time request, each day's check-in and
    check-out with their notes beside what the device recorded that day (time, direction and source) and the day's
    status now. Only the inbox and the request's detail (for those who may see it) read it."""
    if not ids:
        return {}
    found = list(RegularisationRequest.objects.for_company(company_id).filter(pk__in=list(ids))
                 .values('pk', 'employee_id', 'initiated_by', *_CARD_FIELDS, filed_by=F('created_by__name')))
    lines = _line_rows(company_id, [r['pk'] for r in found])
    out = {}
    for r in found:
        rid = str(r.pop('pk'))
        mine = lines.get(rid, [])
        days = [x['local_date'] for x in mine] or [r['local_date'].isoformat()]
        s = {k: r[k] for k in _CARD_FIELDS}
        s.update({'to_date': days[-1], 'initiatedBy': r['initiated_by'], 'filedBy': r['filed_by'],
                  'lines': [{'localDate': x['local_date'], 'inTime': x['in_time'], 'outTime': x['out_time'],
                             'outNextDay': x['out_next_day'], 'inNote': x['in_note'], 'outNote': x['out_note']}
                            for x in mine]})
        if r['kind'] == Kind.MISSED_PUNCH:
            rec = recorded_days(company_id, str(r['employee_id']), days)
            s['recorded'] = [{'localDate': d, **rec[d]} for d in days]
        out[rid] = s
    return out


# ---------------------------------------------------------------- cancel

def cancel_request(user: AuthUser, request_id: str) -> dict:
    """POST /regularisation/:id/cancel: only while pending."""
    rid = parse_uuid(str(request_id))
    # user.company_id, not company_id_of(): an account with no company gets "request not found", as before.
    rr = (RegularisationRequest.objects.for_company(user.company_id).filter(pk=rid)
          .values('employee_id', 'status').first())
    if rr is None:
        raise NotFoundError('request not found')
    assert_manages(user, str(rr['employee_id']), 'attendance')
    # Approved corrections already produced a punch/decision; they cannot be undone here (a new request or HR adjustment supersedes).
    if rr['status'] != Status.PENDING:
        raise ConflictError(f"only pending requests can be cancelled (status {rr['status']})")
    with transaction.atomic():
        # Conditional update: an approval landing at the same moment wins, and the cancel reports the conflict.
        n = (RegularisationRequest.objects.filter(pk=rid, status=Status.PENDING)
             .update(status=Status.CANCELLED, decided_at=Now()))
        if not n:
            raise ConflictError('request was decided in the meantime')
        cancel_workflow(OBJECT_TYPE, rid)
        audit('cancel', 'regularisation_request', actor_id=user.id, row_id=rid)
    return {'ok': True}


# ---------------------------------------------------------------- HR manual punch (TS POST /punch/manual)

def manual_punch(user: AuthUser, body: dict) -> dict:
    """HR manual entry with reason (plan §5.2); audited; day recomputed. {'duplicate', 'punchId'?, 'day'?}."""
    from empora.attendance.service import is_attendance_locked, recompute_for_punch
    from empora.punch.services import ensure_pseudo_device

    if not has_module(user, 'attendance'):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['attendance'])}")
    b = plain(validate(HrPunchIn, body))
    # Nobody adds punches to their own attendance, administrators included (SEC-A-02, SEC-C-03).
    if b['employeeId'] == (str(user.employee_id) if user.employee_id else None):
        raise ForbiddenError('someone else must add punches to your own attendance')
    company_id = company_id_of(user)
    emp_code = (Employee.objects.for_company(company_id).filter(pk=b['employeeId'])
                .values_list('emp_code', flat=True).first())
    if emp_code is None:
        raise NotFoundError('employee not found')
    if is_attendance_locked(b['employeeId'], b['localDate']):
        raise ConflictError('this day is locked by payroll, so its attendance can no longer change; correct any pay '
                            'difference in a later pay run (supplementary or arrears)')
    at = datetime.combine(date.fromisoformat(b['localDate']), time.fromisoformat(b['time']), tzinfo=PUNCH_TZ)
    with transaction.atomic():
        device = ensure_pseudo_device(company_id, 'MANUAL')
        key = hashlib.sha256(f"manual|{b['employeeId']}|{b['localDate']}|{b['time']}|{b['direction']}".encode()).hexdigest()
        punch_id = _insert_punch(
            device_id=device['id'], device_sn=device['serialNo'], vendor=device['vendor'], device_user_pin=emp_code,
            employee_id=b['employeeId'], punched_at=at, device_local_time=_device_local_time(at), local_date=b['localDate'],
            direction=b['direction'], verify_mode='manual', source='manual',
            raw={'reason': b['reason'], 'enteredBy': user.id}, idempotency_key=key)
        if punch_id is None:
            return {'duplicate': True}
        audit('manual_punch', 'punch_event', actor_id=user.id, row_id=punch_id, after=b)
    result = recompute_for_punch(b['employeeId'], int(at.timestamp()) * 1000, punch_id)
    return {'duplicate': False, 'punchId': punch_id, 'day': result.day}


# ---------------------------------------------------------------- offline clock-ins (lib/offlinePunch.ts)

def offline_reason(direction: str, at: str | datetime) -> str:
    from empora.web.format import fmt_time
    return (f'Clocked {direction} at {fmt_time(at)} while offline (time from my phone); '
            'sent automatically when the connection came back.')


def flush_offline_punch(user: AuthUser, body: dict) -> dict:
    """One queued offline clock-in becomes a missed-punch correction for the signed-in user, with the phone's time."""
    p = validate(OfflineClockIn, body)
    if p.get('userId') and p['userId'] != user.id:
        # The queue is per account on a shared phone; another account's clock-in is never filed under this one.
        raise ForbiddenError('this clock-in was saved for another account')
    return create_request(user, {'localDate': p['localDate'], 'kind': Kind.MISSED_PUNCH.value, 'punchTime': p['at'],
                                 'punchDirection': p['direction'], 'reason': offline_reason(p['direction'], p['at'])})


# ---------------------------------------------------------------- helpers for the pages

def shift_options(company_id: str) -> list[dict]:
    """Shifts of the company for the 'Shift worked' select: '<name or code>, HH:MM to HH:MM'. Archived shifts are left
    out (AT-12)."""
    return [{'id': str(s['id']), 'label': f"{s['name_en'] or s['code']}, {s['start_time']:%H:%M} to {s['end_time']:%H:%M}"}
            for s in Shift.objects.for_company(company_id).filter(archived_at__isnull=True).order_by('code')
            .values('id', 'code', 'name_en', 'start_time', 'end_time')]
