"""PR-12 (docs/rigo-parity/09-payroll-reports.md): payroll reports put each person where the payslip was paid (the
placement saved with it), and Pay Grouping and Backdated Changes lists the payslips a later, back-dated transfer
contradicts."""
from __future__ import annotations

import pytest

from .helpers import attendance_for, execute, get, master_data, one, post

ACCOUNTS = '00000000-0000-7000-8000-0000000000a1'
PLANT = '00000000-0000-7000-8000-0000000000a2'
FACTORY = '00000000-0000-7000-8000-0000000000b1'


def locked_month(demo, login_as, *, legacy=False, basic=(('sita', '60000.00'), ('ram', '30000.00'))):
    """A locked Bhadra 2083 regular run for Sita and Ram. With `legacy`, its payslips lose their saved placement before
    the lock, as payslips calculated before placements were kept."""
    hr = login_as(['hr']).token
    master_data(demo)
    c = demo['company_id']
    execute("INSERT INTO org_unit (id, company_id, kind, code, name_en) VALUES (%s, %s, 'department', 'ACC', 'Accounts'), "
            "(%s, %s, 'department', 'PLT', 'Plant')", [ACCOUNTS, c, PLANT, c])
    execute("INSERT INTO branch (id, company_id, code, name_en) VALUES (%s, %s, 'FAC', 'Factory')", [FACTORY, c])
    execute('UPDATE employee_assignment SET org_unit_id = %s WHERE employee_id IN (%s, %s)', [ACCOUNTS, demo['sita'], demo['ram']])
    execute("UPDATE employee SET designation = 'Accountant', job_level = 'L4' WHERE id = %s", [demo['sita']])
    version = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for key, amount in basic:
        post(hr, '/assignments', {'employeeId': demo[key], 'structureVersionId': version, 'from': '2026-01-01',
                                  'baseAmounts': {'BASIC': amount}})
    attendance_for(demo['sita'], '2026-08-17', '2026-09-16')
    attendance_for(demo['ram'], '2026-08-17', '2026-09-16')
    p = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5})
    run = post(hr, '/runs', {'periodId': p.body['period']['id']}).body['id']
    assert post(hr, f'/runs/{run}/compute').status == 200
    if legacy:
        execute("UPDATE payslip SET inputs_snapshot = inputs_snapshot - 'placement' WHERE run_id = %s", [run])
    lock(hr, run)
    return {'demo': demo, 'hr': hr, 'run': run, 'periodId': p.body['period']['id']}


def lock(hr, run):
    assert post(hr, f'/runs/{run}/review', {}).status == 200
    assert post(hr, f'/runs/{run}/approve').status == 200
    assert post(hr, f'/runs/{run}/lock').status == 200


@pytest.fixture
def w(demo, login_as):
    return locked_month(demo, login_as)


@pytest.fixture
def w_legacy(demo, login_as):
    return locked_month(demo, login_as, legacy=True)


def transfer_after_lock(w, *, effective='2026-09-01'):
    """Sita moves to Plant at the Factory from `effective`, entered now (after the lock), as people/career.py would."""
    demo = w['demo']
    sita = demo['sita']
    execute("""UPDATE employee_assignment SET valid = daterange('2026-01-01', %s) WHERE employee_id = %s""", [effective, sita])
    execute("""INSERT INTO employee_assignment (employee_id, valid, org_unit_id, branch_id, employment_type)
               VALUES (%s, daterange(%s, NULL), %s, %s, 'regular')""", [sita, effective, PLANT, FACTORY])
    # The test runs in one transaction, so now() is the lock's own time: the event is dated a day after the lock.
    execute("""INSERT INTO career_event (company_id, employee_id, kind, effective_date, details, status, applied_at, created_at)
               SELECT %s, %s, 'transfer', %s, %s, 'applied', r.locked_at + interval '1 day', r.locked_at + interval '1 day'
               FROM payroll_run r WHERE r.id = %s""",
            [demo['company_id'], sita, effective, '{"branchId": "%s", "orgUnitId": "%s"}' % (FACTORY, PLANT), w['run']])
    execute("UPDATE employee SET designation = 'Plant accountant' WHERE id = %s", [sita])


