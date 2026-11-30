"""
The Calculate & review step's views of a pay run (docs/rigo-parity/07-payroll-processing.md PP-7; Rigo: Salary
Processing step 6, its Total, Regular, Adjusted Amount, Arrears and Default Salary tabs, the Warnings list, the SC and SEP
badges and the per-employee Pay Calculation).

GET /api/v1/payroll/runs/:id/payslips?view=&branchId=&orgUnitId=&workerCategoryId=&jobLevel=&population=&flag=&format=csv

- Filters are the payroll reports' (report_scope.scoped: the placement saved with each payslip); `population=retired`
  keeps the people leaving (an exit on or before the period's end, Rigo's SEP); `flag` keeps payslips with that flag.
- Views:
  - total: every earning and deduction head, gross, deductions and net;
  - regular: each earning head without its one-time input and arrears;
  - adjusted: only the people with one-time inputs in this run, and those inputs per head;
  - arrears: only the people with arrears, and the arrears amount;
  - structure: the full monthly amounts of the salary structure (Rigo's Default Salary).
- Every flag carries its words (FLAG_TEXT), never only the code.
- Each payslip's calculation per head: full monthly amount, unpaid-day deduction, late-penalty share of it, one-time
  adjustment, arrears and the amount paid; Full - Unpaid - Penalty + Adjustment + Arrears = Net for every head.
- Gross, deductions and the heads are shown as the payslip shows them (PS-12 SSF presentation).
"""
from __future__ import annotations

from decimal import Decimal

from django.db.models import BooleanField, ExpressionWrapper, F, Q

from empora.db.models import Payslip, PayslipLine, PayrollInput

from . import ssf_presentation
from .report_scope import scoped, slip_placements

ZERO = Decimal('0')
CENT = Decimal('0.01')
VIEWS = ('total', 'regular', 'adjusted', 'arrears', 'structure')
VIEW_LABEL = {'total': 'Total', 'regular': 'Regular', 'adjusted': 'Adjustments', 'arrears': 'Arrears', 'structure': 'Structure'}

# Each flag in words (Rigo shows SC for a salary change and SEP for someone leaving).
FLAG_TEXT = {
    'FirstPayslip': 'New joiner',
    'LastMonth': 'Leaving',
    'SalaryRevised': 'Salary change',
    'NegativeNet': 'Net pay is negative',
    'MissingAttendance': 'Days without attendance',
    'ZeroAttendance': 'No paid days',
    'UnscheduledDays': 'Days with no shift',
    'HighOvertime': 'Overtime over 20 hours',
    'LateOvertime': 'Overtime from an earlier month',
    'LoanCapped': 'Loan instalment cut to what net allows',
    'TdsCapped': 'TDS cut to what net allows',
    'BelowMinimumWage': 'Below the minimum wage',
    'FestivalNotDerived': 'Festival allowance not worked out',
    'NoRecurringReference': 'No regular pay to work from',
    'SettlementItemsOnly': 'Settlement items only (salary already paid)',
}


def flag_text(code: str, names: dict[str, str] | None = None) -> str:
    """The words for a flag; flags about one head name it ('Bonus is negative')."""
    names = names or {}
    kind, _, arg = code.partition(':')
    if kind == 'NegativeAmount':
        return f'{names.get(arg, arg)} is negative'
    if kind == 'DeductionCapped':
        return f'{names.get(arg, arg)} cut to what net allows'
    if kind == 'DeductionCapExceeded':
        return f'{arg.replace("_", " ").capitalize()} deductions over their limit'
    return FLAG_TEXT.get(code, code)


def _d(v) -> Decimal:
    return Decimal(str(v)) if v not in (None, '') else ZERO


