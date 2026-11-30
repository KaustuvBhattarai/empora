"""
RigoHR's Retirement Settlement Sheet (PR-8): every locked final settlement whose pay month falls in a BS month range,
one row per person, newest exit first. Each earning and deduction head has its own column, leave encashment on exit
included (the LEAVE_ENCASH line, the same amounts as the Leave encashed report); loans and advances one column per
scheme (loan_port.scheme_of: today the loan's kind, PS-10 adds schemes), with what was left unrecovered when the pay
could not cover it; SST and income tax apart (compliance.sst_share); every amount column has a total.

Placement (branch, department, level, designation) comes from placement_of, which reads what the payslip saved and
otherwise the assignment on the last working day; PR-12 replaces it with the saved placement. The filters are those of
report_scope.py (PR-11 later). Bank accounts are masked on screen and in full in the CSV (an audited export).
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db.models import F
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds
from engines.payroll.numeric import to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError
from empora.core.validation import validate
from empora.db.models import Branch, EmployeeAssignment, OrgUnit, Payslip, PayslipLine, PayrollRun

from . import loan_port
from .compliance import sst_share
from .report_scope import ScopeIn, beyond_placement, scope_filter

MONTH_RE = r'^\d{4}-(0[1-9]|1[0-2])$'
ZERO = Decimal(0)
# Heads with their own fixed columns (not repeated among the dynamic ones).
FIXED = frozenset({'GROSS', 'TAXABLE', 'TDS', 'LOAN', 'ROUNDING'})

SettlementsQueryIn = type('SettlementsQueryIn', (ScopeIn,), {
    'from': serializers.RegexField(MONTH_RE, required=False), 'to': serializers.RegexField(MONTH_RE, required=False),
    'format': serializers.ChoiceField(('json', 'csv'), default='json')})


def _ym(v: str) -> tuple[int, int]:
    y, m = v.split('-')
    return int(y), int(m)


def _range(q: dict) -> tuple[tuple[int, int], tuple[int, int]]:
    """(from, to) as (BS year, month); by default the current fiscal year up to this month."""
    today = ad_to_bs(npt_today().isoformat())
    to = _ym(q['to']) if q.get('to') else (today.year, today.month)
    if q.get('from'):
        fr = _ym(q['from'])
    else:
        fr = (to[0], 4) if to[1] >= 4 else (to[0] - 1, 4)
    if fr > to:
        raise BadRequestError('from must not be after to')
    return fr, to


def placement_of(company_id: str, rows: list[dict]) -> dict[str, dict]:
    """Branch, department, level and designation per payslip: the branch and department the payslip saved (its
    placement), otherwise the assignment on the last working day; designation and level from the employee. PR-12
    replaces this with the placement saved on every payslip."""
    on_ids = {(r['employee_id'], r['exit_date'] or r['end_ad']) for r in rows}
    found: dict[tuple, dict] = {}
    for eid, on in on_ids:
        a = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id=eid, valid__contains=on)
             .values('branch_id', 'org_unit_id').first()) or {}
        found[(eid, on)] = a
    branches = dict(Branch.objects.for_company(company_id).values_list('id', 'name_en'))
    units = dict(OrgUnit.objects.for_company(company_id).values_list('id', 'name_en'))
    out = {}
    for r in rows:
        a = found.get((r['employee_id'], r['exit_date'] or r['end_ad'])) or {}
        saved = (r['snapshot'] or {}).get('placement') or {}
        b = saved.get('branch_id') or a.get('branch_id')
        u = saved.get('org_unit_id') or a.get('org_unit_id')
        out[str(r['id'])] = {'branch': branches.get(_uuid(b), '') if b else '', 'department': units.get(_uuid(u), '') if u else '',
                             'designation': r['designation_name'] or r['designation'] or '', 'level': r['job_level'] or ''}
    return out


def _uuid(v):
    import uuid
    try:
        return uuid.UUID(str(v))
    except ValueError:
        return v


def _bank(r: dict, full: bool) -> str:
    if not r['bank_account_last4']:
        return ''
    if not full:
        return f"****{r['bank_account_last4']}"
    try:
        return field_cipher().decrypt(bytes(r['bank_account_enc']), f"employee:{r['employee_id']}:bank") if r['bank_account_enc'] else ''
    except Exception:  # noqa: BLE001 - a key problem shows the masked number rather than failing the sheet
        return f"****{r['bank_account_last4']}"


def settlement_sheet(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/settlements: the retirement settlement sheet."""
    from .leave_reports import _require_hr
    _require_hr(user)
    qy = validate(SettlementsQueryIn, query)
    company_id = company_id_of(user)
    (fy_, fm), (ty, tm) = _range(qy)
    start = bs_month_bounds(fy_, fm)['startAd']
    end = bs_month_bounds(ty, tm)['endAd']
    full = qy['format'] == 'csv'
    slips = list(beyond_placement(company_id, Payslip.objects.for_company(company_id)
                                  .filter(run__run_type=PayrollRun.RunType.FINAL_SETTLEMENT, run__locked_at__isnull=False,
                                          run__period__start_ad__gte=start, run__period__start_ad__lte=end)
                                  .filter(scope_filter(company_id, qy, period=(str(start), str(end)))), qy, end)
                 .values('id', 'employee_id', 'gross', 'total_deductions', 'net', 'tds',
                         snapshot=F('inputs_snapshot'), emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                         alt_code=F('employee__alt_code'), status=F('employee__status'), join_date=F('employee__join_date'),
                         exit_date=F('employee__exit_date'), designation=F('employee__designation'), job_level=F('employee__job_level'),
                         designation_name=F('employee__designation_ref__name_en'),
                         bank_code=F('employee__bank_code'), bank_account_last4=F('employee__bank_account_last4'),
                         bank_account_enc=F('employee__bank_account_enc'), end_ad=F('run__period__end_ad'),
                         bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month')))
    lines = defaultdict(list)
    for ln in (PayslipLine.objects.for_company(company_id).filter(payslip_id__in=[s['id'] for s in slips])
               .order_by('sort_order', 'component_code')
               .values('payslip_id', 'component_code', 'type', 'name_en', 'amount')):
        lines[ln['payslip_id']].append(ln)
    places = placement_of(company_id, slips)
    earn_cols: dict[str, str] = {}
    ded_cols: dict[str, str] = {}
    loan_cols: dict[str, str] = {}
    loan_kind = {}
    loan_ids = {li['loanId'] for s in slips for li in ((s['snapshot'] or {}).get('result') or {}).get('loanInstallments') or []}
    loan_ids |= {ln['id'] for s in slips for ln in ((s['snapshot'] or {}).get('input') or {}).get('loans') or []}
    if loan_ids:
        from empora.db.models import Loan
        loan_kind = {str(i): k for i, k in Loan.objects.for_company(company_id).filter(pk__in=list(loan_ids)).values_list('id', 'kind')}
    rows = []
    for s in slips:
        snap = s['snapshot'] or {}
        row = {'employeeId': str(s['employee_id']), 'payslipId': str(s['id']), 'name': s['name_en'], 'empCode': s['emp_code'],
               'ein': s['alt_code'] or '', **places[str(s['id'])], 'status': str(s['status']).replace('_', ' ').capitalize(),
               'joinDate': str(s['join_date'] or ''), 'joinDateBs': bs_label(s['join_date']) if s['join_date'] else '',
               'exitDate': str(s['exit_date'] or ''), 'exitDateBs': bs_label(s['exit_date']) if s['exit_date'] else '',
               'payMonth': f"{s['bs_year']}-{s['bs_month']:02d}"}
        for ln in lines[s['id']]:
            code = ln['component_code']
            if code in FIXED:
                continue
            if ln['type'] == 'earning':
                earn_cols.setdefault(code, 'Leave encashment on exit' if code == 'LEAVE_ENCASH' else ln['name_en'])
                row[f'e_{code}'] = to_fixed(Decimal(row.get(f'e_{code}') or 0) + ln['amount'], 2)
            elif ln['type'] == 'deduction':
                ded_cols.setdefault(code, ln['name_en'])
                row[f'd_{code}'] = to_fixed(Decimal(row.get(f'd_{code}') or 0) + ln['amount'], 2)
        # Loans and advances per scheme, and what the pay could not cover.
        taken = defaultdict(lambda: ZERO)
        for li in (snap.get('result') or {}).get('loanInstallments') or []:
            taken[li['loanId']] += Decimal(li['amount'])
        left = ZERO
        for ln in (snap.get('input') or {}).get('loans') or []:
            key, label = loan_port.scheme_of(loan_kind.get(ln['id'], ln.get('kind') or 'loan'))
            loan_cols.setdefault(key, label)
            if taken[ln['id']]:
                row[f'l_{key}'] = to_fixed(Decimal(row.get(f'l_{key}') or 0) + taken[ln['id']], 2)
            left += max(Decimal(ln['remaining']) - taken[ln['id']], ZERO)
        row['loanLeft'] = to_fixed(left, 2)
        row['notRecovered'] = left > 0
        row['flag'] = 'Loan not recovered in full' if left > 0 else ''
        sst = sst_share(s['tds'], (snap.get('result') or {}).get('tax'))
        row.update({'gross': to_fixed(s['gross'], 2), 'sst': to_fixed(sst, 2), 'incomeTax': to_fixed(Decimal(s['tds']) - sst, 2),
                    'tds': to_fixed(s['tds'], 2), 'totalDeductions': to_fixed(s['total_deductions'], 2), 'net': to_fixed(s['net'], 2),
                    'bank': s['bank_code'] or '', 'account': _bank(s, full)})
        rows.append(row)
    rows.sort(key=lambda r: (r['exitDate'] or '', r['empCode']), reverse=True)
    columns = [
        {'key': 'name', 'header': 'Name'}, {'key': 'empCode', 'header': 'Code'}, {'key': 'ein', 'header': 'EIN'},
        {'key': 'branch', 'header': 'Branch'}, {'key': 'department', 'header': 'Department'}, {'key': 'level', 'header': 'Level'},
        {'key': 'designation', 'header': 'Designation'}, {'key': 'status', 'header': 'Status'},
        {'key': 'joinDate', 'header': 'Joined (AD)'}, {'key': 'joinDateBs', 'header': 'Joined (BS)'},
        {'key': 'exitDate', 'header': 'Exit (AD)'}, {'key': 'exitDateBs', 'header': 'Exit (BS)'},
        *({'key': f'e_{c}', 'header': n, 'money': True} for c, n in earn_cols.items()),
        {'key': 'gross', 'header': 'Gross pay', 'money': True},
        *({'key': f'd_{c}', 'header': n, 'money': True} for c, n in ded_cols.items()),
        *({'key': f'l_{k}', 'header': n, 'money': True} for k, n in loan_cols.items()),
        *([{'key': 'loanLeft', 'header': 'Loan not recovered', 'money': True}, {'key': 'flag', 'header': 'Flag'}] if loan_cols else []),
        {'key': 'sst', 'header': 'SST', 'money': True}, {'key': 'incomeTax', 'header': 'Income tax', 'money': True},
        {'key': 'tds', 'header': 'TDS', 'money': True},
        {'key': 'totalDeductions', 'header': 'Total deductions', 'money': True}, {'key': 'net', 'header': 'Net pay', 'money': True},
        {'key': 'bank', 'header': 'Bank'}, {'key': 'account', 'header': 'Account'},
    ]
    money_keys = [c['key'] for c in columns if c.get('money')]
    totals = {k: to_fixed(sum((Decimal(r.get(k) or 0) for r in rows), ZERO), 2) for k in money_keys}
    label = f'{fy_}-{fm:02d}_{ty}-{tm:02d}'
    if full:
        audit('export', 'payroll_settlement_sheet', actor_id=user.id, after={'from': f'{fy_}-{fm:02d}', 'to': f'{ty}-{tm:02d}'})
        rows = [*rows, {'name': 'Total', **totals}]
    return {'format': qy['format'], 'filename': f'settlement-sheet-{label}', 'columns': columns, 'rows': rows, 'totals': totals,
            'from': f'{fy_}-{fm:02d}', 'to': f'{ty}-{tm:02d}'}
