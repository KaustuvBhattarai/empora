"""
People and core HR (port of apps/api/src/modules/people/routes.ts): org structure, directory and org chart for
everyone, the full employee profile (self and HR), career events, profile change requests and field-level history.
Every function takes the signed-in AuthUser and a body in the TS camelCase shape, and raises empora.core.errors.
Everything is scoped to the ACTIVE company (company_id_of(user)); ids of another company are not found.
"""
from __future__ import annotations

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import (BooleanField, Count, Exists, ExpressionWrapper, F, FilteredRelation, Func, JSONField, OuterRef,
                              Q, Subquery, TextField, Value)
from django.db.models.functions import Coalesce, JSONObject, Now

from empora.core import safeguards
from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_role, is_manager_of
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.scoping import as_uuid, is_uuid
from empora.core.settings_store import get_setting, put_setting
from empora.core.users import assert_may_close_account
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Branch, CareerEvent, CostCentre, Designation, Employee, EmployeeAssignment,
                              EmployeeFieldHistory, EmployeeTempAssignment, HeadAssignment, OrgUnit, ProfileChangeRequest,
                              WorkerCategory)

from . import career as career_mod
from .change_requests import (HR_ONLY_SECTIONS, REQ_COLS, cancel_request, create_change_request, decrypt_payload, req_row,
                              req_values)
from .directory_policy import blank_fields, in_full, org_chart_allowed, restrict, viewer_for
from .filters import DirectoryFilter
from .profile import (FAMILY_SECRET_COLS, HR_ONLY_PROFILE_SECTIONS, SECRET_FIELDS, SECTION_LABEL, SENSITIVE_SECTIONS, apply_section,
                      diff_section, field_label, hr_only_removed, parse_section, read_profile)
from .serializers import (HR_EDIT_SECTIONS, REQUEST_STATUSES, AvatarIn, BranchIn, ChangeIn, DesignationIn, DirectoryQuery, PolicyIn, UnitIn,
                          one_of)

PEOPLE_POLICY = 'people.policy'
ACTIVE = Employee.Status.ACTIVE
RequestStatus = ProfileChangeRequest.Status


def people_policy(company_id: str) -> dict:
    return validate(PolicyIn, get_setting(company_id, PEOPLE_POLICY) or {})


def _sid(r: dict | None, *keys: str) -> dict | None:
    if r is None:
        return None
    for k in keys:
        if r.get(k) is not None:
            r[k] = str(r[k])
    return r


def employee_in(company_id: str, id_: str) -> dict:
    """Same company, else 404 (never reveal other companies' ids)."""
    e = (Employee.objects.for_company(company_id).filter(pk=id_).values('id', 'name_en', 'status', 'avatar_file_id').first()
         if is_uuid(id_) else None)
    if not e:
        raise NotFoundError('employee not found')
    return _sid(e, 'id', 'avatar_file_id')


def self_or_hr(user: AuthUser, employee_id: str) -> None:
    """The employee themself or HR."""
    if has_role(user, 'hr') or user.employee_id == str(employee_id):
        return
    raise ForbiddenError('only the employee and HR can see this')


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _flag(q: Q) -> ExpressionWrapper:
    return ExpressionWrapper(q, output_field=BooleanField())


def with_current_assignment(qs, on=None):
    """Employees with their assignment on a Nepal date (default today) joined as `a` (a LEFT JOIN on the period that
    covers the date): F('a__branch_id'), F('a__manager__name_en')..."""
    on = on or npt_today()
    return qs.annotate(a=FilteredRelation('employee_assignments', condition=Q(employee_assignments__valid__contains=on)))


# ---------------------------------------------------------------- directory, summary, org chart (everyone)

_DIR_IDS = ('id', 'branch_id', 'org_unit_id', 'manager_id')


def _temp_assignment(today):
    """The acting or deputation assignment running today, as {kind, label, until}."""
    t = (EmployeeTempAssignment.objects.filter(employee=OuterRef('pk'), status=EmployeeTempAssignment.Status.ACTIVE,
                                               start_date__lte=today, end_date__gte=today)
         .order_by('-start_date')
         .annotate(j=JSONObject(kind='kind', label=Coalesce('designation', 'branch__name_en', 'org_unit__name_en'),
                                until='end_date'))
         .values('j')[:1])
    return Subquery(t, output_field=JSONField())


def directory_rows(company_id: str, *extra: str):
    """The directory card columns (DIRECTORY_COLS of the TS route) for a company's employees."""
    today = npt_today()
    return (with_current_assignment(Employee.objects.for_company(company_id), today)
            .annotate(work_email=F('email'), has_avatar=_flag(Q(avatar_file__isnull=False)), branch_id=F('a__branch_id'),
                      branch_name=F('a__branch__name_en'), org_unit_id=F('a__org_unit_id'), unit_name=F('a__org_unit__name_en'),
                      manager_id=F('a__manager_id'), manager_name=F('a__manager__name_en'), temp_assignment=_temp_assignment(today),
                      skills_text=Func(F('skills'), Value(' '), function='array_to_string', output_field=TextField()))
            .values('id', 'emp_code', 'name_en', 'designation', 'work_email', 'work_phone', 'join_date', 'has_avatar', 'branch_id',
                    'branch_name', 'org_unit_id', 'unit_name', 'manager_id', 'manager_name', 'temp_assignment', 'functional_title', *extra))


def directory_page(user: AuthUser, query: dict | None = None) -> dict:
    """One page of active people (?limit=&offset=, at most 1,000 a page) with the true number that match, so a
    screen never presents a cut list as the whole company (audit 04 §13 E21)."""
    q = plain(validate(DirectoryQuery, query or {}))
    company_id = company_id_of(user)
    viewer = viewer_for(user, company_id)
    limit, offset = q.get('limit') or 1000, q.get('offset') or 0
    if not viewer.enabled:
        return {'people': [], 'total': 0, 'limit': limit, 'offset': offset, 'more': False, 'disabled': True}
    qs = restrict(directory_rows(company_id).filter(status=ACTIVE), viewer)
    qs = DirectoryFilter({k: v for k, v in q.items() if k not in ('limit', 'offset')}, queryset=qs).qs.order_by('name_en', 'id')
    rows = [blank_fields(_sid(r, *_DIR_IDS), viewer) for r in qs[offset:offset + limit]]
    total = qs.count() if (offset or len(rows) == limit) else offset + len(rows)
    return {'people': rows, 'total': total, 'limit': limit, 'offset': offset, 'more': offset + len(rows) < total}


def directory(user: AuthUser, query: dict | None = None) -> list[dict]:
    return directory_page(user, query)['people']


def summary(user: AuthUser) -> dict:
    company_id = company_id_of(user)
    today = npt_today()
    active = Q(status=ACTIVE)
    t = (with_current_assignment(Employee.objects.for_company(company_id), today)
         # The employee's probation end is the one the form, confirmation and extension keep current; an assignment
         # period's own value (older data) only fills a gap.
         .annotate(probation=Coalesce(F('probation_end'), F('a__probation_end')))
         .aggregate(active=Count('id', filter=active),
                    joined_30d=Count('id', filter=active & Q(join_date__gt=today - timedelta(days=30))),
                    on_probation=Count('id', filter=active & Q(confirmed_on__isnull=True, probation__gte=today)),
                    leaving=Count('id', filter=active & Q(exit_date__gte=today))))
    current = Q(employee_assignments__valid__contains=today, employee_assignments__employee__status=ACTIVE)
    by_unit = [_sid(r, 'id') for r in OrgUnit.objects.for_company(company_id)
               .annotate(name=F('name_en'), count=Count('employee_assignments', filter=current))
               .order_by('-count', 'name_en').values('id', 'name', 'count')]
    by_branch = [_sid(r, 'id') for r in Branch.objects.for_company(company_id)
                 .annotate(name=F('name_en'), count=Count('employee_assignments', filter=current))
                 .order_by('-count', 'name_en').values('id', 'name', 'count')]
    return {'active': t['active'], 'joinedLast30Days': t['joined_30d'], 'onProbation': t['on_probation'], 'leaving': t['leaving'],
            'byUnit': by_unit, 'byBranch': by_branch}


