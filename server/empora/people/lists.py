"""
Levels, units and locations as managed lists (docs/rigo-parity CH-3), beside branches, departments and designations on
Employees › Org structure.

A person's level, unit and location stay the text Rigo recorded; each list item links the people whose text names it
(migration 0082 keeps the link). Renaming an item renames it on everyone who has it. Items are never deleted, only
marked inactive. Each list also reports the texts people have that name no item, so HR can add them or correct them.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, BusinessUnit, Employee, JobLevel, WorkLocation

from .api import ApiView
from .serializers import StrictSerializer, nullish, nullish_text, text

ACTIVE = Employee.Status.ACTIVE


class LevelIn(StrictSerializer):
    code = text(20)
    nameEn = text(120)
    rank = nullish(serializers.IntegerField, min_value=1, max_value=999)
    # Rigo's Clerical / Non-Clerical (AD-11).
    jobType = nullish(serializers.ChoiceField, choices=JobLevel.JobType.values)
    active = serializers.BooleanField(required=False)


class BusinessUnitIn(StrictSerializer):
    code = text(20)
    nameEn = text(120)
    active = serializers.BooleanField(required=False)


class LocationIn(StrictSerializer):
    code = text(20)
    nameEn = text(120)
    branchId = nullish(serializers.UUIDField)
    active = serializers.BooleanField(required=False)


class ListSpec:
    def __init__(self, key, model, serializer, text_col, label, plural, fields, order, out):
        self.key, self.model, self.serializer, self.text_col = key, model, serializer, text_col
        self.label, self.plural, self.fields, self.order, self.out = label, plural, fields, order, out


SPECS = {
    'levels': ListSpec('levels', JobLevel, LevelIn, 'job_level', 'level', 'Levels',
                       {'code': 'code', 'nameEn': 'name_en', 'rank': 'rank', 'jobType': 'job_type', 'active': 'active'},
                       (F('rank').asc(nulls_last=True), 'name_en'), ('id', 'code', 'name_en', 'rank', 'job_type', 'active')),
    'business-units': ListSpec('business-units', BusinessUnit, BusinessUnitIn, 'business_unit', 'unit', 'Units',
                               {'code': 'code', 'nameEn': 'name_en', 'active': 'active'}, ('name_en',),
                               ('id', 'code', 'name_en', 'active')),
    'locations': ListSpec('locations', WorkLocation, LocationIn, 'work_location', 'location', 'Locations',
                          {'code': 'code', 'nameEn': 'name_en', 'branchId': 'branch_id', 'active': 'active'}, ('name_en',),
                          ('id', 'code', 'name_en', 'branch_id', 'active')),
}


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _out(r: dict) -> dict:
    return {k: (str(v) if k.endswith('id') and v is not None else v) for k, v in r.items()}


def list_items(user: AuthUser, key: str) -> dict:
    """The list in order with how many active people have each item, and the texts people have that name none."""
    spec = SPECS[key]
    cid = company_id_of(user)
    items = [_out(r) for r in spec.model.objects.for_company(cid).order_by(*spec.order)
             .annotate(headcount=Count('employees', filter=Q(employees__status=ACTIVE))).values(*spec.out, 'headcount')]
    col = spec.text_col
    if not has_role(user, 'hr'):
        return {'items': items, 'unlisted': []}
    unlisted = [{'text': r[col], 'count': r['n']} for r in Employee.objects.for_company(cid)
                .filter(**{f'{col}__isnull': False, f'{col}_ref__isnull': True, 'status': ACTIVE}).exclude(**{col: ''})
                .values(col).annotate(n=Count('id')).order_by(col)]
    return {'items': items, 'unlisted': unlisted}


def _fields(spec: ListSpec, b: dict) -> dict:
    return {col: b[k] for k, col in spec.fields.items() if k in b}


def _check_branch(cid: str, b: dict) -> None:
    if b.get('branchId') and not Branch.objects.for_company(cid).filter(pk=b['branchId']).exists():
        raise BadRequestError('branch does not exist in your company')


def _dup(spec: ListSpec, e: IntegrityError) -> ConflictError:
    return ConflictError(f'another {spec.label} already uses this code or name')


def create_item(user: AuthUser, key: str, body: dict) -> dict:
    _hr(user)
    spec = SPECS[key]
    cid = company_id_of(user)
    b = plain(validate(spec.serializer, body))
    _check_branch(cid, b)
    try:
        with transaction.atomic():
            row = spec.model.objects.create(company_id=cid, **_fields(spec, b))
            audit('create', spec.model._meta.db_table, actor_id=user.id, row_id=str(row.pk), after=b)
    except IntegrityError as e:
        raise _dup(spec, e) from e
    return _out(spec.model.objects.for_company(cid).filter(pk=row.pk).values(*spec.out).get())


def update_item(user: AuthUser, key: str, id_: str, body: dict) -> dict:
    _hr(user)
    spec = SPECS[key]
    cid = company_id_of(user)
    id_ = parse_uuid(str(id_))
    b = plain(validate(spec.serializer, body, partial=True))
    _check_branch(cid, b)
    qs = spec.model.objects.for_company(cid).filter(pk=id_)
    try:
        with transaction.atomic():
            before = qs.values(*spec.out).first()
            if not before:
                raise NotFoundError(f'{spec.label} not found')
            sets = _fields(spec, b)
            if sets:
                qs.update(**sets)
            audit('update', spec.model._meta.db_table, actor_id=user.id, row_id=id_, before=_out(before), after=b)
    except IntegrityError as e:
        raise _dup(spec, e) from e
    return _out(qs.values(*spec.out).get())


def ranked_levels(company_id: str) -> dict[str, int | None]:
    """Each level's rank by its name (lower case), for sorting people by level."""
    return {r['name_en'].strip().lower(): r['rank'] for r in JobLevel.objects.for_company(company_id).values('name_en', 'rank')}


