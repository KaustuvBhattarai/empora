"""
The payroll voucher setting and the salary journal (docs/rigo-parity/08-payroll-setup.md PS-11,
09-payroll-reports.md PR-5), as Rigo's Voucher Setting and Salary Journal (Accounting Voucher) at Hulas.

* Accounts have a kind (Pay = debit, Deduction = credit, Net Pay = balance) and a level of detail: one line per
  employee (Employee-wise), or one per branch, department, cost centre or for the company (SUM ...).
* Every pay head (salary component) and system line is associated with an account. The system lines: SST (the 1%
  social security tax inside TDS, split from it with the payslip's own tax computation), NET_PAY (net salary) and
  <code>_PAYABLE, the credit side of an employer contribution (SSF_ER_PAYABLE: the employer's SSF share owed to the
  fund; mapped with SSF_EE to Rigo's SSF Deduction account it makes the 31% line).
* The journal of locked runs: earnings and employer contributions are debits (positive), deductions, the payable
  side of employer contributions and net pay are credits (negative); amounts going to the same account and group are
  added up. Rigo's columns and order: employee deduction lines, then net-pay lines, then expense lines; Description is
  "<Month> <Year>". Branch, department and cost centre come from the placement saved with each payslip.
* A head with an amount but no account is named, and the download is refused until it is mapped, so a voucher that
  leaves money out is never posted. On screen the journal still shows (with the difference it leaves).
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from decimal import localcontext

from django.db import transaction
from django.db.models import Count, F, Q
from rest_framework import serializers

from engines.payroll.numeric import ENGINE_CONTEXT, D

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.bsdate import bs_month_name
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Branch, Company, Employee, EmployeeLedgerCode, GlAccount, GlMapping, OrgUnit, PayrollRun, Payslip,
                              PayslipLine, SalaryComponent)

from .numbers import fx
from .salary_sheet import csv_text
from .serializers import bs_month, text

Kind = GlAccount.Kind
Detail = GlAccount.Detail
SST, NET_PAY, ROUNDING = 'SST', 'NET_PAY', 'ROUNDING'
PAYABLE = '_PAYABLE'
LINE_TYPES = (PayslipLine.Type.EARNING, PayslipLine.Type.DEDUCTION, PayslipLine.Type.EMPLOYER_CONTRIBUTION)
COLUMNS = ('Grouped by', 'Group code', 'Account name', 'Account code', 'Name', 'Employee ledger code', 'Amount', 'Description')
BLOCK = {Kind.DEDUCTION: 0, Kind.NET_PAY: 1, Kind.PAY: 2}

# Rigo's voucher setting at Hulas (Payroll › Options › Voucher Setting, read 27 and 30 Nov): the 8 accounts and the
# associations that have an Empora head. Migration 0111 applies the same to every company it finds.
RIGO_ACCOUNTS = (('IEX131010', 'Gross Salary', Kind.PAY, Detail.SUM_BRANCH),
                 ('CAS121014', 'Vehicle Scheme', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('CAS121010', 'Salary Advance', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('CLI141112', 'CIT', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('CLI141113', 'SSF Deduction', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('LA2061104', 'SST', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('CLI141313', 'TDS', Kind.DEDUCTION, Detail.EMPLOYEE),
                 ('CLI141111', 'Net Salary', Kind.NET_PAY, Detail.EMPLOYEE))
RIGO_BY_CODE = {'BASIC': 'IEX131010', 'DA': 'IEX131010', 'HRA': 'IEX131010', 'ALLOWANCE': 'IEX131010', 'OT': 'IEX131010',
                'FESTIVAL': 'IEX131010', 'LEAVE_ENCASH': 'IEX131010', 'SSF_ER': 'IEX131010', 'PF_ER': 'IEX131010',
                'GRATUITY': 'IEX131010', 'OYVS': 'CAS121014', 'SALA': 'CAS121010', 'CIT': 'CLI141112', 'SSF_EE': 'CLI141113',
                'SSF_ER_PAYABLE': 'CLI141113', SST: 'LA2061104', 'TDS': 'CLI141313', NET_PAY: 'CLI141111'}
# Rigo's mapped heads by name, for pay components brought over from Rigo under their own codes.
RIGO_BY_NAME = {**{n: ('IEX131010', 'pay') for n in (
    'basic salary', 'ssf contribution', 'dearness allowance', 'rf contribution', 'other allowance', 'house rent allowance',
    'site allowance', 'fuel allowance', 'dashain allowance', 'income adjustment', 'overtime', 'skilled manpower',
    'social security fund', 'gratuity', 'fuel and maintenance', 'leave encashment')},
    'own your vehicle scheme': ('CAS121014', 'deduction'), 'salary advance deduction': ('CAS121010', 'deduction'),
    'ssf deduction': ('CLI141113', 'deduction')}


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


# ---------------------------------------------------------------- heads (Rigo's Association list)

def heads(company_id: str) -> list[dict]:
    """Every pay head and system line a voucher can carry, in payslip order: the company's components (active or not,
    as Rigo lists archived heads too), the payable side of each employer contribution, then SST, rounding and net pay."""
    comps = list(SalaryComponent.objects.for_company(company_id).filter(type__in=LINE_TYPES)
                 .order_by('sort_order', 'code').values('code', 'name_en', 'type', 'active'))
    out = []
    for c in comps:
        side = 'debit' if c['type'] in (SalaryComponent.Type.EARNING, SalaryComponent.Type.EMPLOYER_CONTRIBUTION) else 'credit'
        out.append({'head': c['code'], 'name': c['name_en'], 'type': c['type'], 'side': side, 'active': c['active']})
    for c in comps:
        if c['type'] == SalaryComponent.Type.EMPLOYER_CONTRIBUTION:
            out.append({'head': c['code'] + PAYABLE, 'name': f"{c['name_en']}: payable", 'type': 'system', 'side': 'credit',
                        'active': c['active']})
    out += [{'head': SST, 'name': 'SST (social security tax, the 1% in TDS)', 'type': 'system', 'side': 'credit', 'active': True},
            {'head': ROUNDING, 'name': 'Rounding', 'type': 'system', 'side': 'either', 'active': True},
            {'head': NET_PAY, 'name': 'Net Salary', 'type': 'system', 'side': 'credit', 'active': True}]
    return out


# ---------------------------------------------------------------- Rigo's setting

@transaction.atomic
def seed_rigo_voucher(company_id: str) -> dict[str, int]:
    """Rigo's accounts and associations; adds what is missing and never changes an account or mapping that exists."""
    have = {a.code: a for a in GlAccount.objects.for_company(company_id)}
    added = 0
    for code, name, kind, detail in RIGO_ACCOUNTS:
        if code not in have:
            have[code] = GlAccount.objects.create(company_id=company_id, code=code, name=name, kind=kind, detail=detail)
            added += 1
    mapped = set(GlMapping.objects.for_company(company_id).values_list('head', flat=True))
    new: dict[str, GlAccount] = {}
    for head, code in RIGO_BY_CODE.items():
        if head not in mapped and code in have:
            new[head] = have[code]
    for c in SalaryComponent.objects.for_company(company_id).filter(type__in=LINE_TYPES).values('code', 'name_en', 'type'):
        hit = RIGO_BY_NAME.get((c['name_en'] or '').strip().lower())
        if not hit or c['code'] in mapped or c['code'] in new:
            continue
        code, side = hit
        ok = (c['type'] == SalaryComponent.Type.DEDUCTION) == (side == 'deduction')
        if ok and code in have:
            new[c['code']] = have[code]
    GlMapping.objects.bulk_create([GlMapping(company_id=company_id, head=h, account=a) for h, a in new.items()], ignore_conflicts=True)
    return {'accounts': added, 'mappings': len(new)}


