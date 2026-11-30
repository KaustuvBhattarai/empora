"""
Placement periods merged into stretches, for RigoHR's Branch Movement and Service Period reports (RP-9) and the
transfer counts of the career columns (RP-10).

A placement period (employee_assignment) splits whenever anything on it changes: the manager, the cost centre, the
branch... A stretch is the run of consecutive periods with the same branch, department or job status, so a manager
change inside a branch neither splits the stretch nor counts as a transfer. The merge runs in Python, over at most
10,000 periods.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

from empora.core.errors import BadRequestError
from empora.db.models import EmployeeAssignment, OrgUnit

BY = ('branch', 'department', 'job_status')
BY_LABEL = {'branch': 'Branch', 'department': 'Department', 'job_status': 'Job status'}
MAX_PERIODS = 10_000
DAY = timedelta(days=1)


def department_rollup(company_id: str) -> dict[str, tuple[str, str | None]]:
    """Each org unit's department and sub-department, as RigoHR shows them: the department is the topmost unit of kind
    department above the unit (or the unit itself); the sub-department is the unit when it sits below that department,
    else none. Without a department above it, the top of its tree is the department."""
    tree = {str(u['id']): u for u in OrgUnit.objects.for_company(company_id).values('id', 'parent_id', 'kind', 'name_en')}
    out = {}
    for uid, u in tree.items():
        chain, cur, seen = [], u, set()
        while cur and str(cur['id']) not in seen:
            seen.add(str(cur['id']))
            chain.append(cur)
            cur = tree.get(str(cur['parent_id'])) if cur['parent_id'] else None
        top = next((x for x in reversed(chain) if x['kind'] == OrgUnit.Kind.DEPARTMENT), chain[-1])
        out[uid] = (top['name_en'], None if top is u else u['name_en'])
    return out


@dataclass
class Stretch:
    value: str | None
    start: date          # first day
    end: date | None     # last day; None while it lasts


@dataclass
class Placement:
    """One placement period, with what the reports read from it."""
    start: date
    end: date | None
    branch: str | None
    department: str | None
    job_status: str | None


def placements(company_id: str, employee_ids: Iterable[str] | None) -> dict[str, list[Placement]]:
    """Each person's placement periods, oldest first (everyone in the company with None)."""
    units = department_rollup(company_id)
    qs = EmployeeAssignment.objects.for_company(company_id)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    rows = list(qs.order_by('employee_id', 'valid')
                .values('employee_id', 'valid', 'branch__name_en', 'org_unit_id', 'worker_category__name_en')[:MAX_PERIODS + 1])
    if len(rows) > MAX_PERIODS:
        raise BadRequestError('more than 10,000 placement periods: narrow the report with filters or a scope')
    out: dict[str, list[Placement]] = {}
    for r in rows:
        v = r['valid']
        start = v.lower if v.lower_inc else v.lower + DAY
        end = None if v.upper is None else (v.upper if v.upper_inc else v.upper - DAY)
        unit = units.get(str(r['org_unit_id'])) if r['org_unit_id'] else None
        out.setdefault(str(r['employee_id']), []).append(
            Placement(start, end, r['branch__name_en'], unit[0] if unit else None, r['worker_category__name_en']))
    return out


def stretches(periods: list[Placement], by: str) -> list[Stretch]:
    """Consecutive periods with the same value merged; a gap (a break in service) starts a new stretch."""
    out: list[Stretch] = []
    for p in periods:
        v = getattr(p, by)
        last = out[-1] if out else None
        if last and last.value == v and last.end is not None and last.end + DAY == p.start:
            last.end = p.end
        else:
            out.append(Stretch(v, p.start, p.end))
    return out


def clip(s: Stretch, lo: date, hi: date) -> tuple[date, date] | None:
    """The part of a stretch inside the window [lo, hi], or None."""
    start, end = max(s.start, lo), min(s.end or hi, hi)
    return (start, end) if start <= end else None


def days(span: tuple[date, date] | None) -> int:
    return (span[1] - span[0]).days + 1 if span else 0


def ymd(start: date, end: date) -> str:
    """The length of [start, end] as years, months and days: "1y 2m 3d"."""
    stop = end + DAY
    y, m, d = stop.year - start.year, stop.month - start.month, stop.day - start.day
    if d < 0:
        m -= 1
        d += (stop.replace(day=1) - DAY).day
    if m < 0:
        y, m = y - 1, m + 12
    return f'{y}y {m}m {d}d'


def career_facts(company_id: str, on: date) -> dict[str, dict]:
    """What the career columns read from each person's merged stretches, on a date: branch transfers since joining
    (RigoHR's count), the first day of the unbroken run in the job status held on the date, and the branch, department
    and job status the person joined in."""
    out = {}
    for eid, periods in placements(company_id, None).items():
        upto = [p for p in periods if p.start <= on]
        if not upto:
            continue
        first = upto[0]
        by_status = stretches(upto, 'job_status')
        now = next((s for s in by_status if s.start <= on and (s.end is None or s.end >= on)), None)
        out[eid] = {
            'branch_transfers': sum(1 for t in transfers(stretches(upto, 'branch')) if t.on <= on),
            'job_status_since': now.start.isoformat() if now and now.value else None,
            'joined_branch': first.branch, 'joined_department': first.department, 'joined_job_status': first.job_status,
        }
    return out


@dataclass
class Transfer:
    on: date
    source: Stretch
    dest: Stretch


def transfers(merged: list[Stretch]) -> list[Transfer]:
    """Each change of value between two stretches that follow each other without a gap; a stretch with no value (no
    branch recorded) on either side is not a transfer."""
    return [Transfer(b.start, a, b) for a, b in zip(merged, merged[1:])
            if a.end is not None and a.end + DAY == b.start and a.value and b.value and a.value != b.value]
