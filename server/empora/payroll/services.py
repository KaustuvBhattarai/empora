"""
Payroll services, one function per route of payroll/routes.ts: (user, body or query, path params) -> the TS response
body. Access rules, validation messages, company scoping (always the ACTIVE company) and audit entries follow the TS
routes. The JSON API (api.py) and the pages (views.py) both call these; the run engine is in runs.py.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, localcontext

from django.db import transaction
from django.db.models import BooleanField, ExpressionWrapper, F, Max, OuterRef, Prefetch, Q, Value
from django.db.models.functions import Coalesce, Now

from engines.bs_calendar import BsRangeError, ad_to_bs
from engines.payroll import formula_references, validate_formula
from engines.payroll.numeric import ENGINE_CONTEXT, D, ceil, to_fixed
from engines.payroll.tax import sst_part
from engines.payroll.compute import BUILTIN, ONE_OFF, ONE_TIME_BUILTIN

from empora.core.audit import audit
from empora.core.auth import MODULE_ROLES, AuthUser, assert_manages, assert_not_self, company_id_of, has_module
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from empora.core.scoping import as_uuid, exists_in_company
from empora.core.settings_store import get_setting
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Employee, PayChangeReason, PayrollHold, PayrollInput, PayrollRun, Payslip, PayslipLine, RuleVersion,
                              SalaryAssignment, SalaryComponent, SalaryStructure, SalaryStructureVersion, TaxDeclaration)

from . import addon, completeness, pay_events, period_order, run_steps, salary_attendance, salary_history, settlement, ssf_presentation
from . import runs as svc
from .filters import AssignmentFilter
from .numbers import column_row, iso_ms, range_text, strs
from .payslip_html import render_payslip_html
from .queries import department_on, sum_of
from .rules import STATUTORY_KEYS, rules_in_force
from .salary_sheet import salary_sheet, ssf_sheet_csv
from .serializers import (CODE_RE, DECL_FIELDS, RUN_TYPES, AssignmentIn, AttendanceGridIn, BonusRunIn, ComponentIn, ComponentPatchIn,
                          ComponentsQueryIn, ComputeIn, DeclarationIn, DeclarationQueryIn, DeclarationVerifyIn, EmployeeQueryIn, InputPatchIn,
                          InputsIn, MarkIn, NoShiftQueryIn, PayslipsQueryIn, PeriodIn, ReasonIn, ReviewIn, RuleIn, RulesQueryIn, RunIn,
                          SheetQueryIn, StructureIn, StructurePatchIn, StructureVersionIn)
from .tax_savings import DECL_COLUMNS, decide_tax_savings, lock_employee, pending_tax_savings, submit_tax_savings, verify

RunType, RunStatus = PayrollRun.RunType, PayrollRun.Status
# Deemed (non-cash) heads take a month's amount too: Rigo's variable deemed income (PS-20).
ACTIVE_INPUT_TYPES = (SalaryComponent.Type.EARNING, SalaryComponent.Type.DEDUCTION, SalaryComponent.Type.DEEMED)
INPUT_STATUSES = (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED, RunStatus.COMPUTED, RunStatus.REVIEWED)

__all__ = ['CODE_RE', 'RUN_TYPES', 'require_payroll', 'list_rules', 'create_rule', 'approve_rule', 'list_components', 'check_formulas',
           'create_component', 'update_component', 'list_structures', 'create_structure', 'add_structure_version', 'list_assignments',
           'create_assignment', 'assignment_history', 'get_declaration', 'put_declaration', 'verify_declaration', 'list_loans', 'create_loan', 'list_periods',
           'create_period', 'list_runs', 'create_run', 'create_bonus_run', 'run_payslips', 'run_detail', 'run_preflight',
           'run_lock_attendance', 'run_missing_days', 'no_shift_report', 'add_inputs', 'list_inputs', 'input_heads', 'update_input', 'delete_input', 'compute', 'review', 'approve', 'lock',
           'publish', 'reject', 'reopen', 'cancel', 'mark', 'ssf_sheet',
           'salary_sheet_for', 'can_see_payslip', 'list_payslips', 'load_payslip', 'payslip_detail', 'payslip_html', 'has_nul']


def require_payroll(user: AuthUser) -> None:
    if not has_module(user, 'payroll'):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['payroll'])}")


def _cid(user: AuthUser) -> str:
    return company_id_of(user)


def _employee_in(company_id: str, employee_id) -> bool:
    return exists_in_company(Employee, company_id, pk=as_uuid(employee_id))


# ---------------------------------------------------------------- rule versions (plan §6.13)

RULE_FIELDS = ('id', 'rule_key', 'jurisdiction', 'valid_from_ad', 'valid_to_ad', 'valid_from_bs', 'valid_to_bs', 'value', 'source_url', 'note',
               'approved_by_id', 'approved_at', 'supersedes_id', 'created_at', 'created_by_id', 'approval_source', 'approval_note')


def list_rules(user: AuthUser, query: dict) -> dict:
    """Rule versions are jurisdiction-wide (shared by every company): every payroll user may read them, pending ones
    included (payroll uses only approved versions). canManage: the user may add and approve versions (a platform
    administrator); canApprove per row: they may approve that one (pending, and added by someone else)."""
    from empora.core.companies import is_platform_admin
    require_payroll(user)
    qy = validate(RulesQueryIn, query)
    qs = RuleVersion.objects.all()
    if qy.get('key') is not None:
        qs = qs.filter(rule_key=qy['key'])
    if qy.get('asOf') is not None:
        qs = qs & rules_in_force(qy['asOf'])
    platform = is_platform_admin(user)
    r = qs.order_by('rule_key', '-valid_from_ad').values(*RULE_FIELDS, created_by_name=F('created_by__name'),
                                                         approved_by_name=F('approved_by__name'))
    out = []
    for x_ in r:
        row = strs(column_row(RuleVersion, x_), 'id', 'approved_by', 'supersedes_id', 'created_by')
        row.update({'locked': x_['rule_key'] in STATUTORY_KEYS, 'status': 'approved' if x_['approved_at'] else 'pending',
                    'canApprove': platform and not x_['approved_at'] and row['created_by'] != user.id})
        out.append(row)
    return {'rules': out, 'canManage': platform}


def _require_platform_admin(user: AuthUser) -> None:
    from empora.core.companies import is_platform_admin
    if not is_platform_admin(user):
        raise ForbiddenError('statutory rules are shared by every company on this server: only a platform administrator '
                             '(group admin of a group that holds every company) can add or approve them, or the server '
                             'operator with manage.py statutory_rules')


def create_rule(user: AuthUser, body: dict) -> dict:
    """POST /payroll/rules: a platform administrator adds a version; it is pending until someone else approves it."""
    _require_platform_admin(user)
    return create_rule_version(body, actor_id=user.id)


def approve_rule(user: AuthUser, id_: str) -> dict:
    """POST /payroll/rules/:id/approve: a platform administrator other than the one who added it."""
    _require_platform_admin(user)
    return approve_rule_version(parse_uuid(id_), actor_id=user.id, source=RuleVersion.ApprovalSource.USER)


@transaction.atomic
def create_rule_version(body: dict, *, actor_id: str | None) -> dict:
    """A new pending version (the API and manage.py statutory_rules). The value must be one payroll can use; a version
    may supersede only an earlier version of the same rule, and the earlier one is closed when the new one is approved."""
    from .rule_schemas import rule_value_issues
    b = plain(validate(RuleIn, body))
    issues = rule_value_issues(b['ruleKey'], b.get('value'))
    if issues:
        raise ValidationError(issues)
    if b.get('validToAd') and b['validToAd'] < b['validFromAd']:
        raise BadRequestError('the end date cannot be before the start date')
    if b.get('supersedesId'):
        old = RuleVersion.objects.filter(pk=b['supersedesId']).values('rule_key', 'valid_from_ad', 'jurisdiction').first()
        if not old:
            raise NotFoundError('the version to supersede was not found')
        if old['rule_key'] != b['ruleKey']:
            raise BadRequestError(f"a version can only supersede a version of the same rule ({old['rule_key']} is not {b['ruleKey']})")
        if str(old['valid_from_ad']) >= b['validFromAd']:
            raise BadRequestError('a new version must start after the version it supersedes')
    r = RuleVersion.objects.create(
        rule_key=b['ruleKey'], valid_from_ad=b['validFromAd'], valid_to_ad=b.get('validToAd'), valid_from_bs=b['validFromBs'],
        valid_to_bs=b.get('validToBs'), value=b['value'], source_url=b.get('sourceUrl'), note=b.get('note'),
        supersedes_id=b.get('supersedesId'), created_by_id=actor_id)
    audit('create', 'rule_version', actor_id=actor_id, row_id=str(r.pk), after=b)
    _notify_platform_admins(str(r.pk), b['ruleKey'], b['validFromAd'], exclude=actor_id)
    return {'id': str(r.pk), 'status': 'pending'}


@transaction.atomic
def approve_rule_version(rid: str, *, actor_id: str | None, source: str, note: str | None = None) -> dict:
    """Approve a pending version: payroll uses it from its start date. The approver is never the person who added it.
    A version that supersedes another closes the older one the day before it starts. Every company's payroll staff
    are told."""
    from .rule_schemas import rule_value_issues
    r = RuleVersion.objects.select_for_update().filter(pk=rid).values(
        'id', 'rule_key', 'valid_from_ad', 'value', 'approved_at', 'created_by_id', 'supersedes_id').first()
    if not r:
        raise NotFoundError('rule not found')
    if r['approved_at']:
        raise ConflictError('this rule version is already approved')
    if actor_id and r['created_by_id'] and str(r['created_by_id']) == str(actor_id):
        raise ForbiddenError('a different platform administrator must approve a rule version you added')
    issues = rule_value_issues(r['rule_key'], r['value'])
    if issues:
        raise ValidationError(issues)
    RuleVersion.objects.filter(pk=rid).update(approved_by_id=actor_id, approved_at=Now(), approval_source=source, approval_note=note)
    if r['supersedes_id']:
        day_before = r['valid_from_ad'] - timedelta(days=1)
        RuleVersion.objects.filter(pk=r['supersedes_id']).update(valid_to_ad=Coalesce(F('valid_to_ad'), Value(day_before)))
    audit('approve', 'rule_version', actor_id=actor_id, row_id=rid, after={'source': source, 'note': note, 'ruleKey': r['rule_key']})
    _notify_payroll_staff(str(rid), r['rule_key'], r['valid_from_ad'])
    return {'ok': True}


def _notify_payroll_staff(rid: str, rule_key: str, valid_from) -> None:
    """Tell HR, payroll admins and admins of EVERY company that a statutory value changed (it applies to all of them)."""
    from empora.core.users import user_ids_with_role
    from empora.db.models import Company
    from empora.notifications.service import notify
    for cid in Company.objects.values_list('id', flat=True):
        cid = str(cid)
        for uid in dict.fromkeys([*user_ids_with_role(cid, 'hr'), *user_ids_with_role(cid, 'payroll_admin')]):
            notify(company_id=cid, user_id=uid, template='payroll.rule.approved', title='Statutory rule changed',
                   body=f'A new version of {rule_key} applies from {valid_from}. Pay runs for periods from that date use it.',
                   payload={'ruleId': rid, 'ruleKey': rule_key})


def _notify_platform_admins(rid: str, rule_key: str, valid_from, exclude: str | None) -> None:
    from empora.core.companies import platform_admin_ids
    from empora.db.models import AppUser
    from empora.notifications.service import notify
    homes = dict(AppUser.objects.filter(pk__in=platform_admin_ids()).values_list('id', 'company_id'))
    for uid, cid in homes.items():
        if str(uid) != str(exclude or ''):
            notify(company_id=cid and str(cid), user_id=str(uid), template='payroll.rule.pending', title='Statutory rule to approve',
                   body=f'A new version of {rule_key} (from {valid_from}) waits for a second platform administrator.',
                   payload={'ruleId': rid, 'ruleKey': rule_key})


# ---------------------------------------------------------------- components, structures, assignments (plan §9.2)

COMPONENT_FIELDS = ('code', 'company_id', 'name_en', 'name_ne', 'type', 'formula', 'condition', 'depends_on_payment_days', 'taxable',
                    'statutory', 'rounding', 'sort_order', 'active', 'allow_negative', 'tax_treatment', 'tax_on_payment',
                    'prorate_service', 'retirement_fund', 'certificate_group', 'rate_basis')
NEGATIVE_ONLY_EARNINGS = 'only earnings can allow negative one-time amounts (a reversal or recovery line)'
TAX_TIMING_EARNINGS = 'only taxable earnings have a tax treatment (One time) or recover their tax in the month paid'
FUND_DEDUCTIONS = 'only a deduction that is not a statutory line can count toward the retirement deduction (an other fund)'


def components(company_id: str):
    return SalaryComponent.objects.for_company(company_id)


# How a head is paid, as Rigo's list names it (PS-16): the engine's own heads are calculated; FESTIVAL follows the
# festival rules; loan and advance recovery come from loans; a formula head is a percent head; heads paid by a one-time
# input are variable; the rest are a fixed amount on the employee's salary.
LOAN_CODES = frozenset({'LOAN', 'ADVANCE'})
RATE_METHOD = {'unit': 'unit_rate', 'day': 'daily_rate', 'hour': 'hourly_rate'}
RATE_HEADS_EARNINGS = 'only earnings paid by an amount can be rate heads (not formula, built-in or statutory heads)'


def _check_rate_basis(basis, type_, code: str, formula, statutory: bool) -> None:
    """A rate head (PS-21) is an earning paid by its salary amount: no formula, not built in, not statutory."""
    if basis and (type_ != SalaryComponent.Type.EARNING or formula or statutory or code in BUILTIN or code == 'BASIC'):
        raise BadRequestError(RATE_HEADS_EARNINGS)


def component_method(c: dict) -> str:
    code = c['code']
    if code == 'FESTIVAL':
        return 'festival'
    if code in LOAN_CODES:
        return 'loan'
    if c.get('statutory') or (code in BUILTIN and code not in ONE_TIME_BUILTIN) or c['type'] == 'statistical':
        return 'calculated'
    if c.get('formula'):
        return 'percent'
    if c.get('rate_basis'):
        return RATE_METHOD[c['rate_basis']]
    if code in ONE_OFF or code in ONE_TIME_BUILTIN or c.get('tax_treatment') == 'one_time':
        return 'variable'
    return 'fixed'


def list_components(user: AuthUser, query: dict | None = None) -> dict:
    """Every head, or with `type`, `active` (true: Active, false: Archived) and `q` (code or name), Rigo's filtered list.
    Each head carries its display method."""
    require_payroll(user)
    q = plain(validate(ComponentsQueryIn, query or {}))
    qs = components(_cid(user))
    if q.get('type'):
        qs = qs.filter(type=q['type'])
    if q.get('active') is not None:
        qs = qs.filter(active=q['active'])
    if q.get('q'):
        qs = qs.filter(Q(code__icontains=q['q']) | Q(name_en__icontains=q['q']) | Q(name_ne__icontains=q['q']))
    r = qs.order_by('sort_order', 'code').values(*COMPONENT_FIELDS)
    return {'components': [{**strs(c, 'company_id'), 'method': component_method(c)} for c in r]}


_MISSING = object()


def check_formulas(company_id: str, code: str, formula=_MISSING, condition=_MISSING) -> None:
    all_ = list(components(company_id).values('code', 'formula', 'condition'))
    known = [c['code'] for c in all_] + [code]
    for label, src in (('formula', formula), ('condition', condition)):
        if src is not _MISSING and src:
            err = validate_formula(src, known)
            if err:
                raise BadRequestError(f'{label}: {err}')
    # A component may not depend on itself, directly or through others.
    codes = set(known)
    graph: dict[str, list] = {c['code']: [c['formula'], c['condition']] for c in all_}
    cur = graph.get(code, [None, None])
    graph[code] = [formula if formula is not _MISSING else cur[0], condition if condition is not _MISSING else cur[1]]
    deps: dict[str, list[str]] = {}
    for c, srcs in graph.items():
        refs: list[str] = []
        for src in srcs:
            if src:
                try:
                    for r in formula_references(src):
                        if r in codes and r not in refs:
                            refs.append(r)
                except Exception:  # noqa: BLE001 - an invalid stored formula is reported when it runs
                    pass
        deps[c] = refs
    path: list[str] = []
    state: dict[str, int] = {}

    def visit(c: str):
        if state.get(c) == 2:
            return None
        if state.get(c) == 1:
            return [*path[path.index(c):], c]
        state[c] = 1
        path.append(c)
        for d in deps.get(c, []):
            cyc = visit(d)
            if cyc:
                return cyc
        path.pop()
        state[c] = 2
        return None
    cycle = visit(code)
    if cycle:
        raise BadRequestError(f"formula refers back to itself: {' → '.join(cycle)}")


def proration_warnings(company_id: str, code: str) -> list[str]:
    """A formula head that is prorated itself and refers to a head already prorated is prorated twice (PS-2): the
    formula already sees the prorated amount."""
    heads = {c['code']: c for c in components(company_id).values('code', 'formula', 'depends_on_payment_days', 'prorate_service')}
    me = heads.get(code)
    if not me or not me['formula'] or not (me['depends_on_payment_days'] or me['prorate_service']):
        return []
    try:
        refs = formula_references(me['formula'])
    except Exception:  # noqa: BLE001 - an invalid formula is refused before it is saved
        return []
    twice = [r for r in dict.fromkeys(refs) if r in heads and r != code
             and (heads[r]['depends_on_payment_days'] or heads[r]['prorate_service'])]
    return [f'{r} is already prorated, so {code} = {me["formula"]} is prorated twice. Turn off proration on {code}, '
            'or refer to an unprorated head.' for r in twice]


@transaction.atomic
def create_component(user: AuthUser, body: dict) -> dict:
    require_payroll(user)
    b = validate(ComponentIn, body)
    cid = _cid(user)
    if b['code'] in TAX_ADJUSTMENTS:
        raise BadRequestError(f"{b['code']} is the tax adjustment input; it cannot be a pay head")
    check_formulas(cid, b['code'], b.get('formula'), b.get('condition'))
    if b.get('allowNegative') and b['type'] != SalaryComponent.Type.EARNING:
        raise BadRequestError(NEGATIVE_ONLY_EARNINGS)
    treatment = b.get('taxTreatment') or ('one_time' if b['code'] in ONE_OFF else 'regular')
    if (b.get('taxTreatment') == 'one_time' or b.get('taxOnPayment')) and not (b['type'] == SalaryComponent.Type.EARNING and b['taxable']):
        raise BadRequestError(TAX_TIMING_EARNINGS)
    if b.get('retirementFund') and b['type'] != SalaryComponent.Type.DEDUCTION:
        raise BadRequestError(FUND_DEDUCTIONS)
    if b['type'] == SalaryComponent.Type.DEEMED:
        b['taxable'] = True  # deemed income is always taxable (PS-20)
    _check_rate_basis(b.get('rateBasis'), b['type'], b['code'], b.get('formula'), False)
    SalaryComponent.objects.create(rate_basis=b.get('rateBasis'),
        company_id=cid, code=b['code'], name_en=b['nameEn'], name_ne=b.get('nameNe'), type=b['type'], formula=b.get('formula'),
        condition=b.get('condition'), depends_on_payment_days=b['dependsOnPaymentDays'], taxable=b['taxable'], rounding=b['rounding'],
        sort_order=b['sortOrder'], active=b['active'], allow_negative=bool(b.get('allowNegative')), tax_treatment=treatment,
        tax_on_payment=bool(b.get('taxOnPayment')), retirement_fund=bool(b.get('retirementFund')),
        certificate_group=(b.get('certificateGroup') or '').strip() or None,
        prorate_service=b['prorateService'] if b.get('prorateService') is not None else b['dependsOnPaymentDays'])
    audit('create', 'salary_component', actor_id=user.id, row_id=b['code'], after=b)
    warnings = proration_warnings(cid, b['code'])
    return {'code': b['code'], **({'warnings': warnings} if warnings else {})}


@transaction.atomic
def update_component(user: AuthUser, code: str, body: dict) -> dict:
    require_payroll(user)
    b = validate(ComponentPatchIn, body)
    cid = _cid(user)
    found = components(cid).filter(code=code)
    cur = found.values(*COMPONENT_FIELDS).first()
    if not cur:
        raise NotFoundError('component not found')
    # Statutory components (SSF, PF, TDS) follow the law, not the company: their formula, type, condition, taxability
    # and whether they apply at all cannot be changed (sending the current value back is fine). SEC-A-27 note 8.
    if cur['statutory'] and ('formula' in b or 'type' in b or any(
            k in b and b[k] is not None and b[k] != cur[col] for k, col in (('active', 'active'), ('taxable', 'taxable')))
            or ('condition' in b and b['condition'] != cur['condition'])):
        raise ForbiddenError('statutory components are locked (plan §13.8)')
    check_formulas(cid, code, b['formula'] if 'formula' in b else _MISSING, b['condition'] if 'condition' in b else _MISSING)
    if b.get('allowNegative') and (cur['statutory'] or cur['type'] != SalaryComponent.Type.EARNING):
        raise BadRequestError(NEGATIVE_ONLY_EARNINGS)
    # Sending the current value back is fine (the built-in one-off deductions are One time since the migration).
    taxable = b['taxable'] if b.get('taxable') is not None else cur['taxable']
    if (((b.get('taxTreatment') == 'one_time' and cur['tax_treatment'] != 'one_time') or (b.get('taxOnPayment') and not cur['tax_on_payment']))
            and (cur['statutory'] or cur['type'] != SalaryComponent.Type.EARNING or not taxable)):
        raise BadRequestError(TAX_TIMING_EARNINGS)
    if b.get('retirementFund') and not cur['retirement_fund'] and (cur['statutory'] or cur['type'] != SalaryComponent.Type.DEDUCTION):
        raise BadRequestError(FUND_DEDUCTIONS)
    if (b.get('type') or cur['type']) == SalaryComponent.Type.DEEMED:
        b['taxable'] = True  # deemed income is always taxable (PS-20)
    if b.get('rateBasis'):
        _check_rate_basis(b['rateBasis'], b.get('type') or cur['type'], code,
                          b['formula'] if 'formula' in b else cur['formula'], cur['statutory'])
    elif 'formula' in b and b['formula'] and cur['rate_basis'] and 'rateBasis' not in b:
        raise BadRequestError(RATE_HEADS_EARNINGS)
    changes = {col: b[key] for key, col in (('nameEn', 'name_en'), ('nameNe', 'name_ne'), ('dependsOnPaymentDays', 'depends_on_payment_days'),
                                            ('taxable', 'taxable'), ('rounding', 'rounding'), ('sortOrder', 'sort_order'), ('active', 'active'),
                                            ('allowNegative', 'allow_negative'), ('taxTreatment', 'tax_treatment'),
                                            ('taxOnPayment', 'tax_on_payment'), ('prorateService', 'prorate_service'),
                                            ('retirementFund', 'retirement_fund'))
               if b.get(key) is not None}
    if 'certificateGroup' in b:
        changes['certificate_group'] = (b['certificateGroup'] or '').strip() or None
    # formula, condition and the rate basis may be cleared (null); the others keep their value when left out.
    changes.update({k: b[k] for k in ('formula', 'condition') if k in b})
    if 'rateBasis' in b:
        changes['rate_basis'] = b['rateBasis']
    if changes:
        found.update(**changes)
    audit('update', 'salary_component', actor_id=user.id, row_id=code, before=strs(dict(cur), 'company_id'), after=b)
    warnings = proration_warnings(cid, code)
    return {'ok': True, **({'warnings': warnings} if warnings else {})}


def structures(company_id: str):
    return SalaryStructure.objects.for_company(company_id)


def list_structures(user: AuthUser) -> dict:
    require_payroll(user)
    versions = SalaryStructureVersion.objects.order_by('version')
    out = []
    for s in structures(_cid(user)).order_by('code').prefetch_related(Prefetch('salary_structure_versions', queryset=versions)):
        vs = [{'id': str(v.id), 'version': v.version, 'components': v.components, 'frozenAt': v.frozen_at}
              for v in s.salary_structure_versions.all()]
        out.append({'id': str(s.id), 'code': s.code, 'name_en': s.name_en, 'name_ne': s.name_ne, 'versions': vs or None})
    return {'structures': out}


@transaction.atomic
def update_structure(user: AuthUser, id_: str, body: dict) -> dict:
    """PATCH /payroll/structures/:id: rename a structure (English and Nepali names). The code and the versions, which
    payslips refer to, are unchanged."""
    require_payroll(user)
    sid = parse_uuid(id_)
    b = plain(validate(StructurePatchIn, body))
    s = structures(_cid(user)).select_for_update().filter(pk=sid).values('name_en', 'name_ne').first()
    if not s:
        raise NotFoundError('structure not found')
    name_ne = (b.get('nameNe') or '').strip() or None
    SalaryStructure.objects.filter(pk=sid).update(name_en=b['nameEn'].strip(), name_ne=name_ne)
    audit('update', 'salary_structure', actor_id=user.id, row_id=str(sid), before={'nameEn': s['name_en'], 'nameNe': s['name_ne']},
          after={'nameEn': b['nameEn'].strip(), 'nameNe': name_ne})
    return {'id': str(sid), 'nameEn': b['nameEn'].strip(), 'nameNe': name_ne}


@transaction.atomic
def create_structure(user: AuthUser, body: dict) -> dict:
    require_payroll(user)
    b = plain(validate(StructureIn, body))
    s = SalaryStructure.objects.create(company_id=_cid(user), code=b['code'], name_en=b['nameEn'],
                                       name_ne=(b.get('nameNe') or '').strip() or None)
    v = SalaryStructureVersion.objects.create(structure=s, version=1, components=b['components'])
    audit('create', 'salary_structure', actor_id=user.id, row_id=str(s.pk), after=b)
    return {'id': str(s.pk), 'versionId': str(v.pk)}


@transaction.atomic
def add_structure_version(user: AuthUser, id_: str, body: dict) -> dict:
    require_payroll(user)
    sid = parse_uuid(id_)
    b = plain(validate(StructureVersionIn, body))
    # The structure row is locked so two new versions cannot take the same number.
    if not structures(_cid(user)).select_for_update(no_key=True).filter(pk=sid).exists():
        raise NotFoundError('structure not found')
    last = SalaryStructureVersion.objects.filter(structure_id=sid).aggregate(n=Max('version'))['n'] or 0
    v = SalaryStructureVersion.objects.create(structure_id=sid, version=last + 1, components=b['components'])
    audit('create', 'salary_structure_version', actor_id=user.id, row_id=str(v.pk), after=b)
    return {'id': str(v.pk), 'version': v.version}


def list_assignments(user: AuthUser, query: dict) -> dict:
    """The assignments in force, and `lockedThrough`: the end of the latest period with a locked regular run (a salary
    starting on or before it is backdated and needs a second HR user's approval)."""
    require_payroll(user)
    qy = plain(validate(EmployeeQueryIn, query))
    cid = _cid(user)
    qs = AssignmentFilter(qy, queryset=SalaryAssignment.objects.for_company(cid)).qs
    r = (qs.order_by('employee__emp_code', '-valid__startswith')
         .values('employee_id', 'structure_version_id', 'valid', 'base_amounts', 'created_at', 'wage_basis', 'wage_rate',
                 emp_code=F('employee__emp_code'),
                 name_en=F('employee__name_en'), structure_code=F('structure_version__structure__code'),
                 version=F('structure_version__version')))
    out = []
    for a in r:
        a['valid'] = range_text(a['valid'])
        a['wage_rate'] = None if a['wage_rate'] is None else f"{a['wage_rate']:.2f}"
        out.append(strs(a, 'employee_id', 'structure_version_id'))
    through = (PayrollRun.objects.filter(company_id=cid, run_type=RunType.REGULAR, locked_at__isnull=False)
               .aggregate(m=Max('period__end_ad'))['m'])
    return {'assignments': out, 'lockedThrough': through.isoformat() if through else None}


def assignment_history(user: AuthUser, query: dict) -> dict:
    """GET /payroll/assignments/history?employeeId=: the salary in force, every version replaced, and each change with
    its amounts (SEC-C-04). Payroll roles only; the amounts in the audit log are decrypted here and nowhere else."""
    require_payroll(user)
    qy = plain(validate(EmployeeQueryIn, query))
    if not qy.get('employeeId'):
        raise BadRequestError('employeeId required')
    out = salary_history.history(_cid(user), qy['employeeId'])
    if not out:
        raise NotFoundError('employee not found')
    return out


def _check_matrix_codes(cid: str, b: dict, in_structure: set) -> None:
    """Heads from the pay matrix (PS-25): earnings of the structure paid by an amount, given no amount here."""
    codes = b.get('matrixCodes') or []
    if not codes:
        return
    if len(set(codes)) != len(codes):
        raise BadRequestError('each pay matrix head once')
    if b.get('wageBasis') not in (None, 'monthly') and 'BASIC' in codes:
        raise BadRequestError('a daily or hourly wage pays BASIC from its rate, not the pay matrix')
    ok = set(SalaryComponent.objects.for_company(cid).filter(code__in=codes, type=SalaryComponent.Type.EARNING, statutory=False,
                                                             formula__isnull=True).values_list('code', flat=True))
    bad = [c for c in codes if c not in in_structure or c not in ok]
    if bad:
        raise BadRequestError(f"not earnings of this salary structure paid by an amount: {', '.join(bad)}")
    both = [c for c in codes if c in b['baseAmounts']]
    if both:
        raise BadRequestError(f"{', '.join(both)} come from the pay matrix; leave their amounts out")


def _checked_assignment(cid: str, b: dict) -> list[dict]:
    """The structure version's components once the assignment is known to be valid (employee, structure, amounts)."""
    if not _employee_in(cid, b['employeeId']):
        raise NotFoundError('employee not found')
    sv = SalaryStructureVersion.objects.for_company(cid).filter(pk=b['structureVersionId']).values_list('components', flat=True).first()
    if sv is None:
        raise NotFoundError('salary structure version not found')
    in_structure = {c['code'] for c in sv}
    unknown = [c for c in b['baseAmounts'] if c not in in_structure]
    if unknown:
        raise BadRequestError(f"not components of this salary structure: {', '.join(unknown)}")
    # Heads disabled from this start (PS-8): heads of the structure, not paid, and never Basic.
    off = [c for c in b.get('disabledCodes') or [] if c not in in_structure or c in b['baseAmounts'] or c == 'BASIC']
    if off:
        raise BadRequestError(f"these heads cannot be disabled here: {', '.join(off)}")
    if b.get('reasonCode') and not PayChangeReason.objects.for_company(cid).filter(code=b['reasonCode']).exists():
        raise BadRequestError(f"{b['reasonCode']} is not an event reason of this company")
    _check_matrix_codes(cid, b, in_structure)
    basis = b.get('wageBasis') or 'monthly'
    if basis == 'monthly':
        if b.get('wageRate') is not None:
            raise BadRequestError('a monthly salary has no wage rate: give its amounts')
        if not b['baseAmounts'] and not b.get('matrixCodes'):
            raise BadRequestError('baseAmounts needs at least one component amount')
        return sv
    # A daily or hourly wage pays BASIC from the rate (docs/industrial-baseline.md §6).
    if b.get('wageRate') is None or not Decimal(b['wageRate']) > 0:
        raise BadRequestError(f'a {basis} wage needs its rate')
    if 'BASIC' in b['baseAmounts']:
        raise BadRequestError(f'with a {basis} wage BASIC is the rate times the days or hours paid; leave its amount out')
    basic = SalaryComponent.objects.for_company(cid).filter(code='BASIC').values('formula').first()
    if 'BASIC' not in in_structure or basic is None or basic['formula']:
        raise BadRequestError(f'a {basis} wage needs a salary structure with a BASIC component that has no formula')
    return sv


def _write_assignment(b: dict, actor_id: str, extra_audit: dict | None = None) -> dict:
    """Effective-dated (plan §9.1): the assignment in force on the start date is closed the day before and later ones
    are superseded, both kept in salary_assignment_history (SEC-C-04)."""
    return salary_history.write_assignment(b, actor_id, extra_audit)


def _assignment_changes(cid: str, b: dict, backdated_through=None) -> list[dict]:
    """What the approving HR user sees for a salary request: structure, start and each amount against the current one."""
    cur = (SalaryAssignment.objects.filter(employee_id=b['employeeId'], valid__upper_inf=True)
           .values('base_amounts', 'wage_basis', 'wage_rate', name=F('structure_version__structure__name_en')).first()) or {}
    new_name = (SalaryStructureVersion.objects.for_company(cid).filter(pk=b['structureVersionId'])
                .values_list('structure__name_en', flat=True).first())
    old_amounts = cur.get('base_amounts') or {}
    out = [{'field': 'structure', 'label': 'Salary structure', 'from': cur.get('name'), 'to': new_name},
           {'field': 'from', 'label': 'Effective from', 'from': None, 'to': b['from']}]
    old_basis, new_basis = cur.get('wage_basis') or 'monthly', b.get('wageBasis') or 'monthly'
    old_rate = None if cur.get('wage_rate') is None else f"{cur['wage_rate']:.2f}"
    if (old_basis, old_rate) != (new_basis, b.get('wageRate')):
        out.append({'field': 'wage', 'label': 'Wage basis and rate', 'from': f'{old_basis} {old_rate or ""}'.strip() if cur else None,
                    'to': f"{new_basis} {b.get('wageRate') or ''}".strip()})
    if backdated_through:
        out.append({'field': 'backdated', 'label': 'Backdated', 'from': None,
                    'to': f'changes pay already locked (up to {backdated_through.isoformat()}); an arrears run pays or recovers the difference'})
    for code in sorted(set(old_amounts) | set(b['baseAmounts'])):
        frm, to = old_amounts.get(code), b['baseAmounts'].get(code)
        if frm != to:
            out.append({'field': code, 'label': code, 'from': None if frm is None else str(frm), 'to': None if to is None else str(to)})
    return out + pay_change_notes(cid, b)


def pay_change_notes(cid: str, b: dict) -> list[dict]:
    """The heads a change disables, its event reason and its note, as rows the approver sees (PS-8)."""
    out = [{'field': f'{code}:disabled', 'label': code, 'from': None, 'to': 'Disabled'} for code in b.get('disabledCodes') or []]
    if b.get('reasonCode'):
        name = PayChangeReason.objects.for_company(cid).filter(code=b['reasonCode']).values_list('name', flat=True).first()
        out.append({'field': 'reason', 'label': 'Event reason', 'from': None, 'to': name or b['reasonCode']})
    if (b.get('note') or '').strip():
        out.append({'field': 'note', 'label': 'Note', 'from': None, 'to': b['note'].strip()})
    return out


def create_assignment(user: AuthUser, body: dict) -> dict:
    """POST /payroll/assignments. With people.policy.makerChecker on (the default) the new salary waits for a different
    HR user's approval in the approval inbox (SEC-C-03): {'ok', 'pending': True, 'requestId', 'backdated'}. A backdated
    salary (starting on or before the end of pay already locked) always waits for that approval, even with
    maker-checker off (SEC-C-04)."""
    from empora.people.change_requests import create_change_request, second_approvers
    from empora.people.service import people_policy
    require_payroll(user)
    b = plain(validate(AssignmentIn, body))
    cid = _cid(user)
    assert_not_self(user, b['employeeId'], 'another HR or payroll user must set your own salary')
    _checked_assignment(cid, b)
    through = salary_history.locked_pay_through(cid, b['employeeId'])
    backdated = through is not None and b['from'] <= through.isoformat()
    maker_checker = people_policy(cid)['makerChecker']
    if maker_checker or backdated:
        if not maker_checker and not second_approvers(cid, user.id, b['employeeId']):
            raise ConflictError(f'this salary starts on or before {through.isoformat()}, inside pay already locked, so another HR '
                                'user or administrator must approve it and nobody else can: add one who can, or pay the '
                                'difference as a one-time input in an arrears or off-cycle run')
        with transaction.atomic():
            created = create_change_request(company_id=cid, employee_id=b['employeeId'], requested_by=user.id, section='salary',
                                            value=b, reason='Backdated salary set by HR' if backdated else 'Salary set by HR',
                                            by_hr=True, changes=_assignment_changes(cid, b, through if backdated else None))
            audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'],
                  after={'section': 'salary', 'employeeId': b['employeeId'], 'from': b['from'], 'byHr': True,
                         'backdated': backdated})
        return {'ok': True, 'pending': True, 'requestId': created['id'], 'backdated': backdated}
    with transaction.atomic():
        r = _write_assignment(b, user.id)
    return {'ok': True, **r}