def org_chart_around(user: AuthUser, root_id: str) -> dict:
    """One level of the reporting tree around a person (CH-5's org-tree overlay): their manager, them, and the people
    who report to them, each with how many report to them in turn."""
    company_id = company_id_of(user)
    root_id = parse_uuid(str(root_id))
    base = with_current_assignment(Employee.objects.for_company(company_id))
    reports_of = (EmployeeAssignment.objects.for_company(company_id)
                  .filter(manager_id=OuterRef('pk'), valid__contains=npt_today(), employee__status=ACTIVE)
                  .values('manager_id').annotate(n=Count('employee_id')).values('n')[:1])
    cols = ('id', 'name_en', 'designation', 'has_avatar', 'unit_name', 'manager_id', 'reports', 'status')

    def nodes(qs):
        return [_sid(r, 'id', 'manager_id') for r in
                qs.annotate(has_avatar=_flag(Q(avatar_file__isnull=False)), unit_name=F('a__org_unit__name_en'),
                            manager_id=F('a__manager_id'), reports=Coalesce(Subquery(reports_of), 0))
                .order_by('name_en').values(*cols)]
    me = nodes(base.filter(pk=root_id))
    if not me:
        raise NotFoundError('employee not found')
    person = me[0]
    manager = nodes(base.filter(pk=person['manager_id'])) if person['manager_id'] else []
    return {'person': person, 'manager': manager[0] if manager else None,
            'reports': nodes(base.filter(status=ACTIVE, a__manager_id=root_id))}


# What a node of the org chart carries: the directory's card columns it needs, where the person sits, and whether they
# head a unit or a branch. Field names match directory_policy.FIELD_COLUMNS, so the directory's field rules apply.
_CHART_COLS = ('id', 'name_en', 'designation', 'functional_title', 'has_avatar', 'org_unit_id', 'unit_name', 'branch_id',
               'branch_name', 'manager_id', 'temp_assignment', 'head_of', 'head_acting')


def _head_of(company_id: str, today):
    """The unit, else the branch, the person heads today (head_employee already follows the appointment in force,
    acting before regular), and whether that appointment is an acting one."""
    unit = (OrgUnit.objects.for_company(company_id).filter(head_employee=OuterRef('pk')).order_by('name_en').values('name_en')[:1])
    branch = (Branch.objects.for_company(company_id).filter(head_employee=OuterRef('pk')).order_by('name_en').values('name_en')[:1])
    acting = HeadAssignment.objects.for_company(company_id).filter(
        employee=OuterRef('pk'), kind=HeadAssignment.Kind.ACTING, status=HeadAssignment.Status.APPROVED, valid__contains=today)
    return {'head_of': Coalesce(Subquery(unit), Subquery(branch)), 'head_acting': Exists(acting)}


def _nearest_visible(start: str | None, manager_of: dict, visible: set) -> str | None:
    """The first person up the reporting line from `start` (inclusive) whom the viewer may see; None at the top, at a
    manager who has left, or in a loop."""
    seen = set()
    cur = start
    while cur and cur not in visible:
        if cur in seen:
            return None
        seen.add(cur)
        cur = manager_of.get(cur)
    return cur


def org_chart(user: AuthUser) -> dict:
    """
    The reporting tree of the active people the viewer may see, under the directory's rules (people.directory): the
    people the directory shows them, plus themself, their manager and their own reports (the cards that always open
    for them, so no node leads to a closed card). Fields the directory hides are left empty.

    - `manager_id`: the person's manager when the viewer may see them, else None (a manager who has left is none).
    - `parent_id`: the nearest visible person up the reporting line, so the chart stays joined past people the viewer
      may not see. A hidden person's id never leaves the server.
    - `chartAllowed`: False when the org chart setting (people.orgChart) keeps the whole chart from this viewer; they
      get only their own reporting line.
    - `openRoles` (HR only): approved hiring requisitions with places to fill, each anchored under the head of its
      unit (or of the nearest unit above with a head), else unanchored.
    """
    company_id = company_id_of(user)
    viewer = viewer_for(user, company_id)
    allowed = org_chart_allowed(user, company_id)
    qs = directory_rows(company_id).filter(status=ACTIVE)
    rows = [_sid(r, *_DIR_IDS) for r in qs.annotate(**_head_of(company_id, npt_today())).order_by('name_en', 'id')]
    manager_of = {r['id']: r['manager_id'] for r in rows if r['manager_id'] and r['manager_id'] != r['id']}
    me = user.employee_id
    own_line = {me, manager_of.get(me)} | {i for i, m in manager_of.items() if m == me} if me else set()
    if allowed and viewer.enabled:
        visible = ({r['id'] for r in rows} if viewer.unrestricted
                   else {str(i) for i in restrict(qs, viewer).values_list('id', flat=True)}) | own_line
    else:
        visible = own_line
    visible.discard(None)
    nodes = []
    for r in rows:
        if r['id'] not in visible:
            continue
        m = manager_of.get(r['id'])
        full = in_full(r, viewer)
        n = {k: r[k] for k in _CHART_COLS}
        n['manager_id'] = m if m in visible else None
        n['parent_id'] = _nearest_visible(m, manager_of, visible)
        n['is_head'] = bool(r['head_of'])
        if not full and not {'department', 'branch'} <= set(viewer.policy['fields']):
            n['head_of'] = None
        nodes.append(blank_fields(n, viewer))
    out = {'nodes': nodes, 'chartAllowed': allowed}
    if has_role(user, 'hr'):
        out['openRoles'] = _open_roles(company_id, visible)
    return out


def _open_roles(company_id: str, visible: set) -> list[dict]:
    """Approved requisitions with places still to fill (HR's view of the chart), anchored under a visible head."""
    from empora.db.models import HiringRequisition
    reqs = list(HiringRequisition.objects.for_company(company_id)
                .filter(status=HiringRequisition.Status.APPROVED, headcount__gt=F('filled'))
                .annotate(unit_name=F('org_unit__name_en'))
                .order_by('created_at', 'id')
                .values('id', 'title', 'designation', 'headcount', 'filled', 'org_unit_id', 'unit_name'))
    if not reqs:
        return []
    units = {str(u['id']): u for u in OrgUnit.objects.for_company(company_id).values('id', 'parent_id', 'head_employee_id')}

    def anchor(unit_id):
        seen = set()
        while unit_id and unit_id not in seen:
            seen.add(unit_id)
            u = units.get(unit_id)
            if not u:
                return None
            head = str(u['head_employee_id']) if u['head_employee_id'] else None
            if head in visible:
                return head
            unit_id = str(u['parent_id']) if u['parent_id'] else None
        return None
    out = []
    for r in reqs:
        unit_id = str(r['org_unit_id']) if r['org_unit_id'] else None
        out.append({'id': str(r['id']), 'title': r['title'], 'designation': r['designation'], 'open': r['headcount'] - r['filled'],
                    'org_unit_id': unit_id, 'unit_name': r['unit_name'], 'anchor_id': anchor(unit_id)})
    return out


