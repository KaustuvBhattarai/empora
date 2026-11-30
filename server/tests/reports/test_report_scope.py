"""RP-4: the builder's report date and scope (RigoHR's HR Master Report Date and Scope)."""
import pytest

from empora.core.errors import BadRequestError, ValidationError
from empora.reports import service
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one

COLUMNS = ['emp_code', 'branch', 'age', 'service_years']


def run(user, **d):
    return service.run_adhoc(user, {'dataset': 'employees', 'columns': COLUMNS, **d})


def codes(r):
    return [x['emp_code'] for x in r['rows']]


def test_who_is_current_or_left_on_the_report_date(p):
    # Sita joined on 2024-04-13, Ram on 2022-01-01 and Ram left on 2025-06-30.
    execute("UPDATE employee SET exit_date = '2025-06-30', status = 'exited' WHERE id = %s", [p['ram']])
    hr = p['hr']
    assert codes(run(hr, scope='current', asOf='2023-06-01')) == ['E002']          # Sita had not joined yet
    assert codes(run(hr, scope='current', asOf='2025-06-30')) == ['E001', 'E002']  # his last day
    assert codes(run(hr, scope='current')) == ['E001']
    assert codes(run(hr, scope='left')) == ['E002']
    assert codes(run(hr, scope='left', asOf='2025-01-01')) == []
    assert codes(run(hr, scope='everyone', asOf='2023-06-01')) == ['E001', 'E002']
    # Definitions saved before: no scope is the active people today; includeExited is everyone.
    assert codes(run(hr)) == ['E001']
    assert codes(run(hr, includeExited=True)) == ['E001', 'E002']
    assert codes(run(hr, asOf='2023-06-01')) == ['E002']
    with pytest.raises(BadRequestError):
        run(hr, scope='retired')
    with pytest.raises((BadRequestError, ValidationError)):
        run(hr, asOf='2025-13-01')


def test_placement_age_and_service_follow_the_report_date(p):
    other = one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'BRT', 'Biratnagar') RETURNING id",
                [p['company_id']])['id']
    home = one('SELECT b.name_en FROM employee_assignment a JOIN branch b ON b.id = a.branch_id WHERE a.employee_id = %s',
               [p['sita']])['name_en']
    # Sita moves to Biratnagar on 1 September 2025.
    execute("UPDATE employee_assignment SET valid = daterange('2024-04-13', '2025-09-01') WHERE employee_id = %s", [p['sita']])
    execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, employment_type)
               VALUES (%s, daterange('2025-09-01', NULL), %s, 'regular')""", [p['sita'], other])
    then = next(r for r in run(p['hr'], scope='current', asOf='2025-04-13')['rows'] if r['emp_code'] == 'E001')
    assert (then['branch'], then['age'], float(then['service_years'])) == (home, 30, 1.0)
    now = next(r for r in run(p['hr'], scope='current')['rows'] if r['emp_code'] == 'E001')
    assert now['branch'] == 'Biratnagar' and now['age'] == 32