def apply_salary_request(*, company_id: str, employee_id: str, value: dict, actor_id: str, requested_by: str,
                         request_id: str) -> None:
    """An approved maker-checker salary (people.change_requests): checked again and written as the approver. A change
    of one pay head (PS-8) is applied by pay_heads."""
    if isinstance(value, dict) and value.get('op') in ('head', 'line', 'reset'):
        from .pay_heads import apply_change
        apply_change(company_id=company_id, employee_id=str(employee_id), value=value, actor_id=actor_id,
                     extra_audit={'requestedBy': requested_by, 'requestId': request_id})
        return
    b = plain(validate(AssignmentIn, value))
    if b['employeeId'] != str(employee_id):
        raise ConflictError('this salary request does not match its employee')
    _checked_assignment(company_id, b)
    _write_assignment(b, actor_id, {'requestedBy': requested_by, 'requestId': request_id})


# ---------------------------------------------------------------- declarations and loans

DECL_ROW_FIELDS = ('id', 'employee_id', 'fiscal_year_start', 'life_premium', 'health_premium', 'cit_monthly', 'medical_cost',
                   'other_retirement_annual', 'status', 'verified_by_id', 'verified_at', 'updated_at', 'donation', 'cit_from_month',
                   'cit_prev_monthly', 'external_cit', 'housing_premium')