def build_tree(nodes: list[dict]) -> dict:
    """The reporting tree of the org chart page (orgchart/tree.js): each node hangs under its parent_id (the nearest
    visible manager), else its manager_id; anyone whose parent is missing (or would form a loop) becomes a root."""
    by_id = {n['id']: n for n in nodes}
    up = {n['id']: n.get('parent_id') or n.get('manager_id') for n in nodes}
    parent = {i: p for i, p in up.items() if p and p in by_id and p != i}
    for n in nodes:
        seen = {n['id']}
        cur = parent.get(n['id'])
        while cur:
            if cur in seen:
                parent.pop(n['id'], None)
                break
            seen.add(cur)
            cur = parent.get(cur)
    children: dict[str, list[dict]] = {}
    roots = []
    for n in nodes:
        p = parent.get(n['id'])
        if p:
            children.setdefault(p, []).append(n)
        else:
            roots.append(n)
    size: dict[str, int] = {}

    def count(i: str) -> int:
        if i in size:
            return size[i]
        size[i] = 0
        s = sum(1 + count(c['id']) for c in children.get(i, []))
        size[i] = s
        return s
    for n in nodes:
        count(n['id'])
    roots.sort(key=lambda r: (-size.get(r['id'], 0), collate_key(r['name_en'])))
    return {'roots': roots, 'children': children, 'parent': parent, 'size': size}


# ---------------------------------------------------------------- org structure

def _headcount(path: str, today):
    """Active people whose current assignment points here (`path` is the reverse relation to employee_assignment)."""
    return Count(path, filter=Q(**{f'{path}__valid__contains': today, f'{path}__employee__status': ACTIVE}))


def structure(user: AuthUser) -> dict:
    company_id = company_id_of(user)
    today = npt_today()
    branches = [_sid(r, 'id', 'head_employee_id') for r in Branch.objects.for_company(company_id)
                .annotate(head_name=F('head_employee__name_en'), headcount=_headcount('employee_assignments', today))
                .order_by('code').values('id', 'code', 'name_en', 'address', 'phone', 'head_employee_id', 'head_name', 'headcount',
                                         'province', 'district', 'municipality', 'web_clock_in', 'mobile_clock_in')]
    units = [_sid(r, 'id', 'parent_id', 'branch_id', 'head_employee_id', 'cost_centre_id') for r in OrgUnit.objects.for_company(company_id)
             .annotate(head_name=F('head_employee__name_en'), headcount=_headcount('employee_assignments', today))
             .order_by('name_en').values('id', 'code', 'name_en', 'kind', 'parent_id', 'branch_id', 'description', 'head_employee_id',
                                         'head_name', 'headcount', 'cost_centre_id')]
    from .job_architecture import title_levels
    levels = title_levels(company_id)
    designations = [{**_sid(r, 'id', 'org_unit_id', 'job_family_id'), 'level_ids': levels.get(str(r['id']), [])}
                    for r in Designation.objects.for_company(company_id)
                    .annotate(headcount=Count('employees', filter=Q(employees__status=ACTIVE)))
                    .order_by(F('sort_order').asc(nulls_last=True), F('job_level').asc(nulls_last=True), 'name_en')
                    .values('id', 'code', 'name_en', 'grade', 'job_level', 'org_unit_id', 'description', 'active', 'headcount',
                            'sort_order', 'job_family_id', 'category')]
    return {'branches': branches, 'units': units, 'designations': designations}


def _owned_or_null(company_id: str, model, id_, label: str) -> None:
    if id_ and not model.objects.for_company(company_id).filter(pk=id_).exists():
        raise BadRequestError(f'{label} does not exist in your company')


def _unique_violation(e: Exception) -> bool:
    return getattr(getattr(e, '__cause__', None), 'sqlstate', None) == '23505'


def _fk_violation(e: Exception) -> bool:
    return getattr(getattr(e, '__cause__', None), 'sqlstate', None) == '23503'


def _dup(what: str):
    return ConflictError(f'another {what} already uses this code')


def _fields(b: dict, mapping: dict[str, str]) -> dict:
    """The model fields for the body keys that were sent (a partial update changes only those). The head is not among
    them: it is written from the appointment in force (_head_set, empora.people.heads)."""
    return {col: b[k] for k, col in mapping.items() if k in b and k != 'headEmployeeId'}


BRANCH_FIELDS = {'code': 'code', 'nameEn': 'name_en', 'address': 'address', 'phone': 'phone', 'headEmployeeId': 'head_employee_id',
                 'province': 'province', 'district': 'district', 'municipality': 'municipality',
                 'webClockIn': 'web_clock_in', 'mobileClockIn': 'mobile_clock_in'}
BRANCH_PLACE = ('province', 'district', 'municipality')
UNIT_FIELDS = {'kind': 'kind', 'code': 'code', 'nameEn': 'name_en', 'parentId': 'parent_id', 'branchId': 'branch_id',
               'headEmployeeId': 'head_employee_id', 'description': 'description', 'costCentreId': 'cost_centre_id'}
DESIGNATION_FIELDS = {'code': 'code', 'nameEn': 'name_en', 'grade': 'grade', 'jobLevel': 'job_level', 'orgUnitId': 'org_unit_id',
                      'description': 'description', 'active': 'active', 'familyId': 'job_family_id', 'category': 'category',
                      'sortOrder': 'sort_order'}
# What a saved job title answers with (AD-11 adds its order, family, category and levels).
DESIGNATION_SAVED = ('code', 'name_en', 'grade', 'job_level', 'sort_order', 'job_family_id', 'category')


def _designation_saved(company_id: str, pk) -> dict:
    from .job_architecture import title_levels
    row = _sid(Designation.objects.for_company(company_id).filter(pk=pk).values('id', *DESIGNATION_SAVED).get(), 'id', 'job_family_id')
    row['level_ids'] = title_levels(company_id, [pk]).get(str(pk), [])
    return row


def _saved(model, pk, *cols: str) -> dict:
    return _sid(model.objects.filter(pk=pk).values('id', *cols).get(), 'id')


def _head_set(company_id: str, scope: str, place_id: str, employee_id, actor_id: str) -> None:
    """A head set on Org structure is recorded as a regular appointment from today (docs/rigo-parity CH-8)."""
    from .heads import set_directly
    set_directly(company_id, scope, str(place_id), employee_id and str(employee_id), actor_id)


def create_branch(user: AuthUser, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(BranchIn, body))
    _owned_or_null(company_id, Employee, b.get('headEmployeeId'), 'branch head')
    try:
        with transaction.atomic():
            row = Branch.objects.create(company_id=company_id, **_fields(b, BRANCH_FIELDS))
            audit('create', 'branch', actor_id=user.id, row_id=str(row.pk), after=b)
            if b.get('headEmployeeId'):
                _head_set(company_id, 'branch', str(row.pk), b['headEmployeeId'], user.id)
    except IntegrityError as e:
        if _unique_violation(e):
            raise _dup('branch') from e
        raise
    return _saved(Branch, row.pk, 'code', 'name_en')


