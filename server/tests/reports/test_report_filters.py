"""RP-3: pick lists, "is any of / is none of" in the builder, and RigoHR's filter bar (level, job title, unit, job status)
on the People reports."""
import pytest
from django.test import Client

from empora.core.auth import company_id_of
from empora.core.errors import BadRequestError, ForbiddenError
from empora.reports import service
from empora.reports.people import people_filter_options, people_report
from tests.core.fixtures import bearer
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one


def codes(r):
    return sorted(x['emp_code'] for x in r['rows'])


def run(user, *filters, **d):
    return service.run_adhoc(user, {'dataset': 'employees', 'columns': ['emp_code', 'branch', 'designation'],
                                    'filters': list(filters), **d})


def category(company_id, code, name):
    return str(one('INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id',
                   [company_id, code, name])['id'])


def test_level_and_job_status_narrow_a_people_report(p):
    contract = category(p['company_id'], 'CON', 'Contract')
    execute("UPDATE employee SET job_level = 'Mid Level' WHERE id = ANY(%s::uuid[])", [[p['sita'], p['ram']]])
    execute('UPDATE employee_assignment SET worker_category_id = %s WHERE employee_id = %s', [contract, p['sita']])
    execute("INSERT INTO employee_education (employee_id, level, degree, institution) VALUES (%s, 'master', 'MBA', 'KU')", [p['ram']])
    both = people_report(p['hr'], 'education', {'jobLevel': 'Mid Level'}).rows
    assert sorted({r['emp_code'] for r in both}) == ['E001', 'E002']
    only = people_report(p['hr'], 'education', {'jobLevel': ['Mid Level'], 'workerCategoryId': [contract]}).rows
    assert {r['emp_code'] for r in only} == {'E001'}
    assert people_report(p['hr'], 'education', {'jobLevel': ['Senior'], 'designation': ['x']}).rows == []
    opts = people_filter_options(p['hr'])
    assert opts['levels'] == ['Mid Level'] and opts['jobStatuses'] == [{'id': contract, 'name': 'Contract'}]
    with pytest.raises(ForbiddenError):
        people_filter_options(p['sita_user'])


def test_is_none_of_keeps_people_with_no_value_and_is_not_does_not(p):
    factory = one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'FAC', 'Factory') RETURNING id", [p['company_id']])['id']
    execute('UPDATE employee_assignment SET branch_id = %s WHERE employee_id = %s', [factory, p['ram']])
    execute('UPDATE employee_assignment SET branch_id = NULL WHERE employee_id = %s', [p['sita']])
    assert codes(run(p['hr'], {'column': 'branch', 'op': 'not_in', 'value': ['factory']})) == ['E001']
    assert codes(run(p['hr'], {'column': 'branch', 'op': 'neq', 'value': 'Factory'})) == []
    assert codes(run(p['hr'], {'column': 'branch', 'op': 'in', 'value': ['FACTORY', 'Nowhere']})) == ['E002']
    for bad in ({'column': 'branch', 'op': 'in', 'value': []}, {'column': 'branch', 'op': 'in', 'value': 'Factory'},
                {'column': 'age', 'op': 'in', 'value': ['30']}, {'column': 'branch', 'op': 'eq', 'value': ['Factory']},
                {'column': 'branch', 'op': 'in', 'value': ['x'] * 201}):
        with pytest.raises(BadRequestError):
            run(p['hr'], bad)


def test_is_any_of_is_the_union_and_runs_the_same_when_saved(p):
    execute("UPDATE employee SET designation = 'Officer' WHERE id = %s", [p['sita']])
    execute("UPDATE employee SET designation = 'Clerk' WHERE id = %s", [p['ram']])
    f = {'column': 'designation', 'op': 'in', 'value': ['officer', 'CLERK', 'Driver']}
    assert codes(run(p['hr'], f)) == ['E001', 'E002']
    assert codes(run(p['hr'], {**f, 'value': ['Clerk']})) == ['E002']
    saved = service.create_saved(p['hr'], {'name': 'Some titles', 'definition': {
        'dataset': 'employees', 'columns': ['emp_code'], 'filters': [f]}})
    assert codes(service.run_saved(p['hr'], str(saved['id']))) == ['E001', 'E002']


def test_pick_lists_hold_only_the_active_companys_values(p, login_as):
    execute("UPDATE employee SET job_level = 'Officer' WHERE id = %s", [p['sita']])
    other = company_id_of(p['foreign'])
    one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'OB', 'Other branch') RETURNING id", [other])
    one("INSERT INTO employee (company_id, emp_code, name_en, job_level) VALUES (%s, 'X1', 'Xu', 'Foreign level') RETURNING id", [other])
    opts = lambda user, col: service.builder_options(user, {'dataset': 'employees', 'column': col})['values']  # noqa: E731
    assert 'Other branch' not in opts(p['hr'], 'branch') and opts(p['foreign'], 'branch') == ['Other branch']
    assert opts(p['hr'], 'job_level') == ['Officer'] and opts(p['foreign'], 'job_level') == ['Foreign level']
    assert 'female' in opts(p['hr'], 'gender')
    with pytest.raises(BadRequestError):
        opts(p['hr'], 'name')        # free text: contains and starts with
    with pytest.raises(BadRequestError):
        opts(p['hr'], 'nope')
    cols = {c['key']: c['options'] for c in service.builder_datasets(p['hr'])['datasets'][0]['columns']}
    assert cols['branch'] and cols['job_level'] and not cols['name'] and not cols['age']
    # Over HTTP: the builder's pick list (HR only) and the People reports' repeated filters.
    hr = login_as(['hr']).token
    r = Client().get('/api/v1/reports/adhoc/options', {'dataset': 'employees', 'column': 'job_level'}, **bearer(hr))
    assert r.status_code == 200 and r.json() == {'values': ['Officer']}
    ram = login_as(['manager']).token
    assert Client().get('/api/v1/reports/adhoc/options', {'dataset': 'employees', 'column': 'branch'}, **bearer(ram)).status_code == 403
    execute("UPDATE employee SET job_level = 'Clerk' WHERE id = %s", [p['ram']])
    both = Client().get('/api/v1/reports/people/addresses', {'jobLevel': ['Officer', 'Clerk']}, **bearer(hr)).json()['rows']
    assert sorted(r['emp_code'] for r in both) == ['E001', 'E002']
    assert Client().get('/api/v1/reports/people-options', **bearer(hr)).json()['levels'] == ['Clerk', 'Officer']
