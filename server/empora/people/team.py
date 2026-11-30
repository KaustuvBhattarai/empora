"""
My team (CH-16, RigoHR Team Directory and My Team): the people the signed-in person manages, by the same rules as
`hj_manages` (core.auth.manages): their direct reports, everyone in a branch they head, and everyone in a department
they head (with the departments below it), plus their own manager's card. A person without the manager role (a
head has it automatically) has no team of their own. A named proxy (Access authority, CH-15) also sees the people they
file requests for (the 'proxied' view), with what they may file for each.
"""
from __future__ import annotations

from django.db.models import OuterRef, Q, Subquery

from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError
from empora.core.validation import plain, validate
from empora.db.models import AttendanceDay, Branch, Employee, OrgUnit

from .serializers import MyTeamQuery
from .service import ACTIVE, _DIR_IDS, _sid, directory_rows

VIEWS = ('direct', 'branch', 'department', 'proxied')


def _unit_subtree(company_id: str, heads: list[str]) -> list[str]:
    """The departments in `heads` and every department below them."""
    children: dict[str, list[str]] = {}
    for uid, parent in OrgUnit.objects.for_company(company_id).values_list('id', 'parent_id'):
        if parent:
            children.setdefault(str(parent), []).append(str(uid))
    out, todo = set(), list(heads)
    while todo:
        u = todo.pop()
        if u not in out:
            out.add(u)
            todo.extend(children.get(u, ()))
    return sorted(out)


def scopes(company_id: str, employee_id: str) -> dict[str, Q]:
    """The filter of each view for a manager, on today's assignment (`a`, see service.with_current_assignment)."""
    branches = [str(b) for b in Branch.objects.for_company(company_id).filter(head_employee_id=employee_id).values_list('id', flat=True)]
    units = [str(u) for u in OrgUnit.objects.for_company(company_id).filter(head_employee_id=employee_id).values_list('id', flat=True)]
    return {
        'direct': Q(a__manager_id=employee_id),
        'branch': Q(a__branch_id__in=branches) if branches else None,
        'department': Q(a__org_unit_id__in=_unit_subtree(company_id, units)) if units else None,
    }


def _today_status(company_id: str, today):
    day = AttendanceDay.objects.for_company(company_id).filter(employee_id=OuterRef('pk'), local_date=today)
    return {'today_status': Subquery(day.values('status')[:1]), 'first_in': Subquery(day.values('first_in')[:1]),
            'last_out': Subquery(day.values('last_out')[:1])}


def _manager_card(company_id: str, employee_id: str) -> dict | None:
    me = directory_rows(company_id).filter(pk=employee_id).values('manager_id').first()
    if not me or not me['manager_id']:
        return None
    m = directory_rows(company_id).filter(pk=me['manager_id']).first()
    return _sid(m, *_DIR_IDS) if m else None


def my_team(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/my-team?view=direct|branch|department|proxied&q= -> {view, counts, manager, people}. `counts` gives
    the number in each view (0: the person heads no branch or department, or files for no one), `manager` their own
    manager's card. Without `view`, the first view with anyone in it. Rows of the proxied view carry `scopes` (what
    may be filed for that person: leave, attendance, overtime)."""
    from .proxies import proxied_scopes
    q = plain(validate(MyTeamQuery, query or {}))
    if not user.employee_id:
        raise ForbiddenError('My team needs an employee record')
    company_id = company_id_of(user)
    me = str(user.employee_id)
    today = npt_today()
    base = directory_rows(company_id).filter(status=ACTIVE).exclude(pk=me)
    filters = scopes(company_id, me) if has_role(user, 'manager') else dict.fromkeys(VIEWS[:3])
    acting = proxied_scopes(company_id, me)
    filters['proxied'] = Q(pk__in=list(acting)) if acting else None
    counts = {v: (base.filter(f).count() if f is not None else 0) for v, f in filters.items()}
    view = q.get('view') or next((v for v in VIEWS if counts[v]), 'direct')
    people: list[dict] = []
    if filters.get(view) is not None:
        rows = base.filter(filters[view])
        if q.get('q'):
            s = q['q']
            rows = rows.filter(Q(name_en__icontains=s) | Q(emp_code__icontains=s) | Q(designation__icontains=s))
        rows = rows.annotate(**_today_status(company_id, today))
        people = [_sid(r, *_DIR_IDS) for r in rows.order_by('name_en', 'id')]
        if view == 'proxied':
            for p in people:
                p['scopes'] = acting.get(p['id'], [])
    return {'view': view, 'date': today.isoformat(), 'counts': counts, 'manager': _manager_card(company_id, me), 'people': people}
