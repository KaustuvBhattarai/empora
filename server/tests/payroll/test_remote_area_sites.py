"""
AT-19: RigoHR's work site "Remote Area". A site carries a class (A to E, Ka to Nga); a person placed at its branch gets
the remote area deduction pro-rated by their days there in the fiscal year. FY 2083/84 is 2026-07-17 to 2027-07-16 (365
days); Shrawan to Kartik 2083 is 2026-07-17 to 2026-11-16 (123 days, four months).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from tests.punch.api import Browser
from tests.punch.api import patch as api_patch
from tests.support.sql import execute, one

from empora.field.remote_area import class_on, for_tax

from .helpers import attendance_for, get, master_data, post

FY = ('2026-07-17', '2027-07-16')


def _jumla(demo, hr: Browser, cls='A'):
    b = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'JUM', 'Jumla') RETURNING id", [demo['company_id']])['id'])
    r = hr.post('/field/locations', {'name': 'Jumla site', 'branchId': b, 'lat': 29.27, 'lng': 82.18, 'remoteAreaClass': cls})
    assert r.status == 201, r.body
    return b, r.body['id']


def _posted(demo, emp, branch, lo='2026-07-17', hi='2026-11-17'):
    """At the head office until lo, at `branch` from lo until hi (exclusive), then back at the head office."""
    execute('DELETE FROM employee_assignment WHERE employee_id = %s', [emp])
    for start, end, b in (('2026-01-01', lo, demo['branch_id']), (lo, hi, branch), (hi, None, demo['branch_id'])):
        execute("""INSERT INTO employee_assignment (employee_id, valid, branch_id, employment_type)
                   VALUES (%s, daterange(%s, %s), %s, 'regular')""", [emp, start, end, b])


def test_a_site_takes_any_of_the_five_classes_and_none(demo, login_as):
    tok = login_as(['hr']).token
    hr = Browser(tok)
    b, site = _jumla(demo, hr)
    body = {'name': 'Jumla site', 'branchId': b, 'lat': 29.27, 'lng': 82.18}
    for cls in ('A', 'B', 'C', 'D', 'E', None):
        assert hr.put(f'/field/locations/{site}', {**body, 'remoteAreaClass': cls}).status == 200
        listed = next(x for x in hr.get('/field/locations').body['locations'] if x['id'] == site)
        assert listed['remote_area_class'] == cls
    assert hr.put(f'/field/locations/{site}', {**body, 'remoteAreaClass': 'F'}).status == 400
    # Left out, the class is kept.
    hr.put(f'/field/locations/{site}', {**body, 'remoteAreaClass': 'C'})
    assert hr.put(f'/field/locations/{site}', body).status == 200
    assert one('SELECT remote_area_class FROM location WHERE id = %s', [site])['remote_area_class'] == 'C'
    # PATCH changes the class alone and keeps everything else.
    assert api_patch(tok, f'/field/locations/{site}', {'remoteAreaClass': 'E'}).status == 200
    row = one('SELECT name, branch_id, remote_area_class FROM location WHERE id = %s', [site])
    assert (row['name'], str(row['branch_id']), row['remote_area_class']) == ('Jumla site', b, 'E')
    assert api_patch(tok, f'/field/locations/{site}', {'remoteAreaClass': 'Ka'}).status == 400
    # The employee record takes the fifth class too.
    assert api_patch(tok, f"/employees/{demo['ram']}", {'remoteAreaClass': 'E'}).status == 200
    assert one('SELECT remote_area_class FROM employee WHERE id = %s', [demo['ram']])['remote_area_class'] == 'E'


def test_days_follow_the_branch_postings_and_assigned_sites(demo, login_as):
    hr = Browser(login_as(['hr']).token)
    b, site = _jumla(demo, hr)
    _posted(demo, demo['sita'], b)
    found = for_tax(demo['company_id'], [demo['sita'], demo['ram']], *FY)
    assert found == {demo['sita']: {'days': {'A': 123}, 'fyDays': 365}}
    assert class_on(demo['company_id'], demo['sita'], date(2026, 9, 1)) == 'A'
    assert class_on(demo['company_id'], demo['sita'], date(2026, 12, 1)) is None
    # Someone assigned to another site of the branch is not at the classed one.
    other = hr.post('/field/locations', {'name': 'Jumla office', 'branchId': b, 'lat': 29.28, 'lng': 82.19}).body['id']
    _posted(demo, demo['ram'], b)
    assert hr.put(f"/field/staff/{demo['ram']}", {'locationIds': [other]}).status == 200
    assert demo['ram'] not in for_tax(demo['company_id'], [demo['ram']], *FY)
    # The employee page shows the class the posting gives today.
    _posted(demo, demo['ram'], b, '2026-07-17', '2027-07-17')
    hr.put(f"/field/staff/{demo['ram']}", {'locationIds': [site]})
    assert hr.get(f"/employees/{demo['ram']}").body['employee']['site_remote_area_class'] == 'A'


def test_four_months_at_a_ka_site_deduct_four_months_of_the_ka_amount(demo, login_as):
    hr_login = login_as(['hr'])
    hr = Browser(hr_login.token)
    b, _site = _jumla(demo, hr)
    _posted(demo, demo['sita'], b)
    master_data(demo)
    std = get(hr_login.token, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr_login.token, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                                 'baseAmounts': {'BASIC': '100000.00', 'ALLOWANCE': '60000.00'}}).status == 201
    pid = post(hr_login.token, '/periods', {'bsYear': 2083, 'bsMonth': 8}).body['period']['id']
    attendance_for(demo['sita'], '2026-11-17', '2026-12-15')
    run = post(hr_login.token, '/runs', {'periodId': pid, 'employeeIds': [demo['sita']]}).body['id']
    assert post(hr_login.token, f'/runs/{run}/compute').status == 200, 'compute'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, demo['sita']])['inputs_snapshot']
    deducted = Decimal(snap['result']['tax']['remoteAreaDeduction'])
    assert deducted == (Decimal(50000) * 123 / 365).quantize(Decimal('0.01'))          # 123 of 365 days, about 4/12
    assert abs(deducted - Decimal(50000) * 4 / 12) < 200


def test_a_posting_and_a_classed_site_on_the_same_days_count_the_better_class_once(demo, login_as):
    """PR-23 with AT-19: on each day the better of the remote-area posting's class and the work site's class counts, and
    the year is pro-rated once. Placed at a Ga (C) site from Shrawan 1 to Kartik 30 2083 (2026-07-17 to 2026-11-16);
    posted to a Ka (A) area from 2026-09-16 to 2027-01-14. So C for 2026-07-17 to 09-15 (61 days) and A from 09-16 to
    2027-01-14 (121 days: where both apply, the posting's A beats the site's C). The class on the record is not used."""
    from engines.bs_calendar import fiscal_year

    from empora.payroll.remote_area import for_tax as payroll_for_tax

    hr_login = login_as(['hr'])
    hr = Browser(hr_login.token)
    b, _site = _jumla(demo, hr, 'C')
    _posted(demo, demo['sita'], b)
    execute("UPDATE employee SET remote_area_class = 'B' WHERE id = %s", [demo['sita']])
    made = post(hr_login.token, '/remote-area-postings', {'employeeId': demo['sita'], 'from': '2026-09-16', 'to': '2027-01-14',
                                                          'areaClass': 'A', 'localBody': 'Simikot'})
    assert made.status == 201, made

    days = payroll_for_tax(demo['company_id'], [demo['sita']], fiscal_year(2083))
    assert days == {demo['sita']: {'days': {'C': 61, 'A': 121}, 'fyDays': 365}}
    expected = ((Decimal(50000) * 121 + Decimal(30000) * 61) / 365).quantize(Decimal('0.01'))

    report = get(hr_login.token, '/reports/remote-area', {'fiscalYearStart': 2083, 'employeeId': demo['sita']})
    assert report.status == 200, report
    rows = report.body['rows']
    assert [(x['areaClass'], x['days'], x['source']) for x in rows] == [('C', 61, 'Work site'), ('A', 121, 'Posting')]
    assert rows[1]['localBody'] == 'Simikot'
    assert report.body['footer'][0]['amount'] == f'{expected:.2f}'

    # The payslip's tax working deducts the report's total.
    master_data(demo)
    std = get(hr_login.token, '/structures').body['structures'][0]['versions'][0]['id']
    assert post(hr_login.token, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': std, 'from': '2026-01-01',
                                                 'baseAmounts': {'BASIC': '100000.00', 'ALLOWANCE': '60000.00'}}).status == 201
    pid = post(hr_login.token, '/periods', {'bsYear': 2083, 'bsMonth': 8}).body['period']['id']
    attendance_for(demo['sita'], '2026-11-17', '2026-12-15')
    run = post(hr_login.token, '/runs', {'periodId': pid, 'employeeIds': [demo['sita']]}).body['id']
    assert post(hr_login.token, f'/runs/{run}/compute').status == 200, 'compute'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [run, demo['sita']])['inputs_snapshot']
    assert Decimal(snap['result']['tax']['remoteAreaDeduction']) == expected
