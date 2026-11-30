"""RP-10: the service and career summary columns of RigoHR's Promotion Evaluation, Current Status and Service HR Master."""
import json
from datetime import date

from empora.reports import service
from tests.reports.test_reports import p  # noqa: F401 - the fixture
from tests.support.sql import execute, one

D = '2026-11-30'


def sita(user, *columns, **d):
    r = service.run_adhoc(user, {'dataset': 'employees', 'columns': ['emp_code', *columns], 'scope': 'everyone', 'asOf': D, **d})
    return next(x for x in r['rows'] if x['emp_code'] == 'E001')


def event(p, kind, on, status='applied', details=None, before=None):
    execute("""INSERT INTO career_event (company_id, employee_id, kind, effective_date, details, before, status)
               VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
            [p['company_id'], p['sita'], kind, on, json.dumps(details or {}), json.dumps(before) if before else None, status])


def test_designation_since_and_counts_of_applied_events(p):
    event(p, 'promotion', '2025-03-15', details={'designation': 'Officer'}, before={'designation': 'Assistant'})
    event(p, 'promotion', '2026-01-01', status='cancelled')
    event(p, 'promotion', '2027-01-01', status='scheduled')
    event(p, 'transfer', '2025-09-01')
    r = sita(p['hr'], 'designation_since', 'time_in_designation', 'last_promotion', 'promotions', 'transfers',
             'designation_changes', 'last_event', 'last_event_date', 'service_period', 'joined_designation')
    assert (r['designation_since'], r['time_in_designation']) == (date(2025, 3, 15), '1y 8m 15d')
    assert (r['last_promotion'], r['promotions'], r['transfers'], r['designation_changes']) == (date(2025, 3, 15), 1, 1, 0)
    assert (r['last_event'], r['last_event_date']) == ('Transfer', date(2025, 9, 1))
    assert r['service_period'] == '2y 7m 17d'          # joined 13 April 2024
    # No hire event: the designation before the first promotion is the one she joined as.
    assert r['joined_designation'] == 'Assistant'
    # Without a promotion, the designation dates from the join date.
    ram = next(x for x in service.run_adhoc(p['hr'], {'dataset': 'employees', 'columns': ['emp_code', 'designation_since'],
                                                       'scope': 'everyone', 'asOf': D})['rows'] if x['emp_code'] == 'E002')
    assert ram['designation_since'] == date(2022, 1, 1)


def test_highest_education_is_the_highest_level(p):
    for level, degree, year in (('see', 'SEE', 2010), ('plus_two', 'Management', 2012)):
        execute("INSERT INTO employee_education (employee_id, level, degree, institution, end_year) VALUES (%s, %s, %s, 'X', %s)",
                [p['sita'], level, degree, year])
    r = sita(p['hr'], 'highest_education', 'highest_degree', 'highest_education_year')
    assert (r['highest_education'], r['highest_degree'], r['highest_education_year']) == ('Bachelor', 'BBA', 2016)


def test_job_status_since_and_joined_as_follow_the_placement_periods(p):
    cid = p['company_id']
    a, b = (one('INSERT INTO branch (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id', [cid, c, n])['id']
            for c, n in (('A', 'Branch A'), ('B', 'Branch B')))
    tmp, perm = (one('INSERT INTO worker_category (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id', [cid, c, n])['id']
                 for c, n in (('TMP', 'Temporary'), ('PRM', 'Permanent')))
    execute('DELETE FROM employee_assignment WHERE employee_id = %s', [p['sita']])
    for lo, hi, branch, manager, cat in (('2024-04-13', '2025-01-01', a, None, tmp), ('2025-01-01', '2025-06-01', a, None, perm),
                                         ('2025-06-01', '2026-02-01', a, p['ram'], perm), ('2026-02-01', None, b, p['ram'], perm)):
        execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, manager_id, worker_category_id, employment_type)
                   VALUES (%s, daterange(%s, %s), %s, %s, %s, 'regular')""", [p['sita'], lo, hi, branch, manager, cat])
    event(p, 'hire', '2024-04-13', details={'designation': 'Trainee'})
    execute("UPDATE employee SET designation = 'Officer', contract_end = '2027-04-12' WHERE id = %s", [p['sita']])
    r = sita(p['hr'], 'job_status_since', 'job_status_until', 'joined_branch', 'joined_job_status', 'joined_designation',
             'branch_transfers', 'branch')
    # The manager change on 1 June 2025 does not restart the Permanent run.
    assert (r['job_status_since'], r['job_status_until']) == (date(2025, 1, 1), date(2027, 4, 12))
    assert (r['joined_branch'], r['joined_job_status'], r['joined_designation']) == ('Branch A', 'Temporary', 'Trainee')
    assert (r['branch'], r['branch_transfers']) == ('Branch B', 1)
    # On a date before the move: no transfer yet, and Temporary since joining.
    then = sita(p['hr'], 'job_status_since', 'branch_transfers', asOf='2024-12-01')
    assert (then['job_status_since'], then['branch_transfers']) == (date(2024, 4, 13), 0)
    # Filters and sorting work on these columns as on any other.
    moved = service.run_adhoc(p['hr'], {'dataset': 'employees', 'columns': ['emp_code'], 'scope': 'everyone',
                                        'filters': [{'column': 'branch_transfers', 'op': 'gte', 'value': 1}]})
    assert [x['emp_code'] for x in moved['rows']] == ['E001']


def test_last_review(p):
    cycle = one("""INSERT INTO perf_cycle (company_id, name, period_start, period_end, status)
                   VALUES (%s, 'FY 2081/82', '2024-07-16', '2025-07-16', 'closed') RETURNING id""", [p['company_id']])['id']
    execute("""INSERT INTO perf_review (cycle_id, company_id, employee_id, final_rating, manager_score)
               VALUES (%s, %s, %s, 4.20, 4.00)""", [cycle, p['company_id'], p['sita']])
    r = sita(p['hr'], 'last_review_rating', 'last_review_score', 'last_review_cycle')
    assert (float(r['last_review_rating']), float(r['last_review_score']), r['last_review_cycle']) == (4.2, 4.0, 'FY 2081/82')
