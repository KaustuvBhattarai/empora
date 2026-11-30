"""RP-5: summaries in the builder, RigoHR's Employee Count: counts by one or two columns, a pivot, subtotals."""
import csv
import io

import pytest

from empora.core.errors import BadRequestError
from empora.reports import service
from empora.reports.people import people_report
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one

D = '2026-11-30'


@pytest.fixture
def staff(p):
    """Branch A: Sita (female, L5) and Hari (male, L5) and Gita (female, L6); branch B: Ram (male, L6) and Maya (no
    gender recorded, no level); Shyam left branch B before D, and Kiran joins A after D."""
    cid = p['company_id']
    a, b = (str(one('INSERT INTO branch (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id', [cid, c, n])['id'])
            for c, n in (('A', 'Branch A'), ('B', 'Branch B')))

    def place(emp, branch, since='2020-01-01'):
        execute('DELETE FROM employee_assignment WHERE employee_id = %s', [emp])
        execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, employment_type)
                   VALUES (%s, daterange(%s, NULL), %s, 'regular')""", [emp, since, branch])

    def person(code, name, branch, gender, level, join='2020-01-01', exit_date=None, status='active'):
        e = str(one("""INSERT INTO employee (company_id, emp_code, name_en, gender, job_level, join_date, exit_date, status)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                    [cid, code, name, gender, level, join, exit_date, status])['id'])
        place(e, branch, join)
        return e

    execute("UPDATE employee SET gender = 'female', job_level = 'L5' WHERE id = %s", [p['sita']])
    execute("UPDATE employee SET gender = 'male', job_level = 'L6' WHERE id = %s", [p['ram']])
    place(p['sita'], a)
    place(p['ram'], b)
    person('E010', 'Hari', a, 'male', 'L5')
    person('E011', 'Gita', a, 'female', 'L6')
    person('E012', 'Maya', b, None, None)
    person('E013', 'Shyam', b, 'male', 'L5', exit_date='2026-01-01', status='exited')
    person('E014', 'Kiran', a, 'female', 'L5', join='2027-01-01')
    # Anyone else in the demo company is put out of the way: left long ago.
    execute("""UPDATE employee SET status = 'exited', exit_date = '2019-01-01' WHERE company_id = %s
               AND emp_code NOT IN ('E001', 'E002', 'E010', 'E011', 'E012', 'E013', 'E014')""", [cid])
    return p


def count(user, rows, pivot=None, **d):
    return service.run_adhoc(user, {'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'current', 'asOf': D,
                                    'summary': {'rows': rows, **({'pivot': pivot} if pivot else {})}, **d})


def test_branch_then_level_split_by_gender(staff):
    r = count(staff['hr'], ['branch', 'job_level'], 'gender')
    assert [c['header'] for c in r['columns']] == ['Branch', 'Level', 'Female', 'Male', 'Not recorded', 'Total']
    rows = [(x['branch'], x['job_level'], x['p0'], x['p1'], x['p2'], x['total'], x['rowKind']) for x in r['rows']]
    assert rows == [
        ('Branch A', 'L5', 1, 1, 0, 2, 'group'),
        ('Branch A', 'L6', 1, 0, 0, 1, 'group'),
        ('Branch A', 'Total', 2, 1, 0, 3, 'subtotal'),
        ('Branch B', 'L6', 0, 1, 0, 1, 'group'),
        ('Branch B', 'Not recorded', 0, 0, 1, 1, 'group'),
        ('Branch B', 'Total', 0, 1, 1, 2, 'subtotal'),
        ('Total', '', 2, 2, 1, 5, 'total'),
    ]
    assert r['counted'] == 5 and r['summary'] == {'rows': ['Branch', 'Level'], 'pivot': 'Gender', 'measure': 'Count'}
    # Each branch's subtotal is its current people on D; the grand total is the Headcount on a date report for D.
    for branch, n in (('Branch A', 3), ('Branch B', 2)):
        listed = service.run_adhoc(staff['hr'], {'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'current', 'asOf': D,
                                                 'filters': [{'column': 'branch', 'op': 'eq', 'value': branch}]})
        assert listed['total'] == n
    headcount = people_report(staff['hr'], 'headcount-on-date', {'date': D})
    assert sum(x['headcount'] for x in headcount.rows) == 5


def test_the_csv_has_the_rows_and_numbers_of_the_screen(staff):
    d = {'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'current', 'asOf': D,
         'summary': {'rows': ['branch', 'job_level'], 'pivot': 'gender'}}
    screen = service.run_adhoc(staff['hr'], d)
    body = service.run_adhoc(staff['hr'], d, csv=True).content.decode('utf-8-sig')
    lines = list(csv.reader(io.StringIO(body)))
    assert lines[0] == ['Branch', 'Level', 'Female', 'Male', 'Not recorded', 'Total']
    keys = [c['key'] for c in screen['columns']]
    assert lines[1:] == [[str(x[k]) for k in keys] for x in screen['rows']]


def test_filters_and_scope_apply_before_counting(staff):
    women = count(staff['hr'], ['branch'], filters=[{'column': 'gender', 'op': 'eq', 'value': 'female'}])
    assert [(x['branch'], x['total'], x['rowKind']) for x in women['rows']] == [('Branch A', 2, 'group'), ('Total', 2, 'total')]
    everyone = count(staff['hr'], ['branch'], scope='everyone')
    # Kiran joins after D: on D he has no placement, so no branch.
    assert [(x['branch'], x['total']) for x in everyone['rows'] if x['branch'] != 'Total'][:2] == [('Branch A', 3), ('Branch B', 3)]
    left = count(staff['hr'], ['employee_status'], scope='left')
    assert [(x['employee_status'], x['total']) for x in left['rows'] if x['rowKind'] == 'group'][-1][1] >= 1


def test_measures_and_refusals(staff):
    years = service.run_adhoc(staff['hr'], {'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'current', 'asOf': D,
                                            'summary': {'rows': ['branch'], 'measure': 'avg', 'of': 'service_years'}})
    assert years['columns'][-1]['header'].startswith('Average')
    assert all(isinstance(x['total'], (int, float)) for x in years['rows'])
    # More than 20 values in the pivot: refused with a message.
    for i in range(21):
        one("INSERT INTO employee (company_id, emp_code, name_en, join_date) VALUES (%s, %s, 'X', '2020-01-01') RETURNING id",
            [staff['company_id'], f'Z{i:02d}'])
    with pytest.raises(BadRequestError, match='choose a column with fewer values'):
        count(staff['hr'], ['branch'], 'emp_code')
    with pytest.raises(BadRequestError):
        service.run_adhoc(staff['hr'], {'dataset': 'employees', 'columns': ['emp_code'],
                                        'summary': {'rows': ['branch'], 'measure': 'sum', 'of': 'name'}})


def test_summaries_of_a_computed_dataset_and_saved_reports(staff):
    moves = service.run_adhoc(staff['hr'], {'dataset': 'placements', 'columns': ['emp_code'], 'scope': 'current',
                                            'window': {'from': '2026-07-17', 'to': D}, 'summary': {'rows': ['value']}})
    assert [(x['value'], x['total']) for x in moves['rows']] == [('Branch A', 3), ('Branch B', 2), ('Total', 5)]
    saved = service.create_saved(staff['hr'], {'name': 'Employee count', 'definition': {
        'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'current', 'asOf': D,
        'summary': {'rows': ['branch'], 'pivot': 'gender'}}})
    again = service.run_saved(staff['hr'], saved['id'])
    assert again['rows'][-1]['total'] == 5
