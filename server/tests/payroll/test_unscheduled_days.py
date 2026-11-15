"""
No pay without a schedule or an attendance record (SEC-C-05, audit 05 §1.2 item 4; docs/payroll-corrections.md §2):

- working days with no shift, roster or shift assignment stop pre-flight until the company decides how they are paid;
  'paid' pays them as before, 'unpaid' deducts them, an override pays them and says why;
- days without an attendance record (and old OffShift days with nothing scheduled) stop pre-flight; "Calculate missing
  days" and "Lock attendance" calculate them first;
- the no-shift report lists salaried people with days that nothing schedules (JSON and CSV).
"""
from __future__ import annotations

import json

import pytest
from django.test import Client

from hajiri.attendance.service import recompute_day

from .helpers import attendance_for, execute, get, line, master_data, one, post, set_policy

P5 = (2083, 5, '2026-08-17', '2026-09-16')   # Bhadra 2083, 31 days, Saturdays 22, 29 Aug and 5, 12 Sep
NO_SHIFT = ('2026-09-01', '2026-09-02', '2026-09-03')   # Tuesday to Thursday


@pytest.fixture
def w(demo, login_as):
    hr = login_as(['hr'])
    master_data(demo)
    std = get(hr.token, '/structures').body['structures'][0]['versions'][0]['id']
    for emp, base in ((demo['sita'], {'BASIC': '40000.00', 'ALLOWANCE': '20000.00'}), (demo['ram'], {'BASIC': '30000.00', 'DA': '7380.00'})):
        assert post(hr.token, '/assignments', {'employeeId': emp, 'structureVersionId': std, 'from': '2026-01-01', 'baseAmounts': base}).status == 201
    pid = post(hr.token, '/periods', {'bsYear': P5[0], 'bsMonth': P5[1]}).body['period']['id']
    return {'demo': demo, 'hr': hr.token, 'pid': pid, 'cid': demo['company_id']}


def codes(items):
    return [x['code'] for x in items]


def ram_without_a_shift_on_three_days(w):
    """Ram's shift assignment ends on 31 Aug and a new one starts on 4 Sep: 1 to 3 Sep have nothing scheduled."""
    demo = w['demo']
    execute("""UPDATE shift_assignment SET valid = daterange('2026-01-01', '2026-09-01') WHERE employee_id = %s""", [demo['ram']])
    execute("""INSERT INTO shift_assignment (employee_id, shift_id, valid) VALUES (%s, %s, daterange('2026-09-04', NULL))""",
            [demo['ram'], demo['shift_id']])
    for d in NO_SHIFT:
        assert recompute_day(demo['ram'], d).day.status == 'Unscheduled'
    attendance_for(demo['ram'], P5[2], P5[3], locked=False)   # the other days: present, Saturdays off
    attendance_for(demo['sita'], P5[2], P5[3], locked=False)


def ram(w, run_id) -> dict:
    s = next(x for x in get(w['hr'], f'/runs/{run_id}').body['payslips'] if x['employee_id'] == w['demo']['ram'])
    return get(w['hr'], f"/payslips/{s['id']}").body