def _decl_row(r: dict | None) -> dict | None:
    if not r:
        return None
    r = strs(column_row(TaxDeclaration, r), 'id', 'employee_id', 'verified_by')
    for k in ('life_premium', 'health_premium', 'cit_monthly', 'medical_cost', 'other_retirement_annual', 'donation', 'cit_prev_monthly',
              'external_cit', 'housing_premium'):
        if r.get(k) is not None:
            r[k] = str(r[k])
    return r


def _own_or_payroll(user: AuthUser, employee_id: str | None) -> str:
    employee_id = employee_id or user.employee_id
    if not employee_id:
        raise BadRequestError('employeeId required')
    assert_manages(user, employee_id)
    if employee_id != user.employee_id and not has_module(user, 'payroll'):
        raise ForbiddenError()
    return employee_id


def get_declaration(user: AuthUser, query: dict) -> dict:
    qy = plain(validate(DeclarationQueryIn, query))
    employee_id = _own_or_payroll(user, qy.get('employeeId'))
    cid = _cid(user)
    d = _decl_row(TaxDeclaration.objects.for_company(cid).filter(employee_id=employee_id, fiscal_year_start=qy['fiscalYearStart'])
                  .values(*DECL_ROW_FIELDS).first())
    pending = pending_tax_savings(employee_id, qy['fiscalYearStart']) if d or _employee_in(cid, employee_id) else None
    from .donations import limits
    from .tax_savings import deduction_caps
    return {'declaration': d, 'pending': pending, 'limits': limits(qy['fiscalYearStart']), 'caps': deduction_caps(qy['fiscalYearStart'])}