def apply_rigo_setting(user: AuthUser) -> dict:
    """POST /payroll/gl-accounts/rigo: Rigo's setting for this company (what is missing of it)."""
    _require(user)
    cid = company_id_of(user)
    r = seed_rigo_voucher(cid)
    audit('create', 'gl_account', actor_id=user.id, row_id=cid, after={'source': 'rigo_voucher_setting', **r})
    return r


# ---------------------------------------------------------------- accounts

class AccountIn(serializers.Serializer):
    code = text(min=1, max=40, trim=True)
    name = text(min=1, max=100, trim=True)
    kind = serializers.ChoiceField(tuple(Kind.values))
    detail = serializers.ChoiceField(tuple(Detail.values))
    note = text(max=500, required=False, null=True)


class AccountPatchIn(serializers.Serializer):
    code = text(min=1, max=40, trim=True, required=False)
    name = text(min=1, max=100, trim=True, required=False)
    kind = serializers.ChoiceField(tuple(Kind.values), required=False)
    detail = serializers.ChoiceField(tuple(Detail.values), required=False)
    note = text(max=500, required=False, null=True)


ACCOUNT_FIELDS = ('id', 'code', 'name', 'kind', 'detail', 'note')


def _account_row(a: dict) -> dict:
    return {'id': str(a['id']), 'code': a['code'], 'name': a['name'], 'kind': a['kind'], 'kindLabel': Kind(a['kind']).label,
            'detail': a['detail'], 'detailLabel': Detail(a['detail']).label, 'note': a['note'],
            **({'heads': a['n']} if 'n' in a else {})}


