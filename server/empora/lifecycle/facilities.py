"""
Facilities and personal vehicles (docs/rigo-parity/01-core-hr-people.md CH-14, 02-core-hr-events.md EV-25), as Rigo's
Profile › Assets › Facility and Personal vehicle and Core HR › Facilities to Employees. HR only: vehicle numbers and
the internal note are never shown to the employee or their manager.

A facility is current until its end date has passed (no end date: current); then it is history. Every change is audited.
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Now

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import EmployeeAssignment, EmployeeFacility, EmployeeVehicle

from .serializers import FacilityIn, FacilityQuery, RegisterFacilityIn, VehicleIn

FACILITY_FIELDS = ('id', 'employee_id', 'name', 'description', 'start_date', 'end_date', 'note', 'created_at')
VEHICLE_FIELDS = ('id', 'employee_id', 'vehicle_type', 'brand', 'model', 'number', 'created_at')
FACILITY_MAP = (('name', 'name'), ('description', 'description'), ('startDate', 'start_date'), ('endDate', 'end_date'), ('note', 'note'))
VEHICLE_MAP = (('type', 'vehicle_type'), ('brand', 'brand'), ('model', 'model'), ('number', 'number'))


def _hr(user: AuthUser) -> str:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    return company_id_of(user)


def _employee(company_id: str, employee_id) -> str:
    from .api import employee_in
    return employee_in(company_id, str(employee_id))['id']


def _str(r: dict) -> dict:
    for k in ('id', 'employee_id'):
        if r.get(k) is not None:
            r[k] = str(r[k])
    return r


def _is_current(end: date | None, today: date) -> bool:
    return end is None or end >= today


def _day(v) -> date | None:
    return date.fromisoformat(v) if isinstance(v, str) else v


def _check_dates(start, end) -> None:
    start, end = _day(start), _day(end)
    if start and end and end < start:
        raise BadRequestError('the end date cannot be before the start date')


# ---------------------------------------------------------------- facilities

def employee_facilities(user: AuthUser, employee_id: str) -> list[dict]:
    """One person's facilities: current ones first (latest start first), then history."""
    cid = _hr(user)
    eid = _employee(cid, employee_id)
    today = npt_today()
    rows = [_str(r) for r in EmployeeFacility.objects.for_company(cid).filter(employee_id=eid).values(*FACILITY_FIELDS)]
    for r in rows:
        r['current'] = _is_current(r['end_date'], today)
    return sorted(rows, key=lambda r: (not r['current'], -(r['start_date'] or date.min).toordinal(), r['name'].lower()))


def add_facility(user: AuthUser, employee_id: str, body: dict) -> str:
    cid = _hr(user)
    eid = _employee(cid, employee_id)
    b = plain(validate(FacilityIn, body))
    _check_dates(b.get('startDate'), b.get('endDate'))
    with transaction.atomic():
        fid = str(EmployeeFacility.objects.create(company_id=cid, employee_id=eid, created_by_id=user.id,
                                                  **{col: b.get(k) for k, col in FACILITY_MAP}).pk)
        audit('create', 'employee_facility', actor_id=user.id, row_id=fid, after={**b, 'employeeId': eid})
    return fid


def _facility(cid: str, fid, employee_id: str | None = None) -> dict:
    qs = EmployeeFacility.objects.for_company(cid).filter(pk=parse_uuid(str(fid)))
    if employee_id is not None:
        qs = qs.filter(employee_id=parse_uuid(str(employee_id)))
    r = qs.values(*FACILITY_FIELDS).first()
    if not r:
        raise NotFoundError('facility not found')
    return r


def update_facility(user: AuthUser, fid: str, body: dict, *, employee_id: str | None = None) -> None:
    """Change a facility; an end date ends it (it moves to history once that day has passed)."""
    cid = _hr(user)
    before = _facility(cid, fid, employee_id)
    b = plain(validate(FacilityIn, body, partial=True))
    sets = {col: b[k] for k, col in FACILITY_MAP if k in b}
    _check_dates(sets.get('start_date', before['start_date']), sets.get('end_date', before['end_date']))
    if not sets:
        return
    with transaction.atomic():
        EmployeeFacility.objects.for_company(cid).filter(pk=before['id']).update(**sets, updated_at=Now())
        audit('update', 'employee_facility', actor_id=user.id, row_id=str(before['id']),
              before={col: before[col] for col in sets}, after=b)