def put_declaration(user: AuthUser, body: dict) -> dict:
    """
    HR entering a declaration for someone else records it as verified (HR is the verifier). Everyone's own
    declaration, including an HR user's, goes to HR as a tax savings request and only counts once approved.
    """
    b = plain(validate(DeclarationIn, body))
    employee_id = _own_or_payroll(user, b.get('employeeId'))
    cid = _cid(user)
    if not _employee_in(cid, employee_id):
        raise NotFoundError('employee not found')
    values = {k: b[k] for k in DECL_FIELDS}
    fy = b['fiscalYearStart']
    if employee_id == user.employee_id:
        if not b['submit']:
            raise BadRequestError('drafts are not kept; submit the declaration when it is ready')
        with transaction.atomic():
            lock_employee(employee_id)
            req = submit_tax_savings(user, cid, employee_id, fy, values)
        return {'ok': True, 'requestId': req['id'], 'status': 'pending'}
    columns = {DECL_COLUMNS[k]: v for k, v in values.items()}
    if b.get('externalCit') is not None:
        columns['external_cit'] = b['externalCit']
    with transaction.atomic():
        if b['submit']:
            verify(employee_id, fy, columns, user.id)
        else:
            TaxDeclaration.objects.update_or_create(
                employee_id=employee_id, fiscal_year_start=fy,
                defaults={**columns, 'cit_from_month': None, 'cit_prev_monthly': 0, 'status': TaxDeclaration.Status.DRAFT,
                          'verified_by_id': None, 'verified_at': None, 'updated_at': Now()})
        audit('upsert', 'tax_declaration', actor_id=user.id, row_id=employee_id, after=b)
    return {'ok': True, 'status': TaxDeclaration.Status.VERIFIED if b['submit'] else TaxDeclaration.Status.DRAFT}


def verify_declaration(user: AuthUser, employee_id: str, body: dict) -> dict:
    require_payroll(user)
    eid = parse_uuid(employee_id)
    b = validate(DeclarationVerifyIn, body)
    cid = _cid(user)
    if not _employee_in(cid, eid):
        raise NotFoundError('declaration not found')
    assert_not_self(user, eid, 'you cannot verify your own declaration')
    pending = pending_tax_savings(eid, b['fiscalYearStart'])
    with transaction.atomic():
        if pending:
            decide_tax_savings(user, pending, 'approved' if b['decision'] == 'verified' else 'rejected', b.get('reason'))
            return {'ok': True}
        n = (TaxDeclaration.objects.for_company(cid).filter(employee_id=eid, fiscal_year_start=b['fiscalYearStart'])
             .update(status=b['decision'], verified_by_id=user.id, verified_at=Now()))
        if not n:
            raise NotFoundError('declaration not found')
        audit(b['decision'], 'tax_declaration', actor_id=user.id, row_id=eid,
              after={'fiscalYearStart': b['fiscalYearStart'], **({'reason': b['reason']} if b.get('reason') else {})})
    return {'ok': True}


# Loans and advances live in loans.py (PS-10: schemes, month-wise plans, the schedule and the Rigo load).
def list_loans(user: AuthUser, query: dict) -> dict:
    from . import loans
    return loans.list_loans(user, query)


def create_loan(user: AuthUser, body: dict) -> dict:
    from . import loans
    return loans.create_loan(user, body)


def update_loan(user: AuthUser, id_: str, body: dict) -> dict:
    from . import loans
    return loans.update_loan(user, id_, body)


# ---------------------------------------------------------------- periods and runs (plan §13.6 wizard)

def _with_calendar(periods: list[dict]) -> list[dict]:
    """Each period with the provenance of its BS month (calendar: status official/secondary/projected, source;
    empora/core/bs_months.py), so that a projected month says so wherever periods are listed."""
    from empora.core.bs_months import statuses
    found = statuses((p['bs_year'], p['bs_month']) for p in periods)
    for p in periods:
        st = found.get((p['bs_year'], p['bs_month']))
        p['calendar'] = st and {k: st[k] for k in ('status', 'projected', 'sourceRef', 'note')}
    return periods