def list_accounts(user: AuthUser) -> dict:
    _require(user)
    r = (GlAccount.objects.for_company(company_id_of(user)).annotate(n=Count('mappings'))
         .order_by('kind', 'code').values(*ACCOUNT_FIELDS, 'n'))
    rows = sorted((_account_row(a) for a in r), key=lambda a: (BLOCK[a['kind']], a['code']))
    return {'accounts': rows, 'kinds': [{'value': k.value, 'label': k.label} for k in Kind],
            'details': [{'value': d.value, 'label': d.label} for d in Detail]}


@transaction.atomic
def create_account(user: AuthUser, body: dict) -> dict:
    _require(user)
    b = plain(validate(AccountIn, body))
    cid = company_id_of(user)
    if GlAccount.objects.for_company(cid).filter(code__iexact=b['code']).exists():
        raise ConflictError(f"an account with code {b['code']} already exists")
    a = GlAccount.objects.create(company_id=cid, code=b['code'], name=b['name'], kind=b['kind'], detail=b['detail'],
                                 note=(b.get('note') or '').strip() or None)
    audit('create', 'gl_account', actor_id=user.id, row_id=str(a.pk), after=b)
    return {'id': str(a.pk)}


@transaction.atomic
def update_account(user: AuthUser, id_: str, body: dict) -> dict:
    _require(user)
    b = plain(validate(AccountPatchIn, body))
    cid = company_id_of(user)
    a = GlAccount.objects.for_company(cid).select_for_update().filter(pk=parse_uuid(id_)).values(*ACCOUNT_FIELDS).first()
    if not a:
        raise NotFoundError('account not found')
    changes = {k: v for k, v in b.items() if (v if k != 'note' else ((v or '').strip() or None)) != a[k]}
    if 'note' in changes:
        changes['note'] = (changes['note'] or '').strip() or None
    if not changes:
        raise BadRequestError('nothing to change')
    if 'code' in changes and GlAccount.objects.for_company(cid).filter(code__iexact=changes['code']).exclude(pk=a['id']).exists():
        raise ConflictError(f"an account with code {changes['code']} already exists")
    GlAccount.objects.for_company(cid).filter(pk=a['id']).update(**changes)
    audit('update', 'gl_account', actor_id=user.id, row_id=str(a['id']), before={k: a[k] for k in changes}, after=changes)
    return {'id': str(a['id']), **changes}


@transaction.atomic
def delete_account(user: AuthUser, id_: str) -> dict:
    _require(user)
    cid = company_id_of(user)
    a = GlAccount.objects.for_company(cid).select_for_update().filter(pk=parse_uuid(id_)).values(*ACCOUNT_FIELDS).first()
    if not a:
        raise NotFoundError('account not found')
    used = sorted(GlMapping.objects.for_company(cid).filter(account_id=a['id']).values_list('head', flat=True))
    if used:
        raise ConflictError(f"{a['name']} is the account of {', '.join(used)}; associate those heads with another account first",
                            {'heads': used})
    EmployeeLedgerCode.objects.for_company(cid).filter(account_id=a['id']).delete()
    GlAccount.objects.for_company(cid).filter(pk=a['id']).delete()
    audit('delete', 'gl_account', actor_id=user.id, row_id=str(a['id']), before={k: a[k] for k in ACCOUNT_FIELDS if k != 'id'})
    return {'ok': True}


