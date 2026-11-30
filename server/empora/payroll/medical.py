"""Medical tax credit register (PR-21), as Rigo's Medical Tax Credit and Medical Tax Credit Details have it.

Each approved medical expense is recorded with its date, amount and document. In a fiscal year the credit is the
credit rate (15%) of the year's expenses plus the unused credit brought in from the year before; the usable part is the
smallest of that, the cap of the rule in force and the year's tax (Sec 51). What is left over carries forward and is the
next year's opening balance, unless HR records that year's opening (the balance at go-live, or a correction).

A run uses the register in place of the declared medical cost once the employee has an expense in the year; the
declared figure is kept for everyone else.
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, fiscal_year, fiscal_year_of
from engines.payroll.numeric import D, dmin, max0, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import IsoDateField, validate
from empora.db.models import Employee, MedicalCreditOpening, MedicalExpense, PayrollRun, Payslip

from .rules import resolve_rules
from .serializers import amount, fiscal_year as fy_field

# How many years back an opening balance is worked out from carry-forwards before one recorded by HR is needed.
CARRY_YEARS = 6


class MedicalExpenseIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    date = IsoDateField()
    amount = amount()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
    fileId = serializers.UUIDField(required=False, allow_null=True)

    def validate_amount(self, v):
        if D(v) <= 0:
            raise serializers.ValidationError('must be more than 0')
        return v


class MedicalExpensePatchIn(serializers.Serializer):
    date = IsoDateField(required=False)
    amount = amount(required=False)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)

    def validate_amount(self, v):
        if D(v) <= 0:
            raise serializers.ValidationError('must be more than 0')
        return v


class MedicalQueryIn(serializers.Serializer):
    fy = fy_field()
    employeeId = serializers.UUIDField(required=False)


class MedicalOpeningIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    fiscalYearStart = fy_field()
    balance = amount()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)


def _require(user: AuthUser) -> None:
    from .compliance import _require_hr
    _require_hr(user)


def _fy_of(date_ad: str) -> int:
    return fiscal_year_of(ad_to_bs(str(date_ad))).start_year


def _employee(company_id: str, employee_id) -> dict:
    e = Employee.objects.for_company(company_id).filter(pk=as_uuid(str(employee_id))).values('id', 'emp_code', 'name_en').first()
    if not e:
        raise NotFoundError('employee not found')
    return e


def _row(r: dict) -> dict:
    return {'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r['employee__emp_code'], 'name': r['employee__name_en'],
            'fiscalYearStart': r['fiscal_year_start'], 'date': r['expense_date'].isoformat(), 'amount': to_fixed(r['amount'], 2),
            'note': r['note'], 'fileId': str(r['file_id']) if r['file_id'] else None}


_FIELDS = ('id', 'employee_id', 'employee__emp_code', 'employee__name_en', 'fiscal_year_start', 'expense_date', 'amount', 'note', 'file_id')


def list_expenses(user: AuthUser, query: dict) -> dict:
    _require(user)
    q = validate(MedicalQueryIn, query)
    cid = company_id_of(user)
    rows = MedicalExpense.objects.for_company(cid).filter(fiscal_year_start=q['fy'])
    if q.get('employeeId'):
        rows = rows.filter(employee_id=q['employeeId'])
    out = [_row(r) for r in rows.order_by('employee__emp_code', 'expense_date', 'id').values(*_FIELDS)]
    credit = credit_for(cid, str(q['employeeId']), q['fy']) if q.get('employeeId') else None
    return {'expenses': out, 'total': to_fixed(sum((D(r['amount']) for r in out), Decimal(0)), 2), 'credit': credit}


@transaction.atomic
def add_expense(user: AuthUser, body: dict) -> dict:
    from empora.files.store import attach_file
    _require(user)
    b = validate(MedicalExpenseIn, body)
    cid = company_id_of(user)
    emp = _employee(cid, b['employeeId'])
    row = MedicalExpense.objects.create(company_id=cid, employee_id=emp['id'], fiscal_year_start=_fy_of(b['date']), expense_date=b['date'],
                                        amount=b['amount'], note=(b.get('note') or '').strip() or None, file_id=b.get('fileId'),
                                        created_by=user.id)
    if b.get('fileId'):
        attach_file(company_id=cid, file_id=str(b['fileId']), user_id=user.id, purpose='tax_proof', attached_to=f'medical_expense:{row.id}')
    audit('create', 'medical_expense', actor_id=user.id, row_id=str(row.id),
          after={'employeeId': str(emp['id']), 'date': str(b['date']), 'amount': str(b['amount'])})
    return {'id': str(row.id), 'fiscalYearStart': row.fiscal_year_start}


@transaction.atomic
def update_expense(user: AuthUser, id_: str, body: dict) -> dict:
    _require(user)
    b = validate(MedicalExpensePatchIn, body)
    cid = company_id_of(user)
    found = MedicalExpense.objects.for_company(cid).filter(pk=as_uuid(id_))
    cur = found.values('expense_date', 'amount', 'note').first()
    if not cur:
        raise NotFoundError('medical expense not found')
    changes = {}
    if b.get('date'):
        changes.update(expense_date=b['date'], fiscal_year_start=_fy_of(b['date']))
    if b.get('amount') is not None:
        changes['amount'] = b['amount']
    if 'note' in b:
        changes['note'] = (b.get('note') or '').strip() or None
    if changes:
        found.update(**changes)
    audit('update', 'medical_expense', actor_id=user.id, row_id=str(id_),
          before={'date': str(cur['expense_date']), 'amount': str(cur['amount'])}, after={k: str(v) for k, v in changes.items()})
    return {'ok': True}


@transaction.atomic
def delete_expense(user: AuthUser, id_: str) -> dict:
    _require(user)
    cid = company_id_of(user)
    found = MedicalExpense.objects.for_company(cid).filter(pk=as_uuid(id_))
    cur = found.values('employee_id', 'expense_date', 'amount').first()
    if not cur:
        raise NotFoundError('medical expense not found')
    found.delete()
    audit('delete', 'medical_expense', actor_id=user.id, row_id=str(id_),
          before={'employeeId': str(cur['employee_id']), 'date': str(cur['expense_date']), 'amount': str(cur['amount'])})
    return {'ok': True}


@transaction.atomic
def set_opening(user: AuthUser, body: dict) -> dict:
    """The unused credit an employee brings into a year (the go-live balance, or a correction of the carry-forward)."""
    _require(user)
    b = validate(MedicalOpeningIn, body)
    cid = company_id_of(user)
    emp = _employee(cid, b['employeeId'])
    MedicalCreditOpening.objects.for_company(cid).update_or_create(
        employee_id=emp['id'], fiscal_year_start=b['fiscalYearStart'],
        defaults={'company_id': cid, 'balance': b['balance'], 'note': (b.get('note') or '').strip() or None, 'updated_by': user.id,
                  'updated_at': Now()})
    audit('upsert', 'medical_credit_opening', actor_id=user.id, row_id=str(emp['id']),
          after={'fiscalYearStart': b['fiscalYearStart'], 'balance': str(b['balance'])})
    return {'ok': True}


# ---------------------------------------------------------------- the credit

def expenses_total(company_id: str, employee_id: str, fy: int) -> tuple[Decimal, int]:
    """The year's recorded expenses and how many there are."""
    r = (MedicalExpense.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy)
         .aggregate(total=Sum('amount'), n=Count('id')))
    return D(r['total'] or 0), int(r['n'] or 0)


