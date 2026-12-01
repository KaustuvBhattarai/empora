"""
Leave rules (port of apps/api/src/modules/leave/service.ts): day counting with the sandwich rule, hourly leave,
event-based statutory leave, the ledger and balances, substitute (comp-off) credits and encashment at separation.

Numbers follow the TS code: ledger sums are turned into floats (JavaScript Number), and results are rounded with
Math.round semantics, so explanations and JSON match the TS API digit for digit. The number helpers below exist only
for that parity (Python has no standard way to print a number the way a JavaScript template literal does).

Dates come in as 'YYYY-MM-DD' strings (the TS shape) and are turned into datetime.date before they reach a query.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import (
    BooleanField, Case, DecimalField, Exists, ExpressionWrapper, F, OuterRef, Q, Sum, Value, When,
)

from engines.bs_calendar import ad_to_bs, fiscal_year_of

from empora.attendance.repo import resolve_shift
from empora.attendance.service import date_range
from empora.attendance.weekly_off import weekly_offs, with_history
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.db.models import AttendanceDay, Employee, LeaveLedger, LeaveRequest, LeaveType, Roster
from empora.shifts.holiday_rules import holiday_dates
from empora.web.format import to_fixed

from . import sandwich

Status = LeaveRequest.Status
Reason = LeaveLedger.Reason
HELD = (Status.PENDING, Status.APPROVED)          # requests that hold days
ZERO = Value(Decimal(0), output_field=DecimalField())


# ---------------------------------------------------------------- number helpers (JavaScript semantics)

def num(v) -> float:
    """Number(v) of a numeric column or text; None is 0."""
    return 0.0 if v is None else float(v)


def js_round(x: float) -> float:
    """Math.round: halves go up (towards +infinity)."""
    return float(math.floor(x + 0.5))


def round2(x: float) -> float:
    """Math.round(x * 100) / 100."""
    return js_round(x * 100) / 100


def js(x) -> str:
    """How a JavaScript template literal prints a number: 2 not 2.0, 0.5, 1.1."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, (int, float)):
        f = float(x)
        if f.is_integer():
            return str(int(f))
        return repr(f)
    return str(x)


