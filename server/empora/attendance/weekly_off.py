"""The weekly day off: the one place that decides whether a date is an employee's weekly off (05 §1.2 #11, §6.2 #11).

The roster decides first. A roster row for the date without a shift (the roster's "Off" cell) makes the day a weekly
off, and a row with a shift makes it a working day whatever the weekday, so a roster can move the weekly off (work
rostered on the usual day off is an ordinary working day, not all overtime). Without a roster row, the employee's
weekly-off weekdays (`Employee.weekly_off_days`, 0 = Sunday ... 6 = Saturday) decide.

From a date (LV-15): the weekdays that decide are the employee's own rule in force that day (employee_weekly_off), else
the company's rule in force that day (company_weekly_off), else `Employee.weekly_off_days`, which is what every
company has until it first sets a rule. Both rules keep their history, so a change from a date never touches earlier
days. `WeeklyOffSchedule` carries that resolution; it is a list (the weekdays in force today) that `is_weekly_off`
asks for the weekdays of the one day it is given.

Approved shift-change corrections change the shift a day is measured with, never whether it is a day off. Rotation
patterns (workforce/rotation.py) write their days into the roster (roster.source 'pattern'), an off day as an "Off"
cell, so the roster rule above covers them and every caller (attendance engine inputs, clock-in rules, field visits,
leave day counting, calendars) still asks only this module.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date

from engines.bs_calendar import weekday_of

from empora.core.clock import npt_today
from empora.db.models import CompanyWeeklyOff, Employee, EmployeeWeeklyOff, Roster

HALVES = ('first', 'second')

__all__ = ['HALVES', 'half_map', 'half_off_of', 'half_off_value', 'half_offs', 'NOT_ROSTERED', 'WeeklyOffSchedule', 'is_weekly_off', 'roster_cell', 'roster_cells', 'weekly_off_days_of',
           'weekly_offs', 'with_history']


class _NotRostered:
    """No roster row for the day (unlike a row whose shift is empty, which is an "Off" cell)."""

    def __repr__(self) -> str:
        return 'NOT_ROSTERED'


NOT_ROSTERED = _NotRostered()


def _iso(d) -> str:
    return d if isinstance(d, str) else d.isoformat()


def _date(d) -> date:
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def _latest(timeline: list[tuple], on: date):
    """The last entry (date, days[, half days]) whose date is on or before `on` (timeline sorted by date), or None."""
    i = bisect_right([r[0] for r in timeline], on)
    return timeline[i - 1] if i else None


def half_map(raw) -> dict[int, str]:
    """A stored half-day map ({'6': 'first'}) as {weekday: 'first' | 'second'}; anything else is dropped."""
    return {int(k): v for k, v in (raw or {}).items() if v in HALVES}


class WeeklyOffSchedule(list):
    """One employee's weekly-off weekdays by date. As a list it holds the weekdays in force today (so code that only
    needs "the" weekdays keeps working); `days_on(day)` resolves any day: the employee's own rule, else the company's,
    else the employee record's weekdays (`base`). `half_on(day)` is the half of the day that is off when the weekday is a
    half day off in the rule in force ('first' or 'second'), else None. Rule entries are (from, days) or
    (from, days, half days)."""

    def __init__(self, base, company_rules=(), own_rules=()):
        self.base = list(base or [])
        self.company_rules = sorted(company_rules, key=lambda r: r[0])
        self.own_rules = sorted(own_rules, key=lambda r: r[0])
        super().__init__(self.days_on(npt_today()))

    def _rule(self, on):
        d = _date(on)
        return _latest(self.own_rules, d) or _latest(self.company_rules, d)

    def days_on(self, on) -> list[int]:
        rule = self._rule(on)
        return list(rule[1]) if rule is not None else list(self.base)

    def has_half(self) -> bool:
        """Whether any rule of this person's schedule has a half day off."""
        return any(half_map(r[2] if len(r) > 2 else None) for r in (*self.own_rules, *self.company_rules))

    def half_on(self, on) -> str | None:
        rule = self._rule(on)
        if rule is None:
            return None
        wd = weekday_of(_iso(on))
        return half_map(rule[2] if len(rule) > 2 else None).get(wd) if wd not in rule[1] else None


def half_off_of(local_date: str | date, weekly_off_days, roster_shift_id=NOT_ROSTERED) -> str | None:
    """The half of the day that is a weekly off ('first' or 'second') when the weekday is a half day off, else None. A
    roster row decides the day whole (it is a working day or an "Off" day), so it never gives a half."""
    if roster_shift_id is not NOT_ROSTERED or not isinstance(weekly_off_days, WeeklyOffSchedule):
        return None
    return weekly_off_days.half_on(local_date)


def half_off_value(local_date: str | date, weekly_off_days, roster_shift_id=NOT_ROSTERED) -> float:
    """0.5 on a half day off, else 0: how much of the day a weekly off takes."""
    return 0.5 if half_off_of(local_date, weekly_off_days, roster_shift_id) else 0.0


