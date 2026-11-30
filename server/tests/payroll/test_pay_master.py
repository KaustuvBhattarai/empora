"""PR-19 (docs/rigo-parity/09-payroll-reports.md): Rigo's Employee Pay Report as the report builder's salary assignments
dataset (Employee Pay Master): identifiers, placement and one column per pay head of the assignment in force."""
from __future__ import annotations

import pytest

from empora.core.errors import ForbiddenError
from empora.reports import adhoc

from .helpers import execute
from .test_pay_lines import builder
from .test_report_placement import locked_month


def test_the_pay_master_lists_each_assignment_in_force(demo, login_as):
    w = locked_month(demo, login_as)
    hr = w['hr']
    execute("UPDATE employee SET gender = 'female', marital_status = 'couple', ssf_id = 'SSF-77', bank_code = 'NABIL', "
            "bank_account_last4 = '4321' WHERE id = %s", [demo['sita']])
    execute("UPDATE employee SET gender = 'male' WHERE id = %s", [demo['ram']])
    ds = next(d for d in builder(hr, '/adhoc/datasets').json()['datasets'] if d['key'] == 'salary_assignments')
    assert ds['label'] == 'Employee pay master'
    assert ds['defaultColumns'] == ['name', 'emp_code', 'ein', 'gender', 'tax_status']
    keys = [c['key'] for c in ds['columns']]
    assert 'pay_basic' in keys and {'pan_on_file', 'ssf_id', 'pf_id', 'cit_id', 'bank_code', 'bank_account'} <= set(keys)
    cols = ['name', 'emp_code', 'gender', 'tax_status', 'department', 'job_level', 'designation', 'ssf_id', 'bank_code',
            'bank_account', 'pay_basic']
    run = builder(hr, '/adhoc/run', {'dataset': 'salary_assignments', 'columns': cols,
                                     'filters': [{'column': 'gender', 'op': 'eq', 'value': 'female'}]})
    assert run.status_code == 200, run.content
    rows = run.json()['rows']
    assert len(rows) == 1
    sita = rows[0]
    # The amounts are the assignment in force today; the account shows its last four digits only.
    assert float(sita['pay_basic']) == 60000
    assert (sita['tax_status'], sita['department'], sita['job_level'], sita['designation']) == ('Married', 'Accounts', 'L4', 'Accountant')
    assert (sita['ssf_id'], sita['bank_code'], sita['bank_account']) == ('SSF-77', 'NABIL', '****4321')
    by_dept = builder(hr, '/adhoc/run', {'dataset': 'salary_assignments', 'columns': ['emp_code', 'pay_basic'],
                                         'filters': [{'column': 'department', 'op': 'eq', 'value': 'Accounts'}],
                                         'sort': {'column': 'pay_basic', 'dir': 'asc'}}).json()['rows']
    assert [float(r['pay_basic']) for r in by_dept] == [30000, 60000]
    # The columns chosen are saved with the report and run again.
    saved = builder(hr, '/adhoc/saved', {'name': 'Pay master', 'definition': {'dataset': 'salary_assignments', 'columns': cols}})
    assert saved.status_code == 201, saved.content
    again = builder(hr, f"/adhoc/saved/{saved.json()['report']['id']}/run")
    assert again.status_code == 200 and [c['key'] for c in again.json()['columns']] == cols
    # Payroll staff only.
    assert 'salary_assignments' not in [d['key'] for d in adhoc.datasets(lambda module: module != 'payroll')['datasets']]
    with pytest.raises(ForbiddenError):
        adhoc.build_adhoc_query({'dataset': 'salary_assignments', 'columns': ['pay_basic']}, demo['company_id'], '2026-10-01', 10,
                                lambda module: module != 'payroll')