def _projected_override(user: AuthUser, bs_year: int, bs_month: int, override: dict | None, action: str, **context) -> None:
    """A projected BS month needs an explicit, audited reason (409 projected_calendar_month without one)."""
    from empora.core.bs_months import require_projected_override
    require_projected_override(actor_id=user.id, company_id=_cid(user), bs_year=bs_year, bs_month=bs_month, override=override,
                               action=action, context=context)


def list_periods(user: AuthUser) -> dict:
    require_payroll(user)
    r = svc.periods(_cid(user)).order_by('-bs_year', '-bs_month').values()
    return {'periods': _with_calendar([svc._period(p) for p in r])}


@transaction.atomic
def create_period(user: AuthUser, body: dict) -> dict:
    require_payroll(user)
    b = validate(PeriodIn, body)
    _projected_override(user, b['bsYear'], b['bsMonth'], b.get('projectedOverride'), 'payroll_period')
    try:
        return {'period': _with_calendar([svc.ensure_period(_cid(user), b['bsYear'], b['bsMonth'])])[0]}
    except BsRangeError as e:
        raise BadRequestError(f"BS {b['bsYear']}-{b['bsMonth']} is outside the supported calendar: {e}")


RUN_LIST_FIELDS = ('id', 'period_id', 'run_type', 'status', 'totals', 'maker_id', 'checker_id', 'computed_at', 'approved_at', 'locked_at',
                   'disbursed_at', 'filed_at', 'created_at', 'name', 'show_on_payslip')


def list_runs(user: AuthUser) -> dict:
    """The runs, newest first, each with its state in Rigo's words (period_order.run_state)."""
    require_payroll(user)
    cid = _cid(user)
    r = (svc.runs(cid).order_by('-created_at')
         .values(*RUN_LIST_FIELDS, 'preflight', bs_year=F('period__bs_year'), bs_month=F('period__bs_month')))
    runs = ssf_presentation.present_runs(cid, [strs(x_, 'id', 'period_id', 'maker_id', 'checker_id') for x_ in r])
    for x_ in runs:
        # The add-on's own name ("Dashain Bonus"), else the type and month (PP-15).
        x_['label'] = addon.run_label(x_, x_['bs_year'], x_['bs_month'])
    return {'runs': period_order.with_states(cid, runs)}


def run_pay_events(user: AuthUser, id_: str) -> dict:
    """GET /payroll/runs/:id/pay-events: the period's pay changes, Approved and Pending (Rigo's first step, PP-1), and
    the people whose pay changed after the run was calculated."""
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    return {**pay_events.pay_events(cid, run), 'changedSinceCalculation': pay_events.changed_since_compute(cid, run)}


def next_period(user: AuthUser) -> dict:
    """GET /payroll/periods/next: the month "Start next month" opens, and whether it can be started now."""
    from empora.core.clock import npt_today
    require_payroll(user)
    bs = ad_to_bs(npt_today().isoformat())
    return period_order.next_period(_cid(user), (bs.year, bs.month))


@transaction.atomic
def create_run(user: AuthUser, body: dict) -> dict:
    require_payroll(user)
    b = plain(validate(RunIn, body))
    cid = _cid(user)
    p = svc.get_period(cid, b['periodId'])
    _projected_override(user, p['bs_year'], p['bs_month'], b.get('projectedOverride'), 'payroll_run', periodId=p['id'],
                        runType=b['runType'])
    if b['runType'] == RunType.REGULAR:
        dup = (svc.runs(cid).filter(period_id=p['id'], run_type=RunType.REGULAR).exclude(status=RunStatus.CANCELLED)
               .order_by('-created_at').values('id', 'locked_at').first())
        if dup:
            raise ConflictError('a locked regular run already exists for this period; use a supplementary or arrears run' if dup['locked_at']
                                else f"a regular run already exists for this period ({dup['id']}); continue that run instead")
        # Periods in order, one open at a time (PP-2); supplementary, arrears and other runs are never blocked by it.
        period_order.check_new_regular(cid, p['bs_year'], p['bs_month'])
    refs = [str(r) for r in (b.get('referencesRunIds') or ([b['referencesRunId']] if b.get('referencesRunId') else []))]
    if b['runType'] == RunType.ARREARS and not refs:
        raise BadRequestError('arrears runs need referencesRunId')
    emp_ids = b.get('employeeIds')
    fest = None
    if b.get('festivalRuleId'):
        # Add-on pay (PP-15): the festival allowance calculated from a festival rule (PS-4), paid by an off-cycle run.
        if b['runType'] != RunType.OFF_CYCLE:
            raise BadRequestError('a festival rule is paid by an add-on (off-cycle) run')
        fest = addon.festival_payees(cid, b['festivalRuleId'], p)
        if emp_ids is None:
            emp_ids = [r['employeeId'] for r in fest['rows']]
    if b['runType'] == RunType.FINAL_SETTLEMENT:
        if not (emp_ids and len(emp_ids) == 1):
            raise BadRequestError('final settlement runs need exactly one employeeId')
        ex = Employee.objects.for_company(cid).filter(pk=emp_ids[0]).values('exit_date').first()
        if not ex:
            raise NotFoundError('employee not found')
        if not ex['exit_date']:
            raise BadRequestError('final settlement needs an exit date on the employee record')
        if ex['exit_date'].isoformat() > p['end_ad']:
            raise BadRequestError('the exit date is after this period; pick the period containing the exit date')
        settlement.assert_one_settlement(cid, str(emp_ids[0]), ex['exit_date'].isoformat())
    if emp_ids:
        own = Employee.objects.for_company(cid).filter(pk__in=emp_ids).count()
        if own != len(set(emp_ids)):
            raise NotFoundError('one or more employees not found')
    for rid in dict.fromkeys(refs):
        ref = svc.get_run(cid, rid)
        if not ref['locked_at']:
            raise BadRequestError('referenced run must be locked')
        if b['runType'] == RunType.ARREARS and ref['run_type'] not in svc.ARREARS_SOURCES:
            raise BadRequestError('arrears can only correct a locked regular or final settlement run')
    params = {**({'employeeIds': emp_ids} if emp_ids is not None else {}), **({'noticePay': b['noticePay']} if b.get('noticePay') else {}),
              **({'referencesRunIds': list(dict.fromkeys(refs))} if b.get('referencesRunIds') else {}),
              **({'taxRecovery': b['taxRecovery']} if b.get('taxRecovery') else {})}
    if b['runType'] not in (RunType.REGULAR, RunType.FINAL_SETTLEMENT):
        # Rigo's Timing: made before or after the month's regular payroll was saved.
        params['timing'] = addon.timing(cid, p['id'])
    if fest:
        params['festivalRule'] = {'id': str(fest['rule']['id']), 'code': fest['rule']['code'], 'name': fest['rule']['name'],
                                  'fiscalYearStart': fest['fiscalYearStart']}
    with transaction.atomic():
        r = PayrollRun.objects.create(company_id=cid, period_id=p['id'], run_type=b['runType'], references_run_id=refs[0] if refs else None,
                                      params=params, notes=b.get('notes'), maker_id=user.id, name=b.get('name') or None,
                                      show_on_payslip=b['showOnPayslip'])
        audit('create', 'payroll_run', actor_id=user.id, row_id=str(r.pk), after=b)
        if fest:
            lines = addon.festival_inputs(fest, emp_ids)
            if lines:
                add_inputs(user, str(r.pk), {'inputs': lines})
    return {'id': str(r.pk)}


@transaction.atomic
def create_bonus_run(user: AuthUser, body: dict) -> dict:
    require_payroll(user)
    b = plain(validate(BonusRunIn, body))
    cid = _cid(user)
    p = svc.get_period(cid, b['periodId'])
    _projected_override(user, p['bs_year'], p['bs_month'], b.get('projectedOverride'), 'payroll_run', periodId=p['id'],
                        runType=RunType.BONUS)
    alloc = svc.bonus_allocation(cid, b['fiscalYearStart'], b['netProfit'])
    params = {'fiscalYearStart': b['fiscalYearStart'], 'netProfit': b['netProfit'], 'pool': alloc['pool'], 'bonusByEmployee': alloc['byEmployee'],
              'detail': alloc['detail'], 'employeeIds': list(alloc['byEmployee']),
              **({'taxRecovery': b['taxRecovery']} if b.get('taxRecovery') else {})}
    r = PayrollRun.objects.create(company_id=cid, period_id=p['id'], run_type=RunType.BONUS, params=params, maker_id=user.id)
    audit('create', 'payroll_run', actor_id=user.id, row_id=str(r.pk), after={'runType': 'bonus', 'pool': alloc['pool']})
    return {'id': str(r.pk), 'pool': alloc['pool'], 'allocation': alloc['detail']}


def run_payslips(run_id: str) -> list[dict]:
    """The payslips of a run (already loaded through the company), flagged ones first."""
    flagged = ExpressionWrapper(~Q(flags=[]), output_field=BooleanField())
    r = (Payslip.objects.filter(run_id=run_id).order_by(flagged.desc(), 'employee__emp_code')
         .values('id', 'employee_id', 'paid_days', 'lop_days', 'ot_hours', 'gross', 'tds', 'employee_statutory', 'employer_statutory',
                 'total_deductions', 'net', 'flags', 'published_at', emp_code=F('employee__emp_code'), name_en=F('employee__name_en')))
    return [strs(s, 'id', 'employee_id') for s in r]


def run_detail(user: AuthUser, id_: str) -> dict:
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    p = svc.get_period(cid, run['period_id'])
    # Gross, deductions and employer contributions as the payslips show them (PS-12).
    slips = ssf_presentation.present_rows(cid, run_payslips(run['id']))
    total = ((run.get('preflight') or {}).get('info') or {}).get('employees')
    state = period_order.run_state(run, saved=len(slips), total=total if isinstance(total, int) else None,
                                   published=sum(1 for x_ in slips if x_['published_at']))
    return {'run': {**run, 'state': state, 'totals': ssf_presentation.present_run_totals(cid, run)}, 'period': p, 'payslips': slips,
            'addOn': addon.describe(run, p['bs_year'], p['bs_month']),
            'changedSinceCalculation': [] if run['locked_at'] else pay_events.changed_since_compute(cid, run)}


def run_preflight(user: AuthUser, id_: str) -> dict:
    require_payroll(user)
    cid = _cid(user)
    with transaction.atomic():
        run = svc.get_run(cid, parse_uuid(id_))
        pf = svc.preflight(cid, run)
        if run['status'] in (RunStatus.DRAFT, RunStatus.PREFLIGHT_FAILED):
            svc.runs(cid).filter(pk=run['id']).update(status=RunStatus.DRAFT if pf['ok'] else RunStatus.PREFLIGHT_FAILED, preflight=pf)
    return pf


def _queued_message(n: int) -> str:
    return (f'{n} days of attendance are not calculated yet. They are queued, and the background worker calculates them '
            'within a few minutes; try again after that.')


