"""
Finding an account from what a person types to identify themselves: their e-mail address, their employee code
(docs/industrial-baseline.md §5) or their mobile number (AD-7, Rigo's phone sign-in). The one place that does this, for sign-in by employee code and for account
recovery.

An employee code is unique only within a company, so a code that names people in several companies (a group install)
finds nobody unless the company code is given too. Codes and company codes are matched without regard to case and
surrounding spaces. An employee's account is the one whose home employee record it is (app_user.employee_id) or,
failing that, the one with an active membership for it in that company (company_membership.employee_id).

Callers must answer the same way whether an account was found or not (no account enumeration): this module only
returns the account or None, and says nothing about why.

A mobile number is tried only when no employee code matched: the digits of the employee's work mobile, else their
phone, compared on the last ten digits (so +977 98XXXXXXXX and 98XXXXXXXX are the same number). A number held by
more than one employee finds nobody.

Public interface:
- is_email(identifier) -> bool
- normalise(identifier) -> str
- find_account(identifier, company_code=None) -> AppUser | None   (with company__group and employee loaded)
- account_for_employee(employee_id) -> AppUser | None
"""
from __future__ import annotations

import re

from django.db.models import F, Func, TextField, Value
from django.db.models.functions import Coalesce, Lower, NullIf, Right

PHONE_DIGITS = 10
_PHONE_TEXT = re.compile(r'\+?[0-9][0-9 ()-]{6,24}')


def _models():
    from empora.db import models
    return models


def is_email(identifier: str) -> bool:
    return '@' in (identifier or '')


def normalise(identifier: str) -> str:
    return (identifier or '').strip().lower()


def _accounts():
    return _models().AppUser.objects.select_related('company__group', 'employee')


def account_for_employee(employee_id) -> object | None:
    """The account an employee record belongs to: as its home record, else through a membership."""
    m = _models()
    u = _accounts().filter(employee_id=employee_id).first()
    if u:
        return u
    user_id = (m.CompanyMembership.objects.filter(employee_id=employee_id, status=m.CompanyMembership.Status.ACTIVE)
               .values_list('user_id', flat=True).first())
    return _accounts().filter(pk=user_id).first() if user_id else None


def find_account(identifier: str, company_code: str | None = None):
    """The account an e-mail address or employee code names, or None (unknown, or a code that names several)."""
    m = _models()
    ident = normalise(identifier)
    if not ident:
        return None
    if is_email(ident):
        return _accounts().filter(email=Lower(Value(ident))).first()
    people = m.Employee.objects.filter(emp_code__iexact=ident)
    if company_code and company_code.strip():
        people = people.filter(company__code__iexact=company_code.strip())
    found = _accounts_of(people.values_list('id', flat=True)[:10])
    if not found:
        found = _accounts_of(_by_phone(ident, company_code))
    return next(iter(found.values())) if len(found) == 1 else None


def _accounts_of(employee_ids) -> dict:
    found = {}
    for eid in employee_ids:
        u = account_for_employee(eid)
        if u is not None:
            found[u.pk] = u
    return found


def phone_key(text: str | None) -> str | None:
    """The last ten digits of a phone number as typed, or None when it is not one."""
    t = (text or '').strip()
    if not _PHONE_TEXT.fullmatch(t):
        return None
    digits = re.sub(r'\D', '', t)
    return digits[-PHONE_DIGITS:] if len(digits) >= 9 else None


def _digits(field: str):
    return NullIf(Func(Coalesce(F(field), Value('')), Value(r'\D'), Value(''), Value('g'), function='regexp_replace',
                       output_field=TextField()), Value(''))


def _by_phone(ident: str, company_code: str | None) -> list:
    """Employees whose work mobile (else phone) is this number: at most a few, so a shared number finds nobody."""
    key = phone_key(ident)
    if key is None:
        return []
    m = _models()
    people = m.Employee.objects.filter(status=m.Employee.Status.ACTIVE)
    if company_code and company_code.strip():
        people = people.filter(company__code__iexact=company_code.strip())
    people = people.annotate(mobile=Right(Coalesce(_digits('work_mobile'), _digits('phone')), PHONE_DIGITS))
    return list(people.filter(mobile=key).values_list('id', flat=True)[:10])
