"""Children education allowance (docs/rigo-parity/08-payroll-setup.md PS-24; Rigo: Children Education Allowance Rules,
switched off at HKU).

One rule per company, off by default: an amount a month for each eligible child, up to a number of children. A child
is a son or daughter on the family record (the people education fee entries are for, PP-4); with "needs a fee entry"
on (the default), only children with an approved education fee entry for the fiscal year count, so the entries are the
employee's claims; with an age limit, only children under it on the period's last day (a child with no date of birth
does not count). Salary runs pay amount × eligible children on the rule's head (CHILD_EDU, made when the rule is
first saved; a taxable regular earning that HR may rename or reconfigure on Structures).

API: GET/PUT /payroll/child-education (the rule); GET /payroll/child-education/eligible?fy= (per employee, the
children counted and the monthly amount).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError
from empora.core.scoping import as_uuid
from empora.core.settings_store import get_setting, put_setting
from empora.core.validation import plain, validate
from empora.db.models import EducationFeeEntry, Employee, EmployeeFamily, SalaryComponent

from .education_fee import CHILDREN, current_fy, fy_label
from .serializers import CODE_RE, text

KEY = 'payroll.childEducation'
CODE = 'CHILD_EDU'
DEFAULT = {'enabled': False, 'componentCode': CODE, 'amountPerChild': '0.00', 'maxChildren': 2, 'maxAge': None,
           'needsFeeEntry': True}


class RuleIn(serializers.Serializer):
    enabled = serializers.BooleanField()
    componentCode = text(regex=CODE_RE, required=False)
    amountPerChild = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0'), coerce_to_string=True)
    maxChildren = serializers.IntegerField(min_value=1, max_value=10)
    maxAge = serializers.IntegerField(min_value=1, max_value=30, required=False, allow_null=True)
    needsFeeEntry = serializers.BooleanField(default=True)

    def validate(self, attrs):
        if attrs['enabled'] and D(attrs['amountPerChild']) <= 0:
            raise serializers.ValidationError('an amount per child is needed to switch the allowance on')
        return attrs


class EligibleQueryIn(serializers.Serializer):
    fy = serializers.IntegerField(min_value=2070, max_value=2200, required=False)


def _require(user: AuthUser) -> str:
    from .services import require_payroll
    require_payroll(user)
    return company_id_of(user)


def rule_of(company_id: str) -> dict:
    return {**DEFAULT, **(get_setting(company_id, KEY) or {})}


def get_rule(user: AuthUser) -> dict:
    return {'rule': rule_of(_require(user))}


@transaction.atomic
def put_rule(user: AuthUser, body: dict) -> dict:
    cid = _require(user)
    b = plain(validate(RuleIn, body))
    before = rule_of(cid)
    rule = {**before, **b, 'componentCode': b.get('componentCode') or before['componentCode']}
    rule['amountPerChild'] = to_fixed(D(rule['amountPerChild']), 2)
    code = rule['componentCode']
    head = SalaryComponent.objects.for_company(cid).filter(code=code).values('type', 'active').first()
    if head is None:
        SalaryComponent.objects.create(company_id=cid, code=code, name_en='Children education allowance',
                                       name_ne='बाल शिक्षा भत्ता', type=SalaryComponent.Type.EARNING, taxable=True,
                                       sort_order=45, prorate_service=False)
    elif head['type'] != SalaryComponent.Type.EARNING:
        raise BadRequestError(f'{code} is not an earning')
    put_setting(cid, KEY, rule, updated_by=user.id)
    audit('update', 'company_setting', actor_id=user.id, row_id=KEY, before=before, after=rule)
    return {'rule': rule}


# ---------------------------------------------------------------- who is paid

def _age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def eligible_children(company_id: str, rule: dict, employee_ids, fy: int, on: date) -> dict[str, list[dict]]:
    """{employee id: [{id, name}]} of the children who count, at most maxChildren each (eldest first)."""
    ids = [as_uuid(e) for e in employee_ids]
    kids = (EmployeeFamily.objects.for_company(company_id).filter(employee_id__in=ids, relation__in=CHILDREN)
            .order_by('employee_id', 'dob', 'sort', 'name').values('id', 'employee_id', 'name', 'dob'))
    with_entry: set[str] = set()
    if rule['needsFeeEntry']:
        with_entry = {str(f) for f in EducationFeeEntry.objects.for_company(company_id)
                      .filter(employee_id__in=ids, fiscal_year_start=fy, status=EducationFeeEntry.Status.APPROVED)
                      .values_list('family_id', flat=True)}
    out: dict[str, list[dict]] = {}
    for k in kids:
        if rule['needsFeeEntry'] and str(k['id']) not in with_entry:
            continue
        if rule.get('maxAge') and (k['dob'] is None or _age_on(k['dob'], on) >= int(rule['maxAge'])):
            continue
        got = out.setdefault(str(k['employee_id']), [])
        if len(got) < int(rule['maxChildren']):
            got.append({'id': str(k['id']), 'name': k['name']})
    return out


def run_lines(company_id: str, employee_ids, fy: int, on: date) -> dict[str, dict]:
    """The allowance a salary run pays: {employee id: {'code', 'amount', 'note'}}. Empty when the rule is off."""
    rule = rule_of(company_id)
    if not rule['enabled'] or D(rule['amountPerChild']) <= 0:
        return {}
    per = D(rule['amountPerChild'])
    out = {}
    for eid, kids in eligible_children(company_id, rule, employee_ids, fy, on).items():
        if kids:
            n = len(kids)
            out[eid] = {'code': rule['componentCode'], 'amount': to_fixed(per * n, 2),
                        'note': f"{n} {'child' if n == 1 else 'children'} × {to_fixed(per, 2)}"}
    return out


def head_def(company_id: str, code: str) -> dict | None:
    """The engine's definition of the allowance head, for employees whose structure does not carry it."""
    c = SalaryComponent.objects.for_company(company_id).filter(code=code, active=True).values().first()
    if not c:
        return None
    return {'code': c['code'], 'type': c['type'], 'nameEn': c['name_en'], 'nameNe': c['name_ne'], 'formula': None,
            'condition': c['condition'], 'dependsOnPaymentDays': c['depends_on_payment_days'], 'taxable': c['taxable'],
            'statutory': False, 'rounding': c['rounding'], 'sortOrder': c['sort_order'], 'taxTreatment': c['tax_treatment'],
            'taxOnPayment': c['tax_on_payment'], 'prorateService': c['prorate_service']}


def eligible(user: AuthUser, query: dict) -> dict:
    cid = _require(user)
    q = plain(validate(EligibleQueryIn, query))
    fy = q.get('fy') or current_fy()
    rule = rule_of(cid)
    emps = list(Employee.objects.for_company(cid).filter(status='active').order_by('emp_code')
                .values('id', 'emp_code', 'name_en'))
    on = npt_today()
    kids = eligible_children(cid, rule, [e['id'] for e in emps], fy, on)
    per = D(rule['amountPerChild'])
    rows = [{'employeeId': str(e['id']), 'empCode': e['emp_code'], 'name': e['name_en'],
             'children': [k['name'] for k in kids[str(e['id'])]], 'count': len(kids[str(e['id'])]),
             'monthly': to_fixed(per * len(kids[str(e['id'])]), 2) if rule['enabled'] else '0.00'}
            for e in emps if kids.get(str(e['id']))]
    return {'rule': rule, 'fy': fy, 'fyLabel': fy_label(fy), 'rows': rows,
            'total': to_fixed(sum((D(r['monthly']) for r in rows), D(0)), 2)}