def head_detail(line: dict, lop_days: Decimal, penalty_days: Decimal) -> dict:
    """One head's calculation: {full, unpaid, penalty, adjustment, arrears, net} (text, 2 decimals)."""
    amount = _d(line['amount'])
    basis = line.get('basis') or {}
    code = line.get('code', line.get('component_code'))
    arrears = amount if code == 'ARREARS' else ZERO
    adjustment = ZERO if code == 'ARREARS' else _d(basis.get('inputs'))
    prorated = basis.get('prorated') or {}
    before = _d(prorated.get('from')) if prorated else amount
    cut = before - amount
    penalty = (cut * penalty_days / lop_days).quantize(CENT) if cut and lop_days and penalty_days else ZERO
    full = before - adjustment - arrears
    return {'code': code, 'name': line['name_en'], 'type': line['type'], 'full': f'{full:.2f}', 'unpaid': f'{cut - penalty:.2f}',
            'penalty': f'{penalty:.2f}', 'adjustment': f'{adjustment:.2f}', 'arrears': f'{arrears:.2f}', 'net': f'{amount:.2f}'}


def _columns(lines_by_slip: dict, types: tuple[str, ...]) -> list[dict]:
    seen: dict[str, tuple[int, str]] = {}
    for lines in lines_by_slip.values():
        for ln in lines:
            if ln['type'] in types and ln['code'] not in seen and ln['code'] != 'ROUNDING':
                seen[ln['code']] = (types.index(ln['type']) * 100000 + (ln.get('sort_order') or 0), ln['name_en'])
    return [{'code': c, 'name': n, 'type': 'earning' if i < 100000 else 'deduction'}
            for c, (i, n) in sorted(seen.items(), key=lambda kv: kv[1][0])]