def is_weekly_off(local_date: str | date, weekly_off_days, roster_shift_id=NOT_ROSTERED) -> bool:
    """Whether the day is a weekly off. `roster_shift_id`: the roster row's shift for the day (None for an "Off"
    cell), or NOT_ROSTERED when there is no row."""
    if roster_shift_id is not NOT_ROSTERED:
        return roster_shift_id is None
    if isinstance(weekly_off_days, WeeklyOffSchedule):
        weekly_off_days = weekly_off_days.days_on(local_date)
    return weekday_of(_iso(local_date)) in (weekly_off_days or ())


def roster_cell(employee_id: str, local_date: str | date):
    """The roster row's shift id for one day (None for an "Off" cell), or NOT_ROSTERED."""
    row = Roster.objects.filter(employee_id=employee_id, local_date=_iso(local_date)).values_list('shift_id', flat=True)[:1]
    return (str(row[0]) if row[0] else None) if row else NOT_ROSTERED


def roster_cells(employee_ids, lo: str | date, hi: str | date) -> dict[tuple[str, str], str | None]:
    """{(employee_id, 'YYYY-MM-DD'): shift id or None (an "Off" cell)} for every roster row in [lo, hi], one query."""
    ids = list(dict.fromkeys(str(e) for e in employee_ids))
    if not ids:
        return {}
    rows = Roster.objects.filter(employee_id__in=ids, local_date__range=(_iso(lo), _iso(hi)))
    return {(str(e), _iso(d)): (str(s) if s else None) for e, d, s in rows.values_list('employee_id', 'local_date', 'shift_id')}


def with_history(rows: list[dict]) -> list[dict]:
    """Rows with 'id', 'company_id' and 'weekly_off_days' (the record's weekdays), their 'weekly_off_days' replaced by
    a WeeklyOffSchedule when the company or the employee has a rule by date. One query each for the two rule tables, and
    none of them is read for a row whose company has no rules (the common case before HR sets any)."""
    rows = list(rows)
    if not rows:
        return rows
    by_company: dict[str, list[str]] = {}
    for r in rows:
        by_company.setdefault(str(r['company_id']), []).append(str(r['id']))
    company_rules: dict[str, list] = {}
    own: dict[str, list] = {}
    for cid, ids in by_company.items():
        found = list(CompanyWeeklyOff.objects.for_company(cid).values_list('effective_from', 'days', 'half_days'))
        if not found:
            continue
        company_rules[cid] = [(frm, list(days), half) for frm, days, half in found]
        for eid, frm, days, half in (EmployeeWeeklyOff.objects.for_company(cid).filter(employee_id__in=ids)
                                     .values_list('employee_id', 'effective_from', 'days', 'half_days')):
            own.setdefault(str(eid), []).append((frm, list(days), half))
    for r in rows:
        cr, mine = company_rules.get(str(r['company_id']), ()), own.get(str(r['id']), ())
        if cr or mine:
            r['weekly_off_days'] = WeeklyOffSchedule(r.get('weekly_off_days'), cr, mine)
    return rows


def weekly_off_days_of(employee_ids) -> dict[str, list[int]]:
    """{employee_id: weekly-off weekdays} in one to three queries (a WeeklyOffSchedule where a rule by date exists)."""
    ids = list(dict.fromkeys(str(e) for e in employee_ids))
    rows = [{'id': str(i), 'company_id': c, 'weekly_off_days': list(w or [])}
            for i, c, w in Employee.objects.filter(pk__in=ids).values_list('id', 'company_id', 'weekly_off_days')]
    return {r['id']: r['weekly_off_days'] for r in with_history(rows)}


def weekly_offs(employee_ids, dates, *, weekly_off_days: dict[str, list[int]] | None = None) -> dict[tuple[str, str], bool]:
    """is_weekly_off for every (employee, date) at once, in two queries: {(employee_id, 'YYYY-MM-DD'): bool}.
    `weekly_off_days` ({employee_id: weekdays}) saves the employee query when the caller already has them."""
    ids = list(dict.fromkeys(str(e) for e in employee_ids))
    days = sorted({_iso(d) for d in dates})
    if not ids or not days:
        return {}
    offs = weekly_off_days if weekly_off_days is not None else weekly_off_days_of(ids)
    cells = roster_cells(ids, days[0], days[-1])
    return {(e, d): is_weekly_off(d, offs.get(e), cells.get((e, d), NOT_ROSTERED)) for e in ids for d in days}


def half_offs(employee_ids, dates, *, weekly_off_days: dict[str, list[int]] | None = None) -> dict[tuple[str, str], str]:
    """The half day offs among (employee, date): {(employee_id, 'YYYY-MM-DD'): 'first' | 'second'}, only the days that are
    one (a roster row, a full weekly off or a day without a half-day rule never appears). No query unless somebody has a
    half-day weekly off rule."""
    ids = list(dict.fromkeys(str(e) for e in employee_ids))
    days = sorted({_iso(d) for d in dates})
    if not ids or not days:
        return {}
    offs = weekly_off_days if weekly_off_days is not None else weekly_off_days_of(ids)
    live = [e for e in ids if isinstance(offs.get(e), WeeklyOffSchedule) and offs[e].has_half()]
    if not live:
        return {}
    cells = roster_cells(live, days[0], days[-1])
    out = {}
    for e in live:
        for d in days:
            h = half_off_of(d, offs[e], cells.get((e, d), NOT_ROSTERED))
            if h:
                out[(e, d)] = h
    return out
