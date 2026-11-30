"""
Holiday groups (LV-7), as Rigo's Holiday Groups under Organization Holidays: a named set of branches (and, when
needed, single employees). A holiday limited to a group (applicability dimension `holiday_group`,
holiday_rules.py) is a holiday only for people placed in one of its branches that day, or named in it, so someone
transferred into the factory gets its holidays from the transfer date and everyone else is expected at work.

Changing a group's members changes who the holidays of the group apply to: the days of its live holidays are
recomputed for everyone (holidays.holiday_changed); a day payroll has locked is never rewritten.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Count

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, Employee, Holiday, HolidayApplicability, HolidayGroup, HolidayGroupMember

from .holidays import _live, _lock_company, _require_attendance, holiday_changed
from .serializers import HolidayGroupIn


def _holidays_of(company_id: str, group_id) -> list[dict]:
    """The live (not cancelled) holidays limited to the group: their dates and calendars."""
    ids = (HolidayApplicability.objects.for_company(company_id)
           .filter(dimension='holiday_group', value=str(group_id).lower()).values_list('holiday_id', flat=True))
    return list(Holiday.objects.for_company(company_id).filter(pk__in=ids).exclude(status=Holiday.Status.CANCELLED)
                .values('local_date', 'calendar_id'))


def _row(company_id: str, g: HolidayGroup, members: list, used: int) -> dict:
    return {'id': str(g.pk), 'name': g.name, 'note': g.note, 'holidayCount': used,
            'branches': sorted((m for m in members if m['kind'] == 'branch'), key=lambda m: m['name'].casefold()),
            'employees': sorted((m for m in members if m['kind'] == 'employee'), key=lambda m: m['name'].casefold())}


def _members(company_id: str, group_ids) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {str(g): [] for g in group_ids}
    rows = (HolidayGroupMember.objects.for_company(company_id).filter(group_id__in=list(group_ids))
            .values('group_id', 'branch_id', 'branch__name_en', 'employee_id', 'employee__name_en', 'employee__emp_code'))
    for r in rows:
        if r['branch_id']:
            out[str(r['group_id'])].append({'kind': 'branch', 'id': str(r['branch_id']), 'name': r['branch__name_en']})
        else:
            out[str(r['group_id'])].append({'kind': 'employee', 'id': str(r['employee_id']), 'name': r['employee__name_en'],
                                            'code': r['employee__emp_code']})
    return out


def list_groups(user: AuthUser) -> list[dict]:
    """GET /shifts/holiday-groups: every group with its branches and employees and the number of live holidays for it."""
    _require_attendance(user)
    cid = user.company_id
    groups = list(HolidayGroup.objects.for_company(cid).order_by('name'))
    members = _members(cid, [g.pk for g in groups])
    used = {v: n for v, n in (HolidayApplicability.objects.for_company(cid).filter(dimension='holiday_group')
                              .exclude(holiday__status=Holiday.Status.CANCELLED).values_list('value')
                              .annotate(n=Count('id')).order_by())}
    return [_row(cid, g, members[str(g.pk)], used.get(str(g.pk).lower(), 0)) for g in groups]


def _check_members(company_id: str, branch_ids, employee_ids) -> tuple[list[str], list[str]]:
    branches = list(dict.fromkeys(str(b) for b in branch_ids or []))
    people = list(dict.fromkeys(str(e) for e in employee_ids or []))
    if len(Branch.objects.for_company(company_id).filter(pk__in=branches)) != len(branches):
        raise NotFoundError('branch not found')
    if len(Employee.objects.for_company(company_id).filter(pk__in=people)) != len(people):
        raise NotFoundError('employee not found')
    return branches, people


def _set_members(company_id: str, group_id, branches: list[str], people: list[str]) -> None:
    HolidayGroupMember.objects.for_company(company_id).filter(group_id=group_id).delete()
    HolidayGroupMember.objects.bulk_create([HolidayGroupMember(group_id=group_id, branch_id=b) for b in branches]
                                           + [HolidayGroupMember(group_id=group_id, employee_id=e) for e in people])


def _snapshot(company_id: str, g: HolidayGroup) -> dict:
    m = _members(company_id, [g.pk])[str(g.pk)]
    return {'name': g.name, 'note': g.note, 'branchIds': sorted(x['id'] for x in m if x['kind'] == 'branch'),
            'employeeIds': sorted(x['id'] for x in m if x['kind'] == 'employee')}


def _recompute(company_id: str, group_id, reason: str) -> None:
    for h in _holidays_of(company_id, group_id):
        if _live(company_id, h['calendar_id']):
            holiday_changed(company_id, [h['local_date']], reason)


def create_group(user: AuthUser, body: dict) -> dict:
    """POST /shifts/holiday-groups {name, note?, branchIds?, employeeIds?}."""
    _require_attendance(user)
    b = plain(validate(HolidayGroupIn, body))
    cid = user.company_id
    name = b['name'].strip()
    if not name:
        raise BadRequestError('a holiday group needs a name')
    branches, people = _check_members(cid, b.get('branchIds'), b.get('employeeIds'))
    with transaction.atomic():
        _lock_company(cid)
        if HolidayGroup.objects.for_company(cid).filter(name__iexact=name).exists():
            raise ConflictError('a holiday group with this name already exists')
        g = HolidayGroup.objects.create(company_id=cid, name=name, note=(b.get('note') or '').strip() or None,
                                        created_by_id=user.id)
        _set_members(cid, g.pk, branches, people)
        audit('create', 'holiday_group', actor_id=user.id, row_id=g.pk, after=_snapshot(cid, g))
    return {'id': str(g.pk)}


def update_group(user: AuthUser, group_id: str, body: dict) -> dict:
    """PATCH /shifts/holiday-groups/<id>: rename, or change the members (the days of its holidays are recomputed)."""
    _require_attendance(user)
    gid = parse_uuid(group_id)
    b = plain(validate(HolidayGroupIn, body, partial=True))
    cid = user.company_id
    with transaction.atomic():
        _lock_company(cid)
        g = HolidayGroup.objects.for_company(cid).select_for_update().filter(pk=gid).first()
        if not g:
            raise NotFoundError('holiday group not found')
        before = _snapshot(cid, g)
        if 'name' in b:
            name = b['name'].strip()
            if not name:
                raise BadRequestError('a holiday group needs a name')
            if HolidayGroup.objects.for_company(cid).filter(name__iexact=name).exclude(pk=gid).exists():
                raise ConflictError('a holiday group with this name already exists')
            g.name = name
        if 'note' in b:
            g.note = (b['note'] or '').strip() or None
        g.save(update_fields=['name', 'note'])
        if 'branchIds' in b or 'employeeIds' in b:
            branches, people = _check_members(cid, b.get('branchIds', before['branchIds']), b.get('employeeIds', before['employeeIds']))
            _set_members(cid, gid, branches, people)
        after = _snapshot(cid, g)
        audit('update', 'holiday_group', actor_id=user.id, row_id=gid, before=before, after=after)
        if after['branchIds'] != before['branchIds'] or after['employeeIds'] != before['employeeIds']:
            _recompute(cid, gid, 'holiday_group_changed')
    return {'ok': True}


def delete_group(user: AuthUser, group_id: str) -> dict:
    """DELETE /shifts/holiday-groups/<id>: refused while a live holiday is limited to the group."""
    _require_attendance(user)
    gid = parse_uuid(group_id)
    cid = user.company_id
    with transaction.atomic():
        _lock_company(cid)
        g = HolidayGroup.objects.for_company(cid).select_for_update().filter(pk=gid).first()
        if not g:
            raise NotFoundError('holiday group not found')
        if _holidays_of(cid, gid):
            raise ConflictError('holidays are still limited to this group; cancel or change them first')
        before = _snapshot(cid, g)
        # Cancelled holidays may still name it: they go with their link.
        HolidayApplicability.objects.for_company(cid).filter(dimension='holiday_group', value=str(gid).lower()).delete()
        HolidayGroupMember.objects.for_company(cid).filter(group_id=gid).delete()
        g.delete()
        audit('delete', 'holiday_group', actor_id=user.id, row_id=gid, before=before)
    return {'ok': True}