# ---------------------------------------------------------------- mapping (Association)

class MappingIn(serializers.Serializer):
    head = text(min=1, max=60)
    accountId = serializers.UUIDField(allow_null=True)


class MappingsIn(serializers.Serializer):
    mappings = serializers.ListField(child=MappingIn(), min_length=1, max_length=500)


def list_mappings(user: AuthUser) -> dict:
    """Every head with its account, or "Not mapped"."""
    _require(user)
    cid = company_id_of(user)
    accounts = {str(a['id']): a for a in GlAccount.objects.for_company(cid).values(*ACCOUNT_FIELDS)}
    mapped = {h: str(a) for h, a in GlMapping.objects.for_company(cid).values_list('head', 'account_id')}
    out = []
    for h in heads(cid):
        a = accounts.get(mapped.get(h['head'], ''))
        out.append({**h, 'accountId': str(a['id']) if a else None, 'accountCode': a['code'] if a else None,
                    'accountName': a['name'] if a else None})
    return {'heads': out, 'accounts': [_account_row(a) for a in accounts.values()]}


@transaction.atomic
def put_mappings(user: AuthUser, body: dict) -> dict:
    """PUT /payroll/gl-mappings {mappings: [{head, accountId | null}]}: associate heads with accounts (null removes)."""
    _require(user)
    b = plain(validate(MappingsIn, body))
    cid = company_id_of(user)
    known = {h['head'] for h in heads(cid)}
    accounts = {str(i) for i in GlAccount.objects.for_company(cid).values_list('id', flat=True)}
    before = {h: str(a) for h, a in GlMapping.objects.for_company(cid).values_list('head', 'account_id')}
    changed: dict[str, str | None] = {}
    for m in b['mappings']:
        head, acc = m['head'], (str(m['accountId']) if m.get('accountId') else None)
        if head not in known:
            raise BadRequestError(f'{head} is not a pay head or system line of this company')
        if acc and acc not in accounts:
            raise NotFoundError('account not found')
        if before.get(head) == acc:
            continue
        if acc is None:
            GlMapping.objects.for_company(cid).filter(head=head).delete()
        else:
            GlMapping.objects.for_company(cid).update_or_create(company_id=cid, head=head, defaults={'account_id': acc})
        changed[head] = acc
    if changed:
        audit('update', 'gl_mapping', actor_id=user.id, row_id=cid, before={h: before.get(h) for h in changed}, after=changed)
    return {'changed': len(changed)}


# ---------------------------------------------------------------- employee ledger codes

class LedgerQueryIn(serializers.Serializer):
    q = text(max=100, required=False)
    withCode = serializers.ChoiceField(('all', 'with', 'without'), default='all')
    status = serializers.ChoiceField(('active', 'retired', 'all'), default='active')


class LedgerCodeIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    accountId = serializers.UUIDField(required=False, allow_null=True)
    code = text(max=60, trim=True, required=False, null=True)


def list_ledger_codes(user: AuthUser, query: dict) -> dict:
    """Rigo's Employee Ledger Codes: employees (active, retired or all; with or without a code) and their codes."""
    _require(user)
    qy = plain(validate(LedgerQueryIn, query))
    cid = company_id_of(user)
    from empora.core.clock import npt_today
    today = npt_today()
    emps = Employee.objects.for_company(cid)
    if qy['status'] == 'active':
        emps = emps.filter(Q(exit_date__isnull=True) | Q(exit_date__gte=today))
    elif qy['status'] == 'retired':
        emps = emps.filter(exit_date__lt=today)
    if qy.get('q'):
        emps = emps.filter(Q(name_en__icontains=qy['q']) | Q(emp_code__icontains=qy['q']))
    codes: dict[str, dict] = defaultdict(dict)
    for eid, acc, code in EmployeeLedgerCode.objects.for_company(cid).values_list('employee_id', 'account_id', 'code'):
        codes[str(eid)][str(acc) if acc else ''] = code
    rows = []
    for e in emps.order_by('emp_code').values('id', 'emp_code', 'name_en', 'exit_date'):
        mine = codes.get(str(e['id']), {})
        if qy['withCode'] == 'with' and not mine or qy['withCode'] == 'without' and mine:
            continue
        rows.append({'employeeId': str(e['id']), 'empCode': e['emp_code'], 'name': e['name_en'], 'code': mine.get(''),
                     'byAccount': {k: v for k, v in mine.items() if k}})
    return {'employees': rows}


