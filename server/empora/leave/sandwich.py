"""
Per-type sandwich policy (RigoHR's Leave Policy tab, LV-1): how the days off in and around a leave are treated.

A policy is, per kind of day off (weekly off, public holiday, festival holiday) and per position (between two leave days,
just before the leave, just after it), one cell {'leave': bool, 'upTo': int | None}:

* leave True: the day off is charged as leave ("Leave" in RigoHR);
* leave False and upTo N: it stays a day off while the leave is N days or shorter, and is charged once the leave is
  longer ("X up to N days leave");
* leave False and upTo None: it always stays a day off.

'festivalRules' False means festival holidays follow the public holiday rows (RigoHR's "Different Rules for Festival
Holidays" unticked). A type with no policy keeps its old on/off sandwich rule: weekly offs and public holidays between
leave days are charged when it (or the company) has the rule on, and nothing else is.

Exception dates (RigoHR's Sandwich Leave Exception, LV-1): on a date HR has excepted, for everyone or for one person,
the policy is skipped, so a day off on it is never charged as leave (`exception_dates`). Exceptions apply when a request
is made or edited; requests already decided keep the days they charged.
"""
from __future__ import annotations

from datetime import date, timedelta

from empora.core.errors import BadRequestError

KINDS = ('weeklyOff', 'publicHoliday', 'festivalHoliday')
POSITIONS = ('between', 'before', 'after')
KIND_LABEL = {'weeklyOff': 'Weekly off', 'publicHoliday': 'Public holiday', 'festivalHoliday': 'Festival holiday'}
POSITION_LABEL = {'between': 'Between leave days', 'before': 'Before the leave', 'after': 'After the leave'}
# How far before and after a request days off are looked at (a long festival break).
SPAN = 15
FESTIVAL = 'national_festival'


def _cell(leave: bool = False, up_to: int | None = None) -> dict:
    return {'leave': leave, 'upTo': up_to}


def _rows(between: dict, before: dict, after: dict) -> dict:
    return {'between': between, 'before': before, 'after': after}


def legacy(on: bool) -> dict:
    """The policy a type without one follows: the old switch charges weekly offs and public holidays between leave days."""
    keep = _cell()
    row = _rows(_cell(on), keep, keep)
    return {'weeklyOff': dict(row), 'publicHoliday': dict(row), 'festivalHoliday': _rows(keep, keep, keep),
            'festivalRules': False}


def recommended(t: dict) -> dict:
    """RigoHR's settings at Hulas, by the nature of the type (Restore recommended defaults):
    event leave (maternity, mourning...) charges every day off around it, festivals only inside it; unpaid leave charges
    weekly offs and public holidays between its days but leaves festivals as holidays; a paid balance type charges a weekly off between its days once
    the leave is longer than a day, and keeps holidays as holidays."""
    every = _rows(_cell(True), _cell(True), _cell(True))
    keep = _rows(_cell(), _cell(), _cell())
    if t.get('event_days') is not None:
        return {'weeklyOff': every, 'publicHoliday': every, 'festivalHoliday': _rows(_cell(True), _cell(), _cell()),
                'festivalRules': True}
    if not t.get('paid', True):
        between = _rows(_cell(True), _cell(), _cell())
        return {'weeklyOff': between, 'publicHoliday': dict(between), 'festivalHoliday': keep, 'festivalRules': True}
    return {'weeklyOff': _rows(_cell(False, 1), _cell(), _cell()), 'publicHoliday': keep,
            'festivalHoliday': dict(keep), 'festivalRules': True}


def clean(raw) -> dict:
    """A policy sent by the API, checked and normalised (every kind and position present)."""
    if not isinstance(raw, dict):
        raise BadRequestError('sandwich policy must be an object')
    out: dict = {'festivalRules': raw.get('festivalRules') is True}
    for k in KINDS:
        rows = raw.get(k) or {}
        if not isinstance(rows, dict):
            raise BadRequestError(f'{k} must be an object')
        out[k] = {}
        for p in POSITIONS:
            c = rows.get(p) or {}
            if not isinstance(c, dict):
                raise BadRequestError(f'{k}.{p} must be an object')
            up = c.get('upTo')
            if up is not None and (isinstance(up, bool) or not isinstance(up, int) or not 0 <= up <= 999):
                raise BadRequestError(f'{k}.{p}.upTo must be a whole number from 0 to 999')
            leave = c.get('leave') is True
            out[k][p] = {'leave': leave, 'upTo': None if leave else up}
    return out


def policy_of(head: dict, company_rule: bool) -> dict:
    """The policy a type follows (pass the group head: a clubbed type follows its main type)."""
    p = head.get('sandwich_policy')
    return clean(p) if isinstance(p, dict) else legacy(bool(head.get('sandwich_rule')) or company_rule)