def test_the_payslip_keeps_the_designation_and_level_it_was_paid_under(w):
    snap = one("SELECT inputs_snapshot->'placement' AS p FROM payslip WHERE run_id = %s AND employee_id = %s", [w['run'], w['demo']['sita']])
    assert snap['p']['orgUnitId'] == ACCOUNTS
    assert snap['p']['designation'] == 'Accountant' and snap['p']['jobLevel'] == 'L4'


def test_a_reprinted_salary_sheet_shows_the_saved_department(w):
    transfer_after_lock(w)
    sheet = get(w['hr'], f"/runs/{w['run']}/salary-sheet").body
    sita = next(r for r in sheet['rows'] if r['employeeId'] == w['demo']['sita'])
    assert sita['department'] == 'Accounts' and sita['branch'] == 'Head Office'
    assert sita['designation'] == 'Accountant'
    csv = get(w['hr'], f"/runs/{w['run']}/salary-sheet", {'format': 'csv'}).text
    assert 'Accounts' in csv and 'Plant' not in csv


def test_a_payslip_without_a_saved_placement_uses_the_assignment_on_the_last_day(w_legacy):
    w = w_legacy
    transfer_after_lock(w)
    sheet = get(w['hr'], f"/runs/{w['run']}/salary-sheet").body
    sita = next(r for r in sheet['rows'] if r['employeeId'] == w['demo']['sita'])
    assert sita['department'] == 'Plant'
    assert sita['designation'] == 'Plant accountant'


def test_backdated_changes_lists_both_placements(w):
    assert get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5}).body['rows'] == []
    transfer_after_lock(w)
    r = get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5})
    assert r.status == 200, r
    assert [c['header'] for c in r.body['columns']] == [
        'Name', 'EID', 'Pay Month', 'Salary Save Date', 'Saved Branch', 'Saved Department', 'Changed Branch', 'Changed Department',
        'Change Date', 'Change']
    assert len(r.body['rows']) == 1
    row = r.body['rows'][0]
    assert row['employeeId'] == w['demo']['sita']
    assert (row['payMonth'], row['savedBranch'], row['savedDepartment']) == ('Bhadra - 2083', 'Head Office', 'Accounts')
    assert (row['changedBranch'], row['changedDepartment'], row['change']) == ('Factory', 'Plant', 'Transfer')
    assert row['changeDate'] == '16 Bhadra 2083'
    csv = get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5, 'format': 'csv'})
    assert csv.headers['Content-Type'].startswith('text/csv') and 'Factory' in csv.text


def test_a_change_entered_before_the_lock_or_effective_after_the_period_is_not_backdated(w):
    # Effective after the period's last day (16 Sep 2026): the payslip was right when it was made.
    transfer_after_lock(w, effective='2026-09-20')
    assert get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5}).body['rows'] == []
    # Entered before the lock: the run already used it.
    execute("UPDATE career_event SET effective_date = '2026-09-01', created_at = now() - interval '30 days'")
    assert get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5}).body['rows'] == []


def test_report_filters_use_the_saved_placement(w):
    transfer_after_lock(w)
    saved = get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5, 'orgUnitId': ACCOUNTS}).body['rows']
    assert [x['employeeId'] for x in saved] == [w['demo']['sita']]
    assert get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5, 'orgUnitId': PLANT}).body['rows'] == []
    assert get(w['hr'], '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5, 'branchId': FACTORY}).body['rows'] == []


def test_backdated_changes_is_for_payroll_roles(w, login_as):
    mgr = login_as(['manager']).token
    assert get(mgr, '/reports/backdated-changes', {'bsYear': 2083, 'bsMonth': 5}).status == 403
    assert get(mgr, '/reports/periods').status == 403


def test_the_pickers_offer_only_months_and_years_with_locked_payslips(w):
    r = get(w['hr'], '/reports/periods').body
    assert r['latest'] == {'bsYear': 2083, 'bsMonth': 5}
    assert [(m['bsYear'], m['bsMonth']) for m in r['months']] == [(2083, 5)]
    assert [x['id'] for x in r['months'][0]['runs']] == [w['run']]
    assert r['fiscalYears'] == [{'start': 2083, 'label': 'FY 2083/84'}]
    opts = get(w['hr'], '/reports/filter-options').body
    assert {'Accounts', 'Plant'} <= {d['name'] for d in opts['departments']}
    assert opts['levels'] == ['L4'] and opts['banks'] == ['NMB']