def run_lock_attendance(user: AuthUser, id_: str, body: dict | None = None) -> dict:
    """Lock the period's attendance up to its cut-off (RigoHR's "Check for ABS / UPL till", AT-4; none: the period's
    end). Days of salaried employees that have no record yet, or no shift and the old classification, are calculated
    first (SEC-C-05): once the period is locked they could never be. Too many to do at once are queued, and the lock
    waits for them (409). The days after the cut-off are carried to the next run; this run's earlier carried days are
    recalculated and locked; re-opened employees are locked again."""
    from empora.attendance.service import lock_attendance
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    p = svc.get_period(cid, run['period_id'])
    asked = (body or {}).get('cutoff') if isinstance(body, dict) else None
    cutoff = salary_attendance.parse_cutoff(p, asked) if asked or not p.get('attendance_cutoff') else p['attendance_cutoff']
    if p['attendance_locked_at'] and p.get('attendance_cutoff') and asked and cutoff != p['attendance_cutoff']:
        raise ConflictError('attendance of the period is already locked up to '
                            f"{p['attendance_cutoff']}; the cut-off can no longer change")
    salaried = [e for e in svc.active_employees(cid, p, {}) if e['assignment']]
    done = {'recalculated': 0, 'queued': 0, 'failed': 0}
    if not p['attendance_locked_at']:
        done = completeness.refresh_days(completeness.employment_windows(salaried, p['start_ad'], cutoff,
                                                                         until=completeness.today()), 'payroll_lock')
        if done['queued']:
            raise ConflictError(_queued_message(done['queued']))
    with transaction.atomic():
        n = lock_attendance(cid, p['start_ad'], cutoff)
        carried = salary_attendance.carry(cid, p, completeness.employment_windows(salaried, p['start_ad'], p['end_ad']), cutoff)
        settled = salary_attendance.settle_carries(cid, run, p, [e['id'] for e in salaried])
        relocked = salary_attendance.relock(cid, run, {**p, 'attendance_cutoff': cutoff})
        svc.periods(cid).filter(pk=p['id']).update(attendance_locked_at=Coalesce(F('attendance_locked_at'), Now()),
                                                    attendance_cutoff=cutoff)
        audit('lock_attendance', 'payroll_period', actor_id=user.id, row_id=p['id'],
              after={'locked': n, 'calculatedFirst': done['recalculated'], 'failed': done['failed'], 'cutoff': cutoff,
                     'carried': carried, 'previousSettled': settled, 'relocked': relocked})
    return {'locked': n, 'calculatedFirst': done['recalculated'], 'failed': done['failed'], 'cutoff': cutoff,
            'carried': carried, 'previousSettled': settled}


def run_attendance_grid(user: AuthUser, id_: str, query: dict) -> dict:
    """RigoHR's Salary Attendance (AT-4): the run's employees, one code per day, totals P, Leave, ABS, UPL and DED (the
    late-arrival penalty days), the days paid and the loss of pay, and Calculated, Locked or Re-opened."""
    from empora.attendance_tools.services import penalty_unpaid_days
    from empora.reports.service import placed_in
    require_payroll(user)
    cid = _cid(user)
    q = plain(validate(AttendanceGridIn, query))
    run = svc.get_run(cid, parse_uuid(id_))
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    emps = [e for e in svc.active_employees(cid, p, run) if e['assignment']]
    if q.get('branchId') or q.get('orgUnitId'):
        keep = {str(i) for i in Employee.objects.for_company(cid).filter(placed_in(cid, q, ref='pk', on=p['end_ad']))
                .values_list('id', flat=True)}
        emps = [e for e in emps if str(e['id']) in keep]
    if q.get('employeeId'):
        emps = [e for e in emps if str(e['id']) == str(q['employeeId'])]
    emps.sort(key=lambda e: e['emp_code'])
    return salary_attendance.grid(cid, run, p, emps,
                                  penalty_days=lambda eid: penalty_unpaid_days(eid, p['bs_year'], p['bs_month']),
                                  lop_of=lambda eid, lo, hi: svc._attendance(eid, lo, hi)['lop'])


def run_attendance_grid_csv(user: AuthUser, id_: str, query: dict) -> tuple[str, str]:
    from empora.reports.csv import to_csv
    g = run_attendance_grid(user, id_, query)
    cols = [{'key': 'emp_code', 'header': 'Emp code'}, {'key': 'name_en', 'header': 'Name'},
            *({'key': d, 'header': d} for d in g['days']),
            *({'key': k, 'header': h} for k, h in (('present', 'P'), ('leave', 'Leave'), ('absent', 'ABS'), ('upl', 'UPL'),
                                                    ('ded', 'DED'), ('paid_days', 'Paid days'), ('lop_days', 'Loss of pay'),
                                                    ('status', 'Status')))]
    rows = [{**r, **{d: (c['code'] + (' (carried)' if c['carried'] else '')) for d, c in r['days'].items()}} for r in g['rows']]
    return f"salary-attendance-{g['period']['startAd']}.csv", to_csv(cols, rows)


def run_reopen_attendance(user: AuthUser, id_: str, employee_id: str, body: dict | None) -> dict:
    """Re-open one employee's attendance in a run that is not locked (AT-4), with a reason."""
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    reason = (body or {}).get('reason') if isinstance(body, dict) else None
    return salary_attendance.reopen(cid, run, p, str(parse_uuid(employee_id)), reason if isinstance(reason, str) else '',
                                    user.id)


def run_missing_days(user: AuthUser, id_: str) -> dict:
    """'Calculate missing days': the days this run pays that have no attendance record, or no shift and the old
    classification, are calculated now (or queued when there are many). Writes attendance only, never payroll."""
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    pp = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    if pp.get('attendance_locked_at'):
        raise ConflictError('attendance for the period is locked, so days without a record can no longer be calculated; '
                            'calculate the run anyway with a reason (they are then paid as worked)')
    emps = svc.salary_day_employees(cid, run, pp, svc.active_employees(cid, pp, run))
    done = completeness.refresh_days(completeness.employment_windows(emps, pp['start_ad'], pp['end_ad'], until=completeness.today()),
                                     'payroll_check')
    audit('missing_days', 'payroll_run', actor_id=user.id, row_id=run['id'], after=done)
    return {**done, **({'message': _queued_message(done['queued'])} if done['queued'] else {})}


def no_shift_report(user: AuthUser, query: dict) -> dict:
    """Employees with a salary and days that nothing schedules, for a BS month (default: the current one)."""
    require_payroll(user)
    q = plain(validate(NoShiftQueryIn, query))
    if (q.get('bsYear') is None) != (q.get('bsMonth') is None):
        raise BadRequestError('give both bsYear and bsMonth, or neither')
    if q.get('bsYear') is None:
        bs = ad_to_bs(completeness.today())
        q['bsYear'], q['bsMonth'] = bs.year, bs.month
    try:
        r = completeness.no_shift_report(_cid(user), q['bsYear'], q['bsMonth'])
    except BsRangeError as e:
        raise BadRequestError(str(e)) from e
    return {**r, 'format': q['format']}


def get_input_run(user: AuthUser, id_: str) -> dict:
    """The run inputs are added to (404 for another company's run, before any form is drawn)."""
    require_payroll(user)
    return svc.get_run(_cid(user), parse_uuid(id_))


def add_inputs(user: AuthUser, id_: str, body: dict) -> dict:
    run = get_input_run(user, id_)
    cid = _cid(user)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change")
    b = plain(validate(InputsIn, body))
    reversible = _check_input_amounts(cid, b['inputs'])
    if any(i['componentCode'] in TAX_ADJUSTMENTS and not (i.get('note') or '').strip() for i in b['inputs']):
        raise BadRequestError('a tax adjustment needs a reason in its note')
    # A run scoped to named employees only pays them; an input for anyone else would be silently dropped.
    scoped_ids = run['params'].get('employeeIds')
    scoped = set(str(e) for e in scoped_ids) if isinstance(scoped_ids, list) else None
    outside = [e for e in dict.fromkeys(i['employeeId'] for i in b['inputs']) if e not in scoped] if scoped is not None else []
    if outside:
        n = len(scoped)
        raise BadRequestError(f"this run only includes {n} named {'employee' if n == 1 else 'employees'}; {len(outside)} input "
                              f"{'employee is' if len(outside) == 1 else 'employees are'} not in it")
    mine = {str(e) for e in Employee.objects.for_company(cid).filter(pk__in={i['employeeId'] for i in b['inputs']})
            .values_list('id', flat=True)}
    for i in b['inputs']:
        assert_not_self(user, i['employeeId'], 'another HR or payroll user must add pay inputs for you')
    if len(mine) == len({i['employeeId'] for i in b['inputs']}):
        # After the scope and company checks, so those keep their own answers (B20).
        _check_input_heads(cid, run, b['inputs'])
    with transaction.atomic():
        rows = [PayrollInput(run_id=run['id'], employee_id=i['employeeId'], component_code=i['componentCode'],
                             amount=i.get('amount') or '0', units=i.get('units'), note=i.get('note'), created_by_id=user.id)
                for i in b['inputs'] if i['employeeId'] in mine]
        if len(rows) != len(b['inputs']):
            raise NotFoundError('one or more employees do not belong to this company')
        PayrollInput.objects.bulk_create(rows)
        added = len(rows)
        run_steps.clear(cid, run['id'], 'inputs')   # PP-22: an input changed, so Inputs and Review are signed off again
        # New inputs invalidate a maker review; the run must be recomputed and reviewed again.
        if run['status'] == RunStatus.REVIEWED:
            svc.runs(cid).filter(pk=run['id']).update(status=RunStatus.COMPUTED, reviewed_at=None)
        negative = sum(1 for i in b['inputs'] if i['componentCode'] in reversible and (i.get('amount') or '').startswith('-'))
        audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'], after={'count': added, **({'negative': negative} if negative else {})})
    return {'added': added}


# Rigo's Tax Adjustment (PP-12): signed amounts added to this month's income tax (TDS_ADJ) and social security tax
# (SST_ADJ) after they are worked out. They are inputs, not heads, and each needs a reason.
TAX_ADJUSTMENTS = ('TDS_ADJ', 'SST_ADJ')


def _check_input_amounts(cid: str, lines: list[dict]) -> set[str]:
    """Known active earning/deduction codes; a non-zero amount, negative only on an earning that allows reversals.
    Returns the codes that allow negative amounts."""
    rows = dict(components(cid).filter(active=True, type__in=ACTIVE_INPUT_TYPES).values_list('code', 'allow_negative'))
    rows.update({c: True for c in TAX_ADJUSTMENTS})
    reversible = {c for c, neg in rows.items() if neg}
    unknown = [c for c in dict.fromkeys(i['componentCode'] for i in lines) if c not in rows]
    if unknown:
        raise BadRequestError(f"unknown or inactive component code(s): {', '.join(unknown)}")
    with localcontext(ENGINE_CONTEXT):
        for i in lines:
            if i.get('units') is not None:
                continue   # the units of a rate head (PS-21), checked against the head below
            v = D(i['amount'])
            if v.is_zero():
                raise BadRequestError('input amounts must be positive')
            if v < 0 and i['componentCode'] not in reversible:
                raise BadRequestError(f"input amounts must be positive ({i['componentCode']} does not allow negative amounts; "
                                      'only earnings marked for reversals do, such as ARREARS)')
    return reversible