# ---------------------------------------------------------------- API: /api/v1/people/structure/{levels,business-units,locations}

def _views(key: str, name: str):
    """The list view (GET, POST) and item view (PATCH) of one list, each method its own function for its schema."""
    def get(self, request):
        return Response(list_items(request.user, key))

    def post(self, request):
        return Response({'item': create_item(request.user, key, request.data)}, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        return Response({'item': update_item(request.user, key, id, request.data)})
    ser = SPECS[key].serializer
    title = ''.join(p.title() for p in name.split('_'))
    many = type(f'{title}sView', (ApiView,), {
        'get': extend_schema(operation_id=f'people_{name}_list', responses=dict)(get),
        'post': extend_schema(operation_id=f'people_{name}_create', request=ser, responses={201: dict})(post)})
    one = type(f'{title}View', (ApiView,), {
        'patch': extend_schema(operation_id=f'people_{name}_update', request=ser, responses=dict)(patch)})
    return many, one


LevelsView, LevelView = _views('levels', 'level')


@extend_schema(operation_id='people_level_delete', responses={204: None})
def _level_delete(self, request, id):
    """DELETE a level nobody holds and no job title is open to (AD-11); one in use is switched off instead."""
    from .job_architecture import delete_level
    delete_level(request.user, id)
    return Response(status=status.HTTP_204_NO_CONTENT)


LevelView.delete = _level_delete
BusinessUnitsView, BusinessUnitView = _views('business-units', 'business_unit')
LocationsView, LocationView = _views('locations', 'location')


class NepalDivisionsView(ApiView):
    """GET /reference/nepal-divisions: the 7 provinces, 77 districts and 753 local bodies with their wards, for address
    forms (CH-10; the list RP-17 builds on). The same for everyone signed in, so the browser may keep it a day."""

    @extend_schema(operation_id='reference_nepal_divisions', responses=dict)
    def get(self, request):
        from engines.nepal_divisions import divisions
        r = Response(divisions())
        r['Cache-Control'] = 'private, max-age=86400'
        return r
