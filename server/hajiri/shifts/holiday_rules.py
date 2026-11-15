"""
Which holidays apply to an employee on a day: the one rule that the attendance engine's inputs, leave day counting,
the late clock-in block, the calendars and the Sec 41 check share (audit 07 section 2.2 H3-H4, section 6 items 1-2).

A holiday applies to an employee on its date when:

- it is company-wide, or for the branch the employee is assigned to that day;
- it is for everyone, or for the employee's gender (`gender_scope`);
- it is not optional, or the employee has an active election for it (by holiday, or by one of its observance codes).

An optional holiday is never dropped for everyone (as it was before B10) and never given to everyone: it is a holiday
for exactly the employees who elected it.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Q

from hajiri.db.models import Employee, EmployeeAssignment, Holiday, HolidayElection

HOLIDAY_FIELDS = ('id', 'local_date', 'branch_id', 'gender_scope', 'optional', 'name_en', 'name_ne')


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def candidate_holidays(company_id: str, lo, hi):
    """The holidays that can apply to somebody in [lo, hi]."""
    return Holiday.objects.for_company(company_id).filter(local_date__range=(_day(lo), _day(hi)))


def _in_range(rng, d: date) -> bool:
    if rng is None or rng.isempty:
        return False
    if rng.lower is not None and (d < rng.lower if rng.lower_inc else d <= rng.lower):
        return False
    if rng.upper is not None and (d > rng.upper if rng.upper_inc else d >= rng.upper):
        return False
    return True


def active_elections(employee_ids) -> dict[str, tuple[set[str], set[str]]]:
    """{employee_id: (elected holiday ids, elected observance codes)} for the active elections."""
    out: dict[str, tuple[set[str], set[str]]] = defaultdict(lambda: (set(), set()))
    rows = HolidayElection.objects.filter(employee_id__in=list(employee_ids), withdrawn_at__isnull=True)
    for eid, hid, code in rows.values_list('employee_id', 'holiday_id', 'observance'):
        ids, codes = out[str(eid)]
        if hid:
            ids.add(str(hid))
        if code:
            codes.add(code)
    return out


def elected(holiday: dict, elections: tuple[set[str], set[str]] | None) -> bool:
    if not elections:
        return False
    ids, codes = elections
    return str(holiday['id']) in ids or bool(codes.intersection(holiday.get('observances') or ()))


def applies(holiday: dict, person: dict, branch_id: str | None, elections=None) -> bool:
    """Whether one holiday applies to one person on its date. `person` has 'gender'; `branch_id` is the branch the
    person is assigned to on that date."""
    if holiday['branch_id'] is not None and str(holiday['branch_id']) != str(branch_id or ''):
        return False
    if holiday['gender_scope'] != Holiday.GenderScope.ALL and holiday['gender_scope'] != person.get('gender'):
        return False
    if holiday['optional'] and not elected(holiday, elections):
        return False
    return True


def holiday_map(company_id: str, people: list[dict] | None, lo, hi, *, employee_ids=None,
                include_unelected: bool = False) -> dict[tuple[str, str], list[dict]]:
    """
    {(employee_id, 'YYYY-MM-DD'): [holiday rows]} for every holiday that applies to each person in [lo, hi], in a fixed
    number of queries. `people` are dicts with 'id' and 'gender' (or pass `employee_ids` to load them). With
    `include_unelected`, optional holidays the person could elect but has not are included too, marked `applies`
    False (for calendars that show them); every row carries `applies` and `elected`.
    """
    hols = list(candidate_holidays(company_id, lo, hi).order_by('local_date', 'id').values(*HOLIDAY_FIELDS))
    if people is None:
        people = list(Employee.objects.filter(pk__in=list(employee_ids or [])).values('id', 'gender'))
    if not hols or not people:
        return {}
    ids = [str(p['id']) for p in people]
    span = DateRange(_day(lo), _day(hi), '[]')
    assignments: dict[str, list] = defaultdict(list)
    if any(h['branch_id'] for h in hols):
        for eid, branch, valid in (EmployeeAssignment.objects.filter(employee_id__in=ids, valid__overlap=span)
                                   .values_list('employee_id', 'branch_id', 'valid')):
            assignments[str(eid)].append((branch, valid))
    elections = active_elections(ids) if any(h['optional'] for h in hols) else {}
    out: dict[tuple[str, str], list[dict]] = {}
    for p in people:
        eid = str(p['id'])
        mine = elections.get(eid)
        for h in hols:
            d = h['local_date']
            branch = next((b for b, v in assignments.get(eid, ()) if _in_range(v, d)), None)
            ok = applies(h, p, branch, mine)
            if not ok and not (include_unelected and h['optional'] and applies({**h, 'optional': False}, p, branch)):
                continue
            row = {**h, 'local_date': d.isoformat(), 'applies': ok, 'elected': bool(h['optional'] and elected(h, mine))}
            out.setdefault((eid, d.isoformat()), []).append(row)
    return out


def holiday_dates(company_id: str, person: dict, lo, hi) -> set[str]:
    """The dates in [lo, hi] that are a holiday for one person."""
    found = holiday_map(company_id, [person], lo, hi)
    return {d for (_e, d), rows in found.items() if any(r['applies'] for r in rows)}


def is_holiday_for(company_id: str, employee_id: str | None, local_date, *, gender: str | None,
                   branch_id: str | None) -> bool:
    """Whether the day is a holiday for the employee, whose gender and branch on that day the caller already has."""
    d = _day(local_date)
    hols = list(candidate_holidays(company_id, d, d)
                .filter(Q(branch__isnull=True) | Q(branch_id=branch_id))
                .filter(Q(gender_scope=Holiday.GenderScope.ALL) | Q(gender_scope=gender))
                .values(*HOLIDAY_FIELDS))
    if not hols:
        return False
    if any(not h['optional'] for h in hols):
        return True
    if not employee_id:
        return False
    mine = active_elections([employee_id]).get(str(employee_id))
    return any(elected(h, mine) for h in hols)
