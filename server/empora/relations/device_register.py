"""
The mobile device register as Rigo shows it (docs/rigo-parity/01-core-hr-people.md CH-22): the tabs All, Change
requests, Registered, Not registered and Terminated over registered_device, and every device a person has had.

- All: every device, waiting ones first.
- Change requests: a waiting device of someone who already has one approved.
- Registered: approved devices of people still working here.
- Not registered: people the rule covers (it is on, they work here and have a sign-in account) with no approved device.
  When the rule is off nobody is covered, so the tab is empty.
- Terminated: devices still approved or waiting for people who have left.
"""
from __future__ import annotations

from django.db.models import BooleanField, Case, Exists, F, IntegerField, OuterRef, Subquery, Value, When

from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import NotFoundError
from empora.core.validation import parse_uuid
from empora.db.models import AppUser, CompanyMembership, Employee, EmployeeAssignment, RegisteredDevice

DStatus = RegisteredDevice.Status
VIEWS = ('all', 'changes', 'registered', 'unregistered', 'terminated')
LIVE = (DStatus.PENDING, DStatus.APPROVED)
# Reset (Rigo's Reset) frees the device's token so the same phone can be registered again; the row stays as history.
RESET_PREFIX = 'reset:'
DEVICE_FIELDS = ('id', 'employee_id', 'label', 'user_agent', 'status', 'requested_at', 'decided_at', 'last_used_at')


def _devices(company_id: str):
    return RegisteredDevice.objects.for_company(company_id)


def _rows(qs) -> list[dict]:
    rs = (qs.order_by(Case(When(status=DStatus.PENDING, then=0), default=1, output_field=IntegerField()), '-requested_at')
          .values(*DEVICE_FIELDS, employee_name=F('employee__name_en'), emp_code=F('employee__emp_code'),
                  employee_status=F('employee__status'), decided_by_name=F('decided_by__name'))[:500])
    return [{**r, 'id': str(r['id']), 'employee_id': str(r['employee_id'])} for r in rs]


def view_rows(company_id: str, view: str, required: bool) -> dict:
    devices = _devices(company_id)
    approved = devices.filter(employee_id=OuterRef('employee_id'), status=DStatus.APPROVED)
    active = Employee.Status.ACTIVE
    if view == 'changes':
        return {'devices': _rows(devices.filter(status=DStatus.PENDING).filter(Exists(approved)))}
    if view == 'registered':
        return {'devices': _rows(devices.filter(status=DStatus.APPROVED, employee__status=active))}
    if view == 'terminated':
        return {'devices': _rows(devices.filter(status__in=LIVE).exclude(employee__status=active))}
    if view == 'unregistered':
        return {'people': not_registered(company_id) if required else [], 'required': required}
    return {'devices': _rows(devices)}


def not_registered(company_id: str) -> list[dict]:
    """Active people with a sign-in account (their own, or a group membership) and no approved device."""
    member = CompanyMembership.objects.for_company(company_id).filter(employee_id=OuterRef('pk'),
                                                                       status=CompanyMembership.Status.ACTIVE)
    account = AppUser.objects.for_company(company_id).filter(employee_id=OuterRef('pk'), status=AppUser.Status.ACTIVE)
    approved = _devices(company_id).filter(employee_id=OuterRef('pk'), status=DStatus.APPROVED)
    waiting = _devices(company_id).filter(employee_id=OuterRef('pk'), status=DStatus.PENDING)
    placed = EmployeeAssignment.objects.for_company(company_id).filter(employee_id=OuterRef('pk'), valid__contains=npt_today())
    rs = (Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
          .filter(Exists(account) | Exists(member)).exclude(Exists(approved))
          .annotate(waiting=Exists(waiting), branch_name=Subquery(placed.values('branch__name_en')[:1]),
                    department_name=Subquery(placed.values('org_unit__name_en')[:1]))
          .order_by('emp_code').values('id', 'emp_code', 'name_en', 'waiting', 'branch_name', 'department_name')[:2000])
    return [{**r, 'id': str(r['id'])} for r in rs]


def history(user: AuthUser, employee_id: str) -> dict:
    """Every device the person has had, newest first, with who decided it."""
    from .services import _require_hr
    _require_hr(user)
    cid = company_id_of(user)
    eid = parse_uuid(str(employee_id))
    e = Employee.objects.for_company(cid).filter(pk=eid).values('id', 'name_en', 'emp_code').first()
    if not e:
        raise NotFoundError('employee not found')
    rs = (_devices(cid).filter(employee_id=eid).order_by('-requested_at')
          .values(*DEVICE_FIELDS, decided_by_name=F('decided_by__name'),
                  reset=Case(When(token_hash__startswith=RESET_PREFIX, then=Value(True)), default=Value(False),
                             output_field=BooleanField())))
    return {'employee': {**e, 'id': str(e['id'])},
            'devices': [{**r, 'id': str(r['id']), 'employee_id': str(r['employee_id'])} for r in rs]}


def counts(company_id: str, required: bool) -> dict:
    """How many rows each tab has (for the tab labels)."""
    devices = _devices(company_id)
    approved = devices.filter(employee_id=OuterRef('employee_id'), status=DStatus.APPROVED)
    active = Employee.Status.ACTIVE
    return {
        'all': devices.count(),
        'changes': devices.filter(status=DStatus.PENDING).filter(Exists(approved)).count(),
        'registered': devices.filter(status=DStatus.APPROVED, employee__status=active).count(),
        'unregistered': len(not_registered(company_id)) if required else 0,
        'terminated': devices.filter(status__in=LIVE).exclude(employee__status=active).count(),
        'waiting': devices.filter(status=DStatus.PENDING).count(),
    }