def update_branch(user: AuthUser, id_: str, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    b = plain(validate(BranchIn, body, partial=True))
    _owned_or_null(company_id, Employee, b.get('headEmployeeId'), 'branch head')
    try:
        with transaction.atomic():
            qs = Branch.objects.for_company(company_id).filter(pk=id_)
            place = qs.values(*BRANCH_PLACE).first()
            if not (qs.update(**_fields(b, BRANCH_FIELDS)) if _fields(b, BRANCH_FIELDS) else qs.exists()):
                raise NotFoundError('branch not found')
            audit('update', 'branch', actor_id=user.id, row_id=id_, after=b)
            if 'headEmployeeId' in b:
                _head_set(company_id, 'branch', id_, b['headEmployeeId'], user.id)
            if place and any(k in b and b[k] != place[k] for k in BRANCH_PLACE):
                # Holidays limited to a province, district or municipality follow the branch (shifts/holidays.py).
                from empora.shifts.holidays import branch_location_changed
                branch_location_changed(company_id, id_)
    except IntegrityError as e:
        if _unique_violation(e):
            raise _dup('branch') from e
        raise
    return _saved(Branch, id_, 'code', 'name_en')


def delete_branch(user: AuthUser, id_: str) -> None:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    branch = Branch.objects.for_company(company_id).filter(pk=id_)
    if not branch.exists():
        raise NotFoundError('branch not found')
    if EmployeeAssignment.objects.filter(branch_id=id_).exists():
        raise ConflictError('people are (or were) assigned to this branch; move them before deleting it')
    try:
        with transaction.atomic():
            n, _ = branch.delete()
    except IntegrityError as e:
        if _fk_violation(e):
            raise ConflictError('this branch is still used by other records and cannot be deleted') from e
        raise
    if not n:
        raise NotFoundError('branch not found')
    audit('delete', 'branch', actor_id=user.id, row_id=id_)


def _assert_no_cycle(company_id: str, self_id: str, parent_id) -> None:
    """A unit may not sit under itself or under one of its own sub-units."""
    parents = dict(OrgUnit.objects.for_company(company_id).values_list('id', 'parent_id'))
    cur = parent_id
    guard = 0
    while cur and guard < 100:
        guard += 1
        if str(cur) == str(self_id):
            raise BadRequestError('a unit cannot sit under itself or one of its own sub-units')
        cur = parents.get(as_uuid(cur))


def create_unit(user: AuthUser, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(UnitIn, body))
    _owned_or_null(company_id, OrgUnit, b.get('parentId'), 'parent unit')
    _owned_or_null(company_id, Branch, b.get('branchId'), 'branch')
    _owned_or_null(company_id, Employee, b.get('headEmployeeId'), 'unit head')
    _owned_or_null(company_id, CostCentre, b.get('costCentreId'), 'cost centre')
    try:
        with transaction.atomic():
            row = OrgUnit.objects.create(company_id=company_id, **_fields(b, UNIT_FIELDS))
            audit('create', 'org_unit', actor_id=user.id, row_id=str(row.pk), after=b)
            if b.get('headEmployeeId'):
                _head_set(company_id, 'unit', str(row.pk), b['headEmployeeId'], user.id)
    except IntegrityError as e:
        if _unique_violation(e):
            raise _dup('department or team') from e
        raise
    return _saved(OrgUnit, row.pk, 'code', 'name_en', 'kind')


def update_unit(user: AuthUser, id_: str, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    b = plain(validate(UnitIn, body, partial=True))
    _owned_or_null(company_id, OrgUnit, b.get('parentId'), 'parent unit')
    _owned_or_null(company_id, Branch, b.get('branchId'), 'branch')
    _owned_or_null(company_id, Employee, b.get('headEmployeeId'), 'unit head')
    _owned_or_null(company_id, CostCentre, b.get('costCentreId'), 'cost centre')
    if 'parentId' in b:
        _assert_no_cycle(company_id, id_, b['parentId'])
    try:
        with transaction.atomic():
            qs = OrgUnit.objects.for_company(company_id).filter(pk=id_)
            sets = _fields(b, UNIT_FIELDS)
            if not (qs.update(**sets) if sets else qs.exists()):
                raise NotFoundError('unit not found')
            audit('update', 'org_unit', actor_id=user.id, row_id=id_, after=b)
            if 'headEmployeeId' in b:
                _head_set(company_id, 'unit', id_, b['headEmployeeId'], user.id)
    except IntegrityError as e:
        if _unique_violation(e):
            raise _dup('department or team') from e
        raise
    return _saved(OrgUnit, id_, 'code', 'name_en', 'kind')


def delete_unit(user: AuthUser, id_: str) -> None:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    unit = OrgUnit.objects.for_company(company_id).filter(pk=id_)
    if not unit.exists():
        raise NotFoundError('unit not found')
    if OrgUnit.objects.filter(parent_id=id_).exists():
        raise ConflictError('this unit has sub-units; move or delete them first')
    if EmployeeAssignment.objects.filter(org_unit_id=id_).exists():
        raise ConflictError('people are (or were) assigned to this unit; move them before deleting it')
    try:
        with transaction.atomic():
            Designation.objects.for_company(company_id).filter(org_unit_id=id_).update(org_unit=None)
            n, _ = unit.delete()
            if n:
                audit('delete', 'org_unit', actor_id=user.id, row_id=id_)
    except IntegrityError as e:
        if _fk_violation(e):
            raise ConflictError('this unit is still used by other records and cannot be deleted') from e
        raise
    if not n:
        raise NotFoundError('unit not found')


def create_designation(user: AuthUser, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    b = plain(validate(DesignationIn, body))
    _owned_or_null(company_id, OrgUnit, b.get('orgUnitId'), 'department')
    from .job_architecture import check_refs, set_title_levels
    check_refs(company_id, b)
    try:
        with transaction.atomic():
            row = Designation.objects.create(company_id=company_id, **{'active': True, **_fields(b, DESIGNATION_FIELDS)})
            if b.get('levelIds'):
                set_title_levels(company_id, row.pk, b['levelIds'])
            audit('create', 'designation', actor_id=user.id, row_id=str(row.pk), after=b)
    except IntegrityError as e:
        if _unique_violation(e):
            raise _dup('designation') from e
        raise
    return _designation_saved(company_id, row.pk)


def update_designation(user: AuthUser, id_: str, body: dict) -> dict:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    b = plain(validate(DesignationIn, body, partial=True))
    _owned_or_null(company_id, OrgUnit, b.get('orgUnitId'), 'department')
    from .job_architecture import check_refs, set_title_levels, title_levels
    check_refs(company_id, b)
    with transaction.atomic():
        qs = Designation.objects.for_company(company_id).filter(pk=id_)
        sets = _fields(b, DESIGNATION_FIELDS)
        levels_before = title_levels(company_id, [id_]).get(id_, []) if 'levelIds' in b else None
        try:
            with transaction.atomic():
                found = qs.update(**sets) if sets else qs.exists()
        except IntegrityError as e:
            if _unique_violation(e):
                raise _dup('designation') from e
            raise
        if not found:
            raise NotFoundError('designation not found')
        if 'levelIds' in b:
            set_title_levels(company_id, id_, b['levelIds'] or [])
        # Renaming a designation renames it on everyone who holds it.
        if b.get('nameEn'):
            (Employee.objects.for_company(company_id).filter(designation_ref_id=id_).exclude(designation=b['nameEn'])
             .update(designation=b['nameEn'], updated_at=Now()))
        audit('update', 'designation', actor_id=user.id, row_id=id_, after=b,
              **({'before': {'levelIds': levels_before}} if levels_before is not None else {}))
    return _designation_saved(company_id, id_)


def delete_designation(user: AuthUser, id_: str) -> None:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    designation = Designation.objects.for_company(company_id).filter(pk=id_)
    if not designation.exists():
        raise NotFoundError('designation not found')
    if Employee.objects.filter(designation_ref_id=id_).exists():
        raise ConflictError('people hold this designation; mark it inactive instead')
    try:
        with transaction.atomic():
            n, _ = designation.delete()
    except IntegrityError as e:
        if _fk_violation(e):
            raise ConflictError('this designation is still used by other records and cannot be deleted') from e
        raise
    if not n:
        raise NotFoundError('designation not found')
    audit('delete', 'designation', actor_id=user.id, row_id=id_)


# ---------------------------------------------------------------- policy

def get_policy(user: AuthUser) -> dict:
    _hr(user)
    return people_policy(company_id_of(user))


def set_policy(user: AuthUser, body: dict) -> dict:
    """PUT /people/policy. Maker-checker is a safeguard (SEC-A-03): only an administrator changes it, and switching it
    off needs a `reason`, audited and sent to the other administrators."""
    _hr(user)
    company_id = company_id_of(user)
    body, reason = safeguards.pop_reason(body)
    p = validate(PolicyIn, body)
    before = people_policy(company_id)
    change = safeguards.check_change(user, PEOPLE_POLICY, before, p, reason)
    with transaction.atomic():
        put_setting(company_id, PEOPLE_POLICY, p, updated_by=user.id)
        audit('update', 'company_setting', actor_id=user.id, row_id=PEOPLE_POLICY, before=before,
              after={**p, '_safeguards': change} if change else p)
        safeguards.notify_admins(company_id, user, PEOPLE_POLICY, change)
    return p


# ---------------------------------------------------------------- my change requests and photo

def _with_label(r: dict) -> dict:
    from .change_requests import REQUEST_LABEL, type_of
    return {**r, 'sectionLabel': REQUEST_LABEL.get(type_of(r)) or SECTION_LABEL.get(r['section'], r['section'])}


def request_change(user: AuthUser, body: dict) -> dict:
    """POST /people/me/change-requests."""
    from empora.files.store import attach_file
    company_id = company_id_of(user)
    employee_id = user.employee_id
    if not employee_id:
        raise ForbiddenError('only employees have a profile to change')
    b = plain(validate(ChangeIn, body))
    if b['section'] in HR_EDIT_SECTIONS:
        raise ForbiddenError('your income tax treatment is set by HR' if b['section'] == 'tax'
                             else 'your retirement fund options are set by HR')
    if b['section'] in HR_ONLY_PROFILE_SECTIONS:
        raise ForbiddenError(f"{SECTION_LABEL[b['section']].lower()} is recorded by HR")
    section, value = parse_section(b['section'], b.get('value'))
    with transaction.atomic():
        if b.get('proofFileId'):
            attach_file(company_id=company_id, file_id=b['proofFileId'], user_id=user.id, purpose='profile_change',
                        attached_to=f'profile_change:{employee_id}')
        created = create_change_request(company_id=company_id, employee_id=employee_id, requested_by=user.id, section=section, value=value,
                                        reason=b.get('reason'), proof_file_id=b.get('proofFileId'), by_hr=False)
        audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'],
              after={'section': section, 'fields': [x['label'] for x in created['summary'].get('changes') or []]})
    return _with_label(created)


def my_requests(user: AuthUser) -> list[dict]:
    """The employee's own change requests, and HR's bank and ID edits about them (HR-raised salary and job changes are
    not shown: they are HR's until they take effect)."""
    if not user.employee_id:
        return []
    qs = (ProfileChangeRequest.objects.for_company(company_id_of(user)).filter(employee_id=user.employee_id)
          .exclude(section__in=HR_ONLY_SECTIONS).order_by('-created_at'))
    return [_with_label(req_row(r)) for r in req_values(qs)[:100]]


def cancel_my_request(user: AuthUser, id_: str) -> None:
    """Withdraw a pending change: the person who asked for it can (an HR user withdraws the HR actions they raised this
    way too). The employee cannot cancel a change HR raised about them (maker-checker, SEC-A-27 note 4); the HR user who
    raised it, or the approver rejecting it, ends it."""
    id_ = parse_uuid(str(id_))
    company_id = company_id_of(user)
    with transaction.atomic():
        x = ProfileChangeRequest.objects.for_company(company_id).select_for_update().filter(pk=id_).first()
        mine = bool(x) and str(x.requested_by_id) == user.id
        if not x or (not mine and (str(x.employee_id) != user.employee_id or x.section in HR_ONLY_SECTIONS)):
            raise NotFoundError('change request not found')
        if not mine:
            raise ForbiddenError('HR raised this change and it waits for a second HR approval; ask HR to withdraw it')
        if x.status != RequestStatus.PENDING:
            raise ConflictError(f'this request is already {x.status}')
        cancel_request(x, user.id)
        if mine and x.section in HR_ONLY_SECTIONS:
            audit('withdraw', 'profile_change_request', actor_id=user.id, row_id=id_, after={'section': x.section})


def set_avatar(user: AuthUser, employee_id: str, file_id: str | None) -> None:
    from empora.files.store import attach_file, delete_file
    company_id = company_id_of(user)
    with transaction.atomic():
        emp = Employee.objects.for_company(company_id).select_for_update().filter(pk=employee_id).values('avatar_file_id').first()
        if not emp:
            raise NotFoundError('employee not found')
        if file_id:
            attach_file(company_id=company_id, file_id=file_id, user_id=user.id, purpose='avatar', attached_to=f'employee_avatar:{employee_id}')
        old = emp['avatar_file_id'] and str(emp['avatar_file_id'])
        Employee.objects.filter(pk=employee_id).update(avatar_file_id=file_id, updated_at=Now())
        if old and old != file_id:
            delete_file(company_id, old)
        audit('update' if file_id else 'delete', 'employee_avatar', actor_id=user.id, row_id=employee_id)


def set_my_avatar(user: AuthUser, body: dict | None) -> None:
    if not user.employee_id:
        raise ForbiddenError('only employees have a profile photo')
    set_avatar(user, user.employee_id, None if body is None else plain(validate(AvatarIn, body))['fileId'])


def set_employee_avatar(user: AuthUser, employee_id: str, body: dict | None) -> None:
    _hr(user)
    employee_id = parse_uuid(str(employee_id))
    set_avatar(user, employee_id, None if body is None else plain(validate(AvatarIn, body))['fileId'])


# ---------------------------------------------------------------- change requests (HR)

def change_requests(user: AuthUser, status: str = 'pending') -> list[dict]:
    """Every change request in a status ('all' for every status), newest first. GET /people/change-requests pages and
    filters them (change_register, EV-8)."""
    from .change_register import all_requests
    return all_requests(user, status)


def load_request(user: AuthUser, id_: str) -> dict:
    id_ = parse_uuid(str(id_))
    row = ProfileChangeRequest.objects.for_company(company_id_of(user)).filter(pk=id_).values(*REQ_COLS, 'payload_enc').first()
    if not row:
        raise NotFoundError('change request not found')
    if not has_role(user, 'hr') and str(row['employee_id']) != user.employee_id:
        raise NotFoundError('change request not found')
    if row['section'] in HR_ONLY_SECTIONS and (not has_role(user, 'hr') or str(row['employee_id']) == user.employee_id):
        raise NotFoundError('change request not found')
    return row


def request_detail(user: AuthUser, id_: str, *, reveal: bool = False) -> dict:
    row = load_request(user, id_)
    reveal = reveal and has_role(user, 'hr')
    if row['status'] == RequestStatus.PENDING and row['section'] not in HR_ONLY_SECTIONS:
        changes = diff_section(str(row['employee_id']), row['section'], decrypt_payload(row), reveal=reveal)
    else:
        changes = (row['summary'] or {}).get('changes') or []
    if reveal:
        audit('read_sensitive', 'profile_change_request', actor_id=user.id, row_id=str(row['id']))
    rest = req_row({k: v for k, v in row.items() if k != 'payload_enc'})
    return {'request': _with_label(rest), 'changes': changes}


def request_proof(user: AuthUser, id_: str) -> dict:
    """The proof file of a change request (decrypted), for the employee and HR; HR's views are audited."""
    from empora.files.store import read_file
    row = load_request(user, id_)
    if not row['proof_file_id']:
        raise NotFoundError('no proof attached')
    if str(row['employee_id']) != user.employee_id:
        audit('view_file', 'profile_change_request', actor_id=user.id, row_id=str(row['id']))
    return read_file(str(row['company_id']), str(row['proof_file_id']))


def record_file(user: AuthUser, id_: str, file_id: str) -> dict:
    """A file on one of the person's records (an education certificate, a skill or an award; docs/rigo-parity CH-11),
    for the person and HR. HR may also open one the employee uploaded with a change that still waits. HR's views are
    audited."""
    from empora.files.store import file_meta, read_file
    from empora.notifications.service import user_id_for_employee

    from .profile import record_file_ids
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    file_id = parse_uuid(str(file_id))
    employee_in(company_id, id_)
    self_or_hr(user, id_)
    meta = file_meta(company_id, file_id)
    waiting = (meta and has_role(user, 'hr') and meta['purpose'] == 'profile_record' and not meta['attached_to']
               and str(meta['uploaded_by']) == str(user_id_for_employee(id_) or ''))
    if not meta or not (str(file_id) in record_file_ids(company_id, id_) or waiting):
        raise NotFoundError('file not found')
    if user.employee_id != str(id_):
        audit('view_file', 'employee_record', actor_id=user.id, row_id=str(id_), after={'fileId': str(file_id)})
    return read_file(company_id, str(file_id))


# ---------------------------------------------------------------- one person

def _manager_of(company_id: str, employee_id: str):
    return directory_rows(company_id).filter(pk=employee_id).values_list('manager_id', flat=True).first()


def card(user: AuthUser, id_: str) -> dict:
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    viewer = viewer_for(user, company_id)
    p = directory_rows(company_id, 'skills', 'languages', 'status').filter(pk=id_).first()
    if not p:
        raise NotFoundError('person not found')
    # Under the directory's rules (AD-12) a card is closed to someone the viewer may not see, unless it is their own,
    # their manager's or one of their reports'.
    mine = user.employee_id and user.employee_id in (str(id_), str(p['manager_id'] or ''))
    my_manager = user.employee_id and str(id_) == str(_manager_of(company_id, user.employee_id) or '')
    if not (mine or my_manager) and (not viewer.enabled or not restrict(directory_rows(company_id).filter(pk=id_), viewer).exists()):
        raise NotFoundError('person not found')
    today = npt_today()
    reports = [_sid(r, 'id') for r in Employee.objects.for_company(company_id)
               .filter(status=ACTIVE, employee_assignments__manager_id=id_, employee_assignments__valid__contains=today)
               .annotate(has_avatar=_flag(Q(avatar_file__isnull=False)))
               .order_by('name_en').values('id', 'name_en', 'designation', 'has_avatar')]
    p = blank_fields(_sid(p, *_DIR_IDS), viewer)
    p.pop('skills_text', None)
    p['skills'] = list(p['skills'] or [])
    p['languages'] = list(p['languages'] or [])
    return {'person': p, 'reports': reports}


def avatar_file(user: AuthUser, id_: str) -> dict:
    from empora.files.store import read_file
    company_id = company_id_of(user)
    e = employee_in(company_id, parse_uuid(str(id_)))
    if not e['avatar_file_id']:
        raise NotFoundError('no profile photo')
    return read_file(company_id, e['avatar_file_id'])


def profile(user: AuthUser, id_: str, *, reveal: bool = False) -> dict:
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    employee_in(company_id, id_)
    self_or_hr(user, id_)
    if reveal:
        audit('read_sensitive', 'employee_profile', actor_id=user.id, row_id=id_)
    pending_qs = ProfileChangeRequest.objects.for_company(company_id).filter(employee_id=id_, status=RequestStatus.PENDING)
    if user.employee_id == id_ or not has_role(user, 'hr'):
        # HR's pending pay, job, exit and conduct actions stay HR's until they take effect (SEC-A-02).
        pending_qs = pending_qs.exclude(section__in=HR_ONLY_SECTIONS)
    pending = [_sid(r, 'id') for r in pending_qs.values('id', 'section', 'created_at')]
    p = read_profile(id_, reveal=reveal)
    if not has_role(user, 'hr'):
        p = hr_only_removed(p)           # health and ethnicity are HR's (CH-10)
    out = {'profile': p, 'pending': pending, 'secretFields': list(SECRET_FIELDS), 'familySecretFields': list(FAMILY_SECRET_COLS)}
    if user.employee_id != id_ and has_role(user, 'hr'):
        out['retirementStatus'] = retirement_status(company_id, id_)
    return out


def retirement_status(company_id: str, employee_id: str) -> dict:
    """What the Retirement card shows beside the options (PS-17): the SSF and PF regime, and the CIT, other fund and
    external CIT on this fiscal year's verified declaration."""
    from empora.db.models import TaxDeclaration
    from empora.payroll.tax_savings import current_fiscal_year_start
    fy = current_fiscal_year_start()
    regime = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('regime', flat=True).first()
    d = (TaxDeclaration.objects.for_company(company_id)
         .filter(employee_id=employee_id, fiscal_year_start=fy, status=TaxDeclaration.Status.VERIFIED)
         .values('cit_monthly', 'other_retirement_annual', 'external_cit').first()) or {}
    return {'fiscalYearStart': fy, 'regime': regime, 'citMonthly': str(d.get('cit_monthly') or '0.00'),
            'otherFundAnnual': str(d.get('other_retirement_annual') or '0.00'), 'externalCit': str(d.get('external_cit') or '0.00')}


def save_section(user: AuthUser, id_: str, section: str, body) -> dict:
    """PUT /people/:id/profile/:section (HR). With maker-checker on, bank and ID edits become a request (pending)."""
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    employee_in(company_id, id_)
    assert_not_self(user, id_, 'another HR user must edit your own profile; request the change from My profile')
    section, value = parse_section(str(section), body)
    policy = people_policy(company_id)
    if policy['makerChecker'] and section in SENSITIVE_SECTIONS:
        with transaction.atomic():
            created = create_change_request(company_id=company_id, employee_id=id_, requested_by=user.id, section=section, value=value,
                                            reason='Edited by HR', by_hr=True)
            audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'], after={'section': section, 'byHr': True})
        return {'pending': True, 'request': created}
    with transaction.atomic():
        Employee.objects.select_for_update().filter(pk=id_).values_list('id', flat=True).first()   # one HR edit at a time
        ch = apply_section(company_id=company_id, employee_id=id_, section=section, value=value, actor_id=user.id, source='hr_edit')
        if ch:
            audit('update', 'employee_profile', actor_id=user.id, row_id=id_, after={'section': section, 'fields': [x['label'] for x in ch]})
    return {'pending': False, 'changes': ch}


def history(user: AuthUser, id_: str) -> list[dict]:
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    employee_in(company_id, id_)
    self_or_hr(user, id_)
    qs = EmployeeFieldHistory.objects.for_company(company_id).filter(employee_id=id_)
    if not has_role(user, 'hr'):
        qs = qs.exclude(field__in=_HR_ONLY_LABELS)
    return list(qs.annotate(changed_by_name=F('changed_by__name')).order_by('-changed_at', '-id')
                .values('id', 'field', 'old_value', 'new_value', 'source', 'ref_id', 'changed_at', 'changed_by_name')[:500])


# The history labels of the HR-only sections (health, ethnicity), left out for everyone else.
_HR_ONLY_LABELS = [field_label(f) for f in ('height', 'weightKg', 'birthmark', 'healthStatus', 'healthCondition', 'ongoingTreatment',
                                            'disabilityNote', 'ethnicity')]


_DETAIL_NAMES = {'designationId': Designation, 'branchId': Branch, 'orgUnitId': OrgUnit, 'managerId': Employee,
                 'workerCategoryId': WorkerCategory}

#: The categories of Rigo's Events and History table (docs/rigo-parity CH-6): its tabs, by the filter value.
CAREER_CATEGORIES = {
    'transfer': ('Transfer', frozenset({'transfer', 'manager_change', 'unit_transfer', 'location_transfer'})),
    'position': ('Position change', frozenset({'promotion', 'designation_change', 'grade_change', 'employment_type_change',
                                               'confirmation', 'level_change', 'functional_title_change', 'status_change'})),
    'pay': ('Pay change', frozenset({'salary_revision'})),
    # Branch manager and department head appointments (CH-8): not career events, added from head_assignment.
    'assignment': ('Assignment', frozenset()),
}
_PLACEMENT_LINES = (('branchId', 'Branch', 'branch_id'), ('orgUnitId', 'Department', 'org_unit_id'),
                    ('managerId', 'Manager', 'manager_id'))


def career_category(kind: str) -> tuple[str | None, str]:
    """(filter value, label) of an event kind; events outside the three categories are 'Other'."""
    return next(((k, label) for k, (label, kinds) in CAREER_CATEGORIES.items() if kind in kinds), (None, 'Other'))


def _career_pairs(kind: str, d: dict, before: dict | None, lookup, full: bool) -> list[dict]:
    """Rigo's Before and After: each thing the event changes, from the snapshot kept when it was applied (none for an
    event still to come or an imported one) to the value it set. A transfer shows branch, department and manager."""
    b = before or {}
    out: list[dict] = []

    def add(label: str, frm, to) -> None:
        if frm is not None or to is not None:
            out.append({'label': label, 'before': frm, 'after': to})
    # A branch transfer or manager change shows the whole place; a unit or location transfer only what it changes.
    transfer = kind in ('transfer', 'manager_change')
    for key, label, col in _PLACEMENT_LINES:
        if key in d or (transfer and before):
            frm = lookup(key, b.get(col)) if before else None
            add(label, frm, lookup(key, d[key]) if key in d else frm)
    if d.get('designationId') or d.get('designation'):
        add('Designation', b.get('designation'), d.get('designation') or lookup('designationId', d.get('designationId')))
    if d.get('grade'):
        add('Grade', b.get('grade'), d['grade'])
    if d.get('level'):
        add('Level', None, d['level'])
    if d.get('jobStatus'):
        add('Job status', None, d['jobStatus'])
    # Rigo's level, functional title, status, unit and location events (AD-13), and a rehire's placement.
    if d.get('jobLevel'):
        add('Level', b.get('job_level'), d['jobLevel'])
    if d.get('functionalTitle'):
        add('Functional title', b.get('functional_title'), d['functionalTitle'])
    if d.get('workerCategoryId'):
        add('Job status', lookup('workerCategoryId', b.get('worker_category_id')), lookup('workerCategoryId', d['workerCategoryId']))
    if d.get('businessUnit'):
        add('Unit', b.get('business_unit'), d['businessUnit'])
    if d.get('workLocation'):
        add('Location', b.get('work_location'), d['workLocation'])
    if d.get('employmentType'):
        et = b.get('employment_type')
        add('Employment type', career_mod.EMPLOYMENT.get(et, et) if et else None,
            career_mod.EMPLOYMENT.get(d['employmentType'], d['employmentType']))
    if full and d.get('separationType'):
        add('Separation type', None, d['separationType'].replace('_', ' ').capitalize())
    if full and 'revisionPercent' in d:
        rp = d['revisionPercent']
        add('Pay revision', None, f"{'+' if rp > 0 else ''}{int(rp) if float(rp).is_integer() else rp}%")
    return out


def career(user: AuthUser, id_: str, query: dict | None = None) -> list[dict]:
    """GET /people/:id/career[?category=transfer|position|pay]: HR and the employee see everything; their manager
    sees the events without reasons, separation types, salary revisions or suspensions. Each event has Rigo's category,
    its Before and After, and the end date of a temporary one (docs/rigo-parity CH-6)."""
    from empora.core.errors import ValidationError
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    category = (query or {}).get('category') or None
    if category and category not in CAREER_CATEGORIES:
        raise ValidationError([{'path': 'category', 'message': f"choose one of {', '.join(CAREER_CATEGORIES)}"}])
    employee_in(company_id, id_)
    hr = has_role(user, 'hr')
    full = hr or user.employee_id == id_
    if not full and not (has_role(user, 'manager') and user.employee_id and is_manager_of(user.employee_id, id_)):
        raise ForbiddenError('not allowed to see this career history')
    evs = (CareerEvent.objects.for_company(company_id).filter(employee_id=id_).exclude(status=CareerEvent.Status.CANCELLED)
           .annotate(created_by_name=F('created_by__name'), file_name=F('file__filename'))
           .order_by('-effective_date', '-created_at')
           .values('id', 'kind', 'effective_date', 'status', 'details', 'before', 'note', 'created_by_name', 'created_at',
                   'file_id', 'file_name'))
    if category:
        evs = evs.filter(kind__in=CAREER_CATEGORIES[category][1])
    if not has_role(user, 'hr'):
        # An event set to "not shown" in the catalogue (AD-13) leaves the employee's own and their manager's timeline.
        from .event_catalogue import hidden_kinds
        hidden = hidden_kinds(company_id)
        if hidden:
            evs = evs.exclude(kind__in=hidden)
    names: dict[str, str] = {}

    def lookup(key: str, id_value) -> str | None:
        if not id_value:
            return None
        if id_value not in names:
            names[id_value] = (_DETAIL_NAMES[key].objects.filter(pk=id_value).values_list('name_en', flat=True).first()
                               if is_uuid(id_value) else None) or '—'
        return names[id_value]
    out = []
    for ev in evs:
        d = ev['details'] or {}
        parts: list[str] = []
        designation = d.get('designation') or lookup('designationId', d.get('designationId'))
        if designation:
            parts.append(designation)
        if d.get('grade'):
            parts.append(f"grade {d['grade']}")
        # Imported history (docs/rigo-parity EV-4) names the job status and level as Rigo records them.
        if d.get('level'):
            parts.append(f"level {d['level']}")
        if d.get('jobStatus'):
            parts.append(d['jobStatus'])
        branch = lookup('branchId', d.get('branchId'))
        if branch:
            parts.append(f'{branch} branch')
        unit = lookup('orgUnitId', d.get('orgUnitId'))
        if unit:
            parts.append(unit)
        if 'managerId' in d:
            parts.append(f"reports to {lookup('managerId', d['managerId']) or 'nobody'}")
        if d.get('employmentType'):
            parts.append(d['employmentType'].replace('_', '-'))
        if d.get('jobLevel'):
            parts.append(f"level {d['jobLevel']}")
        category = lookup('workerCategoryId', d.get('workerCategoryId'))
        if category:
            parts.append(category)
        if d.get('workLocation'):
            parts.append(d['workLocation'])
        if d.get('functionalTitle'):
            parts.append(d['functionalTitle'])
        if d.get('businessUnit'):
            parts.append(f"{d['businessUnit']} unit")
        if full and (d.get('letterNumber') or d.get('letterDate')):
            parts.append(' '.join(p for p in ('letter', d.get('letterNumber'),
                                              f"of {bs_label(d['letterDate'])}" if d.get('letterDate') else None) if p))
        # Managers see the event but not separation types, salary revisions or reasons.
        if full and d.get('separationType'):
            parts.append(d['separationType'].replace('_', ' '))
        if full and 'revisionPercent' in d:
            rp = d['revisionPercent']
            rp_s = str(int(rp)) if float(rp).is_integer() else str(rp)
            parts.append(f"{'+' if rp > 0 else ''}{rp_s}%")
        if d.get('endDate'):
            parts.append(f"until {bs_label(d['endDate'])}")
        cat_key, cat_label = career_category(ev['kind'])
        out.append({
            'id': str(ev['id']), 'kind': ev['kind'], 'label': d.get('event') or career_mod.CAREER_LABEL[ev['kind']],
            'effectiveDate': ev['effective_date'],
            'status': ev['status'], 'summary': ', '.join(parts), 'note': ev['note'] if full else None,
            'reason': d.get('reason') if full else None, 'createdBy': ev['created_by_name'], 'createdAt': ev['created_at'],
            'category': cat_key, 'categoryLabel': cat_label, 'endDate': d.get('endDate'),
            'changes': _career_pairs(ev['kind'], d, ev['before'], lookup, full),
            # The event's document, opened by HR (GET /people/events/:id/file).
            'file': {'id': str(ev['file_id']), 'filename': ev['file_name']} if ev['file_id'] and hr else None,
        })
    if category in (None, 'assignment'):
        out = sorted([*out, *_appointment_events(company_id, id_, full, hr)], key=lambda e: str(e['effectiveDate']), reverse=True)
    hidden = (CareerEvent.Kind.SALARY_REVISION, CareerEvent.Kind.SUSPENSION)
    return out if full else [e for e in out if e['kind'] not in hidden]


def _appointment_events(company_id: str, employee_id: str, full: bool, hr: bool = False) -> list[dict]:
    """The person's approved head appointments as timeline rows (Rigo's "Assignment" category, CH-8)."""
    from .heads import appointments_of
    out = []
    for h in appointments_of(company_id, employee_id):
        place = 'Branch' if h['scope'] == 'branch' else 'Department'
        until = f", until {bs_label(h['endDate'])}" if h['endDate'] else ''
        out.append({
            'id': f"head:{h['id']}", 'kind': 'head_assignment',
            'label': h['role'] + (' (acting)' if h['kind'] == 'acting' else ''), 'effectiveDate': h['startDate'],
            'status': 'applied', 'summary': f"{h['placeName']}{until}", 'note': h['note'] if full else None,
            'reason': h['reason'] if full else None, 'createdBy': h['requestedBy'], 'createdAt': h['createdAt'],
            'category': 'assignment', 'categoryLabel': 'Assignment', 'endDate': h['endDate'],
            'changes': [{'label': place, 'before': None, 'after': h['placeName']}],
            # The appointment letter, opened by HR (GET /people/heads/:id/file).
            'file': ({'id': h['fileId'], 'filename': f"Letter {h['letterNo']}" if h['letterNo'] else 'Letter',
                      'url': f"/api/v1/people/heads/{h['id']}/file"} if h['fileId'] and hr else None),
        })
    return out


def record_career(user: AuthUser, id_: str, body: dict, *, need_reason: bool = True) -> dict:
    """
    POST /people/:id/career. With maker-checker on, an event with a pay, status or reporting effect
    (career.FOUR_EYES_KINDS) waits for a different HR user's approval (SEC-C-03): {'pending': True, 'requestId'}.

    The reason (CH-6, AD-13): when the catalogue has reasons for the event, one of them must be chosen (`reasonId`, or
    its text); otherwise the reason is typed, or left out. `need_reason=False` for a caller whose form has no reason (a
    rehire from Exits).

    A separation while the lifecycle module is on is an exit (lifecycle.api.hr_exit): the clearance checklist runs and
    the person stays active until the exit is completed, so it returns {'exitId'} (or the pending request) instead of an
    event; the separation goes on the timeline when the exit completes.
    """
    from empora.features.service import feature_on

    from .event_catalogue import has_reasons, pick_reason
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    assert_not_self(user, id_, 'another HR user must record events in your own career history')
    b = career_mod.parse_career(body)
    # A reason chosen from the catalogue is kept as its text (AD-13).
    reason = pick_reason(company_id, b['kind'], reason_id=b['details'].pop('reasonId', None), text=b['details'].get('reason'),
                         required=need_reason)
    b['details'].pop('reason', None)
    if reason:
        b['details']['reason'] = reason
    if b['kind'] == career_mod.Kind.SEPARATION and feature_on(company_id, 'lifecycle'):
        from empora.lifecycle.api import hr_exit
        if b.get('fileId'):
            raise BadRequestError('a separation is recorded as an exit, which takes no document here')
        kind = b['details'].get('separationType')
        if not kind:
            raise BadRequestError('choose the type of separation')
        # A reason from the catalogue is the exit's reason; a typed one stays with its notes, as before.
        listed = has_reasons(company_id, career_mod.Kind.SEPARATION)
        out = hr_exit(user, company_id, id_, kind=kind, voluntary=kind in ('resignation', 'retirement'),
                      lwd=career_mod._d(b['effectiveDate']), reason_category=reason if listed else None,
                      reason=b.get('note') if listed else (reason or b.get('note')))
        if out.get('pending'):
            return {**out, 'request': _with_label(out['request'])}
        return {'exitId': out['id']}
    if b['kind'] in career_mod.FOUR_EYES_KINDS and people_policy(company_id)['makerChecker']:
        if b['kind'] == career_mod.Kind.SEPARATION:
            # Refused now rather than after a second HR user approves it (SEC-A-07); the approver is checked again.
            assert_may_close_account(user, company_id, id_, b['effectiveDate'])
        with transaction.atomic():
            value, changes = career_mod.career_request(company_id, id_, b)
            _attach_event_file(user, company_id, id_, b.get('fileId'))
            created = create_change_request(company_id=company_id, employee_id=id_, requested_by=user.id, section='career',
                                            value=value, reason=b.get('note') or 'Recorded by HR', by_hr=True, changes=changes,
                                            proof_file_id=b.get('fileId'))
            audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'],
                  after={'section': 'career', 'kind': b['kind'], 'effectiveDate': b['effectiveDate'], 'byHr': True})
        return {'pending': True, 'requestId': created['id'], 'request': _with_label(created)}
    with transaction.atomic():
        _attach_event_file(user, company_id, id_, b.get('fileId'))
        ev = career_mod.record_career_event(company_id=company_id, employee_id=id_, kind=b['kind'], effective_date=b['effectiveDate'],
                                            details=b['details'], note=b.get('note'), actor_id=user.id, file_id=b.get('fileId'))
        audit('create', 'career_event', actor_id=user.id, row_id=ev['id'],
              after={'employeeId': id_, 'kind': b['kind'], 'effectiveDate': b['effectiveDate'], 'status': ev['status']})
    return ev


def _attach_event_file(user: AuthUser, company_id: str, employee_id: str, file_id: str | None) -> None:
    """An event's document (EV-9): the HR user's own upload for career events, kept with the employee's career."""
    if file_id:
        from empora.files.store import attach_file
        attach_file(company_id=company_id, file_id=file_id, user_id=user.id, purpose='career_event',
                    attached_to=f'career_event:{employee_id}')


def cancel_career(user: AuthUser, id_: str, event_id: str) -> None:
    _hr(user)
    company_id = company_id_of(user)
    id_ = parse_uuid(str(id_))
    assert_not_self(user, id_, 'another HR user must change your own career history')
    event_id = parse_uuid(str(event_id))
    with transaction.atomic():
        career_mod.cancel_career_event(company_id, id_, event_id)
        audit('cancel', 'career_event', actor_id=user.id, row_id=event_id)