def review(company_id: str, run: dict, qy: dict) -> dict:
    """The rows, columns and totals of one view of the run, filtered."""
    view = qy.get('view') or 'total'
    slips = Payslip.objects.for_company(company_id).filter(run_id=run['id'])
    slips = scoped(company_id, slips, qy, to_ad=run.get('period_end_ad'))
    if qy.get('flag'):
        slips = slips.filter(flags__contains=[qy['flag']])
    flagged = ExpressionWrapper(~Q(flags=[]), output_field=BooleanField())
    rows = list(slips.order_by(flagged.desc(), 'employee__emp_code').values(
        'id', 'employee_id', 'paid_days', 'lop_days', 'bs_days_in_month', 'gross', 'tds', 'total_deductions', 'employer_statutory',
        'net', 'flags', 'published_at', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
        designation=F('employee__designation'), job_level=F('employee__job_level'), placement=F('inputs_snapshot__placement'),
        end_ad=F('run__period__end_ad'), base=F('inputs_snapshot__input__baseAmounts'), days=F('inputs_snapshot__days')))
    ids = [r['id'] for r in rows]
    places = slip_placements(company_id, rows)
    how = ssf_presentation.mode(company_id)
    raw: dict[str, list[dict]] = {}
    for ln in (PayslipLine.objects.for_company(company_id).filter(payslip_id__in=ids).order_by('sort_order')
               .values('payslip_id', 'component_code', 'type', 'name_en', 'amount', 'basis', 'sort_order')):
        raw.setdefault(str(ln['payslip_id']), []).append({**ln, 'code': ln['component_code']})
    lines_by_slip: dict[str, list[dict]] = {}
    for r in rows:
        sid = str(r['id'])
        shown, figures = ssf_presentation.present_lines(
            raw.get(sid, []), {k: r[k] for k in ('gross', 'total_deductions', 'employer_statutory')}, how)
        lines_by_slip[sid] = shown
        r.update(figures)
    names = {ln['code']: ln['name_en'] for lines in lines_by_slip.values() for ln in lines}
    inputs: dict[str, dict[str, Decimal]] = {}
    for i in (PayrollInput.objects.for_company(company_id).filter(run_id=run['id'])
              .values('employee_id', 'component_code', 'amount')):
        e = inputs.setdefault(str(i['employee_id']), {})
        e[i['component_code']] = e.get(i['component_code'], ZERO) + i['amount']

    def amounts(r) -> dict[str, Decimal]:
        lines = lines_by_slip[str(r['id'])]
        if view == 'structure':
            return {k: _d(v) for k, v in (r['base'] or {}).items()}
        if view == 'adjusted':
            return dict(inputs.get(str(r['employee_id']), {}))
        if view == 'arrears':
            return {ln['code']: _d(ln['amount']) for ln in lines if ln['code'] == 'ARREARS'}
        if view == 'regular':
            out = {}
            for ln in lines:
                if ln['type'] == 'earning' and ln['code'] not in ('ARREARS', 'ROUNDING'):
                    d = head_detail(ln, ZERO, ZERO)
                    out[ln['code']] = _d(d['net']) - _d(d['adjustment'])
            return out
        return {ln['code']: _d(ln['amount']) for ln in lines if ln['type'] in ('earning', 'deduction') and ln['code'] != 'ROUNDING'}

    if view == 'adjusted':
        rows = [r for r in rows if inputs.get(str(r['employee_id']))]
    elif view == 'arrears':
        rows = [r for r in rows if any(ln['code'] == 'ARREARS' and _d(ln['amount']) for ln in lines_by_slip[str(r['id'])])]
    shown_lines = {str(r['id']): lines_by_slip[str(r['id'])] for r in rows}
    if view == 'total':
        columns = _columns(shown_lines, ('earning', 'deduction'))
    elif view in ('regular', 'arrears'):
        columns = [c for c in _columns(shown_lines, ('earning',)) if view == 'arrears' or c['code'] != 'ARREARS']
        if view == 'arrears':
            columns = [c for c in columns if c['code'] == 'ARREARS']
    else:
        codes: dict[str, None] = {}
        for r in rows:
            codes.update(dict.fromkeys(amounts(r)))
        order = {c['code']: i for i, c in enumerate(_columns(lines_by_slip, ('earning', 'deduction')))}
        columns = [{'code': c, 'name': names.get(c, c), 'type': 'earning'} for c in sorted(codes, key=lambda c: (order.get(c, 999), c))]

    totals = {c['code']: ZERO for c in columns}
    sums = {k: ZERO for k in ('gross', 'total_deductions', 'tds', 'net')}
    out_rows = []
    for r in rows:
        a = amounts(r)
        for c in columns:
            totals[c['code']] += a.get(c['code'], ZERO)
        for k in sums:
            sums[k] += _d(r[k])
        place = places.get(str(r['id'])) or {}
        out_rows.append({
            'id': str(r['id']), 'employeeId': str(r['employee_id']), 'empCode': r['emp_code'], 'name': r['name_en'],
            'designation': place.get('designation'), 'branch': place.get('branch'), 'department': place.get('department'),
            'level': place.get('jobLevel'), 'paidDays': str(r['paid_days']), 'unpaidDays': str(r['lop_days']),
            'gross': f"{_d(r['gross']):.2f}", 'totalDeductions': f"{_d(r['total_deductions']):.2f}", 'tds': f"{_d(r['tds']):.2f}",
            'net': f"{_d(r['net']):.2f}", 'published': bool(r['published_at']),
            'flags': [{'code': f, 'text': flag_text(f, names)} for f in r['flags'] or []],
            'heads': {c['code']: f"{a.get(c['code'], ZERO):.2f}" for c in columns},
        })
    return {'view': view, 'columns': columns, 'rows': out_rows,
            'totals': {'count': len(out_rows), 'heads': {k: f'{v:.2f}' for k, v in totals.items()},
                       'gross': f"{sums['gross']:.2f}", 'totalDeductions': f"{sums['total_deductions']:.2f}",
                       'tds': f"{sums['tds']:.2f}", 'net': f"{sums['net']:.2f}"},
            'warnings': warnings(rows, names)}


