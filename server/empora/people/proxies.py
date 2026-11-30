"""
Access authority (CH-15, RigoHR's Profile › Access Authority): HR names a colleague (a time-office clerk) who may file
requests for an employee: leave, attendance corrections or overtime (the scopes), from a date and optionally until one.

The proxy files through My team's "Request for…" (CH-16); assert_manages(..., scope=) lets them file and nothing else.
The request is the employee's and goes to the employee's own approvers; the proxy who filed it never decides it
(register_makers below); the audit entry of each filing says it was filed as a proxy (core.auth.via_proxy). Removing a
proxy marks it removed, so access stops at once; the row stays, so what they filed is still never put to them.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import F
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import Employee, EmployeeProxy

SCOPES = tuple(EmployeeProxy.Scope.values)
ACTIVE = Employee.Status.ACTIVE


class ProxyIn(serializers.Serializer):
    proxyEmployeeId = serializers.UUIDField()
    scopes = serializers.ListField(child=serializers.ChoiceField(choices=SCOPES), min_length=1, max_length=3, required=False,
                                   default=list(SCOPES))
    # From today when left out; `to` is the last day (inclusive), open-ended when left out.
    fromDate = IsoDateField(required=False)
    toDate = IsoDateField(required=False, allow_null=True)


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _employee(company_id: str, id_: str) -> dict:
    e = Employee.objects.for_company(company_id).filter(pk=id_).values('id', 'name_en', 'status').first()
    if not e:
        raise NotFoundError('employee not found')
    return e


def _row(r: dict, today) -> dict:
    """One proxy as the Workforce tab lists it (Rigo's employee, job title, added on, added by); `to` is the last day.
    `state`: current, upcoming, ended (past its last day) or removed."""
    v = r['valid']
    if r['removed_at']:
        state = 'removed'
    elif v.upper is not None and v.upper <= today:
        state = 'ended'
    elif v.lower is not None and v.lower > today:
        state = 'upcoming'
    else:
        state = 'current'
    return {'id': str(r['id']), 'proxy_employee_id': str(r['proxy_employee_id']), 'name_en': r['name_en'], 'emp_code': r['emp_code'],
            'designation': r['designation'], 'scopes': list(r['scopes']), 'from': v.lower.isoformat() if v.lower else None,
            'to': (v.upper - timedelta(days=1)).isoformat() if v.upper else None, 'state': state, 'current': state == 'current',
            'added_at': r['created_at'], 'added_by_name': r['added_by_name'],
            'removed_at': r['removed_at'], 'removed_by_name': r['removed_by_name']}


def list_proxies(user: AuthUser, employee_id: str) -> dict:
    """GET /people/:id/proxies: who can file requests for this person; removed and ended ones after (history)."""
    _hr(user)
    company_id = company_id_of(user)
    employee_id = parse_uuid(str(employee_id))
    _employee(company_id, employee_id)
    today = npt_today()
    rows = (EmployeeProxy.objects.for_company(company_id).filter(employee_id=employee_id)
            .order_by(F('removed_at').desc(nulls_first=True), '-valid__startswith', 'proxy_employee__name_en')
            .values('id', 'proxy_employee_id', 'scopes', 'valid', 'created_at', 'removed_at', name_en=F('proxy_employee__name_en'),
                    emp_code=F('proxy_employee__emp_code'), designation=F('proxy_employee__designation'),
                    added_by_name=F('added_by__name'), removed_by_name=F('removed_by__name')))
    order = {'current': 0, 'upcoming': 1, 'ended': 2, 'removed': 3}
    return {'proxies': sorted((_row(dict(r), today) for r in rows), key=lambda x: order[x['state']])}


def add_proxy(user: AuthUser, employee_id: str, body: dict) -> dict:
    """POST /people/:id/proxies {proxyEmployeeId, scopes, fromDate, toDate}."""
    _hr(user)
    company_id = company_id_of(user)
    employee_id = parse_uuid(str(employee_id))
    assert_not_self(user, employee_id, 'another HR user must choose who files requests for you')
    b = plain(validate(ProxyIn, body))
    proxy_id = str(b['proxyEmployeeId'])
    if proxy_id == employee_id:
        raise BadRequestError('a person cannot file requests for themselves as a proxy')
    _employee(company_id, employee_id)
    p = _employee(company_id, proxy_id)
    if p['status'] != ACTIVE:
        raise BadRequestError('the proxy must be an active employee')
    today = npt_today()
    start = b.get('fromDate') or today.isoformat()
    end = b.get('toDate')
    if end and end < start:
        raise BadRequestError('the end date is before the start date')
    upper = date.fromisoformat(end) + timedelta(days=1) if end else None
    try:
        with transaction.atomic():
            created = EmployeeProxy.objects.create(company_id=company_id, employee_id=employee_id, proxy_employee_id=proxy_id,
                                                   scopes=list(dict.fromkeys(b['scopes'])), valid=DateRange(date.fromisoformat(start), upper),
                                                   added_by_id=user.id)
            audit('create', 'employee_proxy', actor_id=user.id, row_id=str(created.pk),
                  after={'employeeId': employee_id, 'proxyEmployeeId': proxy_id, 'scopes': b['scopes'], 'from': start, 'to': end})
    except IntegrityError as e:
        if 'employee_proxy_no_overlap' in str(e):
            raise ConflictError(f"{p['name_en']} can already file for this person on those dates") from None
        raise
    return {'proxy': next(x for x in list_proxies(user, employee_id)['proxies'] if x['id'] == str(created.pk))}


def remove_proxy(user: AuthUser, employee_id: str, proxy_row_id: str) -> None:
    """DELETE /people/:id/proxies/:proxyId: access stops at once. The row is marked removed, not deleted, so a request
    the proxy filed is still never put to them to decide."""
    _hr(user)
    company_id = company_id_of(user)
    employee_id = parse_uuid(str(employee_id))
    proxy_row_id = parse_uuid(str(proxy_row_id))
    today = npt_today()
    with transaction.atomic():
        row = (EmployeeProxy.objects.for_company(company_id).select_for_update()
               .filter(pk=proxy_row_id, employee_id=employee_id).values('id', 'valid', 'proxy_employee_id', 'removed_at').first())
        if not row:
            raise NotFoundError('proxy not found')
        v = row['valid']
        if row['removed_at'] or (v.upper is not None and v.upper <= today):
            raise ConflictError('this proxy has already ended')
        EmployeeProxy.objects.for_company(company_id).filter(pk=proxy_row_id).update(removed_at=Now(), removed_by_id=user.id)
        audit('update', 'employee_proxy', actor_id=user.id, row_id=str(proxy_row_id),
              before={'employeeId': employee_id, 'proxyEmployeeId': str(row['proxy_employee_id'])}, after={'removed': True})


def proxied(user: AuthUser) -> dict:
    """GET /me/proxied: the people the signed-in person may file requests for today, with what they may file."""
    if not user.employee_id:
        return {'people': []}
    company_id = company_id_of(user)
    today = npt_today()
    rows = (EmployeeProxy.objects.for_company(company_id)
            .filter(proxy_employee_id=user.employee_id, valid__contains=today, removed_at__isnull=True, employee__status=ACTIVE)
            .order_by('employee__name_en')
            .values('scopes', 'employee_id', name_en=F('employee__name_en'), emp_code=F('employee__emp_code'),
                    designation=F('employee__designation')))
    return {'people': [{'id': str(r.pop('employee_id')), **r, 'scopes': list(r['scopes'])} for r in rows]}


def files_for_anyone(company_id: str | None, employee_id: str | None) -> bool:
    """The employee is someone's named proxy today."""
    if not company_id or not employee_id:
        return False
    return (EmployeeProxy.objects.for_company(company_id)
            .filter(proxy_employee_id=employee_id, valid__contains=npt_today(), removed_at__isnull=True).exists())


def proxied_scopes(company_id: str, proxy_employee_id: str) -> dict[str, list[str]]:
    """{employee id: scopes} of the people someone files for today (My team's "People I file for")."""
    today = npt_today()
    return {str(e): list(s) for e, s in EmployeeProxy.objects.for_company(company_id)
            .filter(proxy_employee_id=proxy_employee_id, valid__contains=today, removed_at__isnull=True)
            .values_list('employee_id', 'scopes')}


# ---------------------------------------------------------------- the filer never decides it

_FILED = {'leave_request': 'LeaveRequest', 'regularisation_request': 'RegularisationRequest', 'ot_request': 'OtRequest'}


def _proxied_people(company_id: str, cache: dict | None) -> set[str]:
    """The employees who have (or had) a named proxy, in one query shared by every card of an inbox."""
    key = ('proxied-people', company_id)
    if cache is not None and key in cache:
        return cache[key]
    out = {str(e) for e in EmployeeProxy.objects.for_company(company_id).values_list('employee_id', flat=True).distinct()}
    if cache is not None:
        cache[key] = out
    return out


def _proxy_maker(object_type: str):
    def makers(inst: dict, cache: dict | None = None) -> set:
        """The account that filed the request as the employee's proxy: never asked to decide it (SEC-C-03). Only a
        request for someone with a proxy costs a query of its own."""
        from empora.db import models as m
        cid = str(inst['company_id'])
        if not inst.get('employee_id') or str(inst['employee_id']) not in _proxied_people(cid, cache):
            return set()
        model = getattr(m, _FILED[object_type])
        filer = (model.objects.for_company(cid)
                 .filter(pk=inst['object_id'], created_by__employee__proxy_for__employee_id=F('employee_id'))
                 .values_list('created_by_id', flat=True).first())
        return {str(filer)} if filer else set()
    makers.takes_cache = True
    return makers


def register() -> None:
    """Called from PeopleConfig.ready: requests filed by a proxy are never put to that proxy to decide."""
    from empora.workflow.services import register_makers
    for object_type in _FILED:
        register_makers(object_type, _proxy_maker(object_type))