def _rule(fy: int) -> tuple[Decimal, Decimal]:
    """The credit rate and cap of the tax.deductions rule in force at the year's end."""
    rules, _ = resolve_rules(fiscal_year(fy).end_ad)
    d = rules.get('tax.deductions') or {}
    return D(d.get('medicalCreditRate') or '0.15'), D(d.get('medicalCreditCap') or '1500')


def _year_tax(company_id: str, employee_id: str, fy: int) -> Decimal | None:
    """The year's tax before the medical credit, from the latest regular payslip of the year (locked first), or None."""
    f = fiscal_year(fy)
    slips = (Payslip.objects.for_company(company_id)
             .filter(employee_id=employee_id, run__run_type=PayrollRun.RunType.REGULAR,
                     run__period__start_ad__gte=f.start_ad, run__period__start_ad__lte=f.end_ad)
             .exclude(run__locked_at__isnull=True)
             .order_by('-run__period__start_ad', '-run__locked_at').values_list('inputs_snapshot__result__tax', flat=True))
    tax = next((t for t in slips if t), None)
    if not tax or tax.get('grossTax') is None:
        return None
    return max0(D(tax['grossTax']) - D(tax.get('femaleRebate') or 0))


def _first_year(company_id: str, employee_id: str) -> int | None:
    """The first fiscal year with an expense or a recorded balance: nothing carries in from before it."""
    years = [MedicalExpense.objects.for_company(company_id).filter(employee_id=employee_id)
             .order_by('fiscal_year_start').values_list('fiscal_year_start', flat=True).first(),
             MedicalCreditOpening.objects.for_company(company_id).filter(employee_id=employee_id)
             .order_by('fiscal_year_start').values_list('fiscal_year_start', flat=True).first()]
    return min((y for y in years if y is not None), default=None)


