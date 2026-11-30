"""
Reports built on payslip lines (docs/rigo-parity/09-payroll-reports.md PR-16): Rigo's Pay Summary, Consolidated Salary
Sheet and Salary Abstract, as HKU sees them in Rigo.

Every figure comes from locked payslips and their lines, and each person sits where the payslip was paid (the placement
saved with it, PR-12). Head columns are the earning and deduction heads in payroll order (incomes, Gross Income,
deductions, Total Deduction, Net Salary); Gross Income, Total Deduction and Net Salary are the payslip's own figures, so
the grand totals agree with the salary sheet for the same period and filters. The rounding line is not a column, as at
Rigo: Net Salary includes it.

The same loading (`load`, `head_list`, `columns_for`) serves the Annual Tax Summary and Pay Variance and Trend reports.
"""
from __future__ import annotations

from decimal import localcontext

from django.db.models import BooleanField, ExpressionWrapper, F, Q

from engines.bs_calendar import bs_month_bounds
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.collation import collate_key
from empora.core.validation import plain, validate
from empora.db.models import PayrollHold, PayslipLine, SalaryComponent

from .queries import locked_payslips
from .report_scope import _ym, month_label, scoped, slip_placements
from .salary_sheet import csv_text

EARNING, DEDUCTION = 'earning', 'deduction'
# Rigo's Retirement Fund scope: the employee's fund deductions (Deduction PF, CIT, SSF Deduction).
RF_CODES = ('SSF_EE', 'PF_EE', 'CIT')
TAX_CODES = ('SST', 'TDS')
GROSS = {'key': 'gross', 'header': 'Gross Income', 'money': True}
TOTAL_DED = {'key': 'totalDeductions', 'header': 'Total Deduction', 'money': True}
NET = {'key': 'net', 'header': 'Net Salary', 'money': True}
SUMS = ('gross', 'totalDeductions', 'net')


def _require(user: AuthUser) -> str:
    from .compliance import _require_hr
    _require_hr(user)
    return company_id_of(user)


# ---------------------------------------------------------------- loading

def months_between(start: str, end: str) -> list[tuple[int, int]]:
    """The BS months from `start` to `end` ('YYYY-MM'), both included."""
    y, m = _ym(start)
    ty, tm = _ym(end)
    out = []
    while (y, m) <= (ty, tm):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def span(qy: dict) -> dict:
    """{'fromAd', 'toAd', 'months', 'label'} of a query's month (bsYear, bsMonth) or range (from, to)."""
    if qy.get('bsYear') and qy.get('bsMonth'):
        months = [(qy['bsYear'], qy['bsMonth'])]
    else:
        months = months_between(qy['from'], qy['to'])
    first, last = bs_month_bounds(*months[0]), bs_month_bounds(*months[-1])
    label = month_label(*months[0]) if len(months) == 1 else f'{month_label(*months[0])} - {month_label(*months[-1])}'
    return {'fromAd': first['startAd'], 'toAd': last['endAd'], 'months': months, 'label': label}


def slips_in(company_id: str, qy: dict, sp: dict):
    """The locked payslips of the span, narrowed by the shared filters (on the saved placement)."""
    slips = locked_payslips().filter(run__company_id=company_id, run__period__start_ad__gte=sp['fromAd'],
                                     run__period__end_ad__lte=sp['toAd'])
    return scoped(company_id, slips, qy, to_ad=sp['toAd'])