def out(x):
    """A number for JSON: integral values as int (JSON.stringify prints 10, not 10.0)."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def fixed(x: float, digits: int) -> str:
    """Number.prototype.toFixed: (-0).toFixed(2) is '0.00' in JavaScript (a negated empty sum is -0 here and there)."""
    return to_fixed(0.0 if x == 0 else x, digits)


def dec(x) -> Decimal:
    """A number for a leave-days column (numeric(…, 3) since LV-5; the 2-decimal columns round it when stored), rounded
    like PostgreSQL rounds a float it stores (half away from zero)."""
    return Decimal(str(x)).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)


def iso(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v.isoformat()
    return str(v)[:10]


def day(v) -> date:
    """A date from 'YYYY-MM-DD' (or a date)."""
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def add_iso(d: str, n: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def hhmm(t) -> str | None:
    """A time column as 'HH:MM' (to_char(t, 'HH24:MI'))."""
    if t is None or isinstance(t, str):
        return t[:5] if t else None
    return t.strftime('%H:%M')


# ---------------------------------------------------------------- rows

def _type(r: dict | None) -> dict | None:
    """A leave_type row (`.values()`) with its ids as strings."""
    if r is None:
        return None
    t = dict(r)
    for k in ('id', 'company_id', 'club_with_id', 'disabled_by_id'):
        if t.get(k) is not None:
            t[k] = str(t[k])
    if t.get('applies_to_categories') is not None:
        t['applies_to_categories'] = [str(c) for c in t['applies_to_categories']]
    return t


def type_rows(qs) -> list[dict]:
    return [_type(r) for r in qs.values()]


def get_leave_type(type_id: str, company_id: str | None = None) -> dict | None:
    """One leave type; with `company_id`, only if it belongs to that company."""
    qs = LeaveType.objects.for_company(company_id) if company_id is not None else LeaveType.objects.all()
    return _type(qs.filter(pk=type_id).values().first())


def leave_type_by_code(company_id: str, code: str) -> dict | None:
    return _type(LeaveType.objects.for_company(company_id).filter(code=code).values().first())


def get_employee_lite(employee_id: str, company_id: str | None = None) -> dict | None:
    """The employee fields the leave rules need; with `company_id`, only an employee of that company."""
    qs = Employee.objects.for_company(company_id) if company_id is not None else Employee.objects.all()
    r = qs.filter(pk=employee_id).values('id', 'company_id', 'gender', 'weekly_off_days', 'join_date', 'probation_end',
                                         'exit_date', 'status').first()
    if not r:
        return None
    emp = {'id': str(r['id']), 'company_id': str(r['company_id']), 'gender': r['gender'],
           'weekly_off_days': list(r['weekly_off_days'] or []), 'join_date': iso(r['join_date']),
           'probation_end': iso(r['probation_end']), 'exit_date': iso(r['exit_date']), 'status': r['status']}
    return with_history([emp])[0]


def latest_days():
    """attendance_day rows that are the newest computed version of their day (what v_attendance_latest shows)."""
    newer = AttendanceDay.objects.filter(employee=OuterRef('employee'), local_date=OuterRef('local_date'),
                                         version__gt=OuterRef('version'))
    return AttendanceDay.objects.exclude(Exists(newer))


def _not(qs, exclude_id):
    return qs.exclude(pk=exclude_id) if exclude_id else qs


# ---------------------------------------------------------------- day counting

def working_days_between(emp: dict, from_: str, to: str) -> tuple[list[str], list[str]]:
    """Dates in [from, to] that are neither weekly offs nor (gender-aware, branch-aware) holidays: (working, non_working).
    Weekly offs follow the roster first (attendance/weekly_off.py): a rostered shift on the usual day off is a working
    day the leave covers, and a roster "Off" day is not."""
    # Holidays that apply to this person on each day (their branch that day, gender, elected optional holidays).
    holidays = holiday_dates(emp['company_id'], {'id': emp['id'], 'gender': emp['gender']}, day(from_), day(to))
    working: list[str] = []
    non_working: list[str] = []
    dates = date_range(from_, to)
    eid = str(emp['id'])
    off = weekly_offs([eid], dates, weekly_off_days={eid: emp['weekly_off_days']})
    for d in dates:
        (non_working if d in holidays or off[(eid, d)] else working).append(d)
    return working, non_working


def group_head(t: dict) -> dict:
    """The type whose order and sandwich rule a type follows: the type it is clubbed with, or itself."""
    if not t.get('club_with_id'):
        return t
    return get_leave_type(t['club_with_id']) or t


def _held(employee_id: str, exclude_id: str | None = None):
    # Tenancy: one employee, resolved in the caller's company (get_employee_lite with the company, assert_manages).
    return _not(LeaveRequest.objects.filter(employee_id=employee_id, status__in=HELD), exclude_id)


def _days_taken(employee_id: str, dates: list[str], exclude_id: str | None = None) -> set[str]:
    """Of `dates`, those another held request already covers: inside its dates, charged by it, or bridged by it."""
    if not dates:
        return set()
    lo, hi = day(min(dates)), day(max(dates))
    want = [day(d) for d in dates]
    rows = (_held(employee_id, exclude_id)
            .filter(Q(from_date__lte=hi, to_date__gte=lo) | Q(charged_off_days__overlap=want)
                    | Q(bridge_days__gt=0, bridge_from__lte=hi, bridge_to__gte=lo))
            .values('from_date', 'to_date', 'charged_off_days', 'bridge_from', 'bridge_to', 'bridge_days'))
    taken = set()
    for r in rows:
        for d in dates:
            x = day(d)
            if (r['from_date'] <= x <= r['to_date'] or x in (r['charged_off_days'] or [])
                    or (r['bridge_days'] and r['bridge_from'] and r['bridge_from'] <= x <= r['bridge_to'])):
                taken.add(d)
    return taken


def _full_day_leave_on(employee_id: str, d: str, exclude_id: str | None = None) -> bool:
    x = day(d)
    return _held(employee_id, exclude_id).filter(half_day__isnull=True, from_time__isnull=True, from_date__lte=x,
                                                 to_date__gte=x).exists()


def _clubbing(cal: dict, dates: list[str], charged: set[str], record_working: str,
              excepted: set[str] | frozenset = frozenset()) -> list[dict]:
    """The Leave Clubbing tab of the Sandwich Policy popup: Date | Day | Day type | Record."""
    rows = []
    for d in dates:
        c = cal.get(d) or {'kind': None, 'label': 'Working day'}
        kind = c['kind']
        day_type = 'Working day' if kind is None else (
            'Weekly off' if kind == 'weeklyOff' else f"{sandwich.KIND_LABEL[kind]}: {c['label']}")
        record = record_working if kind is None else ('Leave (sandwich)' if d in charged else
                                                      'Day off (sandwich exception)' if d in excepted else 'Day off')
        rows.append({'date': d, 'day': sandwich.weekday(d), 'kind': kind or 'working', 'dayType': day_type,
                     'record': record, 'charged': kind is None or d in charged})
    return rows


def compute_leave_days(emp: dict, t: dict, from_: str, to: str, half_day: str | None, sandwich_policy: bool,
                       exclude_id: str | None = None) -> dict:
    """
    Days deducted for a request (plan §10.6, LV-1): the working days, plus the days off in and around the range that the
    type's sandwich policy charges (leave/sandwich.py). Half-day requests are a single date worth 0.5; event-based
    statutory leave (maternity, mourning) runs in calendar days, plus any days off around it its policy charges.
    A day off on a sandwich exception date (LV-1) is never charged, inside the dates or next to them.
    The result lists each charged day off (chargedOffDays), the days off an exception left uncharged (exceptionDays)
    and the calendar around the request (clubbing).
    """
    policy = sandwich.policy_of(group_head(t), sandwich_policy)
    rules = sandwich.rule_tables(policy)
    if half_day:
        if from_ != to:
            raise BadRequestError('half-day leave must be a single date')
        if not t['allow_half_day']:
            raise BadRequestError(f"{t['name_en']} cannot be taken as a half day")
        cal = sandwich.classify(emp, from_, to)
        if cal[from_]['kind'] is not None:
            raise BadRequestError(f'{from_} is not a working day')
        # The half that is already the weekly off cannot be taken as leave (LV-15).
        if cal[from_].get('half') and cal[from_]['half'] == ('first' if half_day == 'first_half' else 'second'):
            raise BadRequestError(f"{from_} is already a half day off in the {cal[from_]['half']} half")
        label = 'First half' if half_day == 'first_half' else 'Second half'
        return {'days': 0.5, 'workingDays': [from_], 'excludedDays': [], 'chargedOffDays': [], 'sandwichApplied': False,
                'explanation': 'Half day will be deducted', 'clubbing': _clubbing(cal, [from_], set(), label),
                'rules': rules}
    rng = date_range(from_, to)                     # refuses a range too long to be a leave
    lo, hi = sandwich.shift(from_, -sandwich.SPAN), sandwich.shift(to, sandwich.SPAN)
    cal = sandwich.classify(emp, lo, hi)
    skip = sandwich.exception_dates(emp['company_id'], emp['id'], lo, hi)
    event = t['event_days'] is not None
    working = [d for d in rng if cal[d]['kind'] is None]
    non_working = [d for d in rng if cal[d]['kind'] is not None]
    if not event and not working:
        raise BadRequestError('the selected range contains no working days')
    # A half day off is a working day worth half a day (LV-15); that is the length the sandwich rule weighs.
    half_off_days = [d for d in working if cal[d].get('half')]
    block = len(rng) if event else len(working) - 0.5 * len(half_off_days)
    inside: list[str] = []
    if event:
        inside = [d for d in non_working if d not in skip]
    else:
        first, last = working[0], working[-1]
        for d in non_working:
            pos = 'between' if first < d < last else ('before' if d < first else 'after')
            if d not in skip and sandwich.charges(policy, cal[d]['kind'], pos, block):
                inside.append(d)
    # Days off just before and just after the request. A run that reaches another full-day leave is the gap between two
    # leaves, which bridge_across charges (once); a day another request already holds is never charged twice.
    before = sandwich.run_beside(cal, from_, -1)
    after = sandwich.run_beside(cal, to, 1)
    taken = _days_taken(emp['id'], before + after, exclude_id)
    outside: list[str] = []
    for run, pos, step in ((before, 'before', -1), (after, 'after', 1)):
        if not run or _full_day_leave_on(emp['id'], sandwich.shift(run[-1], step), exclude_id):
            continue
        outside += [d for d in run if d not in taken and d not in skip
                    and sandwich.charges(policy, cal[d]['kind'], pos, block)]
    charged = sorted(inside + outside)
    shown = sorted(before) + rng + after
    excepted = sorted(d for d in shown if d in skip and cal[d]['kind'] is not None)
    clubbing = _clubbing(cal, shown, set(charged), 'Leave', set(excepted))
    excluded = [d for d in non_working if d not in inside]
    if event:
        kept = [d for d in non_working if d in skip]
        days = len(rng) - len(kept) + len(outside)
        extra = f' and {len(outside)} day(s) off next to it (sandwich policy)' if outside else ''
        extra += f'; {len(kept)} day(s) off on sandwich exception dates not counted' if kept else ''
        return {'days': days, 'workingDays': [d for d in rng if d not in kept], 'excludedDays': kept,
                'chargedOffDays': charged, 'exceptionDays': excepted, 'sandwichApplied': bool(outside),
                'clubbing': clubbing, 'rules': rules,
                'explanation': f"{len(rng) - len(kept)} calendar day(s) of {t['name_en']}{extra}"}
    days = len(working) - 0.5 * len(half_off_days) + len(inside) + len(outside)
    # The off half of a half day off between leave days is charged like a weekly off between them (half a day).
    if not event and half_off_days:
        first, last = working[0], working[-1]
        off_halves = [d for d in half_off_days if first < d < last and d not in skip
                      and sandwich.charges(policy, 'weeklyOff', 'between', block)]
        days += 0.5 * len(off_halves)
    if charged:
        explanation = (f'{days} day(s) will be deducted: {len(working)} working day(s) and {len(charged)} weekly-off/holiday '
                       'day(s) counted as leave (sandwich policy)')
        if excluded:
            explanation += f'; {len(excluded)} weekly-off/holiday day(s) excluded'
    elif excluded:
        explanation = f'{len(working)} working day(s) will be deducted; {len(excluded)} weekly-off/holiday day(s) excluded'
    else:
        explanation = f'{len(working)} working day(s) will be deducted'
    if excepted:
        explanation += f'; {len(excepted)} day(s) off on sandwich exception dates not charged'
    return {'days': days, 'workingDays': working, 'excludedDays': excluded, 'chargedOffDays': charged,
            'exceptionDays': excepted, 'sandwichApplied': bool(charged), 'clubbing': clubbing, 'rules': rules,
            'explanation': explanation}


HOURLY_MIN_MINUTES = 30
HOURLY_DEFAULTS = {'enabled': True, 'hoursPerDay': 8, 'maxHours': 2, 'minMinutes': HOURLY_MIN_MINUTES, 'stepMinutes': 0,
                   'shiftWorkers': False}


def round3(x: float) -> float:
    return js_round(x * 1000) / 1000


def _to_min(s: str) -> int:
    return int(s[0:2]) * 60 + int(s[3:5])


def compute_hourly_leave(emp: dict, t: dict, day_: str, from_time: str, to_time: str, cfg: dict | None = None) -> dict:
    """
    Hourly (short) leave on one working day (LV-5, RigoHR's Hourly Leave settings): the window must sit inside the day's
    (daytime) shift and within the company's limits, and is deducted as hours / hours in a leave day (8: one hour is
    0.125 day), to 3 decimals. Unpaid types can be taken by the hour too; their hours reach loss of pay.
    """
    cfg = {**HOURLY_DEFAULTS, **(cfg or {})}
    if not cfg['enabled']:
        raise BadRequestError('hourly leave is turned off for this company')
    if not t['allow_hourly']:
        raise BadRequestError(f"{t['name_en']} cannot be taken by the hour")
    if t['event_days'] is not None:
        raise BadRequestError('leave counted per event cannot be taken by the hour')
    working, _ = working_days_between(emp, day_, day_)
    if not working:
        raise BadRequestError('hourly leave must be on a working day')
    # Tenancy: the same employee, resolved in the caller's company.
    if not cfg['shiftWorkers'] and Roster.objects.filter(employee_id=emp['id'], local_date=day(day_)).exists():
        raise BadRequestError('hourly leave is not available on rostered shifts; apply for a half or full day')
    shift = resolve_shift(emp['id'], day_)
    if not shift:
        raise BadRequestError('there is no shift on this day to take hourly leave from')
    start, end = _to_min(shift.start), _to_min(shift.end)
    if end <= start:
        raise BadRequestError('hourly leave is not available on shifts that cross midnight; apply for a half or full day')
    f, tt = _to_min(from_time), _to_min(to_time)
    if tt <= f:
        raise BadRequestError('the end time must be after the start time')
    if f < start or tt > end:
        raise BadRequestError(f'hourly leave must be within your shift ({shift.start}–{shift.end})')
    minutes = tt - f
    least = max(1, int(cfg['minMinutes'] or 0))
    if minutes < least:
        raise BadRequestError(f'hourly leave must be at least {least} minutes')
    step = int(cfg['stepMinutes'] or 0)
    if step and minutes % step:
        raise BadRequestError(f'hourly leave is taken in steps of {step} minutes')
    scheduled = end - start - shift.break_minutes
    if scheduled <= 0 or minutes >= scheduled:
        raise BadRequestError('this covers the whole working day; apply for a full day instead')
    most = num(cfg['maxHours'])
    if most and minutes > most * 60:
        raise BadRequestError(f'hourly leave can be at most {js(most)} hour(s) a request; apply for a half or full day')
    per_day = num(cfg['hoursPerDay']) or 8
    days = max(0.001, round3(minutes / (per_day * 60)))
    hours = round2(minutes / 60)
    return {'days': out(days), 'hours': out(hours), 'minutes': minutes, 'workingDays': [day_], 'excludedDays': [],
            'chargedOffDays': [], 'sandwichApplied': False,
            'clubbing': [{'date': day_, 'day': sandwich.weekday(day_), 'kind': 'working', 'dayType': 'Working day',
                          'record': f'{from_time}–{to_time}', 'charged': True}],
            'explanation': f'{js(hours)} hour(s) of a {js(per_day)}-hour working day = {js(days)} day(s) will be deducted'}


EVENT_GAP_DAYS = 30


def _sum(qs, expr='delta_days') -> float:
    return num(qs.aggregate(s=Sum(expr))['s'])


def event_days_used(employee_id: str, leave_type_id: str, from_: str, to: str, exclude_id: str | None = None) -> float:
    """Days already requested (pending or approved) for the same event: requests of the type within EVENT_GAP_DAYS."""
    gap = timedelta(days=EVENT_GAP_DAYS)
    qs = LeaveRequest.objects.filter(employee_id=employee_id, leave_type_id=leave_type_id, status__in=HELD,
                                     to_date__gte=day(from_) - gap, from_date__lte=day(to) + gap)
    return _sum(_not(qs, exclude_id), 'days_requested')


def ledger_balance(employee_id: str, leave_type_id: str, as_of: str | None = None) -> float:
    qs = LeaveLedger.objects.filter(employee_id=employee_id, leave_type_id=leave_type_id)
    if as_of is not None:
        qs = qs.filter(effective_date__lte=day(as_of))
    return _sum(qs)


def pending_days(employee_id: str, leave_type_id: str) -> float:
    """Days held by pending requests, including the non-working days a request bridges on the type that pays for them."""
    lt = str(leave_type_id)
    held = (Case(When(leave_type_id=lt, then=F('days_requested')), default=ZERO, output_field=DecimalField())
            + Case(When(bridge_type_id=lt, then=F('bridge_days')), default=ZERO, output_field=DecimalField()))
    qs = LeaveRequest.objects.filter(Q(leave_type_id=lt) | Q(bridge_type_id=lt), employee_id=employee_id,
                                     status=Status.PENDING)
    return _sum(qs, held)


def pending_by_type(employee_id: str) -> dict[str, float]:
    """pending_days for every type at once (one query): {leave_type_id: days held by pending requests}."""
    held: dict[str, Decimal] = {}
    for lt, days, bt, bridge in (LeaveRequest.objects.filter(employee_id=employee_id, status=Status.PENDING)
                                 .values_list('leave_type_id', 'days_requested', 'bridge_type_id', 'bridge_days')):
        held[str(lt)] = held.get(str(lt), Decimal(0)) + days
        if bt is not None:
            held[str(bt)] = held.get(str(bt), Decimal(0)) + bridge
    return {k: num(v) for k, v in held.items()}


def bridge_across(emp: dict, t: dict, from_: str, to: str, sandwich_policy: bool, exclude_id: str | None = None,
                  leave_days: float | None = None) -> dict | None:
    """
    Sandwich across requests: when this request and another pending or approved full-day leave are separated only by
    weekly offs or holidays, those days are charged to whichever of the two types comes first in the leave order (a
    clubbed type takes the order of the type it is clubbed with; on a tie, this request's type), when that type's
    sandwich policy charges every one of them as "between" days (leave/sandwich.py; the length is both leaves together).
    Event-based types never absorb bridge days; an unpaid type does only when it has a policy of its own (without one,
    the old rule kept unpaid leave off weekends). A gap is charged once.
    """
    if t['event_days'] is not None:
        return None
    f, tt = day(from_), day(to)
    held = _held(emp['id'], exclude_id)
    adjacent = (held.filter(half_day__isnull=True, from_time__isnull=True)
                .filter(Q(to_date__range=(f - timedelta(days=15), f - timedelta(days=2)))
                        | Q(from_date__range=(tt + timedelta(days=2), tt + timedelta(days=15))))
                .values('id', 'leave_type_id', 'from_date', 'to_date', 'days_requested'))
    # Leave before this request first, then the nearest.
    adj = sorted(adjacent, key=lambda a: (not a['to_date'] < f, abs((a['from_date'] - f).days)))
    my_head = group_head(t)
    for a in adj:
        a_from, a_to = iso(a['from_date']), iso(a['to_date'])
        before = a_to < from_
        gap_from = add_iso(a_to, 1) if before else add_iso(to, 1)
        gap_to = add_iso(from_, -1) if before else add_iso(a_from, -1)
        if gap_from > gap_to:
            continue
        cal = sandwich.classify(emp, gap_from, gap_to)
        gap = sorted(cal)
        if any(cal[d]['kind'] is None for d in gap):
            continue
        # A gap holding a sandwich exception date is not charged: not every day of it may be (LV-1).
        if sandwich.exception_dates(emp['company_id'], emp['id'], gap_from, gap_to):
            continue
        gf, gt = day(gap_from), day(gap_to)
        taken = held.filter(Q(bridge_days__gt=0, bridge_from__lte=gt, bridge_to__gte=gf)
                            | Q(from_date__lte=gt, to_date__gte=gf)
                            | Q(charged_off_days__overlap=[day(d) for d in gap])).exists()
        if taken:
            continue
        other = get_leave_type(str(a['leave_type_id']))
        if not other:
            continue
        other_head = group_head(other)
        mine_first = my_head['id'] == other_head['id'] or my_head['sort_order'] <= other_head['sort_order']
        owner = t if mine_first else other
        owner_head = my_head if mine_first else other_head
        if owner['event_days'] is not None:
            continue
        if not owner['paid'] and not isinstance(owner_head.get('sandwich_policy'), dict):
            continue
        policy = sandwich.policy_of(owner_head, sandwich_policy)
        mine = leave_days if leave_days is not None else len(working_days_between(emp, from_, to)[0])
        mine -= 0.5 * sum(1 for d in sandwich.classify(emp, from_, to).values() if d.get('half'))
        length = mine + num(a['days_requested'])
        if not all(sandwich.charges(policy, cal[d]['kind'], 'between', length) for d in gap):
            continue
        days = len(gap)
        return {
            'days': days, 'typeId': owner['id'], 'typeName': owner['name_en'], 'from': gap_from, 'to': gap_to,
            'adjacentRequestId': str(a['id']),
            'explanation': f"{days} weekly-off/holiday day(s) between this and your "
                           f"{'other' if other['id'] == t['id'] else other['name_en']} leave will be charged to "
                           f"{owner['name_en']} (sandwich policy)",
        }
    return None


# ---------------------------------------------------------------- balances

def balances(emp: dict, as_of_ad: str) -> list[dict]:
    """Balance explanation per plan §13.5: Opening (1 Shrawan) + accruals - taken - lapsed + carried forward."""
    fy = fiscal_year_of(ad_to_bs(as_of_ad))
    fy_start = day(fy.start_ad)
    types = type_rows(LeaveType.objects.for_company(emp['company_id']).filter(active=True)
                      .filter(Q(gender_scope=LeaveType.GenderScope.ALL) | Q(gender_scope=emp['gender']))
                      .order_by('sort_order', 'code'))
    # Ledger totals per type, reason and side of the fiscal-year start (summed as numbers like the TS code).
    groups: dict[str, list[dict]] = {}
    for g in (LeaveLedger.objects.filter(employee_id=emp['id'])
              .values('leave_type_id', 'reason',
                      in_fy=ExpressionWrapper(Q(effective_date__gte=fy_start), output_field=BooleanField()))
              .annotate(total=Sum('delta_days')).order_by()):
        groups.setdefault(str(g['leave_type_id']), []).append(g)
    pending_all = pending_by_type(emp['id'])
    result = []
    for t in types:
        r = groups.get(t['id'], [])

        def s(reason: str, in_fy: bool) -> float:
            return sum((num(x['total']) for x in r if x['reason'] == reason and x['in_fy'] == in_fy), 0.0)

        opening = sum((num(x['total']) for x in r if not x['in_fy']), 0.0)
        accrued = s(Reason.ACCRUAL, True) + s(Reason.ALLOCATION, True)
        taken = -s(Reason.USAGE, True)
        cancelled = s(Reason.CANCELLATION, True)
        lapsed = -s(Reason.EXPIRY, True)
        carried = s(Reason.CARRY_FORWARD, True)
        adjustments = s(Reason.ADJUSTMENT, True)
        comp_off = s(Reason.COMP_OFF, True)
        encashed = -s(Reason.ENCASHMENT, True)
        balance = sum((num(x['total']) for x in r), 0.0)
        pending = pending_all.get(t['id'], 0.0)
        base = {'leaveTypeId': t['id'], 'code': t['code'], 'nameEn': t['name_en'], 'nameNe': t['name_ne'], 'paid': t['paid'],
                'encashable': t['encashable']}
        if t['event_days'] is not None:
            per_event = num(t['event_days'])
            ev = (LeaveRequest.objects.filter(employee_id=emp['id'], leave_type_id=t['id'], status__in=HELD,
                                              to_date__gte=day(as_of_ad) - timedelta(days=EVENT_GAP_DAYS))
                  .order_by('from_date').values('from_date', 'to_date').first())
            used = event_days_used(emp['id'], t['id'], iso(ev['from_date']), iso(ev['to_date'])) if ev else 0.0
            left = max(0.0, per_event - used)
            extra = f'; {js(used)} day(s) already requested for the current event, {js(left)} left' if used else ''
            result.append({**base, 'opening': 0, 'accrued': 0, 'taken': out(taken), 'cancelled': out(cancelled), 'lapsed': 0,
                           'carried': 0, 'adjustments': 0, 'compOff': 0, 'encashed': 0, 'pending': out(pending),
                           'balance': out(left), 'available': out(left), 'fiscalYear': fy.label,
                           'explanation': f'Up to {js(per_event)} paid day(s) per event (statutory){extra}; '
                                          f'{fixed(taken, 2)} day(s) taken this fiscal year'})
            continue
        result.append({**base, 'opening': out(opening), 'accrued': out(accrued), 'taken': out(taken), 'cancelled': out(cancelled),
                       'lapsed': out(lapsed), 'carried': out(carried), 'adjustments': out(adjustments), 'compOff': out(comp_off),
                       'encashed': out(encashed), 'pending': out(pending), 'balance': out(balance),
                       'available': out(balance - pending), 'fiscalYear': fy.label,
                       'explanation': f'Opening {fixed(opening, 2)} on 1 Shrawan {fy.start_year} + accrued {fixed(accrued, 2)} '
                                      + (f'+ carried forward {fixed(carried, 2)} ' if carried else '')
                                      + f'+ comp-off {fixed(comp_off, 2)} + adjustments {fixed(adjustments, 2)} − taken {fixed(taken, 2)} '
                                      f'+ cancelled {fixed(cancelled, 2)} − lapsed {fixed(lapsed, 2)} − encashed {fixed(encashed, 2)} '
                                      f'= {fixed(balance, 2)} days' + (f' ({js(pending)} pending)' if pending else '')})
    return result


# ---------------------------------------------------------------- used by other modules

def credit_comp_off(employee_id: str, days: float, expires_on: str, *, ref_type: str, ref_id: str, note: str | None = None,
                    posted_by: str | None = None) -> str:
    """Credit substitute leave for holiday/weekly-off work or comp-off (Sec 42: expires 21 days after). Returns the ledger id."""
    from empora.core.clock import npt_today
    emp = get_employee_lite(employee_id)
    if not emp:
        raise NotFoundError('employee not found')
    t = leave_type_by_code(emp['company_id'], 'SUBSTITUTE')
    if not t:
        raise NotFoundError('SUBSTITUTE leave type is not configured')
    row = LeaveLedger.objects.create(employee_id=employee_id, leave_type_id=t['id'], effective_date=npt_today(),
                                     delta_days=dec(days), reason=Reason.COMP_OFF, ref_type=ref_type, ref_id=str(ref_id),
                                     expires_on=day(expires_on) if expires_on else None, note=note, posted_by_id=posted_by)
    return str(row.id)


def encashable_balances(employee_id: str) -> list[dict]:
    """Encashable balances at separation (Sec 49(2)): [{'leaveTypeId', 'code', 'days'}] with days > 0."""
    emp = get_employee_lite(employee_id)
    if not emp:
        raise NotFoundError('employee not found')
    result = []
    for t in (LeaveType.objects.for_company(emp['company_id']).filter(encashable=True).order_by('sort_order')
              .values('id', 'code')):
        b = ledger_balance(employee_id, str(t['id']))
        if b > 0:
            result.append({'leaveTypeId': str(t['id']), 'code': t['code'], 'days': out(b)})
    return result


def post_encashment(employee_id: str, leave_type_id: str, days: float, *, ref_type: str, ref_id: str,
                    posted_by: str | None = None) -> None:
    """Post the encashment row (payroll final settlement calls this once the run is locked)."""
    from empora.core.clock import npt_today
    LeaveLedger.objects.create(employee_id=employee_id, leave_type_id=leave_type_id, effective_date=npt_today(),
                               delta_days=dec(-days), reason=Reason.ENCASHMENT, ref_type=ref_type, ref_id=str(ref_id),
                               posted_by_id=posted_by)


def assert_no_overlap(employee_id: str, from_: str, to: str, exclude_id: str | None = None) -> None:
    qs = LeaveRequest.objects.filter(employee_id=employee_id, status__in=HELD, from_date__lte=day(to), to_date__gte=day(from_))
    if _not(qs, exclude_id).exists():
        raise ConflictError('an existing leave request already covers part of this range')


def has_locked_day(employee_id: str, from_: str, to: str) -> bool:
    """Any latest attendance day in [from, to] already locked by payroll? Leave decisions never change such days."""
    return latest_days().filter(employee_id=employee_id, local_date__range=(day(from_), day(to)),
                                locked_at__isnull=False).exists()