def warnings(rows: list[dict], names: dict[str, str]) -> list[dict]:
    """Rigo's Warnings list: each flag in words with how many payslips have it and who."""
    out: dict[str, dict] = {}
    for r in rows:
        for f in r['flags'] or []:
            w = out.setdefault(f, {'code': f, 'text': flag_text(f, names), 'people': []})
            w['people'].append({'id': str(r['id']), 'empCode': r['emp_code'], 'name': r['name_en']})
    return sorted(({**w, 'count': len(w['people'])} for w in out.values()), key=lambda w: (-w['count'], w['text']))


def calculation(company_id: str, run: dict, payslip_id: str) -> dict:
    """Rigo's Pay Calculation for one payslip: month days, unpaid days (and the late-penalty part), paid days, and per
    head Full, Unpaid deduction, Penalty, Adjustment, Arrears and Net."""
    from empora.core.errors import NotFoundError
    r = (Payslip.objects.for_company(company_id).filter(run_id=run['id'], pk=payslip_id)
         .values('id', 'bs_days_in_month', 'paid_days', 'lop_days', 'gross', 'total_deductions', 'employer_statutory', 'net',
                 'flags', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'), days=F('inputs_snapshot__days'))
         .first())
    if not r:
        raise NotFoundError('payslip not found')
    lines = [{**ln, 'code': ln['component_code']} for ln in
             PayslipLine.objects.for_company(company_id).filter(payslip_id=r['id']).order_by('sort_order')
             .values('component_code', 'type', 'name_en', 'amount', 'basis', 'sort_order')]
    lines, figures = ssf_presentation.present_lines(
        lines, {k: r[k] for k in ('gross', 'total_deductions', 'employer_statutory')}, ssf_presentation.mode(company_id))
    lop = _d(r['lop_days'])
    penalty = _d((r['days'] or {}).get('penalty'))
    heads = [head_detail(ln, lop, penalty) for ln in lines if ln['type'] in ('earning', 'deduction') and ln['code'] != 'ROUNDING']
    names = {ln['code']: ln['name_en'] for ln in lines}
    return {'id': str(r['id']), 'empCode': r['emp_code'], 'name': r['name_en'], 'monthDays': r['bs_days_in_month'],
            'unpaidDays': f'{lop - penalty:.2f}', 'penaltyDays': f'{penalty:.2f}', 'paidDays': str(r['paid_days']),
            'heads': heads, 'gross': f"{_d(figures['gross']):.2f}", 'totalDeductions': f"{_d(figures['total_deductions']):.2f}",
            'net': f"{_d(r['net']):.2f}", 'flags': [{'code': f, 'text': flag_text(f, names)} for f in r['flags'] or []]}


def csv_table(result: dict) -> tuple[list[dict], list[dict]]:
    """The view as CSV columns and rows, with the totals row last (the same rows and totals as the screen)."""
    cols = [{'key': 'empCode', 'header': 'Employee code'}, {'key': 'name', 'header': 'Name'}, {'key': 'branch', 'header': 'Branch'},
            {'key': 'department', 'header': 'Department'}, {'key': 'level', 'header': 'Level'},
            {'key': 'paidDays', 'header': 'Paid days'}, {'key': 'unpaidDays', 'header': 'Unpaid days'}]
    cols += [{'key': f"h:{c['code']}", 'header': c['name']} for c in result['columns']]
    if result['view'] == 'total':
        cols += [{'key': 'gross', 'header': 'Gross'}, {'key': 'totalDeductions', 'header': 'Deductions'},
                 {'key': 'tds', 'header': 'TDS'}, {'key': 'net', 'header': 'Net'}]
    cols.append({'key': 'flags', 'header': 'Flags'})
    rows = [{**r, **{f'h:{k}': v for k, v in r['heads'].items()}, 'flags': '; '.join(f['text'] for f in r['flags'])}
            for r in result['rows']]
    t = result['totals']
    rows.append({'empCode': 'Total', 'name': f"{t['count']} employees", **{f'h:{k}': v for k, v in t['heads'].items()},
                 'gross': t['gross'], 'totalDeductions': t['totalDeductions'], 'tds': t['tds'], 'net': t['net']})
    return cols, rows
