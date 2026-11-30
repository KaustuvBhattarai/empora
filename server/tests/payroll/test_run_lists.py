"""The pay run's unpaid days and overtime lists (docs/rigo-parity/07-payroll-processing.md PP-9; empora/payroll/run_lists.py)."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from empora.db.models import LatePenalty

from .helpers import attendance_for, execute, get, master_data, one, post

BHADRA = ('2026-08-17', '2026-09-16')


@pytest.fixture
def run(demo, login_as):
    hr = login_as(['hr']).token
    master_data(demo)
    std = get(hr, '/structures').body['structures'][0]['versions'][0]['id']
    for emp in (demo['sita'], demo['ram']):
        assert post(hr, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01',
                                         'baseAmounts': {'BASIC': '40000.00'}}).status == 201
    attendance_for(demo['sita'], *BHADRA, absent=('2026-08-20', '2026-08-21', '2026-08-24'))
    attendance_for(demo['ram'], *BHADRA)
    # One unpaid leave day and a half day for Sita, and an applied late penalty of half a day.
    execute("""UPDATE attendance_day SET status = 'OnLeave', flags = '[{"kind": "UnpaidLeave"}]'::jsonb
               WHERE employee_id = %s AND local_date = '2026-08-25'""", [demo['sita']])
    execute("UPDATE attendance_day SET status = 'HalfDay' WHERE employee_id = %s AND local_date = '2026-08-26'", [demo['sita']])
    LatePenalty.objects.create(company_id=demo['company_id'], employee_id=demo['sita'], bs_year=2083, bs_month=5, late_days=3,
                               penalty_days=D('0.5'), unpaid_days=D('0.5'))
    # Ram: leave still waiting, two hours of approved overtime and one hour detected.
    lt = one('SELECT id FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1', [demo['company_id']])['id']
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, status)
               VALUES (%s, %s, '2026-09-01', '2026-09-02', 2, 'pending')""", [demo['ram'], lt])
    execute('UPDATE employee SET ot_eligible = true WHERE id = %s', [demo['ram']])
    execute("""INSERT INTO ot_slip (employee_id, local_date, detected_min, approved_min, status, day_type)
               VALUES (%s, '2026-08-27', 120, 120, 'approved', 'working'), (%s, '2026-08-28', 60, NULL, 'detected', 'working')""",
            [demo['ram'], demo['ram']])
    period = post(hr, '/periods', {'bsYear': 2083, 'bsMonth': 5}).body['period']['id']
    return {'hr': hr, 'demo': demo, 'id': post(hr, '/runs', {'periodId': period}).body['id']}


def test_unpaid_days_add_up_to_the_payslip(run):
    hr, demo, rid = run['hr'], run['demo'], run['id']
    a = get(hr, f'/runs/{rid}/absence').body
    assert a['state'] == 'settled' and a['counts'] == {'settled': 1, 'pending': 1, 'days': '5.00'}
    sita = a['rows'][0]
    assert (sita['employeeId'], sita['absent'], sita['unpaidLeave'], sita['penalty'], sita['total']) == \
        (demo['sita'], '3.50', '1.00', '0.50', '5.00')
    assert set(a['cutoff']) == {'attendanceLockedAt', 'attendanceLockedBy', 'lastDeviceSync', 'daysProcessed', 'daysExpected'}
    assert a['cutoff']['daysExpected'] > 0 and a['cutoff']['daysProcessed'] <= a['cutoff']['daysExpected']

    # The day-by-day sheet adds up to the Total.
    d = get(hr, f"/runs/{rid}/absence/{demo['sita']}").body
    assert sum(D(x['days']) for x in d['days']) == D(d['total']) == D('5.00')
    assert [x['event'] for x in d['days'] if x['date'] == '2026-08-25'] == ['Unpaid leave']
    assert any(x['kind'] == 'penalty' and x['date'] is None for x in d['days'])
    assert all(x['bs'] for x in d['days'] if x['date'])

    # Pending lists Ram's waiting leave, linked to Approvals.
    p = get(hr, f'/runs/{rid}/absence', {'state': 'pending'}).body
    assert [r['employeeId'] for r in p['rows']] == [demo['ram']]
    req = p['rows'][0]['requests'][0]
    assert req['kind'] == 'leave' and req['link'] == '/approvals?kind=leave_request' and req['days'] == '2.00'
    assert get(hr, f'/runs/{rid}/absence', {'state': 'nope'}).status == 400

    # Overtime: two hours to be paid, one waiting, none posted.
    o = get(hr, f'/runs/{rid}/overtime').body
    assert o['counts']['to_pay'] == {'employees': 1, 'slips': 1, 'hours': '2.00'}
    assert o['counts']['waiting'] == {'employees': 1, 'slips': 1, 'hours': '1.00'}
    assert o['counts']['posted']['slips'] == 0 and o['rows'][0]['dates'] == ['2026-08-27']

    # The calculation uses the same unpaid days and pays the same overtime hours.
    assert post(hr, f'/runs/{rid}/compute').status == 200
    lop = one('SELECT lop_days FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, demo['sita']])['lop_days']
    assert lop == D('5.00')
    snap = one('SELECT inputs_snapshot FROM payslip WHERE run_id = %s AND employee_id = %s', [rid, demo['ram']])['inputs_snapshot']
    assert sum(s['min'] for s in snap['otSlips']) == 120
    # Posted: the slips the lock marks paid (as _post_overtime does).
    execute("""UPDATE ot_slip SET status = 'posted', posted_payslip_id = (SELECT id FROM payslip WHERE run_id = %s AND employee_id = %s)
               WHERE employee_id = %s AND status = 'approved'""", [rid, demo['ram'], demo['ram']])
    posted = get(hr, f'/runs/{rid}/overtime', {'state': 'posted'}).body
    assert posted['counts']['posted'] == {'employees': 1, 'slips': 1, 'hours': '2.00'} and len(posted['rows']) == 1