def credit_for(company_id: str, employee_id: str, fy: int, _depth: int = 0, _first: int | None = None) -> dict:
    """The year's medical credit: opening balance, the expenses and their credit, what is usable and what carries on."""
    if _depth == 0:
        _first = _first_year(company_id, employee_id)
    stored = (MedicalCreditOpening.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy)
              .values_list('balance', flat=True).first())
    if stored is not None:
        opening, source = D(stored), 'recorded'
    elif _first is not None and _first < fy and _depth < CARRY_YEARS:
        prev = credit_for(company_id, employee_id, fy - 1, _depth + 1, _first)
        opening, source = D(prev['carryForward']), 'carried'
    else:
        opening, source = Decimal(0), 'none'
    spent, count = expenses_total(company_id, employee_id, fy)
    rate, cap = _rule(fy)
    this_year = spent * rate
    available = opening + this_year
    tax = _year_tax(company_id, employee_id, fy) if available > 0 else None
    usable = dmin(available, cap) if tax is None else dmin(available, cap, tax)
    return {'fiscalYearStart': fy, 'opening': to_fixed(opening, 2), 'openingSource': source, 'expenses': to_fixed(spent, 2),
            'count': count, 'rate': to_fixed(rate, 4), 'creditThisYear': to_fixed(this_year, 2), 'available': to_fixed(available, 2),
            'cap': to_fixed(cap, 2), 'tax': None if tax is None else to_fixed(tax, 2), 'usable': to_fixed(usable, 2),
            'carryForward': to_fixed(max0(available - usable), 2)}


def engine_declaration(company_id: str, employee_id: str, fy: int) -> dict:
    """What a run passes the engine: the recorded expenses in place of the declared medical cost once there are any,
    and the credit brought in from the year before. Empty when the employee has neither (the declaration stands)."""
    spent, count = expenses_total(company_id, employee_id, fy)
    stored = (MedicalCreditOpening.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start=fy)
              .values_list('balance', flat=True).first())
    if stored is not None:
        opening = D(stored)
    elif MedicalExpense.objects.for_company(company_id).filter(employee_id=employee_id, fiscal_year_start__lt=fy,
                                                              fiscal_year_start__gte=fy - CARRY_YEARS).exists():
        opening = D(credit_for(company_id, employee_id, fy - 1)['carryForward'])
    else:
        opening = Decimal(0)
    out: dict = {}
    if count:
        out['medicalCost'] = to_fixed(spent, 2)
    if opening > 0:
        out['medicalCreditOpening'] = to_fixed(opening, 2)
    return out


def report(user: AuthUser, query: dict) -> dict:
    """Rigo's Medical Tax Credit Details for a year: everyone with an expense or a balance brought in."""
    _require(user)
    q = validate(MedicalQueryIn, query)
    cid = company_id_of(user)
    fy = q['fy']
    ids = set(MedicalExpense.objects.for_company(cid).filter(fiscal_year_start__gte=fy - CARRY_YEARS, fiscal_year_start__lte=fy)
              .values_list('employee_id', flat=True))
    ids |= set(MedicalCreditOpening.objects.for_company(cid).filter(fiscal_year_start__gte=fy - CARRY_YEARS, fiscal_year_start__lte=fy)
               .values_list('employee_id', flat=True))
    if q.get('employeeId'):
        ids &= {as_uuid(str(q['employeeId']))}
    emps = Employee.objects.for_company(cid).filter(pk__in=ids).order_by('emp_code').values('id', 'emp_code', 'name_en')
    rows = []
    for e in emps:
        c = credit_for(cid, str(e['id']), fy)
        if D(c['available']) > 0 or c['count']:
            rows.append({'employeeId': str(e['id']), 'empCode': e['emp_code'], 'name': e['name_en'], **c})
    return {'fiscalYearStart': fy, 'rows': rows}