@transaction.atomic
def put_ledger_code(user: AuthUser, body: dict) -> dict:
    _require(user)
    b = plain(validate(LedgerCodeIn, body))
    cid = company_id_of(user)
    if not Employee.objects.for_company(cid).filter(pk=as_uuid(b['employeeId'])).exists():
        raise NotFoundError('employee not found')
    acc = str(b['accountId']) if b.get('accountId') else None
    if acc and not GlAccount.objects.for_company(cid).filter(pk=as_uuid(acc)).exists():
        raise NotFoundError('account not found')
    return _set_code(user, cid, b['employeeId'], acc, (b.get('code') or '').strip() or None)


def _set_code(user: AuthUser, company_id: str, employee_id: str, account_id: str | None, code: str | None) -> dict:
    mine = EmployeeLedgerCode.objects.for_company(company_id).filter(employee_id=employee_id)
    qs = mine.filter(account_id=account_id) if account_id else mine.filter(account_id__isnull=True)
    before = qs.values_list('code', flat=True).first()
    if before == code:
        return {'changed': False}
    if code is None:
        qs.delete()
    elif before is None:
        EmployeeLedgerCode.objects.create(employee_id=employee_id, account_id=account_id, code=code)
    else:
        from django.db.models.functions import Now
        qs.update(code=code, updated_at=Now())
    audit('update', 'employee_ledger_code', actor_id=user.id, row_id=str(employee_id),
          before={'accountId': account_id, 'code': before}, after={'accountId': account_id, 'code': code})
    return {'changed': True}


def import_ledger_codes(user: AuthUser, text_: str | None) -> dict:
    """CSV: employee code, ledger code, and optionally account code (for one account). All rows or none."""
    _require(user)
    if not text_:
        raise BadRequestError('send CSV as text/csv body or {"csv": "..."}')
    rws = list(csv.reader(io.StringIO(text_.lstrip('﻿'))))
    if len(rws) < 2:
        raise BadRequestError('CSV needs a header row and at least one data row')
    header = [h.strip().lower() for h in rws[0]]
    pick = lambda *names: next((i for i, h in enumerate(header) if h in names), None)  # noqa: E731
    ei, ci, ai = pick('employee code', 'emp_code', 'eid', 'employee id'), pick('ledger code', 'employee ledger code', 'code'), \
        pick('account code', 'account')
    if ei is None or ci is None:
        raise BadRequestError('the CSV needs the columns employee code and ledger code')
    cid = company_id_of(user)
    by_code = {c.lower(): str(i) for i, c in Employee.objects.for_company(cid).values_list('id', 'emp_code')}
    accounts = {c.lower(): str(i) for i, c in GlAccount.objects.for_company(cid).values_list('id', 'code')}
    errors, todo = [], []
    for n, raw in enumerate(rws[1:], start=2):
        cell = lambda i: raw[i].strip() if i is not None and i < len(raw) else ''  # noqa: E731
        if not any(x.strip() for x in raw):
            continue
        eid = by_code.get(cell(ei).lower())
        acc = accounts.get(cell(ai).lower()) if cell(ai) else None
        if not eid:
            errors.append({'row': n, 'message': f'no employee with code {cell(ei)}'})
        elif cell(ai) and not acc:
            errors.append({'row': n, 'message': f'no account with code {cell(ai)}'})
        elif len(cell(ci)) > 60:
            errors.append({'row': n, 'message': 'the ledger code is longer than 60 characters'})
        else:
            todo.append((eid, acc, cell(ci) or None))
    if errors:
        raise BadRequestError('some rows have errors; nothing was imported', {'errors': errors})
    with transaction.atomic():
        changed = sum(1 for eid, acc, code in todo if _set_code(user, cid, eid, acc, code)['changed'])
    return {'imported': len(todo), 'changed': changed}


# ---------------------------------------------------------------- the journal

