"""
Imported attendance history: RigoHR's day codes for past dates, loaded by attendance_tools/history_import.py and read back
by the attendance reports and a person's attendance history. An imported day is a result, never an input: it creates no
penalty, deduction, leave posting, approval or notification, and payroll does not read it.

Day codes (one per person per day, as in Rigo's Salary Attendance):
- P present; ABS absent; UPL unpaid leave; TRV travel; any leave type's code (AL, SL, ...) is paid leave;
- WH weekly off, NH holiday, with "P" after it ("WH P", "NH P") when the off day was worked; they carry no shares;
- a half is "X/2", an hourly leave is "X(0.183)" (its share of the day); two halves are written side by side
  ("UPL/2 AL/2", "SL/2 ABS/2");
- what a day's codes leave unaccounted for is present ("AL/2" is half leave and half present), except that a lone "P/2" is
  half present and half absent (the same as attendance/summary.py reads a half day).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from empora.db.models import ImportedAttendanceDay

from .summary import TOTALS

ZERO, ONE = Decimal(0), Decimal(1)
OFF_CODES = ('WH', 'NH', 'OFF')
FIXED = {'P': 'present', 'ABS': 'absent', 'UPL': 'upl', 'TRV': 'travel'}
_TOKEN = re.compile(r'^([A-Z][A-Z0-9_-]*?)(?:(/2)|\((\d*\.?\d+)\))?$')
_EMPTY = {'', '-', '–', '—'}


def parse_code(text: str, leave_codes: set[str]) -> tuple[str, dict[str, Decimal]] | None:
    """The canonical code of a day and its shares (present, leave, absent, upl, travel); None for an empty cell. Raises
    ValueError with a plain message when the code is unknown or does not add up to one day."""
    raw = (text or '').strip()
    if raw in _EMPTY:
        return None
    shares = dict.fromkeys(TOTALS, ZERO)
    tokens = [t for t in re.split(r'[\s,;+]+', raw.upper()) if t]
    parsed: list[tuple[str, Decimal]] = []
    for t in tokens:
        m = _TOKEN.match(t)
        if not m:
            raise ValueError(f'"{t}" is not a day code')
        name, half, frac = m.group(1), m.group(2), m.group(3)
        if name not in FIXED and name not in OFF_CODES and name not in leave_codes:
            raise ValueError(f'"{name}" is not a day code or a leave type code')
        weight = Decimal('0.5') if half else (Decimal(frac) if frac else ONE)
        if weight <= 0 or weight > 1:
            raise ValueError(f'"{t}" must be between 0 and 1 day')
        if name in OFF_CODES and (half or frac):
            raise ValueError(f'"{t}" cannot be part of a day')
        parsed.append((name, weight.quantize(Decimal('0.001'))))
    canonical = ' '.join(t for t in tokens)
    names = [n for n, _ in parsed]
    if any(n in OFF_CODES for n in names):
        extra = [n for n in names if n not in OFF_CODES]
        if len(names) > 2 or any(n != 'P' for n in extra) or sum(n in OFF_CODES for n in names) > 1:
            raise ValueError(f'"{raw}": an off day can only be followed by P (worked)')
        return canonical, shares
    total = sum(w for _, w in parsed)
    if total > ONE:
        raise ValueError(f'"{raw}" adds up to more than one day')
    for name, w in parsed:
        shares[FIXED.get(name, 'leave')] += w
    rest = ONE - total
    if rest > 0:
        lone_present = len(parsed) == 1 and parsed[0][0] == 'P'
        shares['absent' if lone_present else 'present'] += rest
    return canonical, shares


def status_of(code: str, shares: dict) -> str:
    """The AttendanceDay status that shows an imported day (for a person's history)."""
    first = code.split(' ')[0]
    if first == 'WH':
        return 'WeeklyOff'
    if first == 'NH':
        return 'Holiday'
    if first == 'OFF':
        return 'OffShift'
    if shares['travel'] >= ONE:
        return 'Travel'
    if shares['absent'] >= ONE:
        return 'Absent'
    if shares['leave'] + shares['upl'] >= ONE:
        return 'OnLeave'
    if shares['leave'] + shares['upl'] > 0:
        return 'HalfDayLeave'
    if shares['absent'] > 0:
        return 'HalfDay'
    return 'Present'


def imported_days(company_id, employee_ids, start: date, end: date) -> dict:
    """{(employee id, date): {'code', 'shares'}} of the imported days in the range."""
    out = {}
    for r in (ImportedAttendanceDay.objects.for_company(company_id)
              .filter(employee_id__in=list(employee_ids), local_date__range=(start, end))
              .values('employee_id', 'local_date', 'code', *TOTALS)):
        out[(str(r['employee_id']), r['local_date'])] = {'code': r['code'], 'shares': {k: Decimal(r[k]) for k in TOTALS}}
    return out


def with_imported(company_id, employee_id, rows: list[dict], start, end) -> list[dict]:
    """A person's days with their imported history among them: an imported day stands in for the stored one of its
    date; it is marked `imported` and carries its day code."""
    start, end = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    got = imported_days(company_id, [employee_id], start, end)
    if not got:
        return rows
    kept = [r for r in rows if (str(employee_id), r['local_date']) not in got]
    for (eid, d), v in got.items():
        kept.append({'id': None, 'employee_id': eid, 'local_date': d, 'bs_date': None, 'version': 0,
                     'status': status_of(v['code'], v['shares']), 'shift_id': None, 'first_in': None, 'last_out': None,
                     'worked_min': 0, 'break_min': 0, 'late_min': 0, 'early_min': 0, 'ot_min': 0, 'ot': {}, 'flags': [],
                     'computed_at': None, 'locked_at': None, 'imported': True, 'code': v['code']})
    return sorted(kept, key=lambda r: r['local_date'])