def load(company_id: str, slips_qs) -> tuple[list[dict], dict[str, dict]]:
    """(slips, heads): each payslip with its run, period, employee, saved placement and its earning and deduction lines
    ({code: Decimal}); heads {code: {'code', 'name', 'type', 'order'}} over all of them."""
    slips = list(slips_qs.order_by('employee__emp_code', 'run__period__start_ad', 'run__locked_at').values(
        'id', 'employee_id', 'run_id', 'gross', 'total_deductions', 'net', run_type=F('run__run_type'), locked_at=F('run__locked_at'),
        bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month'), end_ad=F('run__period__end_ad'),
        emp_code=F('employee__emp_code'), name=F('employee__name_en'), ein=F('employee__alt_code'),
        designation=F('employee__designation'), job_level=F('employee__job_level'), unit=F('employee__business_unit'),
        join_date=F('employee__join_date'), exit_date=F('employee__exit_date'), bank_code=F('employee__bank_code'),
        has_account=ExpressionWrapper(Q(employee__bank_account_enc__isnull=False), output_field=BooleanField()),
        placement=F('inputs_snapshot__placement')))
    places = slip_placements(company_id, slips)
    by_id = {}
    for s in slips:
        s['place'] = places[str(s['id'])]
        s['lines'] = {}
        by_id[str(s['id'])] = s
    heads: dict[str, dict] = {}
    lines = (PayslipLine.objects.for_company(company_id).filter(payslip__in=slips_qs.values('id'), type__in=(EARNING, DEDUCTION))
             .exclude(component_code='ROUNDING').values('payslip_id', 'component_code', 'type', 'name_en', 'sort_order', 'amount'))
    with localcontext(ENGINE_CONTEXT):
        for ln in lines:
            s = by_id.get(str(ln['payslip_id']))
            if s is None:
                continue
            code = ln['component_code']
            s['lines'][code] = s['lines'].get(code, D(0)) + D(ln['amount'])
            h = heads.get(code)
            if not h or ln['sort_order'] < h['order']:
                heads[code] = {'code': code, 'name': ln['name_en'], 'type': ln['type'], 'order': ln['sort_order']}
    return slips, heads


def configured_heads(company_id: str, heads: dict[str, dict]) -> dict[str, dict]:
    """The heads seen in the lines plus every active earning and deduction head of the company (Rigo's Pay Summary
    lists every configured head, a zero one as '-')."""
    out = dict(heads)
    for c in (SalaryComponent.objects.for_company(company_id).filter(active=True, type__in=(EARNING, DEDUCTION))
              .exclude(code='ROUNDING').values('code', 'name_en', 'type', 'sort_order')):
        out.setdefault(c['code'], {'code': c['code'], 'name': c['name_en'], 'type': c['type'], 'order': c['sort_order']})
    return out