def test_unscheduled_days_wait_for_the_company_decision(w):
    ram_without_a_shift_on_three_days(w)
    run_id = post(w['hr'], '/runs', {'periodId': w['pid']}).body['id']
    lock = post(w['hr'], f'/runs/{run_id}/lock-attendance')
    assert lock.status == 200 and lock.body['locked'] == 62 and lock.body['calculatedFirst'] == 0

    pf = post(w['hr'], f'/runs/{run_id}/preflight').body
    blocker = next(b for b in pf['blockers'] if b['code'] == 'unscheduled_days')
    assert blocker['count'] == 3 and blocker['employees'] == ['E002: 3 days']
    assert blocker['to'] == '/payroll/no-shift?year=2083&month=5'
    assert 'Settings > Payroll' in blocker['message']
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 409

    # Paid: the behaviour before the choice existed, now visible on the payslip.
    set_policy(w['cid'], unscheduledDays='paid')
    pf = post(w['hr'], f'/runs/{run_id}/preflight').body
    assert pf['ok'] and 'unscheduled_days' in codes(pf['warnings'])
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    d = ram(w, run_id)
    assert d['payslip']['paid_days'] == '31.00' and 'UnscheduledDays' in d['payslip']['flags']
    assert any(e['code'] == 'UNSCHEDULED' and 'paid as worked' in e['text'] for e in d['payslip']['explain'])

    # Unpaid: deducted as unpaid days, 30,000 x 28/31.
    set_policy(w['cid'], unscheduledDays='unpaid')
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    d = ram(w, run_id)
    assert (d['payslip']['paid_days'], d['payslip']['lop_days']) == ('28.00', '3.00')
    assert line(d['lines'], 'BASIC') == '27096.77'
    snap = one('SELECT inputs_snapshot FROM payslip WHERE id = %s', [d['payslip']['id']])['inputs_snapshot']
    assert snap['days'] == {'unscheduled': 3, 'unscheduledPolicy': 'unpaid', 'unscheduledDeducted': '3.00', 'missing': 0}
    # Sita had a shift every day: nothing changes for her.
    sita = next(x for x in get(w['hr'], f'/runs/{run_id}').body['payslips'] if x['employee_id'] == w['demo']['sita'])
    assert sita['paid_days'] == '31.00' and 'UnscheduledDays' not in sita['flags']

    # Undecided again: HR may still calculate with an audited reason, which pays the days and says so.
    set_policy(w['cid'], unscheduledDays='undecided')
    assert post(w['hr'], f'/runs/{run_id}/compute', {'overrideReason': 'roster fixed on paper, confirmed by plant manager'}).status == 200
    d = ram(w, run_id)
    assert d['payslip']['paid_days'] == '31.00'
    assert any(e['code'] == 'UNSCHEDULED' and 'overridden' in e['text'] for e in d['payslip']['explain'])
    audit = one("SELECT after FROM audit_log WHERE action = 'preflight_override' AND row_id = %s ORDER BY id DESC LIMIT 1", [run_id])
    assert 'unscheduled_days' in audit['after']['blockers']


def test_the_setting_takes_only_the_three_choices(w, login_as):
    admin = login_as(['admin', 'hr']).token
    put = lambda body: Client().put('/api/v1/settings/payroll.policy', json.dumps(body), content_type='application/json',  # noqa: E731
                                    HTTP_AUTHORIZATION=f'Bearer {admin}')
    assert put({'unscheduledDays': 'sometimes'}).status_code == 400
    assert put({'unscheduledDays': 'unpaid'}).status_code == 200
    v = one("SELECT value FROM company_setting WHERE company_id = %s AND key = 'payroll.policy'", [w['cid']])['value']
    assert v['unscheduledDays'] == 'unpaid'


def test_days_without_a_record_are_calculated_before_the_lock(w):
    demo = w['demo']
    attendance_for(demo['sita'], P5[2], P5[3], locked=False)
    attendance_for(demo['ram'], P5[2], P5[3], locked=False)
    execute("DELETE FROM attendance_day WHERE employee_id = %s AND local_date IN ('2026-09-01', '2026-09-02')", [demo['sita']])
    # An OffShift day from before the Unscheduled status, with no roster row behind it.
    execute("UPDATE attendance_day SET status = 'OffShift', worked_min = 0 WHERE employee_id = %s AND local_date = '2026-09-08'",
            [demo['ram']])
    run_id = post(w['hr'], '/runs', {'periodId': w['pid']}).body['id']
    pf = post(w['hr'], f'/runs/{run_id}/preflight').body
    gap = next(b for b in pf['blockers'] if b['code'] == 'attendance_days_missing')
    assert gap['employees'] == ['E001: 2 days', 'E002: 1 day'] and gap['fixable'] is True

    done = post(w['hr'], f'/runs/{run_id}/missing-days')
    assert done.status == 200 and done.body == {'recalculated': 3, 'queued': 0, 'failed': 0}
    # Both have the GEN shift and no punches on those days: absent now, so the days are no longer paid unseen.
    days = {(r['employee_id'], r['local_date'].isoformat()): r['status'] for r in
            [one('SELECT employee_id::text, local_date, status FROM v_attendance_latest WHERE employee_id = %s AND local_date = %s', [e, d])
             for e, d in ((demo['sita'], '2026-09-01'), (demo['sita'], '2026-09-02'), (demo['ram'], '2026-09-08'))]}
    assert set(days.values()) == {'Absent'}
    pf = post(w['hr'], f'/runs/{run_id}/preflight').body
    assert 'attendance_days_missing' not in codes(pf['blockers'])

    # Lock attendance calculates a day that disappeared meanwhile before freezing the period.
    execute("DELETE FROM attendance_day WHERE employee_id = %s AND local_date = '2026-09-10'", [demo['ram']])
    lock = post(w['hr'], f'/runs/{run_id}/lock-attendance')
    assert lock.status == 200 and lock.body['calculatedFirst'] == 1 and lock.body['locked'] == 62
    # After the lock nothing can be calculated any more.
    assert post(w['hr'], f'/runs/{run_id}/missing-days').status == 409
    assert post(w['hr'], f'/runs/{run_id}/compute').status == 200
    assert ram(w, run_id)['payslip']['lop_days'] == '2.00'   # 8 and 10 Sep, absent


