"""
Organization resources, as Rigo's (docs/rigo-parity/02-core-hr-events.md EV-27): categories, access groups and
acknowledgement templates for company policies (now resources: a file or a page, a draft or published), who an access
group reaches, and the onboarding task a resource completes when the joiner acknowledges it.

An access group is a list of rules; each rule pairs a level with a department (with the units below it) or a job title,
and any part may be left out. Someone is in the group when one rule matches all the parts it gives, by their level and
job title on the record and their department today.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (CompanyPolicy, Employee, EmployeeAssignment, LifecycleTask, OrgUnit, ResourceAccessGroup,
                              ResourceAckTemplate, ResourceCategory)

from .serializers import AckTemplateIn, ResourceAccessGroupIn, ResourceCategoryIn


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def resource_link(policy_id) -> str:
    """Where an onboarding task sends the joiner to read a resource (and what acknowledging it completes)."""
    return f'/me/profile/documents?resource={policy_id}'


# ---------------------------------------------------------------- who an access group reaches

def _norm(s) -> str:
    return ' '.join(str(s or '').split()).lower()


def group_members(company_id: str, rules: list[dict], people: list[str] | None = None) -> set[str]:
    """Active employees (of `people`, when given) that one of the rules matches."""
    rules = [r for r in (rules or []) if r.get('level') or r.get('orgUnitId') or r.get('designation')]
    if not rules:
        return set()
    from empora.documents.services import _unit_children, _units_under
    qs = Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
    if people is not None:
        qs = qs.filter(pk__in=people)
    staff = {str(e['id']): e for e in qs.values('id', 'job_level', 'designation')}
    units = dict(EmployeeAssignment.objects.for_company(company_id).filter(employee_id__in=list(staff), valid__contains=npt_today())
                 .values_list('employee_id', 'org_unit_id'))
    children = _unit_children(company_id) if any(r.get('orgUnitId') for r in rules) else {}
    compiled = [(_norm(r.get('level')), _units_under(company_id, [str(r['orgUnitId'])], children) if r.get('orgUnitId') else None,
                 _norm(r.get('designation'))) for r in rules]
    out = set()
    for eid, e in staff.items():
        unit = units.get(e['id'])
        unit = str(unit) if unit else None
        for level, under, title in compiled:
            if level and _norm(e['job_level']) != level:
                continue
            if under is not None and unit not in under:
                continue
            if title and _norm(e['designation']) != title:
                continue
            out.add(eid)
            break
    return out


def group_rules(company_id: str, group_id) -> list[dict]:
    g = ResourceAccessGroup.objects.for_company(company_id).filter(pk=group_id).values_list('rules', flat=True).first()
    return g or []


# ---------------------------------------------------------------- categories, access groups, acknowledgement templates

def _unique(e: IntegrityError) -> bool:
    return 'name_idx' in str(e)


def _rows(model, company_id: str, *fields) -> list[dict]:
    return [plain(r) for r in model.objects.for_company(company_id).order_by('name').values('id', 'name', *fields)]


def lists(user: AuthUser) -> dict:
    """Categories, access groups and templates (the pickers on the resource form; HR)."""
    cid = _hr(user)
    used = {}
    for col in ('category_id', 'access_group_id', 'ack_template_id'):
        counts: dict[str, int] = {}
        for v in CompanyPolicy.objects.for_company(cid).exclude(**{f'{col}__isnull': True}).values_list(col, flat=True):
            counts[str(v)] = counts.get(str(v), 0) + 1
        used[col] = counts
    cats = [{**r, 'resources': used['category_id'].get(r['id'], 0)} for r in _rows(ResourceCategory, cid)]
    groups = [{**r, 'resources': used['access_group_id'].get(r['id'], 0), 'members': len(group_members(cid, r['rules']))}
              for r in _rows(ResourceAccessGroup, cid, 'rules')]
    tpls = [{**r, 'resources': used['ack_template_id'].get(r['id'], 0)} for r in _rows(ResourceAckTemplate, cid, 'body')]
    return {'categories': cats, 'accessGroups': groups, 'ackTemplates': tpls}


KINDS = {
    'categories': (ResourceCategory, ResourceCategoryIn, 'resource_category', 'category_id', 'category'),
    'access-groups': (ResourceAccessGroup, ResourceAccessGroupIn, 'resource_access_group', 'access_group_id', 'access group'),
    'ack-templates': (ResourceAckTemplate, AckTemplateIn, 'resource_ack_template', 'ack_template_id', 'acknowledgement template'),
}


def _kind(kind: str):
    if kind not in KINDS:
        raise NotFoundError('not found')
    return KINDS[kind]


def _clean(kind: str, company_id: str, b: dict) -> dict:
    b = {**b, 'name': b['name'].strip()} if 'name' in b else dict(b)
    if kind == 'access-groups' and 'rules' in b:
        rules = []
        unit_ids = {str(r['orgUnitId']) for r in b['rules'] if r.get('orgUnitId')}
        if unit_ids and OrgUnit.objects.for_company(company_id).filter(pk__in=unit_ids).count() != len(unit_ids):
            raise BadRequestError('unknown department')
        for r in b['rules']:
            rule = {'level': (r.get('level') or '').strip() or None, 'orgUnitId': str(r['orgUnitId']) if r.get('orgUnitId') else None,
                    'designation': (r.get('designation') or '').strip() or None}
            if not any(rule.values()):
                raise BadRequestError('each rule needs a level, a department or a job title')
            rules.append(rule)
        if not rules:
            raise BadRequestError('add at least one rule')
        b['rules'] = rules
    return b


def create(user: AuthUser, kind: str, body: dict) -> dict:
    cid = _hr(user)
    model, ser, table, _, what = _kind(kind)
    b = _clean(kind, cid, plain(validate(ser, body)))
    try:
        with transaction.atomic():
            rid = str(model.objects.create(company_id=cid, **b).pk)
            audit('create', table, actor_id=user.id, row_id=rid, after=b)
    except IntegrityError as e:
        if _unique(e):
            raise ConflictError(f'a {what} with this name already exists') from e
        raise
    return {'id': rid}


def update(user: AuthUser, kind: str, id_: str, body: dict) -> dict:
    cid = _hr(user)
    model, ser, table, _, what = _kind(kind)
    b = _clean(kind, cid, plain(validate(ser, body, partial=True)))
    try:
        with transaction.atomic():
            if not model.objects.for_company(cid).filter(pk=parse_uuid(id_)).update(**b):
                raise NotFoundError(f'{what} not found')
            audit('update', table, actor_id=user.id, row_id=id_, after=b)
    except IntegrityError as e:
        if _unique(e):
            raise ConflictError(f'a {what} with this name already exists') from e
        raise
    return {'ok': True}


def delete(user: AuthUser, kind: str, id_: str) -> dict:
    cid = _hr(user)
    model, _, table, col, what = _kind(kind)
    pk = parse_uuid(id_)
    with transaction.atomic():
        if CompanyPolicy.objects.for_company(cid).filter(**{col: pk}).exists():
            raise ConflictError(f'resources still use this {what}; change them first')
        if not model.objects.for_company(cid).filter(pk=pk).delete()[0]:
            raise NotFoundError(f'{what} not found')
        audit('delete', table, actor_id=user.id, row_id=id_)
    return {'ok': True}


def check_refs(company_id: str, b: dict) -> None:
    """The category, access group and template named on a resource belong to the company."""
    for key, model, what in (('categoryId', ResourceCategory, 'category'), ('accessGroupId', ResourceAccessGroup, 'access group'),
                             ('ackTemplateId', ResourceAckTemplate, 'acknowledgement template')):
        if b.get(key) and not model.objects.for_company(company_id).filter(pk=b[key]).exists():
            raise BadRequestError(f'unknown {what}')


# ---------------------------------------------------------------- onboarding

def complete_onboarding_tasks(company_id: str, employee_id: str, policy_id, user_id: str) -> int:
    """Acknowledging a resource completes the person's open checklist tasks that point to it (and the checklist, when
    that was its last open task)."""
    from empora.lifecycle.service import complete_case_if_done
    tasks = LifecycleTask.objects.for_company(company_id).filter(employee_id=employee_id, status=LifecycleTask.Status.OPEN,
                                                                 link=resource_link(policy_id))
    found = [(str(t), str(c)) for t, c in tasks.values_list('id', 'case_id')]
    if found:
        LifecycleTask.objects.for_company(company_id).filter(pk__in=[t for t, _ in found]).update(
            status=LifecycleTask.Status.DONE, done_by_id=user_id, done_at=Now())
        for tid, _ in found:
            audit('complete', 'lifecycle_task', actor_id=user_id, row_id=tid, after={'acknowledged': str(policy_id)})
        for case_id in {c for _, c in found}:
            complete_case_if_done(case_id)
    return len(found)
