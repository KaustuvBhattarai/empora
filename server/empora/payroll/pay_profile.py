"""
Accounts & Tax of an employee as Rigo holds them (docs/rigo-parity/08-payroll-setup.md PS-13; Rigo: Employee Profile >
Accounts & Tax). Every field Rigo shows is kept as Rigo shows it, odd values included: CIT "Enabled" while the employee
has no CIT declaration, and Yes/No flags never set stay blank (None), apart from an explicit No.

What pay does with them:
- Tax paid as (single or couple) is the tax band; blank follows the employee's marital status.
- Pay through cash or cheque: no bank account needed (pre-flight does not stop for one).
- Do not calculate salary = Yes: left out of pay runs, and pre-flight lists them.
- Fixed tax rate, Local employee, Do not calculate tax, Income from other sources, Gratuity number and the CIT, SSF and
  PF enrolment flags are held for the record (the tax engine's own rules decide tax).

GET/PUT /api/v1/payroll/employees/:id/accounts-tax. Every read is scoped to the company.
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.crypto import field_cipher
from empora.core.errors import NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import Employee, EmployeePayProfile

Profile = EmployeePayProfile
FLAGS = ('local_employee', 'no_tax', 'no_salary', 'other_income', 'cit_enabled', 'ssf_enabled', 'pf_enabled')
# API name -> column.
FIELDS = {'taxPaidAs': 'tax_status', 'payThrough': 'pay_through', 'fixedTaxRate': 'fixed_tax_rate',
          'localEmployee': 'local_employee', 'doNotCalculateTax': 'no_tax', 'doNotCalculateSalary': 'no_salary',
          'incomeFromOtherSources': 'other_income', 'gratuityNo': 'gratuity_no', 'citEnabled': 'cit_enabled',
          'ssfEnabled': 'ssf_enabled', 'pfEnabled': 'pf_enabled', 'additionalBank': 'bank2_code',
          'additionalBankBranch': 'bank2_branch'}


class AccountsTaxIn(serializers.Serializer):
    taxPaidAs = serializers.ChoiceField(('single', 'couple'), allow_null=True, required=False)
    payThrough = serializers.ChoiceField(('bank', 'cash', 'cheque'), allow_null=True, required=False)
    fixedTaxRate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, allow_null=True, required=False)
    localEmployee = serializers.BooleanField(allow_null=True, required=False)
    doNotCalculateTax = serializers.BooleanField(allow_null=True, required=False)
    doNotCalculateSalary = serializers.BooleanField(allow_null=True, required=False)
    incomeFromOtherSources = serializers.BooleanField(allow_null=True, required=False)
    gratuityNo = serializers.CharField(max_length=60, allow_null=True, allow_blank=True, required=False)
    citEnabled = serializers.BooleanField(allow_null=True, required=False)
    ssfEnabled = serializers.BooleanField(allow_null=True, required=False)
    pfEnabled = serializers.BooleanField(allow_null=True, required=False)
    additionalBank = serializers.CharField(max_length=120, allow_null=True, allow_blank=True, required=False)
    additionalBankBranch = serializers.CharField(max_length=120, allow_null=True, allow_blank=True, required=False)
    # Write only: the full number is encrypted; reads show its last four digits.
    additionalAccount = serializers.RegexField(r'^[0-9A-Za-z-]{4,34}$', allow_null=True, allow_blank=True, required=False)


def _employee(company_id: str, employee_id: str) -> dict:
    e = (Employee.objects.for_company(company_id).filter(pk=employee_id)
         .values('id', 'marital_status', 'is_resident', 'remote_area_class', 'disability', 'regime', 'ssf_id', 'pf_id', 'cit_id',
                 'bank_code', 'bank_branch', 'bank_account_last4').first())
    if not e:
        raise NotFoundError('employee not found')
    return e


def get(company_id: str, employee_id: str) -> dict:
    """The Accounts & Tax page: the employee's own pay fields and the Rigo fields beside them."""
    e = _employee(company_id, employee_id)
    p = Profile.objects.for_company(company_id).filter(employee_id=employee_id).values().first() or {}
    out = {api: p.get(col) for api, col in FIELDS.items()}
    if out['fixedTaxRate'] is not None:
        out['fixedTaxRate'] = str(out['fixedTaxRate'])
    out['additionalAccount'] = f"****{p['bank2_account_last4']}" if p.get('bank2_account_last4') else None
    out['taxPaidAsEffective'] = p.get('tax_status') or e['marital_status']
    out['employee'] = {'residentialStatus': 'resident' if e['is_resident'] else 'non_resident', 'remoteArea': e['remote_area_class'],
                       'handicapped': e['disability'], 'regime': e['regime'], 'ssfNo': e['ssf_id'], 'pfNo': e['pf_id'],
                       'citNo': e['cit_id'], 'bank': e['bank_code'], 'bankBranch': e['bank_branch'],
                       'account': f"****{e['bank_account_last4']}" if e['bank_account_last4'] else None}
    return out