# Built-in heads the engine works out itself and never adds a one-time amount to (engines/payroll/compute.py): SSF,
# PF, gratuity, CIT, TDS, loan recovery and the totals. OT, FESTIVAL and LEAVE_ENCASH do take one-time amounts.
IGNORES_INPUTS = BUILTIN - ONE_TIME_BUILTIN


def _check_input_heads(cid: str, run: dict, lines: list[dict]) -> None:
    """Refuse, all or nothing, every line the calculation would ignore (B20): an employee the run does not pay or who
    has no salary for its period, a head outside the employee's salary structure for the period, a head worked out by
    a formula, and the built-ins above. Each refused line is listed with its reason in `details`."""
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    wanted = {i['employeeId'] for i in lines}
    emps = {e['id']: e for e in svc.active_employees(cid, p, run) if e['id'] in wanted}
    codes = {str(i): c for i, c in Employee.objects.for_company(cid).filter(pk__in=wanted).values_list('id', 'emp_code')}
    heads: dict[str, dict[str, dict]] = {}
    from .loans import scheme_codes
    loan_heads = scheme_codes(cid)   # recovered from the loans and advances themselves (PS-10)
    refused = []
    for n, i in enumerate(lines, start=1):
        emp, code = emps.get(i['employeeId']), i['componentCode']
        reason = None
        if emp is None:
            reason = 'this run does not pay this employee (not employed in its period, or paid by a final settlement)'
        elif not emp['assignment']:
            reason = 'this employee has no salary assignment for the period'
        else:
            sv = str(emp['assignment']['structure_version_id'])
            if sv not in heads:
                heads[sv] = {c['code']: c for c in svc.components_for(cid, sv)}
            head = heads[sv].get(code)
            if code in TAX_ADJUSTMENTS:
                pass
            elif head is None:
                reason = "not in this employee's salary structure"
            elif i.get('units') is not None and not head.get('rateBasis'):
                reason = 'not a rate head, so it takes an amount, not units'
            elif head['formula']:
                reason = 'worked out by a formula, so a one-time amount would be ignored'
            elif code in IGNORES_INPUTS or code in loan_heads:
                reason = 'worked out by Empora, so a one-time amount would be ignored'
        if reason:
            refused.append({'line': n, 'employeeId': i['employeeId'], 'employeeCode': codes.get(i['employeeId']),
                            'code': code, 'reason': reason})
    if refused:
        first = '; '.join(f"line {r['line']}, {r['employeeCode'] or r['employeeId']} {r['code']}: {r['reason']}" for r in refused[:3])
        more = f' (and {len(refused) - 3} more)' if len(refused) > 3 else ''
        raise BadRequestError(f'{len(refused)} input{"s" if len(refused) != 1 else ""} would be ignored by the calculation, '
                              f'so nothing was saved: {first}{more}', details=refused)


def input_heads(user: AuthUser, id_: str, employee_id: str | None) -> dict:
    """The heads one employee can take a one-time input on in this run (PS-3): the earnings and deductions of their
    salary structure for the run's period that are not worked out by a formula or by Empora. Empty, with the reason,
    when the run does not pay them or they have no salary for the period."""
    run = get_input_run(user, id_)
    cid = _cid(user)
    eid = parse_uuid(employee_id or '')
    p = svc.pay_period(cid, run, svc.get_period(cid, run['period_id']))
    emp = next((e for e in svc.active_employees(cid, p, run) if e['id'] == str(eid)), None)
    if emp is None:
        return {'codes': [], 'reason': 'this run does not pay this employee (not employed in its period, or paid by a final settlement)'}
    if not emp['assignment']:
        return {'codes': [], 'reason': 'this employee has no salary assignment for the period'}
    heads = svc.components_for(cid, str(emp['assignment']['structure_version_id']))
    codes = [h['code'] for h in sorted(heads, key=lambda h: (h['sortOrder'], h['code']))
             if h['type'] in ACTIVE_INPUT_TYPES and not h['formula'] and h['code'] not in IGNORES_INPUTS]
    return {'codes': [*codes, *TAX_ADJUSTMENTS], 'reason': None}


INPUT_FIELDS = ('id', 'employee_id', 'component_code', 'amount', 'units', 'note')


def _input_row(run: dict, input_id: str):
    found = PayrollInput.objects.filter(pk=parse_uuid(input_id), run_id=run['id'])
    row = found.values(*INPUT_FIELDS).first()
    if not row:
        raise NotFoundError('input not found')
    return found, strs(row, 'id', 'employee_id')


def _inputs_changed(cid: str, run: dict) -> None:
    """A changed input invalidates the maker review: the run is recalculated and reviewed again, and the Inputs and
    Review steps are signed off again (PP-22)."""
    run_steps.clear(cid, run['id'], 'inputs')
    if run['status'] == RunStatus.REVIEWED:
        svc.runs(cid).filter(pk=run['id'], status=RunStatus.REVIEWED).update(status=RunStatus.COMPUTED, reviewed_at=None)


def update_input(user: AuthUser, id_: str, input_id: str, body: dict) -> dict:
    """Correct a one-time input before the run is approved (audited, before and after)."""
    run = get_input_run(user, id_)
    cid = _cid(user)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change" + (' (reopen it first)' if run['status'] == RunStatus.APPROVED else ''))
    b = plain(validate(InputPatchIn, body))
    with transaction.atomic():
        found, cur = _input_row(run, input_id)
        assert_not_self(user, cur['employee_id'], 'another HR or payroll user must change pay inputs for you')
        changes = {}
        if b.get('amount') is not None:
            _check_input_amounts(cid, [{'componentCode': cur['component_code'], 'amount': b['amount']}])
            changes['amount'] = b['amount']
        if 'note' in b:
            changes['note'] = b['note'] or None
        if not changes:
            raise BadRequestError('nothing to change: send amount or note')
        found.update(**changes)
        _inputs_changed(cid, run)
        audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'],
              before={'input': {**cur, 'amount': str(cur['amount'])}}, after={'inputId': cur['id'], **changes})
    return {'ok': True}


def delete_input(user: AuthUser, id_: str, input_id: str) -> dict:
    """Remove a one-time input before the run is approved (audited with what was removed)."""
    run = get_input_run(user, id_)
    cid = _cid(user)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change" + (' (reopen it first)' if run['status'] == RunStatus.APPROVED else ''))
    with transaction.atomic():
        found, cur = _input_row(run, input_id)
        assert_not_self(user, cur['employee_id'], 'another HR or payroll user must change pay inputs for you')
        found.delete()
        _inputs_changed(cid, run)
        audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'], before={'input': {**cur, 'amount': str(cur['amount'])}},
              after={'deleted': cur['id']})
    return {'ok': True}


def run_tax(user: AuthUser, id_: str) -> dict:
    """Rigo's Tax Adjustment step (PP-12): per payslip of the run, the SST and TDS worked out, the adjustments and the
    tax withheld."""
    run = get_input_run(user, id_)
    rows = []
    with localcontext(ENGINE_CONTEXT):
        for s in (Payslip.objects.for_company(_cid(user)).filter(run_id=run['id']).order_by('employee__emp_code')
                  .values('employee_id', 'tds', tax=F('inputs_snapshot__result__tax'), emp_code=F('employee__emp_code'),
                          name_en=F('employee__name_en'))):
            t = s['tax'] or {}
            sst = sst_part(s['tds'], t)
            split = 'calculatedIncomeTax' in t
            rows.append({'employeeId': str(s['employee_id']), 'empCode': s['emp_code'], 'name': s['name_en'],
                         'sst': t.get('calculatedSst') or to_fixed(sst, 2),
                         'tds': t.get('calculatedIncomeTax') if split else t.get('calculatedTds') or to_fixed(D(s['tds']) - sst, 2),
                         'sstAdjustment': t.get('sstAdjustment') or '0.00', 'tdsAdjustment': t.get('tdsAdjustment') or '0.00',
                         'adjustedSst': to_fixed(sst, 2), 'adjustedTds': to_fixed(D(s['tds']) - sst, 2),
                         'adjusted': 'calculatedTds' in t})
    return {'rows': rows}


def remove_tax_adjustments(user: AuthUser, id_: str) -> dict:
    """Rigo's 'Delete Everyone's Tax Adjustment': every TDS_ADJ and SST_ADJ input of the run (audited). Recalculate
    the run to restore the calculated tax."""
    run = get_input_run(user, id_)
    cid = _cid(user)
    if run['status'] not in INPUT_STATUSES:
        raise ConflictError(f"run is {run['status']}; inputs can no longer change")
    with transaction.atomic():
        found = PayrollInput.objects.for_company(cid).filter(run_id=run['id'], component_code__in=TAX_ADJUSTMENTS)
        removed = [{**strs(r, 'id', 'employee_id'), 'amount': str(r['amount'])} for r in found.values(*INPUT_FIELDS)]
        found.delete()
        if removed:
            _inputs_changed(cid, run)
            audit('inputs', 'payroll_run', actor_id=user.id, row_id=run['id'], before={'taxAdjustments': removed},
                  after={'deleted': len(removed)})
    return {'removed': len(removed)}


def list_inputs(user: AuthUser, id_: str) -> dict:
    run = get_input_run(user, id_)
    r = (PayrollInput.objects.filter(run_id=run['id']).order_by('employee__emp_code')
         .values('id', 'employee_id', 'component_code', 'amount', 'units', 'note', 'created_at', emp_code=F('employee__emp_code'),
                 added_by=F('created_by__name')))
    return {'inputs': [{**strs(i, 'id', 'employee_id'), 'created_at': iso_ms(i['created_at'])} for i in r]}