class JournalQueryIn(serializers.Serializer):
    runId = serializers.UUIDField(required=False)
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200, required=False)
    bsMonth = bs_month(required=False)
    format = serializers.ChoiceField(('json', 'csv'), default='json')
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    departmentId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)
    # Rigo's employee population; it shows Active Employees first.
    population = serializers.ChoiceField(('active', 'retired', 'all'), default='active')


def _sst_of(tds_amount, result: dict | None):
    """The SST part of a payslip's TDS, from its own tax computation: the 1% band's share of the tax before the
    female rebate and medical credit (which lower every band alike), never more than the TDS itself."""
    from engines.payroll.numeric import to_dp
    tax = (result or {}).get('tax') or {}
    tds = D(tds_amount)
    bands = tax.get('bands') or []
    first = bands[0] if bands else None
    gross = D(tax.get('grossTax') or 0)
    if not first or first.get('waived') or first.get('rate') != '0.01' or not gross > 0 or not tds > 0:
        return D(0)
    return min(tds, to_dp(tds * D(first['tax']) / gross, 2))


def _runs(company_id: str, qy: dict) -> list[dict]:
    runs = PayrollRun.objects.for_company(company_id).filter(locked_at__isnull=False)
    if qy.get('runId'):
        one = (PayrollRun.objects.for_company(company_id).filter(pk=qy['runId'])
               .values('id', 'locked_at', 'run_type', 'period__bs_year', 'period__bs_month', 'period__end_ad').first())
        if not one:
            raise NotFoundError('pay run not found')
        if not one['locked_at']:
            raise ConflictError('the voucher is made from a locked run: lock the run first')
        return [one]
    if qy.get('bsYear') is None or qy.get('bsMonth') is None:
        raise BadRequestError('choose a pay run, or a year and month')
    return list(runs.filter(period__bs_year=qy['bsYear'], period__bs_month=qy['bsMonth'])
                .order_by('locked_at').values('id', 'locked_at', 'run_type', 'period__bs_year', 'period__bs_month', 'period__end_ad'))


