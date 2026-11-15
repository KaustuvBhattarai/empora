"""
The Labour Act Sec 41 check of a holiday calendar (audit 07 section 2.2 H1 and section 6 item 3): for each employee
and BS year, a warning when the calendar gives fewer paid public holidays than the minimum (13; 14 for women), or
leaves out May Day, or International Women's Day for women.

The minimum is the rule version `labour.public_holiday_min` (install-wide, approved like every statutory value; the
shipped version is SHIPPED, stored by migration labour_public_holiday_min). The check reads it and never blocks
anything. Without an approved, well-formed version the check is not run and the report says why. How days are counted:

- a holiday counts for an employee when it applies to them on its date by the attendance rule (branch, gender,
  applicability, and for an optional holiday their election), is not cancelled and counts toward Sec 41
  (`counts_toward_sec41`). A draft calendar is checked as if published: that is when HR needs the answer;
- two holidays on the same day are one day;
- May Day is a counted holiday with the observance code `may_day` or on 1 May, Women's Day one with `womens_day` or on
  8 March (both are fixed Gregorian days);
- the whole BS year is checked for everyone employed at some point in it: the question is what the calendar gives,
  not how much of it someone who joined late could use. A day outside the person's assignments takes the nearest
  one (branch, employment type). No pro-rating: audit 07 records none;
- days that fall on the employee's weekly day off (roster first, then the weekly-off days, as attendance decides) are
  counted and also reported as `onWeeklyOff`: audit 07 does not say whether they count, so HR sees them.
"""
from __future__ import annotations

from datetime import date

from django.db.models import Q

from engines.bs_calendar import weekday_of
from hajiri.core.auth import AuthUser
from hajiri.core.errors import NotFoundError
from hajiri.db.models import Employee, Holiday, HolidayCalendar, Roster

from .holiday_calendars import _year, year_bounds
from .holiday_rules import HOLIDAY_FIELDS, holiday_map
from .holidays import CANCELLED, _require_attendance, employees_on

RULE_KEY = 'labour.public_holiday_min'
# The version shipped with this release (Labour Act 2074 Sec 41(1) as audit 07 H1 reads it); migration
# labour_public_holiday_min stores a frozen copy of it, approved (source 'seed'), and a test keeps the two equal.
SHIPPED = {'total': 13, 'female': 14, 'required': ['may_day'], 'requiredFemale': ['womens_day']}
# Observances that are a fixed Gregorian day: any counted holiday on that day is the observance.
FIXED_DAYS = {'may_day': (5, 1), 'womens_day': (3, 8)}
LABELS = {'may_day': 'May Day (1 May)', 'womens_day': "International Women's Day (8 March)"}


def _codes(v) -> list[str] | None:
    if v is None:
        return []
    return [str(x) for x in v] if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def rule_on(as_of) -> tuple[dict | None, str | None]:
    """(the approved minimum in force on the date, None) or (None, 'missing' | 'malformed'). A value the check cannot
    read is reported, never guessed."""
    from hajiri.payroll.rules import approved_value     # read-only use of the statutory rule store
    v = approved_value(RULE_KEY, as_of)
    if v is None:
        return None, 'missing'
    if not isinstance(v, dict):
        return None, 'malformed'
    total, female = v.get('total'), v.get('female', v.get('total'))
    required, required_female = _codes(v.get('required')), _codes(v.get('requiredFemale'))
    if (not all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 366 for n in (total, female))
            or required is None or required_female is None):
        return None, 'malformed'
    return {'total': total, 'female': female, 'required': required, 'requiredFemale': required_female}, None


def _observes(rows: list[dict], code: str) -> bool:
    fixed = FIXED_DAYS.get(code)
    for r in rows:
        d = date.fromisoformat(r['local_date'])
        if code in (r.get('observances') or ()) or (fixed and (d.month, d.day) == fixed):
            return True
    return False


