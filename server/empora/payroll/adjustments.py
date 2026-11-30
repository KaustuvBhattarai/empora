"""
Rigo's Adjustment in Payroll (docs/rigo-parity/09-payroll-reports.md PR-10): the one-time amounts HR added to a pay run
(payroll_input), each against the pay head it changed.

One row per employee and adjusted head, as at Rigo: Employee name | EID | Adjusted (the head) | Type (Income,
Deduction or Tax) | Calculated Amount | Adjustment | Final Amount | Adjusted by, then when and the note (Empora's).
Final Amount is the payslip line; Adjustment is the inputs on that head (added up when there are several); Calculated
Amount is the line without them, so Calculated + Adjustment = Final on every row. An edited input shows its latest
amount; the audit log keeps what it was before. No totals row, and paged, as at Rigo; the file has every row.
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import F

from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.collation import collate_key
from empora.core.errors import NotFoundError
from empora.core.validation import plain, validate
from empora.db.models import PayrollInput, PayrollRun, PayslipLine, SalaryComponent

from .numbers import iso_ms
from .pay_lines import _require, paginate
from .queries import locked_payslips
from .report_scope import scoped, window

COLUMNS = [
    {'key': 'name', 'header': 'Employee name'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'head', 'header': 'Adjusted'},
    {'key': 'type', 'header': 'Type'}, {'key': 'calculated', 'header': 'Calculated Amount', 'money': True},
    {'key': 'adjustment', 'header': 'Adjustment', 'money': True}, {'key': 'final', 'header': 'Final Amount', 'money': True},
    {'key': 'adjustedBy', 'header': 'Adjusted by'}, {'key': 'adjustedAt', 'header': 'Adjusted on'}, {'key': 'note', 'header': 'Note'},
]
TAX_HEADS = ('TDS', 'SST')


def _type(code: str, kind: str) -> str:
    if code in TAX_HEADS:
        return 'Tax'
    return 'Income' if kind == 'earning' else 'Deduction'


def head_options(company_id: str) -> list[dict]:
    """Rigo's Adjustment head select: every earning and deduction head, its type after the name ("Basic Salary
    (Income)")."""
    rows = (SalaryComponent.objects.for_company(company_id).filter(type__in=('earning', 'deduction'))
            .values('code', 'name_en', 'type', 'sort_order'))
    rows = sorted(rows, key=lambda c: (c['type'] != 'earning', c['sort_order'], collate_key(c['name_en'])))
    return [{'code': c['code'], 'label': f"{c['name_en']} ({_type(c['code'], c['type'])})"} for c in rows]


def adjustments(user, query: dict) -> dict:
    """GET /payroll/reports/adjustments?runId=|bsYear=&bsMonth=&component=: the adjustments of one run, or of every locked
    run of a month, with the report filters (branch, department, level, status, employee)."""
    from .serializers import AdjustmentsQueryIn
    company_id = _require(user)
    qy = plain(validate(AdjustmentsQueryIn, query))
    if qy.get('runId'):
        run = PayrollRun.objects.for_company(company_id).filter(pk=qy['runId']).values('id', 'period__end_ad', 'period__bs_year',
                                                                                         'period__bs_month').first()
        if not run:
            raise NotFoundError('payroll run not found')
        from empora.db.models import Payslip
        slips = scoped(company_id, Payslip.objects.for_company(company_id).filter(run_id=run['id']), qy, to_ad=run['period__end_ad'])
        label = f"{run['period__bs_year']}-{run['period__bs_month']:02d}"
    else:
        w = window(qy)
        slips = scoped(company_id, locked_payslips().filter(run__company_id=company_id, run__period__bs_year=qy['bsYear'],
                                                            run__period__bs_month=qy['bsMonth']), qy, to_ad=w['toAd'])
        label = f"{qy['bsYear']}-{qy['bsMonth']:02d}"
    slip_rows = list(slips.values('id', 'run_id', 'employee_id', emp_code=F('employee__emp_code'), name=F('employee__name_en')))
    by_slip = {(str(s['run_id']), str(s['employee_id'])): s for s in slip_rows}
    inputs = PayrollInput.objects.for_company(company_id).filter(run_id__in={s['run_id'] for s in slip_rows})
    if qy.get('component'):
        inputs = inputs.filter(component_code=qy['component'])
    inputs = list(inputs.order_by('created_at').values('run_id', 'employee_id', 'component_code', 'amount', 'note', 'created_at',
                                                       author=F('created_by__name')))
    lines: dict[tuple, dict] = {}
    for ln in (PayslipLine.objects.for_company(company_id).filter(payslip_id__in=[s['id'] for s in slip_rows])
               .values('payslip_id', 'component_code', 'type', 'name_en', 'amount')):
        k = (str(ln['payslip_id']), ln['component_code'])
        cur = lines.get(k)
        lines[k] = {**ln, 'amount': D(ln['amount']) + (cur['amount'] if cur else D(0))}
    names = {c['code']: (c['name_en'], c['type']) for c in SalaryComponent.objects.for_company(company_id).values('code', 'name_en', 'type')}
    groups: dict[tuple, dict] = {}
    with localcontext(ENGINE_CONTEXT):
        for i in inputs:
            slip = by_slip.get((str(i['run_id']), str(i['employee_id'])))
            if not slip:
                continue
            k = (str(slip['id']), i['component_code'])
            g = groups.setdefault(k, {'slip': slip, 'code': i['component_code'], 'amount': D(0), 'authors': [], 'notes': [], 'at': None})
            g['amount'] = g['amount'] + D(i['amount'])
            if i['author'] and i['author'] not in g['authors']:
                g['authors'].append(i['author'])
            if i['note']:
                g['notes'].append(i['note'])
            g['at'] = i['created_at']
        rows = []
        for (slip_id, code), g in groups.items():
            line = lines.get((slip_id, code))
            final = line['amount'] if line else D(0)
            name, kind = (line['name_en'], line['type']) if line else names.get(code, (code, 'earning'))
            rows.append({'employeeId': str(g['slip']['employee_id']), 'name': g['slip']['name'], 'empCode': g['slip']['emp_code'],
                         'head': name, 'code': code, 'type': _type(code, kind), 'calculated': to_fixed(final - g['amount'], 2),
                         'adjustment': to_fixed(g['amount'], 2), 'final': to_fixed(final, 2), 'adjustedBy': ', '.join(g['authors']),
                         'adjustedAt': iso_ms(g['at']), 'note': '; '.join(g['notes'])})
    rows.sort(key=lambda r: (collate_key(r['empCode'] or ''), collate_key(r['head'])))
    total = len(rows)
    page_rows, page, pages = paginate(rows, qy['page'], qy['pageSize'])
    if qy['format'] == 'csv':
        audit('export', 'payroll_adjustments', actor_id=user.id, after={'period': label, 'runId': str(qy['runId']) if qy.get('runId') else None,
                                                                       'rows': total})
        page_rows = rows
    return {'format': qy['format'], 'filename': f'adjustments-{label}', 'title': 'Adjustment in Payroll', 'columns': COLUMNS,
            'rows': page_rows, 'page': page, 'pageSize': qy['pageSize'], 'pages': pages, 'total': total, 'heads': head_options(company_id)}


__all__ = ['adjustments', 'head_options']