def test_a_rostered_day_off_is_not_a_gap(w):
    demo = w['demo']
    attendance_for(demo['sita'], P5[2], P5[3], locked=False)
    attendance_for(demo['ram'], P5[2], P5[3], locked=False)
    execute("UPDATE attendance_day SET status = 'OffShift', worked_min = 0 WHERE employee_id = %s AND local_date = '2026-09-08'",
            [demo['ram']])
    execute("INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, '2026-09-08', NULL)", [demo['ram']])
    run_id = post(w['hr'], '/runs', {'periodId': w['pid']}).body['id']
    pf = post(w['hr'], f'/runs/{run_id}/preflight').body
    assert 'attendance_days_missing' not in codes(pf['blockers']) and 'unscheduled_days' not in codes(pf['blockers'])


def test_the_no_shift_report_lists_salaried_people_with_days_nothing_schedules(w, login_as):
    demo = w['demo']
    execute('DELETE FROM shift_assignment WHERE employee_id = %s', [demo['ram']])
    execute("INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, '2026-09-01', %s), (%s, '2026-09-02', NULL)",
            [demo['ram'], demo['shift_id'], demo['ram']])
    assert recompute_day(demo['ram'], '2026-09-03').day.status == 'Unscheduled'
    r = get(w['hr'], '/reports/no-shift', {'bsYear': 2083, 'bsMonth': 5})
    assert r.status == 200
    assert r.body['period'] == {'bsYear': 2083, 'bsMonth': 5, 'startAd': '2026-08-17', 'endAd': '2026-09-16', 'days': 31,
                                'attendanceLocked': False}
    assert r.body['salaried'] == 2
    [row] = r.body['rows']
    assert {k: row[k] for k in ('empCode', 'currentShift', 'daysEmployed', 'daysWithoutShift', 'firstDayWithoutShift',
                                'unscheduledDays')} == {
        'empCode': 'E002', 'currentShift': 'None', 'daysEmployed': 31, 'daysWithoutShift': 29,
        'firstDayWithoutShift': '2026-08-17', 'unscheduledDays': 1}
    assert r.body['totals'] == {'employees': 1, 'daysWithoutShift': 29, 'unscheduledDays': 1}

    csv = Client().get('/api/v1/payroll/reports/no-shift', {'bsYear': 2083, 'bsMonth': 5, 'format': 'csv'},
                       HTTP_AUTHORIZATION=f"Bearer {w['hr']}")
    assert csv.status_code == 200 and csv['Content-Type'].startswith('text/csv')
    text = csv.content.decode('utf-8-sig')
    assert text.splitlines()[0].startswith('Employee code,Name,Department,Shift assignment')
    assert 'E002,Ram Thapa' in text and 'no-shift-2083-05.csv' in csv['Content-Disposition']

    assert get(w['hr'], '/reports/no-shift', {'bsYear': 2083}).status == 400
    assert get(w['hr'], '/reports/no-shift').status == 200
    assert get(login_as(['employee'], demo['sita']).token, '/reports/no-shift').status == 403
