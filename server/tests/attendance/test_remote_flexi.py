"""
AT-22: remote and hybrid categories with dated assignments, work-from-home requests against the limits, and the flexi
settlement (RigoHR Remote work settings, Remote employees, Remote requests and Flexi settlement).

Dates: 2026-11-24 is a Tuesday (weekday 2), 2026-12-01 a Tuesday and 2026-12-02/03 Wednesday and Thursday of the same
Sunday-to-Saturday week. BS 2083 Kartik (month 7) is 2026-10-18 to 2026-11-16.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.punch.api import Browser
from tests.support.sql import execute, one

from empora.attendance.remote import remote_clock_in
from empora.attendance.service import recompute_day
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError


def _category(hr: Browser, **over):
    body = {'name': 'Hybrid Tuesdays', 'arrangement': 'hybrid', 'defaultDays': [2], 'weeklyLimit': 1, 'monthlyLimit': 4,
            'attendanceRequired': False, 'channels': ['mobile'], 'recordLocation': True, **over}
    r = hr.post('/attendance/remote/categories', body)
    assert r.status == 201, r.body
    return r.body['id']


def _assign(hr: Browser, employee_id, category_id, frm='2026-11-01'):
    r = hr.post('/attendance/remote/assignments', {'employeeIds': [employee_id], 'categoryId': category_id, 'from': frm})
    assert r.status == 201, r.body


def test_hybrid_default_days_need_no_request_and_a_request_over_the_limit_is_flagged(demo, login_as):
    hr = Browser(login_as(['hr']).token)
    sita = Browser(login_as(['employee'], demo['sita']).token)
    cat = _category(hr)
    _assign(hr, demo['sita'], cat)
    listed = hr.get('/attendance/remote/categories').body['categories']
    assert [(c['name'], c['default_days'], c['people']) for c in listed] == [('Hybrid Tuesdays', [2], 1)]
    # A default day: no request is needed (or taken).
    r = sita.post('/regularisation', {'localDate': '2026-12-01', 'kind': 'wfh', 'reason': 'Working from home'})
    assert r.status == 400 and 'no request is needed' in r.body['error']
    # Within the weekly limit of one, then over it: filed, and flagged for the approver.
    assert sita.post('/regularisation', {'localDate': '2026-12-02', 'kind': 'wfh', 'reason': 'Plumber visit'}).status == 201
    assert sita.post('/regularisation', {'localDate': '2026-12-03', 'kind': 'wfh', 'reason': 'Child unwell'}).status == 201
    flags = {r['local_date']: (r['over_limit'], r['category_name']) for r in hr.get('/attendance/remote/requests').body['requests']}
    assert flags == {'2026-12-02': (False, 'Hybrid Tuesdays'), '2026-12-03': (True, 'Hybrid Tuesdays')}
    assert hr.get('/attendance/remote/requests', {'overLimit': 'true'}).body['requests'][0]['local_date'] == '2026-12-03'
    # The form sees the category and what is used.
    me = sita.get('/attendance/remote/me', {'date': '2026-12-04'}).body
    assert me['category']['name'] == 'Hybrid Tuesdays' and me['defaultDay'] is False and me['used']['week'] == 2
    assert sita.get('/attendance/remote/me', {'date': '2026-12-01'}).body['defaultDay'] is True
    # Someone without a category files as before, with no limits.
    ram = Browser(login_as(['employee'], demo['ram']).token)
    assert ram.post('/regularisation', {'localDate': '2026-12-01', 'kind': 'wfh', 'reason': 'Home'}).status == 201


def test_a_default_day_counts_as_worked_only_when_the_category_needs_no_clock_in(demo, login_as):
    hr = Browser(login_as(['hr']).token)
    assert recompute_day(demo['sita'], '2026-11-24').day.status == 'Absent'
    cat = _category(hr, name='Remote, no clock-in', arrangement='remote', defaultDays=[], attendanceRequired=False)
    _assign(hr, demo['sita'], cat)
    assert recompute_day(demo['sita'], '2026-11-24').day.status == 'WFH'
    # A category that needs a clock-in keeps the day absent without one.
    assert hr.send('patch', f'/attendance/remote/categories/{cat}', {'attendanceRequired': True}).status == 200
    assert recompute_day(demo['sita'], '2026-11-24').day.status == 'Absent'
    # The clock-in channel is the category's.
    assert remote_clock_in(demo['company_id'], demo['sita'], '2026-11-24', 'mobile')['name'] == 'Remote, no clock-in'
    with pytest.raises(BadRequestError):
        remote_clock_in(demo['company_id'], demo['sita'], '2026-11-24', 'web')
    # Assignments are dated: ending one stops it, and the history keeps it.
    a = hr.get('/attendance/remote/assignments').body['assignments'][0]
    assert a['from'] == '2026-11-01' and a['to'] is None and a['current'] is True
    assert hr.delete(f"/attendance/remote/assignments/{a['id']}").status == 200
    a = hr.get('/attendance/remote/assignments').body['assignments'][0]
    assert (a['to'], a['current']) == ((npt_today() - timedelta(days=1)).isoformat(), False)
    assert hr.delete(f'/attendance/remote/categories/{cat}').status == 409
    other = _category(hr, name='Unused')
    assert hr.delete(f'/attendance/remote/categories/{other}').status == 200


def _flexi_days(demo, hr: Browser, employee_id, worked, n=10):
    sid = one("SELECT id FROM shift WHERE company_id = %s AND code = 'FLX'", [demo['company_id']])
    if sid is None:
        r = hr.post('/shifts', {'code': 'FLX', 'nameEn': 'Flexi', 'start': '09:00', 'end': '18:00', 'breakMinutes': 60,
                                'kind': 'flexi', 'targetMin': 480})
        assert r.status == 201, r.body
        sid = {'id': r.body['id']}
    d = date(2026, 10, 19)                          # Monday 19 Oct 2026, inside Kartik 2083
    for _ in range(n):
        execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, shift_id)
                   VALUES (%s, %s, 99, 'Present', %s, 'h', %s)""", [employee_id, d, worked, sid['id']])
        d += timedelta(days=1)
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, worked_min, inputs_hash, shift_id)
               VALUES (%s, %s, 99, 'WeeklyOff', 0, 'h', %s)""", [employee_id, d, sid['id']])


def test_flexi_settlement_posts_leave_and_overtime_once_and_reverses_with_a_reason(demo, login_as):
    hr = Browser(login_as(['hr']).token)
    execute('UPDATE employee SET ot_eligible = true WHERE id = %s', [demo['ram']])
    _flexi_days(demo, hr, demo['sita'], worked=360)        # 10 days, 120 minutes short each: 1,200 short
    _flexi_days(demo, hr, demo['ram'], worked=510)         # 10 days, 30 minutes over each: 300 over
    month = {'bsYear': 2083, 'bsMonth': 7}
    rows = {r['employee_id']: r for r in hr.get('/attendance/flexi/settlement', month).body['rows']}
    assert (rows[demo['sita']]['target_min'], rows[demo['sita']]['worked_min'], rows[demo['sita']]['balance_min']) == (4800, 3600, -1200)
    assert rows[demo['ram']]['balance_min'] == 300
    leave_type = one('SELECT id FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1', [demo['company_id']])['id']
    body = {**month, 'shortfall': 'leave', 'surplus': 'ot', 'leaveTypeId': str(leave_type)}
    r = hr.post('/attendance/flexi/settlement', body)
    assert r.status == 201 and r.body['posted'] == 2, r.body
    s = one("SELECT * FROM flexi_settlement WHERE employee_id = %s AND status = 'posted'", [demo['sita']])
    # 1,200 minutes short at 240 a half day: five half days, nothing carried.
    assert (s['action'], s['leave_days'], s['carried_out_min']) == ('leave', Decimal('2.5'), 0)
    led = one('SELECT delta_days, ref_type FROM leave_ledger WHERE id = %s', [s['leave_ledger_id']])
    assert (led['delta_days'], led['ref_type']) == (Decimal('-2.500'), 'flexi_settlement')
    o = one("SELECT * FROM flexi_settlement WHERE employee_id = %s AND status = 'posted'", [demo['ram']])
    slip = one('SELECT status, approved_min, local_date FROM ot_slip WHERE id = %s', [o['ot_slip_id']])
    assert (o['action'], o['ot_min'], slip['status'], slip['approved_min']) == ('ot', 300, 'approved', 300)
    assert slip['local_date'] == date(2026, 11, 16)                     # the month's last day
    # Posted once: again is refused for one person, and a whole-month post skips the settled.
    assert hr.post('/attendance/flexi/settlement', {**body, 'employeeIds': [demo['sita']]}).status == 409
    assert hr.post('/attendance/flexi/settlement', body).body['posted'] == 0
    # Reversal needs a reason, gives the leave back and withdraws the overtime.
    assert hr.post(f"/attendance/flexi/settlement/{s['id']}/reverse", {'reason': ''}).status == 400
    assert hr.post(f"/attendance/flexi/settlement/{s['id']}/reverse", {'reason': 'Wrong month'}).status == 200
    assert one('SELECT sum(delta_days) AS n FROM leave_ledger WHERE ref_id = %s', [s['id']])['n'] == 0
    assert hr.post(f"/attendance/flexi/settlement/{o['id']}/reverse", {'reason': 'Recheck hours'}).status == 200
    assert one('SELECT status FROM ot_slip WHERE id = %s', [o['ot_slip_id']])['status'] == 'rejected'
    assert hr.post(f"/attendance/flexi/settlement/{o['id']}/reverse", {'reason': 'Again'}).status == 409
    hist = hr.get('/attendance/flexi/settlement/history', month).body['settlements']
    assert sorted((h['status'], h['reverse_reason']) for h in hist) == [('reversed', 'Recheck hours'), ('reversed', 'Wrong month')]
    # After a reversal it can be posted again, carrying this time.
    r = hr.post('/attendance/flexi/settlement', {**month, 'shortfall': 'carry', 'surplus': 'carry'})
    assert r.body['posted'] == 2
    assert one("SELECT carried_out_min FROM flexi_settlement WHERE employee_id = %s AND status = 'posted'",
               [demo['sita']])['carried_out_min'] == -1200
    # An employee cannot settle.
    sita = Browser(login_as(['employee'], demo['sita']).token)
    assert sita.get('/attendance/flexi/settlement', month).status == 403