def save(company_id: str, employee_id: str, body: dict, actor_id: str) -> dict:
    """Store the fields sent; a field left out keeps its value, null makes it blank."""
    _employee(company_id, employee_id)
    b = plain(validate(AccountsTaxIn, body))
    values = {FIELDS[k]: (v or None) if isinstance(v, str) else v for k, v in b.items() if k in FIELDS}
    if 'fixed_tax_rate' in values and values['fixed_tax_rate'] is not None:
        values['fixed_tax_rate'] = Decimal(str(values['fixed_tax_rate']))
    if 'additionalAccount' in b:
        acct = (b['additionalAccount'] or '').strip()
        values['bank2_account_enc'] = field_cipher().encrypt(acct, f'employee:{employee_id}:bank2') if acct else None
        values['bank2_account_last4'] = acct[-4:] if acct else None
    with transaction.atomic():
        before = Profile.objects.for_company(company_id).filter(employee_id=employee_id).values(*FIELDS.values()).first()
        if before is None:
            Profile.objects.create(employee_id=employee_id, company_id=company_id, updated_by_id=actor_id, **values)
        else:
            Profile.objects.for_company(company_id).filter(employee_id=employee_id).update(**values, updated_by_id=actor_id,
                                                                                         updated_at=Now())
        audit('update', 'employee_pay_profile', actor_id=actor_id, row_id=employee_id,
              before={k: str(v) for k, v in (before or {}).items() if v is not None},
              after={k: ('****' if k == 'bank2_account_enc' else str(v)) for k, v in values.items() if k != 'bank2_account_last4'})
    return get(company_id, employee_id)


# ---------------------------------------------------------------- used by pay runs

def of(company_id: str, ids) -> dict[str, dict]:
    """{employee id: {tax_status, pay_through, no_salary}} for those with a row."""
    rows = (Profile.objects.for_company(company_id).filter(employee_id__in=list(ids))
            .values_list('employee_id', 'tax_status', 'pay_through', 'no_salary'))
    return {str(e): {'tax_status': t, 'pay_through': p, 'no_salary': n} for e, t, p, n in rows}


def no_salary(company_id: str, ids) -> set[str]:
    """Employees with Do not calculate salary = Yes."""
    return {str(e) for e in Profile.objects.for_company(company_id).filter(employee_id__in=list(ids), no_salary=True)
            .values_list('employee_id', flat=True)}


def not_by_bank(company_id: str, ids) -> set[str]:
    """Employees paid in cash or by cheque (no bank account needed)."""
    return {str(e) for e in Profile.objects.for_company(company_id).filter(employee_id__in=list(ids), pay_through__in=('cash', 'cheque'))
            .values_list('employee_id', flat=True)}


def tax_status(company_id: str, ids) -> dict[str, str]:
    """{employee id: 'single' | 'couple'} where Tax paid as is set."""
    return {str(e): t for e, t in Profile.objects.for_company(company_id).filter(employee_id__in=list(ids), tax_status__isnull=False)
            .values_list('employee_id', 'tax_status')}