def rule(policy: dict, kind: str, position: str) -> dict:
    if kind == 'festivalHoliday' and not policy.get('festivalRules'):
        kind = 'publicHoliday'
    return policy[kind][position]


def charges(policy: dict, kind: str, position: str, leave_days: float) -> bool:
    c = rule(policy, kind, position)
    if c['leave']:
        return True
    return c['upTo'] is not None and leave_days > c['upTo']


def treatment(c: dict) -> tuple[str, str]:
    """(Leave days, Treatment) as the Leave Rule tab shows a cell."""
    if c['leave']:
        return 'Any length', 'Leave'
    if c['upTo'] is None:
        return 'Any length', 'Day off'
    return f"Up to {c['upTo']} day{'s' if c['upTo'] != 1 else ''}; longer: Leave", 'Day off'


def rule_tables(policy: dict) -> list[dict]:
    """The Leave Rule tab: a table per kind of day off (Description | Leave days | Treatment)."""
    tables = []
    for k in KINDS:
        rows = []
        for p in POSITIONS:
            days, how = treatment(rule(policy, k, p))
            rows.append({'position': p, 'description': f'{KIND_LABEL[k]} {POSITION_LABEL[p].lower()}', 'leaveDays': days,
                         'treatment': how})
        note = 'Follows the public holiday rules' if k == 'festivalHoliday' and not policy.get('festivalRules') else None
        tables.append({'kind': k, 'title': KIND_LABEL[k], 'rows': rows, 'note': note})
    return tables


# ---------------------------------------------------------------- the calendar around a request

def classify(emp: dict, lo: str, hi: str) -> dict[str, dict]:
    """{date: {'kind': None | weeklyOff | publicHoliday | festivalHoliday, 'label': text}} for one person over [lo, hi].
    A holiday on a weekly off counts as the holiday. Weekly offs follow the roster (attendance/weekly_off.py). A weekday
    that is only a half day off (LV-15) is a working day that carries `half` ('first' or 'second': the half that is off):
    it is worth half a day of leave."""
    from empora.attendance.service import date_range
    from empora.attendance.weekly_off import half_offs, weekly_offs
    from empora.shifts.holiday_rules import holiday_map

    dates = date_range(lo, hi)
    eid = str(emp['id'])
    off = weekly_offs([eid], dates, weekly_off_days={eid: emp['weekly_off_days']})
    halves = half_offs([eid], dates, weekly_off_days={eid: emp['weekly_off_days']})
    hols = holiday_map(emp['company_id'], [{'id': eid, 'gender': emp['gender']}], date.fromisoformat(lo), date.fromisoformat(hi))
    out = {}
    for d in dates:
        rows = [h for h in hols.get((eid, d), ()) if h.get('applies')]
        if rows:
            fest = any(h.get('kind') == FESTIVAL for h in rows)
            out[d] = {'kind': 'festivalHoliday' if fest else 'publicHoliday', 'label': rows[0].get('name_en') or 'Holiday'}
        elif off[(eid, d)]:
            out[d] = {'kind': 'weeklyOff', 'label': 'Weekly off'}
        elif (eid, d) in halves:
            out[d] = {'kind': None, 'label': f'Working day ({halves[(eid, d)]} half off)', 'half': halves[(eid, d)]}
        else:
            out[d] = {'kind': None, 'label': 'Working day'}
    return out


def weight(cal: dict, d: str) -> float:
    """How much of a day a working day is worth as leave: half on a half day off, else one."""
    return 0.5 if cal[d].get('half') else 1


def exception_dates(company_id, employee_id, lo: str, hi: str) -> set[str]:
    """The dates in [lo, hi] on which the sandwich policy is skipped for this person: an exception HR entered for every
    employee or for them."""
    from django.db.models import Q

    from empora.db.models import LeaveSandwichException
    first, last = date.fromisoformat(lo), date.fromisoformat(hi)
    rows = (LeaveSandwichException.objects.for_company(company_id)
            .filter(Q(employee__isnull=True) | Q(employee_id=employee_id), from_date__lte=last, to_date__gte=first)
            .values_list('from_date', 'to_date'))
    out: set[str] = set()
    for f, t in rows:
        d, end = max(f, first), min(t, last)
        while d <= end:
            out.add(d.isoformat())
            d += timedelta(days=1)
    return out


def weekday(d: str) -> str:
    return date.fromisoformat(d).strftime('%A')


def shift(d: str, n: int) -> str:
    try:
        return (date.fromisoformat(d) + timedelta(days=n)).isoformat()
    except OverflowError:
        return (date.min if n < 0 else date.max).isoformat()


def run_beside(cal: dict, start: str, step: int) -> list[str]:
    """The days off next to `start` going one way (step -1 before, +1 after), nearest first."""
    run, d = [], start
    for _ in range(SPAN):
        d = shift(d, step)
        if d not in cal or cal[d]['kind'] is None:
            break
        run.append(d)
    return run