def head_list(heads: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """(incomes, deductions) in payroll order."""
    ordered = sorted(heads.values(), key=lambda h: (h['order'], collate_key(h['code'])))
    return [h for h in ordered if h['type'] == EARNING], [h for h in ordered if h['type'] == DEDUCTION]


def head_col(h: dict) -> dict:
    return {'key': f"h:{h['code']}", 'header': h['name'], 'money': True, 'code': h['code'], 'type': 'income' if h['type'] == EARNING else 'deduction'}


def columns_for(heads: dict[str, dict], choice: str, components: list[str] | None = None) -> list[dict]:
    """The money columns of a report: Rigo's Columns to show (Pay Summary) and Scope (Consolidated Salary Sheet)."""
    inc, ded = head_list(heads)
    if choice == 'everything':
        return [*map(head_col, inc), GROSS, *map(head_col, ded), TOTAL_DED, NET]
    if choice == 'incomes':
        return [*map(head_col, inc), GROSS]
    if choice == 'gross':
        return [GROSS]
    if choice == 'deductions':
        return [*map(head_col, ded), TOTAL_DED]
    if choice == 'retirement':
        return [head_col(h) for h in ded if h['code'] in RF_CODES]
    if choice == 'taxes':
        return [head_col(h) for h in ded if h['code'] in TAX_CODES]
    if choice == 'net':
        return [NET]
    wanted = set(components or [])
    return [head_col(h) for h in [*inc, *ded] if h['code'] in wanted]


def figures(slips: list[dict], cols: list[dict]) -> dict:
    """The sums of `cols` over some payslips (2-decimal strings) and #Emp (distinct people)."""
    out = {'count': len({str(s['employee_id']) for s in slips})}
    for c in cols:
        t = D(0)
        for s in slips:
            v = s['lines'].get(c['code'], 0) if 'code' in c else s[{'gross': 'gross', 'totalDeductions': 'total_deductions', 'net': 'net'}[c['key']]]
            t = t + D(v)
        out[c['key']] = to_fixed(t, 2)
    return out


def change_rows(prev: dict, cur: dict, keys: list[str], label_change: str = 'Period Change') -> list[dict]:
    """Rigo's change rows: the change (latest - previous) and the % change (change / previous x 100; '' when the
    previous figure is zero)."""
    ch, pct = {'_kind': 'change', 'label': label_change}, {'_kind': 'pct', 'label': '% Change'}
    for k in keys:
        a, b = D(prev.get(k) or 0), D(cur.get(k) or 0)
        diff = b - a
        ch[k] = to_fixed(diff, 2) if k != 'count' else int(diff)
        pct[k] = to_fixed(diff / a * 100, 2) if a != 0 else ''
    return [ch, pct]


def with_csv(qy: dict, out: dict) -> dict:
    """A report's answer; the CSV download has the rows then the footer rows (Grand Total)."""
    if qy.get('format') == 'csv':
        out = {**out, 'csvRows': [*out['rows'], *out.get('footer', [])]}
    return {'format': qy.get('format', 'json'), **out}


# ---------------------------------------------------------------- Pay Summary

DIMENSIONS = {
    'branch': ('Branch', lambda s: s['place']['branch']),
    'department': ('Department', lambda s: s['place']['department']),
    'level': ('Level', lambda s: s['place']['jobLevel']),
    'unit': ('Unit', lambda s: (s['unit'] or '').strip() or None),
    'title': ('Job Title', lambda s: s['place']['designation']),
}


def _grouped(slips: list[dict], key) -> list[tuple[str, list[dict]]]:
    groups: dict[str, list[dict]] = {}
    for s in slips:
        groups.setdefault(key(s) or 'Not set', []).append(s)
    return sorted(groups.items(), key=lambda kv: (kv[0] == 'Not set', collate_key(kv[0])))


def pay_summary(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/pay-summary: Rigo's Pay Summary for a pay month. Rows by Summarize by (Branch, Department,
    Level, Unit or Job Title), optionally Group by a second one and Employee details; #Emp and the heads chosen in
    Columns to show, with the Grand Total. Compare with a second month: the earlier month, the month, Period Change and
    % Change for each row and for the Grand Total."""
    from .serializers import PaySummaryQueryIn
    company_id = _require(user)
    qy = plain(validate(PaySummaryQueryIn, query))
    sp = span(qy)
    slips, heads = load(company_id, slips_in(company_id, qy, sp))
    compare = qy.get('compareYear') is not None
    prev_slips: list[dict] = []
    if compare:
        cq = {**qy, 'bsYear': qy['compareYear'], 'bsMonth': qy['compareMonth']}
        prev_slips, prev_heads = load(company_id, slips_in(company_id, cq, span(cq)))
        heads = {**prev_heads, **heads}
    every = configured_heads(company_id, heads)
    money = columns_for(every, qy['columns'], qy.get('components'))
    keys = ['count', *[c['key'] for c in money]]
    dim_label, dim = DIMENSIONS[qy['summarize']]
    sub = DIMENSIONS.get(qy['groupBy'])
    show_emps = qy['employees'] == 'show'
    lead = [{'key': 'group', 'header': dim_label}]
    if sub:
        lead.append({'key': 'sub', 'header': sub[0]})
    if show_emps:
        lead.append({'key': 'employee', 'header': 'Employee'})
    if compare:
        lead.append({'key': 'label', 'header': 'Period'})
    columns = [*lead, {'key': 'count', 'header': '#Emp'}, *money]
    rows: list[dict] = []
    with localcontext(ENGINE_CONTEXT):
        def emp_rows(group: list[dict]) -> list[dict]:
            out = []
            for _eid, mine in _grouped(group, lambda s: str(s['employee_id'])):
                out.append({'_kind': 'employee', 'employee': f"{mine[0]['name']} ({mine[0]['emp_code']})", **figures(mine, money)})
            return sorted(out, key=lambda r: collate_key(r['employee']))

        if compare:
            cur_label, prev_label = month_label(qy['bsYear'], qy['bsMonth']), month_label(qy['compareYear'], qy['compareMonth'])
            names = sorted({dim(s) or 'Not set' for s in [*slips, *prev_slips]}, key=lambda n: (n == 'Not set', collate_key(n)))

            def four(label, prev, cur):
                p = {'_kind': 'prev', 'label': prev_label, **figures(prev, money)}
                c = {'_kind': 'current', 'label': cur_label, **figures(cur, money)}
                p['group'] = label
                return [p, c, *change_rows(p, c, keys)]
            for n in names:
                rows.extend(four(n, [s for s in prev_slips if (dim(s) or 'Not set') == n], [s for s in slips if (dim(s) or 'Not set') == n]))
            footer = four('Grand Total', prev_slips, slips)
            subtitle = f'{cur_label} compare with {prev_label}'
        else:
            for name, group in _grouped(slips, dim):
                rows.append({'_kind': 'group', 'group': name, **figures(group, money)})
                if sub:
                    for sname, sgroup in _grouped(group, sub[1]):
                        rows.append({'_kind': 'sub', 'sub': sname, **figures(sgroup, money)})
                        if show_emps:
                            rows.extend(emp_rows(sgroup))
                elif show_emps:
                    rows.extend(emp_rows(group))
            footer = [{'_kind': 'total', 'group': 'Grand Total', **figures(slips, money)}] if slips else []
            subtitle = sp['label']
    if qy['format'] == 'csv':
        audit('export', 'payroll_pay_summary', actor_id=user.id,
              after={'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth'], 'summarize': qy['summarize'], 'rows': len(rows)})
    file = f"pay-summary-{qy['bsYear']}-{qy['bsMonth']:02d}"
    inc, ded = head_list(every)
    return with_csv(qy, {'filename': file, 'title': f'{dim_label} Summary', 'subtitle': subtitle, 'columns': columns,
                         'rows': rows, 'footer': footer,
                         'heads': [{'code': h['code'], 'name': h['name'], 'type': 'income' if h['type'] == EARNING else 'deduction'}
                                   for h in [*inc, *ded]]})


# ---------------------------------------------------------------- Consolidated Salary Sheet

def paginate(rows: list, page: int, size: int) -> tuple[list, int, int]:
    """(the rows of `page`, the page shown, the number of pages): a page past the end shows the last page."""
    pages = max(1, -(-len(rows) // size))
    page = max(1, min(page, pages))
    return rows[(page - 1) * size: page * size], page, pages


def consolidated(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/consolidated: Rigo's Consolidated Salary Sheet over a range of pay months. One row per
    employee: Employee Name, EID, EIN, Periods ('n/m': months with a locked regular payslip, of the months in the
    range), the heads of the Scope, then Addition (joined within the range) and Separation (left within it). Paged on
    the server; the Grand Total covers every row, not only the page (Rigo's paging was broken at HKU)."""
    from .serializers import ConsolidatedQueryIn
    company_id = _require(user)
    qy = plain(validate(ConsolidatedQueryIn, query))
    sp = span(qy)
    slips, heads = load(company_id, slips_in(company_id, qy, sp))
    money = columns_for(heads, qy['scope'])
    columns = [{'key': 'name', 'header': 'Employee Name'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'ein', 'header': 'EIN'},
               {'key': 'periods', 'header': 'Periods'}, *money, {'key': 'addition', 'header': 'Addition'},
               {'key': 'separation', 'header': 'Separation'}]
    m = len(sp['months'])
    rows = []
    with localcontext(ENGINE_CONTEXT):
        mine: dict[str, list[dict]] = {}
        for s in slips:
            mine.setdefault(str(s['employee_id']), []).append(s)
        for eid, group in mine.items():
            e = group[0]
            paid = {(s['bs_year'], s['bs_month']) for s in group if s['run_type'] == 'regular'}
            f = figures(group, money)
            f.pop('count')
            join, leave = e['join_date'], e['exit_date']
            rows.append({'employeeId': eid, 'name': e['name'], 'empCode': e['emp_code'], 'ein': e['ein'] or '',
                         'periods': f'{len(paid)}/{m}', **f,
                         'addition': join.isoformat() if join and sp['fromAd'] <= join.isoformat() <= sp['toAd'] else '',
                         'separation': leave.isoformat() if leave and sp['fromAd'] <= leave.isoformat() <= sp['toAd'] else ''})
        grand = figures(slips, money)
        grand.pop('count')
    footer = [{'_kind': 'total', 'name': 'Grand Total', **grand}] if rows else []
    total = len(rows)
    page_rows, page, pages = paginate(rows, qy['page'], qy['pageSize'])
    if qy['format'] == 'csv':
        audit('export', 'payroll_consolidated_sheet', actor_id=user.id,
              after={'from': qy['from'], 'to': qy['to'], 'scope': qy['scope'], 'rows': total})
        page_rows = rows
    return with_csv(qy, {'filename': f"consolidated-salary-sheet-{qy['from']}-to-{qy['to']}", 'title': 'Consolidated Salary Sheet',
                         'subtitle': sp['label'], 'columns': columns, 'rows': page_rows, 'footer': footer,
                         'page': page, 'pageSize': qy['pageSize'], 'pages': pages, 'total': total})


# ---------------------------------------------------------------- Salary Abstract

def abstract(user: AuthUser, query: dict) -> dict:
    """GET /payroll/reports/abstract: Rigo's Salary Abstract for a pay month (every locked run). Four tables: Incomes
    with the Incomes Total, Deductions with the Deductions Total, Net Salary Paid, and Payment Mode (each bank, Cash)
    with Total Paid, which equals the net pay. Only heads with an amount. Pay on hold is its own payment-mode row
    (Empora's), so Total Paid still equals the net pay."""
    from .serializers import AbstractQueryIn
    company_id = _require(user)
    qy = plain(validate(AbstractQueryIn, query))
    sp = span(qy)
    qs = slips_in(company_id, qy, sp)
    slips, heads = load(company_id, qs)
    held_pairs = set(PayrollHold.objects.for_company(company_id).filter(run_id__in={s['run_id'] for s in slips}).exclude(status=PayrollHold.Status.CANCELLED)
                     .values_list('run_id', 'employee_id'))
    inc, ded = head_list(heads)
    with localcontext(ENGINE_CONTEXT):
        def table(hs):
            out = []
            for h in hs:
                t = D(0)
                for s in slips:
                    t = t + s['lines'].get(h['code'], D(0))
                if t != 0:
                    out.append({'code': h['code'], 'name': h['name'], 'amount': to_fixed(t, 2)})
            return out

        def total(xs, k='amount'):
            t = D(0)
            for x in xs:
                t = t + D(x[k])
            return to_fixed(t, 2)
        incomes, deductions = table(inc), table(ded)
        modes: dict[str, D] = {}
        for s in slips:
            net = D(s['net'])
            if net <= 0:
                continue
            name = ('Held' if (s['run_id'], s['employee_id']) in held_pairs
                    else ((s['bank_code'] or '').strip() or 'Bank') if s['has_account'] else 'Cash')
            modes[name] = modes.get(name, D(0)) + net
        order = sorted(modes, key=lambda n: (n in ('Cash', 'Held'), n == 'Held', collate_key(n)))
        payment = [{'name': n, 'amount': to_fixed(modes[n], 2)} for n in order]
        net_paid = total([{'amount': s['net']} for s in slips])
        out = {'filename': f"salary-abstract-{qy['bsYear']}-{qy['bsMonth']:02d}", 'title': 'Salary Abstract', 'subtitle': sp['label'],
               'incomes': incomes, 'incomesTotal': total(incomes), 'deductions': deductions, 'deductionsTotal': total(deductions),
               'netPaid': net_paid, 'paymentModes': payment, 'totalPaid': total(payment), 'employees': len({s['employee_id'] for s in slips})}
    if qy['format'] == 'csv':
        audit('export', 'payroll_salary_abstract', actor_id=user.id, after={'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth']})
    return {'format': qy['format'], **out}


def abstract_csv(a: dict) -> str:
    """The abstract's four tables one under the other, as Rigo stacks them."""
    rows: list[list] = [[a['title'], a['subtitle']], [], ['Incomes', 'Amount'], *[[x['name'], x['amount']] for x in a['incomes']],
                        ['Incomes Total', a['incomesTotal']], [], ['Deductions', 'Amount'],
                        *[[x['name'], x['amount']] for x in a['deductions']], ['Deductions Total', a['deductionsTotal']], [],
                        ['Net Salary Paid', a['netPaid']], [], ['Payment Mode', 'Amount'],
                        *[[x['name'], x['amount']] for x in a['paymentModes']], ['Total Paid', a['totalPaid']]]
    return csv_text(rows, bom=True)


__all__ = ['abstract', 'abstract_csv', 'columns_for', 'consolidated', 'figures', 'load', 'months_between', 'paginate', 'pay_summary',
           'slips_in', 'span']