def build_journal(company_id: str, qy: dict, *, full_accounts: bool = False) -> dict:
    """The journal lines of the chosen locked runs (see the module docstring)."""
    runs = _runs(company_id, qy)
    if qy.get('runId'):
        y, m = runs[0]['period__bs_year'], runs[0]['period__bs_month']
    else:
        y, m = qy['bsYear'], qy['bsMonth']
    description = bs_month_name(y, m)
    run_ids = [r['id'] for r in runs]
    end_ad = max((r['period__end_ad'] for r in runs), default=None)
    slips = list(Payslip.objects.for_company(company_id).filter(run_id__in=run_ids).values(
        'id', 'employee_id', 'net', 'run_id', placement=F('inputs_snapshot__placement'), result=F('inputs_snapshot__result'),
        emp_code=F('employee__emp_code'), name=F('employee__name_en'), exit_date=F('employee__exit_date'),
        last4=F('employee__bank_account_last4')))
    # Where each person was paid: the placement saved with the payslip; today's assignment on the period end for a
    # payslip calculated before placements were kept.
    missing = [str(s['employee_id']) for s in slips if not s['placement']]
    if missing and end_ad:
        from empora.workforce.placement import placements
        found = placements(company_id, date.fromisoformat(str(end_ad)), missing)
        for s in slips:
            if not s['placement']:
                p = found.get(str(s['employee_id'])) or {}
                s['placement'] = {'branchId': p.get('branch_id'), 'orgUnitId': p.get('org_unit_id'), 'costCentreId': p.get('cost_centre_id')}
    # Filters (PR-11): the saved placement, the employee, and Rigo's population (retired: left on or before the period end).
    org = qy.get('orgUnitId') or qy.get('departmentId')
    pop = qy.get('population') or 'active'

    def keep(s) -> bool:
        p = s['placement'] or {}
        if qy.get('branchId') and str(p.get('branchId')) != str(qy['branchId']):
            return False
        if org and str(p.get('orgUnitId')) != str(org):
            return False
        if qy.get('employeeId') and str(s['employee_id']) != str(qy['employeeId']):
            return False
        left = bool(s['exit_date'] and end_ad and s['exit_date'] <= end_ad)
        return pop == 'all' or (pop == 'retired') == left
    slips = [s for s in slips if keep(s)]
    by_slip = {str(s['id']): s for s in slips}
    lines = (PayslipLine.objects.for_company(company_id).filter(payslip_id__in=list(by_slip), type__in=LINE_TYPES)
             .values('payslip_id', 'component_code', 'type', 'name_en', 'amount', 'sort_order'))
    accounts = {str(a['id']): a for a in GlAccount.objects.for_company(company_id).values(*ACCOUNT_FIELDS)}
    mapping = {h: str(a) for h, a in GlMapping.objects.for_company(company_id).values_list('head', 'account_id')}
    names = {h['head']: h['name'] for h in heads(company_id)}
    order = {h['head']: i for i, h in enumerate(heads(company_id))}
    totals: dict[tuple, object] = defaultdict(lambda: D(0))
    unmapped: dict[str, object] = defaultdict(lambda: D(0))
    head_order: dict[str, int] = {}

    with localcontext(ENGINE_CONTEXT):
        def post(s: dict, head: str, amount, name: str | None = None) -> None:
            if amount.is_zero():
                return
            acc = mapping.get(head)
            if not acc or acc not in accounts:
                unmapped[head] = unmapped[head] + abs(amount)
                names.setdefault(head, name or head)
                return
            a = accounts[acc]
            p = s['placement'] or {}
            key = {Detail.EMPLOYEE: ('employee', str(s['employee_id'])), Detail.SUM_BRANCH: ('branch', str(p.get('branchId') or '')),
                   Detail.SUM_DEPARTMENT: ('department', str(p.get('orgUnitId') or '')),
                   Detail.SUM_COST_CENTRE: ('cost_centre', str(p.get('costCentreId') or '')),
                   Detail.SUM_COMPANY: ('company', '')}[a['detail']]
            totals[(acc, *key)] = totals[(acc, *key)] + amount
            head_order[acc] = min(head_order.get(acc, 10 ** 6), order.get(head, 10 ** 5))

        for ln in lines:
            s = by_slip[str(ln['payslip_id'])]
            amt, code = D(ln['amount']), ln['component_code']
            if ln['type'] == PayslipLine.Type.EARNING:
                post(s, code, amt, ln['name_en'])
            elif ln['type'] == PayslipLine.Type.EMPLOYER_CONTRIBUTION:
                post(s, code, amt, ln['name_en'])
                post(s, code + PAYABLE, -amt, f"{ln['name_en']}: payable")
            elif code == 'TDS':
                sst = _sst_of(amt, s['result'])
                post(s, SST, -sst)
                post(s, 'TDS', -(amt - sst), ln['name_en'])
            else:
                post(s, code, -amt, ln['name_en'])
        for s in slips:
            post(s, NET_PAY, -D(s['net']))

        emp = {str(s['employee_id']): s for s in slips}
        branch_ids = {k[2] for k in totals if k[1] == 'branch' and k[2]}
        unit_ids = {k[2] for k in totals if k[1] == 'department' and k[2]}
        cc_ids = {k[2] for k in totals if k[1] == 'cost_centre' and k[2]}
        branches = {str(i): (c, n) for i, c, n in Branch.objects.for_company(company_id).filter(pk__in=branch_ids)
                    .values_list('id', 'code', 'name_en')}
        units = {str(i): (c, n) for i, c, n in OrgUnit.objects.for_company(company_id).filter(pk__in=unit_ids)
                 .values_list('id', 'code', 'name_en')}
        from empora.db.models import CostCentre
        ccs = {str(i): (c, n) for i, c, n in CostCentre.objects.for_company(company_id).filter(pk__in=cc_ids)
               .values_list('id', 'code', 'name_en')}
        company = Company.objects.filter(pk=as_uuid(company_id)).values('code', 'name_en').first() or {'code': '', 'name_en': ''}
        ledger: dict[tuple[str, str], str] = {}
        for eid, acc, code in (EmployeeLedgerCode.objects.for_company(company_id).filter(employee_id__in=[s['employee_id'] for s in slips])
                               .values_list('employee_id', 'account_id', 'code')):
            ledger[(str(eid), str(acc) if acc else '')] = code
        banks: dict[str, str] = {}
        if full_accounts:
            c = field_cipher()
            for eid, enc in Employee.objects.for_company(company_id).filter(pk__in=list(emp)).values_list('id', 'bank_account_enc'):
                if enc:
                    banks[str(eid)] = c.decrypt(bytes(enc), f'employee:{eid}:bank')

        rows = []
        for (acc, level, ref), amount in totals.items():
            if amount.is_zero():
                continue
            a = accounts[acc]
            if level == 'employee':
                s = emp[ref]
                net = a['kind'] == Kind.NET_PAY
                grouped = 'Employee Net Pay' if net else 'Employee'
                code = (banks.get(ref) or (f"****{s['last4']}" if s['last4'] else '')) if net else ''
                name, sort_name = s['name'], s['emp_code'] or ''
                ledger_code = ledger.get((ref, acc)) or ledger.get((ref, '')) or ''
            else:
                grouped = {'branch': 'Branch', 'department': 'Department', 'cost_centre': 'Cost Centre', 'company': 'Company'}[level]
                found = (branches if level == 'branch' else units if level == 'department' else ccs).get(ref) if level != 'company' \
                    else (company['code'], company['name_en'])
                code, name = found if found else ('', {'branch': 'No branch', 'department': 'No department',
                                                       'cost_centre': 'No cost centre'}.get(level, ''))
                sort_name, ledger_code = code or name, ''
            rows.append({'groupedBy': grouped, 'groupCode': code or '', 'accountName': a['name'], 'accountCode': a['code'], 'name': name,
                         'employeeLedgerCode': ledger_code, 'amount': fx(amount), 'description': description,
                         **({'empCode': emp[ref]['emp_code'], 'employeeId': ref} if level == 'employee' else {}),
                         '_sort': (BLOCK[a['kind']], sort_name, head_order.get(acc, 0), a['code'])})
        rows.sort(key=lambda r: r['_sort'])
        for r in rows:
            r.pop('_sort')
        debits = sum((D(r['amount']) for r in rows if D(r['amount']) > 0), D(0))
        credits = sum((-D(r['amount']) for r in rows if D(r['amount']) < 0), D(0))
        return {'period': {'bsYear': y, 'bsMonth': m, 'label': description}, 'runs': [str(i) for i in run_ids],
                'employees': len(slips), 'lines': rows,
                'totals': {'debits': fx(debits), 'credits': fx(credits), 'difference': fx(debits - credits)},
                'unmapped': [{'head': h, 'name': names.get(h, h), 'amount': fx(v)}
                             for h, v in sorted(unmapped.items(), key=lambda kv: order.get(kv[0], 10 ** 5))]}


