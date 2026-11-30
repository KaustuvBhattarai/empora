"""
One definition of a complete employee record (docs/rigo-parity/03-core-hr-reports.md RP-11, D5), used by the Record
completeness report (RigoHR's Employee Personal Records) and by Know Your Employee, so both give a person the same
percent.

Each check is a yes/no on the employee row, built as a database expression so a report can show it as a column and
filter by it ("missing citizenship"). The counted checks make the percent; the others (RigoHR's optional columns:
grandfather, national ID, passport, driving licence, nominee, and HR's own job fields) can be shown and filtered but
do not lower it. Each counted check belongs to the profile section where the employee fills it in, which is what Know
Your Employee lists as missing.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Callable

from django.db.models import BooleanField, Exists, ExpressionWrapper, OuterRef, Q, QuerySet, TextField, Value
from django.db.models.fields.json import KT
from django.db.models.functions import Coalesce
from django.db.models.lookups import Exact

from empora.db.models import (Employee, EmployeeAssignment, EmployeeEducation, EmployeeEmergencyContact, EmployeeFamily)


def _flag(q: Q) -> ExpressionWrapper:
    return ExpressionWrapper(q, output_field=BooleanField())


def _set(col: str) -> Callable:
    return lambda cid, on: _flag(Q(**{f'{col}__isnull': False}))


def _text(col: str) -> Callable:
    return lambda cid, on: _flag(Q(**{f'{col}__isnull': False}) & ~Q(**{col: ''}))


def _has(model, **filters) -> Callable:
    return lambda cid, on: Exists(model.objects.for_company(cid).filter(employee=OuterRef('pk'), **filters))


def _placed(**filters) -> Callable:
    """The placement on the day has this set (a department, a manager)."""
    return lambda cid, on: Exists(EmployeeAssignment.objects.for_company(cid)
                                  .filter(employee=OuterRef('pk'), valid__contains=on, **filters))


def _address(cid, on):
    return _flag(~Q(Exact(Coalesce(KT('permanent_address__district'), Value(''), output_field=TextField()), Value(''))))


def _phone(cid, on):
    return _flag((Q(phone__isnull=False) & ~Q(phone='')) | (Q(personal_phone__isnull=False) & ~Q(personal_phone='')))


def _ssf(cid, on):
    """An SSF member needs an SSF ID; anyone else passes."""
    return _flag(~Q(regime=Employee.Regime.SSF) | (Q(ssf_id__isnull=False) & ~Q(ssf_id='')))


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    section: str                                  # where it is filled in ('job' is HR's: not a profile section)
    build: Callable                               # (company_id, on) -> a boolean expression on Employee
    counted: bool = True


#: In RigoHR's order of record types: personal information, family, health, identification, education; then ours.
CHECKS: tuple[Check, ...] = (
    Check('dob', 'Date of birth', 'personal', _set('dob')),
    Check('gender', 'Gender', 'personal', _set('gender')),
    Check('marital_status', 'Marital status', 'personal', _set('marital_status')),
    Check('blood_group', 'Blood group', 'personal', _set('blood_group')),
    Check('phone', 'Phone', 'contact', _phone),
    Check('personal_email', 'Personal email', 'contact', _text('personal_email')),
    Check('address', 'Permanent address', 'contact', _address),
    Check('father', 'Father', 'family', _has(EmployeeFamily, relation='father')),
    Check('mother', 'Mother', 'family', _has(EmployeeFamily, relation='mother')),
    Check('grandfather', 'Grandfather', 'family', _has(EmployeeFamily, relation='grandfather'), counted=False),
    Check('nominee', 'Nominee', 'family', _has(EmployeeFamily, is_nominee=True), counted=False),
    Check('emergency', 'Emergency contact', 'emergency', _has(EmployeeEmergencyContact)),
    Check('citizenship', 'Citizenship', 'ids', _set('citizenship_no_enc')),
    Check('pan', 'PAN', 'ids', _set('pan_enc')),
    Check('ssf_id', 'SSF ID', 'ids', _ssf),
    Check('national_id', 'National ID', 'ids', _set('national_id_enc'), counted=False),
    Check('passport', 'Passport', 'ids', _set('passport_no_enc'), counted=False),
    Check('licence', 'Driving licence', 'ids', _set('licence_no_enc'), counted=False),
    Check('bank', 'Bank account', 'bank', _set('bank_account_enc')),
    Check('education', 'Education', 'education', _has(EmployeeEducation)),
    Check('photo', 'Photo', 'photo', _set('avatar_file')),
    Check('designation', 'Designation', 'job', _text('designation'), counted=False),
    Check('department', 'Department', 'job', _placed(org_unit__isnull=False), counted=False),
    Check('manager', 'Manager', 'job', _placed(manager__isnull=False), counted=False),
)
BY_KEY = {c.key: c for c in CHECKS}
COUNTED = tuple(c for c in CHECKS if c.counted)
#: The profile sections in Know Your Employee's order.
SECTIONS = ('personal', 'contact', 'emergency', 'family', 'education', 'ids', 'bank', 'photo')


def annotate(qs: QuerySet, company_id: str, on: date) -> QuerySet:
    """Employees with each check as `chk_<key>` (a boolean)."""
    return qs.annotate(**{f'chk_{c.key}': c.build(company_id, on) for c in CHECKS})


def missing_filter(qs: QuerySet, keys) -> QuerySet:
    """Only the people missing every one of these checks (on a queryset from annotate)."""
    return qs.filter(**{f'chk_{k}': False for k in keys})


def values() -> list[str]:
    return [f'chk_{c.key}' for c in CHECKS]


def flags(row: dict) -> dict[str, bool]:
    return {c.key: bool(row[f'chk_{c.key}']) for c in CHECKS}


def percent(f: dict[str, bool]) -> int:
    """The share of the counted checks present, rounded half up."""
    return math.floor(sum(1 for c in COUNTED if f[c.key]) / len(COUNTED) * 100 + 0.5)


def missing(f: dict[str, bool], counted_only: bool = True) -> list[Check]:
    return [c for c in (COUNTED if counted_only else CHECKS) if not f[c.key]]


def missing_sections(f: dict[str, bool]) -> list[str]:
    """The profile sections with a counted check missing, in Know Your Employee's order."""
    gaps = {c.section for c in missing(f)}
    return [s for s in SECTIONS if s in gaps]
