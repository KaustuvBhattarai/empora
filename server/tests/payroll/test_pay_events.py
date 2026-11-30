"""Pay changes of a pay run's period, Approved and Pending, and blocking events (docs/rigo-parity/07-payroll-processing.md
PP-1; empora/payroll/pay_events.py)."""
from __future__ import annotations

from datetime import date

import pytest

from empora.db.models import EmployeeExit
from empora.lifecycle.service import record_exit
from tests.web.factories import set_safeguards

from .helpers import attendance_for, execute, get, master_data, post

# Bhadra 2083: 17 Aug to 16 Sep 2026.
START, END = '2026-08-17', '2026-09-16'


@pytest.fixture
def pay(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
        attendance_for(emp, START, END)
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    run = post(hr, '/runs', {'periodId': period}).body['id']
    return {'hr': hr, 'std': std, 'run': run, 'demo': demo}


def test_approved_pay_review_shows_each_head_before_and_after(pay):
    hr, demo = pay['hr'], pay['demo']
    assert post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': pay['std'], 'from': '2026-08-20',
                                     'baseAmounts': {'BASIC': '45000.00'}}).status == 201
    ev = get(hr, f"/runs/{pay['run']}/pay-events").body
    review = next(r for r in ev['approved'] if r['employeeId'] == demo['sita'])
    assert review['event'] == 'Pay review' and review['effectiveDate'] == '2026-08-20' and review['status'] == 'approved'
    assert review['changes'] == [{'code': 'BASIC', 'before': '40000.00', 'after': '45000.00'}]
    assert ev['pending'] == []


def test_joiners_and_leavers_are_listed(pay):
    hr, demo = pay['hr'], pay['demo']
    execute("UPDATE employee SET join_date = '2026-08-25' WHERE id = %s", [demo['ram']])
    record_exit(company_id=demo['company_id'], employee_id=demo['sita'], kind='resignation', voluntary=True,
                last_working_day=date(2026, 9, 10), actor_id=None)
    ev = get(hr, f"/runs/{pay['run']}/pay-events").body
    events = {r['employeeId']: r['event'] for r in ev['approved']}
    assert events[demo['ram']] == 'New join'
    assert events[demo['sita']] == 'Separation – Resignation'


def test_a_pending_salary_change_blocks_the_calculation(pay, login_as):
    hr, demo = pay['hr'], pay['demo']
    set_safeguards(demo['company_id'], maker_checker=True)
    login_as(['hr'])  # a second HR user, who can approve it
    r = post(hr, '/assignments', {'employeeId': demo['sita'], 'structureVersionId': pay['std'], 'from': '2026-09-01',
                                  'baseAmounts': {'BASIC': '50000.00'}})
    assert r.status in (200, 201, 202) and r.body['pending'] is True
    ev = get(hr, f"/runs/{pay['run']}/pay-events").body
    waiting = ev['pending'][0]
    assert waiting['event'] == 'Pay review' and waiting['status'] == 'pending' and waiting['requestId'] == r.body['requestId']
    assert {'code': 'BASIC', 'before': '40000.00', 'after': '50000.00'} in waiting['changes']

    pf = post(hr, f"/runs/{pay['run']}/preflight").body
    blocker = next(b for b in pf['blockers'] if b['code'] == 'pay_changes_pending')
    assert blocker['count'] == 1 and blocker['to'] == '/employees/requests' and 'E001' in blocker['employees'][0]
    assert pf['info']['payChanges'] == {'approved': 0, 'pending': 1}
    assert post(hr, f"/runs/{pay['run']}/compute").status == 409

    # Decided (here rejected) or overridden with a reason, the run calculates.
    execute("UPDATE profile_change_request SET status = 'rejected' WHERE id = %s", [r.body['requestId']])
    assert 'pay_changes_pending' not in [b['code'] for b in post(hr, f"/runs/{pay['run']}/preflight").body['blockers']]
    execute("UPDATE profile_change_request SET status = 'pending' WHERE id = %s", [r.body['requestId']])
    assert post(hr, f"/runs/{pay['run']}/compute", {'overrideReason': 'the raise is for next month'}).status == 200


def test_a_pending_resignation_is_listed(pay):
    hr, demo = pay['hr'], pay['demo']
    EmployeeExit.objects.create(company_id=demo['company_id'], employee_id=demo['ram'], kind='resignation', voluntary=True,
                                submitted_on=date(2026, 8, 20), proposed_lwd=date(2026, 9, 5))
    ev = get(hr, f"/runs/{pay['run']}/pay-events").body
    row = next(r for r in ev['pending'] if r['employeeId'] == demo['ram'])
    assert row['event'] == 'Separation – Resignation' and row['link'] == '/employees/exits' and row['effectiveDate'] == '2026-09-05'


def test_a_salary_written_after_the_calculation_stops_the_lock(pay):
    hr, demo, run = pay['hr'], pay['demo'], pay['run']
    assert post(hr, f'/runs/{run}/compute').status == 200
    assert post(hr, f'/runs/{run}/review').status == 200
    assert post(hr, f'/runs/{run}/approve').status == 200
    assert post(hr, '/assignments', {'employeeId': demo['ram'], 'structureVersionId': pay['std'], 'from': '2026-09-01',
                                     'baseAmounts': {'BASIC': '42000.00'}}).status == 201
    assert get(hr, f'/runs/{run}').body['changedSinceCalculation'] == ['E002: salary changed']
    refused = post(hr, f'/runs/{run}/lock')
    assert refused.status == 409 and refused.body['details']['code'] == 'pay_changed_after_calculation'
    assert 'E002' in refused.body['error']
    assert post(hr, f'/runs/{run}/reopen', {'reason': 'salary changed'}).status == 200
    assert post(hr, f'/runs/{run}/compute').status == 200
    assert post(hr, f'/runs/{run}/review').status == 200
    assert post(hr, f'/runs/{run}/approve').status == 200
    assert post(hr, f'/runs/{run}/lock').status == 200