def _weekly_off(company_id: str, people: list[dict], days: set[str]) -> set[tuple[str, str]]:
    """(employee_id, day) pairs among the holiday days that are a weekly off: the roster row when there is one (an
    "Off" cell has no shift), else the weekly-off weekdays (attendance/weekly_off.py). One query, holiday days only."""
    if not people or not days:
        return set()
    cells = {(str(e), d.isoformat()): s for e, d, s in Roster.objects.for_company(company_id).filter(
        employee_id__in=[p['id'] for p in people], local_date__in=sorted(days)).values_list('employee_id', 'local_date', 'shift_id')}
    out = set()
    for p in people:
        eid, offs = str(p['id']), set(p['weekly_off_days'] or ())
        for d in days:
            key = (eid, d)
            if (cells[key] is None) if key in cells else weekday_of(d) in offs:
                out.add(key)
    return out


def check(company_id: str, bs_year: int, lo: date, hi: date, calendar_id) -> dict:
    """The check of one company's BS year ([lo, hi] in AD): the rule used and one row per employee employed in it,
    those with a warning first."""
    rule, issue = rule_on(hi)
    in_year = Q(calendar__isnull=True, local_date__range=(lo, hi))
    hols = list(Holiday.objects.for_company(company_id).exclude(status=CANCELLED).filter(counts_toward_sec41=True)
                .filter((Q(calendar_id=calendar_id) | in_year) if calendar_id else in_year)
                .order_by('local_date', 'id').values(*HOLIDAY_FIELDS))
    people = list(Employee.objects.for_company(company_id).filter(pk__in=employees_on(company_id, [lo, hi]))
                  .order_by('emp_code', 'id').values('id', 'emp_code', 'name_en', 'gender', 'disability', 'weekly_off_days'))
    found = holiday_map(company_id, people, lo, hi, holidays=hols, nearest=True) if hols and people else {}
    mine_of: dict[str, list[dict]] = {}
    for (eid, _d), group in found.items():
        mine_of.setdefault(eid, []).extend(r for r in group if r['applies'])
    off = _weekly_off(company_id, people, {r['local_date'] for rows in mine_of.values() for r in rows})
    rows = []
    for p in people:
        eid = str(p['id'])
        mine = mine_of.get(eid, [])
        days = sorted({r['local_date'] for r in mine})
        row = {'employeeId': eid, 'empCode': p['emp_code'], 'nameEn': p['name_en'], 'gender': p['gender'],
               'days': len(days), 'onWeeklyOff': sum(1 for d in days if (eid, d) in off),
               'required': None, 'missing': [], 'ok': None}
        if rule:
            female = p['gender'] == Employee.Gender.FEMALE
            codes = rule['required'] + (rule['requiredFemale'] if female else [])
            row['required'] = rule['female'] if female else rule['total']
            row['missing'] = [c for c in dict.fromkeys(codes) if not _observes(mine, c)]
            row['ok'] = row['days'] >= row['required'] and not row['missing']
        rows.append(row)
    rows.sort(key=lambda r: (r['ok'] is not False, r['empCode'] or ''))
    return {'bsYear': bs_year, 'from': lo, 'to': hi, 'calendarId': calendar_id,
            'rule': {**rule, 'key': RULE_KEY} if rule else None, 'ruleIssue': issue,
            'summary': {'employees': len(rows),
                        'short': sum(1 for r in rows if r['ok'] is False and r['days'] < r['required']),
                        'missingRequired': sum(1 for r in rows if r['missing']),
                        'ok': sum(1 for r in rows if r['ok'] is True)},
            'labels': LABELS, 'employees': rows}


def report(user: AuthUser, bs_year) -> dict:
    """GET /shifts/holiday-calendars/<bsYear>/sec41: the Sec 41 check of the year's calendar (or of the year's
    holidays when it has no calendar yet)."""
    _require_attendance(user)
    year = _year(bs_year)
    lo, hi = year_bounds(year)
    if lo is None:
        raise NotFoundError('holiday calendar not found')
    cal = HolidayCalendar.objects.for_company(user.company_id).filter(bs_year=year).values_list('id', flat=True).first()
    return check(user.company_id, year, lo, hi, cal)
