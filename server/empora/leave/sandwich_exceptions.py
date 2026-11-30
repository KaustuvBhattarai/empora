"""
Sandwich leave exceptions (docs/rigo-parity/05-leave.md LV-1), as RigoHR's Leave & Time › Sandwich Leave Exception:
"the system ignores sandwich leave policy for that date and selected employee(s) can request leave without policy
restriction". HR adds a date range for every employee or for one, with a required note; the day count of a new or
edited request then never charges a day off inside it (leave/sandwich.py `exception_dates`). Requests decided before
keep their days. Every change is audited.

    GET    /leave/sandwich-exceptions?from&to&employeeId    the list, newest dates first
    POST   /leave/sandwich-exceptions                        {employeeId|null, from, to, note}
    DELETE /leave/sandwich-exceptions/<id>
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import F, Q

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import plain, validate
from empora.db.models import Employee, LeaveSandwichException

from .serializers import SandwichExceptionIn, SandwichExceptionQueryIn

#: The longest range one exception may cover (a year).
MAX_DAYS = 366


def _row(r: dict) -> dict:
    return {'id': str(r['id']), 'appliesTo': 'employee' if r['employee_id'] else 'all',
            'employeeId': str(r['employee_id']) if r['employee_id'] else None, 'empCode': r['emp_code'], 'nameEn': r['name_en'],
            'from': r['from_date'].isoformat(), 'to': r['to_date'].isoformat(), 'note': r['note'],
            'enteredBy': r['entered_by'], 'createdAt': r['created_at'].isoformat()}


def _values(qs):
    return qs.values('id', 'employee_id', 'from_date', 'to_date', 'note', 'created_at', emp_code=F('employee__emp_code'),
                     name_en=F('employee__name_en'), entered_by=F('created_by__name'))


def list_exceptions(user: AuthUser, query: dict) -> dict:
    """The company's exceptions overlapping [from, to] (either may be left out), for one person (theirs and everyone's)
    or all: {'exceptions': [...]}."""
    q = plain(validate(SandwichExceptionQueryIn, query))
    qs = LeaveSandwichException.objects.for_company(user.company_id)
    if q.get('from'):
        qs = qs.filter(to_date__gte=date.fromisoformat(q['from']))
    if q.get('to'):
        qs = qs.filter(from_date__lte=date.fromisoformat(q['to']))
    if q.get('employeeId'):
        qs = qs.filter(Q(employee__isnull=True) | Q(employee_id=q['employeeId']))
    return {'exceptions': [_row(r) for r in _values(qs.order_by('-from_date', '-created_at'))[:1000]]}


def create_exception(user: AuthUser, body: dict) -> dict:
    """Add an exception for every employee (no employeeId) or for one. {'id'}"""
    b = plain(validate(SandwichExceptionIn, body or {}))
    first, last = date.fromisoformat(b['from']), date.fromisoformat(b['to'])
    if first > last:
        raise BadRequestError('the end date must be on or after the start date')
    if (last - first).days + 1 > MAX_DAYS:
        raise BadRequestError(f'an exception can cover at most {MAX_DAYS} days')
    note = b['note'].strip()
    if not note:
        raise BadRequestError('note is required')
    emp_id = b.get('employeeId')
    if emp_id and not Employee.objects.for_company(user.company_id).filter(pk=emp_id).exists():
        raise NotFoundError('employee not found')
    with transaction.atomic():
        row = LeaveSandwichException.objects.create(company_id=user.company_id, employee_id=emp_id, from_date=first,
                                                    to_date=last, note=note, created_by_id=user.id)
        audit('create', 'leave_sandwich_exception', actor_id=user.id, row_id=str(row.pk),
              after={'employeeId': emp_id, 'from': b['from'], 'to': b['to'], 'note': note})
    return {'id': str(row.pk)}


def delete_exception(user: AuthUser, exception_id: str) -> None:
    with transaction.atomic():
        qs = LeaveSandwichException.objects.for_company(user.company_id).filter(pk=as_uuid(exception_id))
        r = _values(qs.select_for_update(of=('self',))).first()
        if not r:
            raise NotFoundError('exception not found')
        qs.delete()
        audit('delete', 'leave_sandwich_exception', actor_id=user.id, row_id=str(r['id']), before=_row(r))