def journal(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/journal and /payroll/runs/<id>/voucher. ?format=csv downloads it in Rigo's columns, refused
    while any head with an amount has no account. On screen a net-pay line's group code (the bank account) shows its
    last 4 digits; the file has it in full for HR (audited), as the bank sheet."""
    _require(user)
    qy = plain(validate(JournalQueryIn, query))
    cid = company_id_of(user)
    as_csv = qy.get('format') == 'csv'
    full = as_csv and has_role(user, 'hr')
    j = build_journal(cid, qy, full_accounts=full)
    if not as_csv:
        return j
    if j['unmapped']:
        listed = ', '.join(f"{u['name']} ({u['head']})" for u in j['unmapped'])
        raise ConflictError(f'these heads have an amount but no account: {listed}. Associate them with an account in Payroll '
                            'setup › Accounting, then download again', {'unmapped': j['unmapped']})
    if not j['lines']:
        raise ConflictError('there is nothing to download: no locked payslip matches')
    if full:
        audit('read_sensitive', 'payroll_voucher', actor_id=user.id, row_id=j['runs'][0] if len(j['runs']) == 1 else cid,
              after={'period': j['period']['label'], 'runs': j['runs'], 'bankAccounts': 'full'})
    body = csv_text([COLUMNS, *([r['groupedBy'], r['groupCode'], r['accountName'], r['accountCode'], r['name'],
                                 r['employeeLedgerCode'], r['amount'], r['description']] for r in j['lines'])], bom=True)
    p = j['period']
    return {'csv': body, 'filename': f"salary-journal-{p['bsYear']}-{p['bsMonth']:02d}.csv"}
