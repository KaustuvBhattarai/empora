"""PR-16 (docs/rigo-parity/09-payroll-reports.md): the pay-lines dataset in the report builder, and Rigo's Pay Summary,
Consolidated Salary Sheet and Salary Abstract built on payslip lines."""
from __future__ import annotations

import pytest
from django.test import Client

from engines.payroll.numeric import D
from empora.core.errors import ForbiddenError
from empora.payroll.pay_lines import paginate
from empora.reports import adhoc

from .helpers import attendance_for, execute, get, post
from .test_deposit_sheets import taxed  # noqa: F401  (Bhadra 2083: a locked regular run and a locked bonus run)
from .test_report_placement import ACCOUNTS, lock, locked_month

MONTH = {'bsYear': 2083, 'bsMonth': 5}


@pytest.fixture
def two(demo, login_as):
    """Locked regular runs for Bhadra and Ashwin 2083 (Sita and Ram)."""
    w = locked_month(demo, login_as)
    hr = w['hr']
    attendance_for(demo['sita'], '2026-09-17', '2026-10-17')
    attendance_for(demo['ram'], '2026-09-17', '2026-10-17')
    execute("UPDATE salary_assignment SET base_amounts = jsonb_set(base_amounts, '{BASIC}', '\"66000.00\"') WHERE employee_id = %s",
            [demo['sita']])
    p = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 6})
    run = post(hr, '/runs', {'periodId': p.body['period']['id']}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    lock(hr, run)
    return {**w, 'ashwin': run}


def total(rows, key):
    return sum((D(r.get(key) or 0) for r in rows), D(0))


def test_pay_summary_grand_total_equals_the_salary_sheet(taxed):  # noqa: F811
    hr = taxed['hr']
    sheet = get(hr, '/reports/salary-sheet', MONTH).body
    r = get(hr, '/reports/pay-summary', MONTH)
    assert r.status == 200, r
    s = r.body
    assert s['title'] == 'Branch Summary' and s['subtitle'] == 'Bhadra 2083'
    heads = [c['header'] for c in s['columns']]
    assert heads[:2] == ['Branch', '#Emp'] and heads[-1] == 'Net Salary'
    assert heads.index('Gross Income') < heads.index('Total Deduction') < heads.index('Net Salary')
    g = s['footer'][0]
    assert g['group'] == 'Grand Total' and g['count'] == 2
    for code, v in sheet['totals']['earnings'].items():
        assert D(g[f'h:{code}']) == D(v), code
    for code, v in sheet['totals']['deductions'].items():
        assert D(g[f'h:{code}']) == D(v), code
    for k in ('gross', 'totalDeductions', 'net'):
        assert D(g[k]) == D(sheet['totals'][k]), k
    # Rows by department, grouped by level, with the people.
    d = get(hr, '/reports/pay-summary', {**MONTH, 'summarize': 'department', 'groupBy': 'level', 'employees': 'show'}).body
    kinds = [(r['_kind'], r.get('group') or r.get('sub') or r.get('employee')) for r in d['rows']]
    assert kinds[0] == ('group', 'Accounts') and ('sub', 'L4') in kinds
    assert [k for k, _ in kinds].count('employee') == 2
    assert d['columns'][:4] == [{'key': 'group', 'header': 'Department'}, {'key': 'sub', 'header': 'Level'},
                                {'key': 'employee', 'header': 'Employee'}, {'key': 'count', 'header': '#Emp'}]


def test_pay_summary_columns_to_show(taxed):  # noqa: F811
    hr = taxed['hr']
    inc = get(hr, '/reports/pay-summary', {**MONTH, 'columns': 'incomes'}).body['columns']
    assert inc[-1]['header'] == 'Gross Income' and all(c.get('type') != 'deduction' for c in inc)
    net = get(hr, '/reports/pay-summary', {**MONTH, 'columns': 'net'}).body['columns']
    assert [c['header'] for c in net] == ['Branch', '#Emp', 'Net Salary']
    sel = get(hr, '/reports/pay-summary', {**MONTH, 'columns': 'select', 'components': 'basic,TDS'}).body
    assert [c['key'] for c in sel['columns']] == ['group', 'count', 'h:BASIC', 'h:TDS']
    assert {'code': 'BASIC', 'name': sel['heads'][0]['name'], 'type': 'income'} == sel['heads'][0]
    assert get(hr, '/reports/pay-summary', {**MONTH, 'columns': 'select'}).status == 400
    assert get(hr, '/reports/pay-summary', {**MONTH, 'summarize': 'level', 'groupBy': 'level'}).status == 400
    csv = get(hr, '/reports/pay-summary', {**MONTH, 'format': 'csv'})
    assert 'pay-summary-2083-05.csv' in csv.headers['Content-Disposition']
    assert csv.text.lstrip('﻿').startswith('Branch,#Emp,') and '\r\nGrand Total,2,' in csv.text


def test_pay_summary_compare_mode(two):
    hr = two['hr']
    r = get(hr, '/reports/pay-summary', {'bsYear': 2083, 'bsMonth': 6, 'compareYear': 2083, 'compareMonth': 5})
    assert r.status == 200, r
    s = r.body
    assert s['subtitle'] == 'Ashwin 2083 compare with Bhadra 2083'
    assert [c['key'] for c in s['columns']][:3] == ['group', 'label', 'count']
    prev, cur, change, pct = s['footer']
    assert [prev['label'], cur['label'], change['label'], pct['label']] == ['Bhadra 2083', 'Ashwin 2083', 'Period Change', '% Change']
    for k in ('h:BASIC', 'gross', 'net'):
        assert D(change[k]) == D(cur[k]) - D(prev[k]), k
        assert D(pct[k]) == (D(change[k]) / D(prev[k]) * 100).quantize(D('0.01')), k
    assert D(change['h:BASIC']) == D('6000.00')
    assert len(s['rows']) % 4 == 0 and s['rows'][0]['_kind'] == 'prev'
    assert get(hr, '/reports/pay-summary', {'bsYear': 2083, 'bsMonth': 6, 'compareYear': 2083, 'compareMonth': 5,
                                            'groupBy': 'level'}).status == 400


def test_consolidated_sheet_over_a_range(two):
    demo, hr = two['demo'], two['hr']
    execute("UPDATE employee SET join_date = '2026-08-01' WHERE id = %s", [demo['ram']])
    execute("UPDATE employee SET exit_date = '2026-10-10' WHERE id = %s", [demo['sita']])
    q = {'from': '2083-04', 'to': '2083-06'}
    r = get(hr, '/reports/consolidated', q)
    assert r.status == 200, r
    c = r.body
    assert c['subtitle'] == 'Shrawan 2083 - Ashwin 2083' and c['total'] == 2 and c['pages'] == 1 and c['page'] == 1
    head = [x['header'] for x in c['columns']]
    assert head[:4] == ['Employee Name', 'EID', 'EIN', 'Periods'] and head[-4:] == ['Total Deduction', 'Net Salary', 'Addition', 'Separation']
    rows = {x['employeeId']: x for x in c['rows']}
    assert rows[demo['sita']]['periods'] == '2/3' and rows[demo['ram']]['periods'] == '2/3'
    assert rows[demo['ram']]['addition'] == '2026-08-01' and rows[demo['ram']]['separation'] == ''
    assert rows[demo['sita']]['separation'] == '2026-10-10' and rows[demo['sita']]['addition'] == ''
    g = c['footer'][0]
    assert g['name'] == 'Grand Total'
    sheets = [get(hr, f"/runs/{rid}/salary-sheet").body for rid in (two['run'], two['ashwin'])]
    assert D(g['net']) == sum((D(s['totals']['net']) for s in sheets), D(0)) == total(c['rows'], 'net')
    assert D(g['h:BASIC']) == sum((D(s['totals']['earnings']['BASIC']) for s in sheets), D(0))
    # Scope: the retirement fund heads only.
    rf = get(hr, '/reports/consolidated', {**q, 'scope': 'retirement'}).body
    assert all(x['key'] in ('name', 'empCode', 'ein', 'periods', 'addition', 'separation') or x['key'] in ('h:SSF_EE', 'h:PF_EE', 'h:CIT')
               for x in rf['columns'])
    assert [x['header'] for x in get(hr, '/reports/consolidated', {**q, 'scope': 'net'}).body['columns']][4] == 'Net Salary'
    # A page past the end shows the last page, and the Grand Total still covers everyone.
    late = get(hr, '/reports/consolidated', {**q, 'page': 7, 'pageSize': 10}).body
    assert late['page'] == 1 and len(late['rows']) == 2 and late['footer'] == c['footer']
    assert get(hr, '/reports/consolidated', {**q, 'pageSize': 15}).status == 400
    assert get(hr, '/reports/consolidated', {'from': '2083-04'}).status == 400
    csv = get(hr, '/reports/consolidated', {**q, 'format': 'csv'})
    lines = csv.text.lstrip('﻿').strip().split('\r\n')
    assert lines[0].startswith('Employee Name,EID,EIN,Periods,') and lines[-1].startswith('Grand Total,') and len(lines) == 4


def test_paging_splits_rows_and_keeps_the_last_page():
    rows = list(range(45))
    assert paginate(rows, 1, 20) == (list(range(20)), 1, 3)
    assert paginate(rows, 3, 20) == (list(range(40, 45)), 3, 3)
    assert paginate(rows, 9, 20) == (list(range(40, 45)), 3, 3)
    assert paginate([], 1, 20) == ([], 1, 1)


def test_salary_abstract(taxed):  # noqa: F811
    hr = taxed['hr']
    sheet = get(hr, '/reports/salary-sheet', MONTH).body
    r = get(hr, '/reports/abstract', MONTH)
    assert r.status == 200, r
    a = r.body
    assert D(a['incomesTotal']) == D(sheet['totals']['gross'])
    assert D(a['deductionsTotal']) == D(sheet['totals']['totalDeductions'])
    assert D(a['netPaid']) == D(sheet['totals']['net']) == D(a['totalPaid'])
    assert a['paymentModes'] == [{'name': 'NMB', 'amount': a['netPaid']}]
    assert all(D(x['amount']) != 0 for x in a['incomes'] + a['deductions'])
    execute("UPDATE employee SET bank_account_enc = NULL WHERE id = %s", [taxed['demo']['ram']])
    modes = {m['name']: m['amount'] for m in get(hr, '/reports/abstract', MONTH).body['paymentModes']}
    assert set(modes) == {'NMB', 'Cash'} and sum(D(v) for v in modes.values()) == D(a['netPaid'])
    csv = get(hr, '/reports/abstract', {**MONTH, 'format': 'csv'})
    assert 'salary-abstract-2083-05.csv' in csv.headers['Content-Disposition']
    assert '\r\nIncomes,Amount\r\n' in csv.text and '\r\nTotal Paid,' in csv.text
    assert get(hr, '/reports/abstract', {**MONTH, 'orgUnitId': ACCOUNTS}).body['netPaid'] == a['netPaid']


def builder(tok, path, body=None):
    import json
    h = {'HTTP_AUTHORIZATION': f'Bearer {tok}'}
    if body is None:
        return Client().get(f'/api/v1/reports{path}', **h)
    return Client().post(f'/api/v1/reports{path}', json.dumps(body), content_type='application/json', **h)


def test_pay_lines_dataset_is_for_payroll_staff(taxed, login_as):  # noqa: F811
    demo = taxed['demo']
    hr = login_as(['hr']).token
    keys = [d['key'] for d in builder(hr, '/adhoc/datasets').json()['datasets']]
    assert 'payslip_lines' in keys
    run = builder(hr, '/adhoc/run', {'dataset': 'payslip_lines',
                                     'columns': ['period', 'run_type', 'emp_code', 'branch', 'department', 'job_level', 'component',
                                                 'line_type', 'amount'],
                                     'filters': [{'column': 'component', 'op': 'eq', 'value': 'BASIC'}]})
    assert run.status_code == 200, run.content
    rows = run.json()['rows']
    assert {r['period'] for r in rows} == {'2083-05'} and {r['line_type'] for r in rows} == {'Income'}
    sita = [r for r in rows if r['emp_code'] == next(x['empCode'] for x in get(taxed['hr'], f"/runs/{taxed['run']}/salary-sheet").body['rows']
                                                       if x['employeeId'] == demo['sita'])]
    assert sita and sita[0]['department'] == 'Accounts' and sita[0]['job_level'] == 'L4'
    # Someone without the payroll module neither sees nor runs it (every HR user has it today: the gate is the module).
    assert 'payslip_lines' not in [d['key'] for d in adhoc.datasets(lambda module: module != 'payroll')['datasets']]
    with pytest.raises(ForbiddenError):
        adhoc.build_adhoc_query({'dataset': 'payslip_lines', 'columns': ['amount']}, demo['company_id'], '2026-10-01', 10,
                                lambda module: module != 'payroll')
    assert builder(login_as(['employee'], demo['sita']).token, '/adhoc/datasets').status_code == 403