def delete_facility(user: AuthUser, fid: str, *, employee_id: str | None = None) -> None:
    cid = _hr(user)
    before = _facility(cid, fid, employee_id)
    with transaction.atomic():
        EmployeeFacility.objects.for_company(cid).filter(pk=before['id']).delete()
        audit('delete', 'employee_facility', actor_id=user.id, row_id=str(before['id']), before=_str(dict(before)))


# ---------------------------------------------------------------- the register (Core HR › Facilities to Employees)

def register(user: AuthUser, query: dict | None = None) -> list[dict]:
    """?view=current (default) | history | all; ?branchId= ?orgUnitId= (the units below count) by where the person
    works today; ?employeeId= ?search= (facility, employee name or code)."""
    cid = _hr(user)
    q = plain(validate(FacilityQuery, query or {}))
    today = npt_today()
    qs = EmployeeFacility.objects.for_company(cid)
    view = q.get('view') or 'current'
    if view == 'current':
        qs = qs.filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
    elif view == 'history':
        qs = qs.filter(end_date__lt=today)
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    if q.get('search'):
        s = q['search']
        qs = qs.filter(Q(name__icontains=s) | Q(employee__name_en__icontains=s) | Q(employee__emp_code__icontains=s))
    placed = EmployeeAssignment.objects.for_company(cid).filter(employee_id=OuterRef('employee_id'), valid__contains=today)
    if q.get('branchId'):
        qs = qs.filter(Exists(placed.filter(branch_id=q['branchId'])))
    if q.get('orgUnitId'):
        from empora.employees.service import units_under
        qs = qs.filter(Exists(placed.filter(org_unit_id__in=units_under(cid, str(q['orgUnitId'])))))
    rows = (qs.annotate(employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                        branch_name=Subquery(placed.values('branch__name_en')[:1]),
                        department_name=Subquery(placed.values('org_unit__name_en')[:1]))
            .order_by('employee__emp_code', F('start_date').desc(nulls_last=True), 'name')
            .values(*FACILITY_FIELDS, 'employee_name', 'emp_code', 'branch_name', 'department_name')[:2000])
    out = [_str(r) for r in rows]
    for r in out:
        r['current'] = _is_current(r['end_date'], today)
    return out


def register_add(user: AuthUser, body: dict) -> str:
    b = plain(validate(RegisterFacilityIn, body))
    eid = str(b.pop('employeeId'))
    return add_facility(user, eid, b)


# ---------------------------------------------------------------- personal vehicles

def employee_vehicles(user: AuthUser, employee_id: str) -> list[dict]:
    cid = _hr(user)
    eid = _employee(cid, employee_id)
    return [_str(r) for r in EmployeeVehicle.objects.for_company(cid).filter(employee_id=eid).order_by('created_at')
            .values(*VEHICLE_FIELDS)]


def _vehicle(cid: str, vid, employee_id: str) -> dict:
    r = (EmployeeVehicle.objects.for_company(cid).filter(pk=parse_uuid(str(vid)), employee_id=parse_uuid(str(employee_id)))
         .values(*VEHICLE_FIELDS).first())
    if not r:
        raise NotFoundError('vehicle not found')
    return r


def add_vehicle(user: AuthUser, employee_id: str, body: dict) -> str:
    cid = _hr(user)
    eid = _employee(cid, employee_id)
    b = plain(validate(VehicleIn, body))
    with transaction.atomic():
        vid = str(EmployeeVehicle.objects.create(company_id=cid, employee_id=eid, created_by_id=user.id,
                                                 **{col: b.get(k) for k, col in VEHICLE_MAP}).pk)
        audit('create', 'employee_vehicle', actor_id=user.id, row_id=vid, after={**b, 'employeeId': eid})
    return vid


def update_vehicle(user: AuthUser, employee_id: str, vid: str, body: dict) -> None:
    cid = _hr(user)
    before = _vehicle(cid, vid, employee_id)
    b = plain(validate(VehicleIn, body, partial=True))
    sets = {col: b[k] for k, col in VEHICLE_MAP if k in b}
    if not sets:
        return
    with transaction.atomic():
        EmployeeVehicle.objects.for_company(cid).filter(pk=before['id']).update(**sets, updated_at=Now())
        audit('update', 'employee_vehicle', actor_id=user.id, row_id=str(before['id']),
              before={col: before[col] for col in sets}, after=b)


def delete_vehicle(user: AuthUser, employee_id: str, vid: str) -> None:
    cid = _hr(user)
    before = _vehicle(cid, vid, employee_id)
    with transaction.atomic():
        EmployeeVehicle.objects.for_company(cid).filter(pk=before['id']).delete()
        audit('delete', 'employee_vehicle', actor_id=user.id, row_id=str(before['id']), before=_str(dict(before)))