def compute(user: AuthUser, id_: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(ComputeIn, body or {})
    override = {'reason': b['overrideReason'], 'roles': list(user.roles)} if b.get('overrideReason') else None
    return svc.compute_run(_cid(user), parse_uuid(id_), user.id, override)


def review(user: AuthUser, id_: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(ReviewIn, body or {})
    svc.review_run(_cid(user), parse_uuid(id_), user.id, b.get('notes'))
    return {'ok': True}


def approve(user: AuthUser, id_: str) -> dict:
    require_payroll(user)
    return {'ok': True, **svc.approve_run(_cid(user), parse_uuid(id_), user.id, user.roles)}


def lock(user: AuthUser, id_: str) -> dict:
    require_payroll(user)
    return svc.lock_run(_cid(user), parse_uuid(id_), user.id)


def publish(user: AuthUser, id_: str) -> dict:
    require_payroll(user)
    return {'published': svc.publish_run(_cid(user), parse_uuid(id_), user.id)}


def reject(user: AuthUser, id_: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(ReasonIn, body or {})
    return {'ok': True, **svc.reject_run(_cid(user), parse_uuid(id_), user.id, user.roles, b['reason'])}


def reopen(user: AuthUser, id_: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(ReasonIn, body or {})
    return {'ok': True, **svc.reopen_run(_cid(user), parse_uuid(id_), user.id, user.roles, b['reason'])}


def cancel(user: AuthUser, id_: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(ReasonIn, body or {})
    return {'ok': True, **svc.cancel_run(_cid(user), parse_uuid(id_), user.id, user.roles, b['reason'])}


def mark(user: AuthUser, id_: str, to: str, body: dict | None) -> dict:
    require_payroll(user)
    b = validate(MarkIn, body or {})
    return {'ok': True, **svc.mark_run(_cid(user), parse_uuid(id_), user.id, user.roles, to, b.get('reference') or None)}


# ---------------------------------------------------------------- outputs (plan §11.10)

def ssf_sheet(user: AuthUser, id_: str) -> tuple[str, str]:
    require_payroll(user)
    cid = _cid(user)
    run = svc.get_run(cid, parse_uuid(id_))
    employer = (get_setting(cid, 'company.profile', {}) or {}).get('ssfEmployerId')
    return f"ssf-{run['id']}.csv", ssf_sheet_csv(run['id'], employer)


def salary_sheet_for(user: AuthUser, id_: str, query: dict) -> tuple[str, dict]:
    """(format, sheet). JSON, ?format=csv for Excel, ?format=html to print. Audited like the TS route."""
    require_payroll(user)
    fmt = validate(SheetQueryIn, query)['format']
    sheet = salary_sheet(_cid(user), parse_uuid(id_), reveal=fmt == 'csv')
    if not sheet:
        raise NotFoundError('payroll run not found')
    # The employer's SSF inside gross, as Rigo shows it, unless the company chose otherwise (PS-12).
    sheet = ssf_presentation.present_sheet(sheet, ssf_presentation.mode(_cid(user)))
    if not sheet['rows'] and fmt != 'json':
        raise ConflictError('this run has no payslips yet; calculate it first')
    audit('salary_sheet', 'payroll_run', actor_id=user.id, row_id=sheet['run']['id'], after={'format': fmt})
    return fmt, sheet


def month_sheet_for(user: AuthUser, query: dict) -> tuple[str, dict]:
    """(format, sheet): Rigo's Monthly Salary Sheet, every locked run of a BS month (or one), with the report filters.
    The file carries full PAN and account numbers; every view is audited."""
    from .salary_sheet import month_sheet
    from .serializers import SalarySheetQueryIn
    require_payroll(user)
    qy = plain(validate(SalarySheetQueryIn, query))
    sheet = month_sheet(_cid(user), qy, reveal=qy['format'] == 'csv')
    audit('salary_sheet', 'payroll_period', actor_id=user.id, row_id=f"{qy['bsYear']}-{qy['bsMonth']:02d}",
          after={'format': qy['format'], 'runId': str(qy['runId']) if qy.get('runId') else None, 'rows': len(sheet['rows'])})
    return qy['format'], sheet


# ---------------------------------------------------------------- payslips (employee self-service, plan §13.7)

def can_see_payslip(user: AuthUser, employee_id: str) -> bool:
    return has_module(user, 'payroll') or user.employee_id == str(employee_id)


def payslips(company_id: str):
    """Payslips of the company's runs."""
    return Payslip.objects.filter(run__company_id=company_id)


def list_payslips(user: AuthUser, query: dict) -> dict:
    qy = plain(validate(PayslipsQueryIn, query))
    employee_id = qy.get('employeeId') or user.employee_id
    if not employee_id:
        raise BadRequestError('employeeId required')
    assert_manages(user, employee_id)   # 404 outside the company, 403 for unrelated employees
    if not can_see_payslip(user, employee_id):
        raise ForbiddenError('payslips are visible to the employee and to HR only')
    qs = payslips(_cid(user)).filter(employee_id=employee_id)
    if not has_module(user, 'payroll'):
        qs = qs.filter(published_at__isnull=False)
    fy = qy.get('fiscalYearStart')
    if fy is not None:
        qs = qs.filter(Q(run__period__bs_month__gte=4, run__period__bs_year=fy) | Q(run__period__bs_month__lt=4, run__period__bs_year=fy + 1))
    r = (qs.order_by('-run__period__bs_year', '-run__period__bs_month', '-created_at')
         .values('id', 'run_id', 'paid_days', 'lop_days', 'ot_hours', 'gross', 'tds', 'total_deductions', 'net', 'published_at',
                 run_type=F('run__run_type'), run_name=F('run__name'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'),
                 locked_at=F('run__locked_at')))
    return {'payslips': ssf_presentation.present_rows(_cid(user), [strs(s, 'id', 'run_id') for s in r])}


PAYSLIP_FIELDS = ('id', 'run_id', 'employee_id', 'inputs_snapshot', 'rule_version_ids', 'bs_days_in_month', 'paid_days', 'lop_days',
                  'ot_hours', 'gross', 'taxable', 'tds', 'employee_statutory', 'employer_statutory', 'total_deductions', 'net', 'ytd',
                  'explain', 'flags', 'published_at', 'created_at')


def load_payslip(user: AuthUser, id_: str) -> tuple[dict, list[dict]]:
    pid = parse_uuid(id_)
    row = (payslips(company_id_of(user)).filter(pk=pid)
           .annotate(department=department_on(OuterRef('run__period__end_ad'), 'employee_id'))
           .values(*PAYSLIP_FIELDS, 'department', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                   name_ne=F('employee__name_ne'), designation=F('employee__designation'), ssf_id=F('employee__ssf_id'),
                   bank_account_last4=F('employee__bank_account_last4'), pan_enc=F('employee__pan_enc'),
                   company_en=F('run__company__name_en'), company_ne=F('run__company__name_ne'), bs_year=F('run__period__bs_year'),
                   bs_month=F('run__period__bs_month'), start_ad=F('run__period__start_ad'), end_ad=F('run__period__end_ad'),
                   locked_at=F('run__locked_at'), company_id=F('run__company_id'), run_type=F('run__run_type'), run_name=F('run__name'))
           .first())
    if not row:
        raise NotFoundError('payslip not found')
    row = strs(row, 'id', 'run_id', 'employee_id', 'company_id')
    row['start_ad'], row['end_ad'] = row['start_ad'].isoformat(), row['end_ad'].isoformat()
    if not can_see_payslip(user, row['employee_id']):
        raise ForbiddenError()
    if not has_module(user, 'payroll') and not row['published_at']:
        raise NotFoundError('payslip not found')
    lines = list(PayslipLine.objects.filter(payslip_id=pid).order_by('sort_order')
                 .values('type', 'name_en', 'name_ne', 'amount', 'basis', 'sort_order', code=F('component_code')))
    hold = (PayrollHold.objects.filter(run_id=row['run_id'], employee_id=row['employee_id'],
                                       status__in=(PayrollHold.Status.HELD, PayrollHold.Status.RELEASING))
            .values('status', 'reason').first())
    row['held'] = {'status': hold['status'], 'reason': hold['reason'] if has_module(user, 'payroll') else None} if hold else None
    # The employer's SSF inside gross, as Rigo shows it, unless the company chose otherwise (PS-12): shown only.
    lines, shown = ssf_presentation.present_lines(
        lines, {k: row[k] for k in ('gross', 'total_deductions', 'employer_statutory')}, ssf_presentation.mode(row['company_id']))
    row.update(shown)
    return row, lines


def payslip_company(company_id: str, row: dict) -> dict:
    """The company block of a payslip (AD-26): its name, postal address and registration number, from the company profile."""
    from empora.company_settings.address import full_address
    profile = get_setting(company_id, 'company.profile', {}) or {}
    return {'nameEn': row['company_en'], 'nameNe': row['company_ne'], 'address': full_address(profile),
            'registrationNo': (profile.get('registrationNo') or '').strip() or None}


def payslip_detail(user: AuthUser, id_: str) -> dict:
    row, lines = load_payslip(user, id_)
    rest = {k: v for k, v in row.items() if k not in ('pan_enc', 'inputs_snapshot')}
    # Rigo's "Pay Change Events this month": the approved changes of pay effective inside the payslip's period (PP-13).
    from .pay_changes import approved_rows
    keep = ('effective', 'code', 'head', 'before', 'after', 'difference', 'reason')
    changes = ([{k: c[k] for k in keep} for c in approved_rows(_cid(user), from_=str(row['start_ad']), to=str(row['end_ad']),
                                                               employee_ids=[str(row['employee_id'])])]
               if row.get('start_ad') and row.get('employee_id') else [])
    return {'payslip': rest, 'company': payslip_company(_cid(user), row), 'lines': lines, 'tax': ((row.get('inputs_snapshot') or {}).get('result') or {}).get('tax'),
            'payChanges': changes}


def _month_projected(bs_year: int, bs_month: int) -> bool:
    from empora.core.bs_months import month_status
    try:
        return month_status(bs_year, bs_month)['projected']
    except BsRangeError:
        return False


def payslip_html(user: AuthUser, id_: str) -> str:
    row, lines = load_payslip(user, id_)
    pol = get_setting(_cid(user), 'payslip.policy', {}) or {}
    numerals = 'devanagari' if pol.get('numerals') == 'devanagari' else 'latin'
    pan = field_cipher().decrypt(bytes(row['pan_enc']), f"employee:{row['employee_id']}:pan") if row['pan_enc'] is not None else None
    ytd = row.get('ytd') or {}
    return render_payslip_html({
        'company': payslip_company(_cid(user), row), 'payslipId': row['id'], 'numerals': numerals,
        'employee': {'code': row['emp_code'], 'nameEn': row['name_en'], 'nameNe': row['name_ne'], 'designation': row['designation'],
                     'department': row['department'], 'panMasked': f'*****{pan[-4:]}' if pan else None,
                     'ssfMasked': f"*******{str(row['ssf_id'])[-4:]}" if row['ssf_id'] else None,
                     'bankMasked': f"****{row['bank_account_last4']}" if row['bank_account_last4'] else None},
        'period': {'bsYear': row['bs_year'], 'bsMonth': row['bs_month'], 'startAd': row['start_ad'], 'endAd': row['end_ad'],
                   'projected': _month_projected(row['bs_year'], row['bs_month'])},
        'paidDays': str(row['paid_days']), 'lopDays': str(row['lop_days']), 'otHours': str(row['ot_hours']),
        'lines': [{'code': ln['code'], 'type': ln['type'], 'nameEn': ln['name_en'], 'nameNe': ln['name_ne'], 'amount': str(ln['amount'])} for ln in lines],
        'gross': str(row['gross']), 'totalDeductions': str(row['total_deductions']), 'employerStatutory': str(row['employer_statutory']),
        'net': str(row['net']), 'ytd': {'gross': ytd.get('gross') or '0', 'tds': ytd.get('tds') or '0', 'statutory': ytd.get('statutory') or '0'},
        'explain': row.get('explain') or [], 'held': bool(row['held']),
    })


def has_nul(v) -> bool:
    if isinstance(v, str):
        return '\x00' in v
    if isinstance(v, dict):
        return any(has_nul(k) or has_nul(x_) for k, x_ in v.items())
    if isinstance(v, (list, tuple)):
        return any(has_nul(x_) for x_ in v)
    return False
