"""
Job architecture (docs/rigo-parity/10-admin.md AD-11, Rigo's Organization Structure): job families, the levels each job
title (designation) is open to, and its family, category and order. Levels themselves are the managed list of CH-3
(empora.people.lists, with Rigo's Clerical / Non-Clerical type).

- A job title may sit on several levels, as in Rigo (Manager → Mid Level, Senior Level).
- A family or level in use cannot be removed; switching it off hides it from forms and keeps it on records.
- An employee whose level is not one of their title's levels is flagged (`level_mismatch`), not refused: Rigo's own
  data has such people and it is copied as it is.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Designation, DesignationLevel, Employee, JobFamily, JobLevel

from .api import ApiView
from .serializers import StrictSerializer, nullish_text, text


class FamilyIn(StrictSerializer):
    code = nullish_text(20)
    nameEn = text(120)
    active = serializers.BooleanField(required=False)


FAMILY_FIELDS = {'code': 'code', 'nameEn': 'name_en', 'active': 'active'}
FAMILY_OUT = ('id', 'code', 'name_en', 'active')


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _out(r: dict) -> dict:
    return {k: (str(v) if k.endswith('id') and v is not None else v) for k, v in r.items()}


# ---------------------------------------------------------------- job families

def list_families(user: AuthUser) -> dict:
    """Every family (active first, then by name) with how many job titles it holds."""
    cid = company_id_of(user)
    rows = (JobFamily.objects.for_company(cid).annotate(titles=Count('designations'))
            .order_by('-active', 'name_en').values(*FAMILY_OUT, 'titles'))
    return {'items': [_out(r) for r in rows]}


def _family_body(b: dict) -> dict:
    out = {col: b[k] for k, col in FAMILY_FIELDS.items() if k in b}
    if 'code' in out:
        out['code'] = (out['code'] or '').strip() or None
    if 'name_en' in out:
        out['name_en'] = out['name_en'].strip()
    return out


def create_family(user: AuthUser, body: dict) -> dict:
    cid = _hr(user)
    b = plain(validate(FamilyIn, body))
    try:
        with transaction.atomic():
            row = JobFamily.objects.create(company_id=cid, **_family_body(b))
            audit('create', 'job_family', actor_id=user.id, row_id=str(row.pk), after=b)
    except IntegrityError as e:
        raise ConflictError('another job family already uses this name or code') from e
    return _out(JobFamily.objects.for_company(cid).filter(pk=row.pk).values(*FAMILY_OUT).get())


def update_family(user: AuthUser, id_: str, body: dict) -> dict:
    cid = _hr(user)
    id_ = parse_uuid(str(id_))
    b = plain(validate(FamilyIn, body, partial=True))
    qs = JobFamily.objects.for_company(cid).filter(pk=id_)
    try:
        with transaction.atomic():
            before = qs.values(*FAMILY_OUT).first()
            if not before:
                raise NotFoundError('job family not found')
            sets = _family_body(b)
            if sets:
                qs.update(**sets)
            audit('update', 'job_family', actor_id=user.id, row_id=id_, before=_out(before), after=b)
    except IntegrityError as e:
        raise ConflictError('another job family already uses this name or code') from e
    return _out(qs.values(*FAMILY_OUT).get())


@transaction.atomic
def delete_family(user: AuthUser, id_: str) -> None:
    """Only a family no job title uses; one in use is switched off instead."""
    cid = _hr(user)
    id_ = parse_uuid(str(id_))
    row = JobFamily.objects.for_company(cid).filter(pk=id_).values(*FAMILY_OUT).first()
    if not row:
        raise NotFoundError('job family not found')
    if Designation.objects.for_company(cid).filter(job_family_id=id_).exists():
        raise ConflictError('job titles belong to this family; switch it off instead')
    JobFamily.objects.for_company(cid).filter(pk=id_).delete()
    audit('delete', 'job_family', actor_id=user.id, row_id=id_, before=_out(row))


# ---------------------------------------------------------------- levels in use

def level_in_use(cid: str, level_id: str) -> bool:
    return (Employee.objects.for_company(cid).filter(job_level_ref_id=level_id).exists()
            or DesignationLevel.objects.for_company(cid).filter(job_level_id=level_id).exists())


@transaction.atomic
def delete_level(user: AuthUser, id_: str) -> None:
    """Only a level nobody holds and no job title is open to; one in use is switched off instead."""
    cid = _hr(user)
    id_ = parse_uuid(str(id_))
    row = JobLevel.objects.for_company(cid).filter(pk=id_).values('id', 'code', 'name_en', 'rank', 'job_type', 'active').first()
    if not row:
        raise NotFoundError('level not found')
    if level_in_use(cid, id_):
        raise ConflictError('this level is in use by people or job titles; switch it off instead')
    JobLevel.objects.for_company(cid).filter(pk=id_).delete()
    audit('delete', 'job_level', actor_id=user.id, row_id=id_, before=_out(row))


# ---------------------------------------------------------------- the levels of a job title

def check_refs(cid: str, b: dict) -> None:
    """The levels and family named in a job title body belong to the company."""
    ids = b.get('levelIds') or []
    if ids and JobLevel.objects.for_company(cid).filter(pk__in=ids).count() != len(set(ids)):
        raise BadRequestError('a level does not exist in your company')
    if b.get('familyId') and not JobFamily.objects.for_company(cid).filter(pk=b['familyId']).exists():
        raise BadRequestError('job family does not exist in your company')


def set_title_levels(cid: str, designation_id: str, level_ids) -> list[str]:
    """Replace the levels a job title is open to (inside the caller's transaction). Returns them in rank order."""
    ids = list(dict.fromkeys(str(x) for x in level_ids or ()))
    links = DesignationLevel.objects.for_company(cid).filter(designation_id=designation_id)
    links.exclude(job_level_id__in=ids).delete()
    have = {str(x) for x in links.values_list('job_level_id', flat=True)}
    DesignationLevel.objects.bulk_create([DesignationLevel(company_id=cid, designation_id=designation_id, job_level_id=x)
                                          for x in ids if x not in have])
    return title_levels(cid, [designation_id]).get(str(designation_id), [])


def title_levels(cid: str, designation_ids=None) -> dict[str, list[str]]:
    """{designation id: [level ids in rank order]}."""
    qs = DesignationLevel.objects.for_company(cid)
    if designation_ids is not None:
        qs = qs.filter(designation_id__in=list(designation_ids))
    out: dict[str, list[str]] = {}
    for d, lv in (qs.order_by('job_level__rank', 'job_level__name_en').values_list('designation_id', 'job_level_id')):
        out.setdefault(str(d), []).append(str(lv))
    return out


def level_mismatch(cid: str, employee_ids=None) -> set[str]:
    """Employees whose level is not one of their job title's levels (titles without levels never flag anyone)."""
    qs = Employee.objects.for_company(cid).filter(job_level_ref__isnull=False, designation_ref__isnull=False)
    if employee_ids is not None:
        qs = qs.filter(pk__in=list(employee_ids))
    has_levels = DesignationLevel.objects.for_company(cid).filter(designation_id=OuterRef('designation_ref_id'))
    allowed = DesignationLevel.objects.for_company(cid).filter(designation_id=OuterRef('designation_ref_id'),
                                                               job_level_id=OuterRef('job_level_ref_id'))
    return {str(x) for x in qs.filter(Exists(has_levels)).exclude(Exists(allowed)).values_list('id', flat=True)}


# ---------------------------------------------------------------- API: /api/v1/people/structure/families

class FamiliesView(ApiView):
    @extend_schema(operation_id='people_job_family_list', responses=dict)
    def get(self, request):
        return Response(list_families(request.user))

    @extend_schema(operation_id='people_job_family_create', request=FamilyIn, responses={201: dict})
    def post(self, request):
        return Response({'item': create_family(request.user, request.data)}, status=status.HTTP_201_CREATED)


class FamilyView(ApiView):
    @extend_schema(operation_id='people_job_family_update', request=FamilyIn, responses=dict)
    def patch(self, request, id):
        return Response({'item': update_family(request.user, id, request.data)})

    @extend_schema(operation_id='people_job_family_delete', responses={204: None})
    def delete(self, request, id):
        delete_family(request.user, id)
        return Response(status=status.HTTP_204_NO_CONTENT)
