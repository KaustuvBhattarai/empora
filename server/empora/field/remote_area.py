"""
The remote area class from work-site postings (AT-19; RigoHR's Work Site "Remote Area", None and Ka to Nga).

A work site (location) may carry an Income Tax Rules class, A (Ka) to E (Nga). On a day, a person's class is the best
class (A deducts most) among the classed sites of the branch they are placed in that day (employee_assignment, dated):
the sites they are assigned to at that branch (location_assignment) when they have any there, else every active site
of the branch. Sites without a branch count only for the people assigned to them. Payroll's remote area deduction is
then each class's amount pro-rated by the days of the fiscal year spent at it (engines/payroll/tax.py), so four
months at a Ka site gives about 4/12 of the Ka amount. A dated remote-area posting (PR-23, payroll/remote_area.py) on
the same day counts instead when its class is better. Someone with no classed day keeps the class on their record
(employee.remote_area_class) for the whole year, as before.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db.backends.postgresql.psycopg_any import DateRange

from empora.db.models import EmployeeAssignment, Location, LocationAssignment

ORDER = ('A', 'B', 'C', 'D', 'E')
LABEL = {'A': 'A (Ka)', 'B': 'B (Kha)', 'C': 'C (Ga)', 'D': 'D (Gha)', 'E': 'E (Nga)'}


def _best(classes) -> str | None:
    found = [c for c in classes if c in ORDER]
    return min(found, key=ORDER.index) if found else None


class Sites:
    """The company's active sites and who is assigned to which, loaded once for many people."""

    def __init__(self, company_id: str, employee_ids=None):
        self.sites = list(Location.objects.for_company(company_id).filter(active=True)
                          .values('id', 'branch_id', 'remote_area_class'))
        self.any_class = any(s['remote_area_class'] for s in self.sites)
        mine = LocationAssignment.objects.for_company(company_id)
        if employee_ids is not None:
            mine = mine.filter(employee_id__in=list(employee_ids))
        self.assigned: dict[str, set] = {}
        if self.any_class:
            for e, loc in mine.values_list('employee_id', 'location_id'):
                self.assigned.setdefault(str(e), set()).add(loc)

    def class_at(self, employee_id: str, branch_id) -> str | None:
        """The person's class while placed at a branch."""
        mine = self.assigned.get(str(employee_id), set())
        at_branch = [s for s in self.sites if s['branch_id'] is not None and s['branch_id'] == branch_id]
        chosen = [s for s in at_branch if s['id'] in mine] or at_branch
        chosen = chosen + [s for s in self.sites if s['branch_id'] is None and s['id'] in mine]
        return _best(s['remote_area_class'] for s in chosen)


def spans(company_id: str, employee_ids, start: date, end: date, sites: Sites | None = None) -> dict[str, list[tuple]]:
    """{employee_id: [(from, to, class, branch_id)]}: the stretches inside [start, end] each person is placed at a branch
    whose sites give them a class."""
    ids = [str(e) for e in employee_ids]
    sites = sites or Sites(company_id, ids)
    if not sites.any_class or not ids:
        return {}
    out: dict[str, list[tuple]] = {}
    rows = (EmployeeAssignment.objects.for_company(company_id)
            .filter(employee_id__in=ids, valid__overlap=DateRange(start, end, '[]'))
            .values('employee_id', 'valid', 'branch_id'))
    for r in rows:
        cls = sites.class_at(r['employee_id'], r['branch_id'])
        if not cls:
            continue
        v = r['valid']
        lo = max(v.lower, start) if v.lower else start
        hi = min(v.upper - timedelta(days=1) if not v.upper_inc else v.upper, end) if v.upper else end
        if lo > hi:
            continue
        out.setdefault(str(r['employee_id']), []).append((lo, hi, cls, r['branch_id']))
    return out


def days_by_class(company_id: str, employee_ids, start: date, end: date, sites: Sites | None = None) -> dict[str, dict[str, int]]:
    """{employee_id: {class: days in [start, end]}} for the people with any classed day."""
    out: dict[str, dict[str, int]] = {}
    for eid, stretches in spans(company_id, employee_ids, start, end, sites).items():
        mine = out.setdefault(eid, {})
        for lo, hi, cls, _branch in stretches:
            mine[cls] = mine.get(cls, 0) + (hi - lo).days + 1
    return out


def for_tax(company_id: str, employee_ids, fy_start: str, fy_end: str) -> dict[str, dict]:
    """{employee_id: {'days': {class: n}, 'fyDays': n}}: the engine input remoteAreaDays of each person with a classed
    day in the fiscal year."""
    s, e = date.fromisoformat(fy_start), date.fromisoformat(fy_end)
    fy_days = (e - s).days + 1
    return {eid: {'days': d, 'fyDays': fy_days} for eid, d in days_by_class(company_id, employee_ids, s, e).items()}


def class_on(company_id: str, employee_id: str, day: date) -> str | None:
    """The class a person's posting gives them on a day (the employee page shows it beside their own class)."""
    found = days_by_class(company_id, [employee_id], day, day)
    return next(iter(found.get(str(employee_id), {})), None)
