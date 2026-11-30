"""The stored late penalty calculation (AT-3): Run calculation, Edit total penalty days, Send to Payroll, reverse and
recalculate, the lock, who sees what, the CSV, and Skip Penalty and own grace from the attendance rules (AT-10)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from engines.bs_calendar import bs_month_bounds

from empora.attendance_tools.late_penalty import payroll_penalty_days
from empora.attendance_tools.services import extras_policy, penalty_unpaid_days, save_extras_policy
from empora.db.models import AuditLog, LatePenalty, LeaveLedger
from tests.punch.api import get, patch, post, put
from tests.support.sql import execute, one

Y, M = 2083, 5                       # Bhadra 2083, in the past


def workdays(n: int, skip: int = 0) -> list[str]:
    """n working days (not Saturday, the demo weekly off) of the month, after `skip` of them."""
    start = date.fromisoformat(bs_month_bounds(Y, M)['startAd'])
    out, d = [], start
    while len(out) < n + skip:
        if d.weekday() != 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out[skip:]


def punch_day(hr, emp, d, time_in='10:40', time_out='18:00'):
    for t, direction in ((time_in, 'in'), (time_out, 'out')):
        r = post(hr, '/punch/manual', {'employeeId': emp, 'localDate': d, 'time': t, 'direction': direction, 'reason': 'test data'})
        assert r.status == 201, r.body


@pytest.fixture
def s(demo, login_as):
    company = demo['company_id']
    p = extras_policy(company)
    save_extras_policy(company, {**p, 'secondApproval': {**p['secondApproval'], 'enabled': False}}, None)
    hr = login_as(['hr']).token
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s', [demo['ram'], demo['sita']])
    return {'hr': hr, 'sita': login_as(['employee'], demo['sita']).token, 'login': login_as}


def policy(hr, **late):
    r = put(hr, '/attendance-tools/policy', {'latePenalty': {'enabled': True, **late}})
    assert r.status == 200, r.body
    return r.body['policy']['latePenalty']


def line_of(body, emp):
    return next((ln for ln in body['lines'] if ln['employeeId'] == emp), None)


def report(hr, **q):
    r = get(hr, '/attendance-tools/penalties', {'bsYear': Y, 'bsMonth': M, **q})
    assert r.status == 200, r.body
    return r.body


def test_direct_cut_off_calculate_edit_send_reverse_and_lock(demo, s):
    hr, sita = s['hr'], s['sita']
    ram = s['login'](['manager'], demo['ram']).token
    lp = policy(hr)                                      # a rule without the count keys: Direct Cut-Off, HKU's values
    assert lp['style'] == 'cutoff' and lp['cutoff']['checkIn'] == {'graceMin': 15, 'cutoffEnabled': True, 'cutoffMin': 120}
    days = workdays(4)
    for d in days:
        punch_day(hr, demo['ram'], d)                     # 10:40 for a 10:00 shift: 40 minutes late
        punch_day(hr, demo['sita'], d)
    # Sita has Skip Penalty in her attendance rules: she gets no line.
    assert put(hr, f"/attendance-tools/rules/{demo['sita']}", {'skipLatePenalty': True}).status == 200

    assert post(sita, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 403
    c = post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M})
    assert c.status == 200, c.body
    assert c.body['calculatedTill'] == bs_month_bounds(Y, M)['endAd']
    body = report(hr)
    assert body['style'] == 'cutoff' and body['run']['styleName'] == 'Direct Cut-Off Penalty Policy'
    assert line_of(body, demo['sita']) is None
    ln = line_of(body, demo['ram'])
    assert (ln['calculatedDays'], ln['penaltyDays'], ln['status'], ln['statusLabel']) == (0.5, 0.5, 'not_sent', 'Not sent')
    assert ln['breakdown']['lateCheckIns'] == 4 and ln['breakdown']['irregularDays'] == 4
    assert [d['in'] for d in ln['days']] == [40, 40, 40, 40] and ln['presentDays'] == 4
    assert body['totals'] == {'people': 1, 'withPenalty': 1, 'notSent': 1, 'sent': 0, 'penaltyDays': 0.5}

    # Who sees it: a manager their team only (Ram manages Sita, who has no line), the employee their own line.
    assert line_of(report(ram), demo['ram']) is None
    assert get(sita, '/attendance-tools/penalties', {'bsYear': Y, 'bsMonth': M}).status == 403
    me = get(ram, '/attendance-tools/penalties/me', {'bsYear': Y, 'bsMonth': M}).body
    assert (me['style'], me['projectedDays'], me['line']['statusLabel']) == ('cutoff', 0.5, 'Not sent')

    # Edit total penalty days needs a note and quarter days.
    url = f"/attendance-tools/penalties/lines/{ln['id']}"
    assert patch(hr, url, {'overrideDays': 0.25}).status == 400
    assert patch(hr, url, {'overrideDays': 0.3, 'note': 'device clock'}).status == 400
    assert patch(ram, url, {'overrideDays': 0, 'note': 'not HR'}).status == 403
    assert patch(hr, url, {'overrideDays': 0.25, 'note': 'first time this year'}).status == 200
    ln = line_of(report(hr), demo['ram'])
    assert (ln['calculatedDays'], ln['overrideDays'], ln['penaltyDays'], ln['overrideNote']) == (0.5, 0.25, 0.25, 'first time this year')

    # Send to Payroll: the days become payroll penalty days, no leave is taken.
    ledger_before = LeaveLedger.objects.filter(employee_id=demo['ram']).count()
    sent = post(hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M})
    assert sent.status == 200, sent.body
    assert (sent.body['sent'], sent.body['penaltyDays']) == (1, 0.25)
    p = LatePenalty.objects.get(employee_id=demo['ram'], bs_year=Y, bs_month=M)
    assert (float(p.unpaid_days), float(p.leave_days), p.rule['payroll'], p.rule['style']) == (0.25, 0, 'penalty_days', 'cutoff')
    assert LeaveLedger.objects.filter(employee_id=demo['ram']).count() == ledger_before
    assert payroll_penalty_days(demo['company_id'], demo['ram'], Y, M) == 0.25
    assert penalty_unpaid_days(demo['ram'], Y, M) == 0              # not loss of pay as well
    ln = line_of(report(hr), demo['ram'])
    assert (ln['status'], ln['penaltyId']) == ('sent', str(p.id))
    assert report(hr)['run']['sentAt'] is not None
    assert patch(hr, url, {'overrideDays': 0, 'note': 'too late now'}).status == 409
    assert post(hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M}).body['sent'] == 0

    # A later change to attendance: recalculation leaves the sent line as it is.
    punch_day(hr, demo['ram'], workdays(1, skip=4)[0], time_in='12:10')       # very late: past check-in + 120 min
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 200
    ln = line_of(report(hr), demo['ram'])
    assert (ln['status'], ln['penaltyDays']) == ('sent', 0.25)

    # Reversed, the line is recalculated and can be sent again: 4 irregular days (0.5) and the cut-off day (0.5); the
    # cut-off day is charged once, so it does not count again as an irregular day.
    assert post(hr, f"/attendance-tools/penalties/{p.id}/reverse", {'reason': 'recalculate after the time request'}).status == 200
    assert line_of(report(hr), demo['ram'])['status'] == 'reversed'
    assert payroll_penalty_days(demo['company_id'], demo['ram'], Y, M) == 0
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 200
    ln = line_of(report(hr), demo['ram'])
    b = ln['breakdown']
    assert (ln['status'], ln['calculatedDays'], ln['overrideDays']) == ('not_sent', 1, None)
    assert (b['irregularDays'], b['veryLateCheckIns'], b['slabDays'], b['cutoffInDays']) == (4, 1, '0.5', '0.5')

    # Edited to 0 with a note and sent: nothing reaches payroll, and the note is audited.
    url = f"/attendance-tools/penalties/lines/{ln['id']}"
    assert patch(hr, url, {'overrideDays': 0, 'note': 'approved field work'}).status == 200
    assert post(hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M}).body == {'sent': 1, 'skipped': 0, 'penaltyDays': 0, 'applied': 1}
    assert LatePenalty.objects.get(pk=p.id).status == 'reversed'
    assert payroll_penalty_days(demo['company_id'], demo['ram'], Y, M) == 0
    assert AuditLog.objects.filter(action='edit_late_penalty', after__note='approved field work').exists()
    assert AuditLog.objects.filter(action='send_late_penalty', after__overrideNote='approved field work').exists()

    # The CSV has an In and an Out row per person.
    csv = get(hr, '/attendance-tools/penalties/export', {'bsYear': Y, 'bsMonth': M})
    assert csv.status == 200 and csv.headers['Content-Type'].startswith('text/csv')
    lines = csv.text.lstrip('﻿').splitlines()
    assert lines[0].startswith('EID,Name,Branch,Row,')
    assert [x.split(',')[3] for x in lines[1:]] == ['In', 'Out']

    # A locked regular pay run freezes the month.
    bounds = bs_month_bounds(Y, M)
    per = one("""INSERT INTO payroll_period (company_id, bs_year, bs_month, start_ad, end_ad, days) VALUES (%s, %s, %s, %s, %s, %s)
                 ON CONFLICT (company_id, bs_year, bs_month) DO UPDATE SET days = EXCLUDED.days RETURNING id""",
              [demo['company_id'], Y, M, bounds['startAd'], bounds['endAd'], bounds['days']])
    execute("INSERT INTO payroll_run (company_id, period_id, run_type, status, locked_at) VALUES (%s, %s, 'regular', 'locked', now())",
            [demo['company_id'], per['id']])
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 409
    assert patch(hr, url, {'overrideDays': None}).status == 409
    assert post(hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M}).status == 409
    assert report(hr)['locked'] is True


def test_progressive_with_own_month_grace(demo, s):
    hr = s['hr']
    lp = policy(hr, style='progressive')
    assert lp['progressive']['checkIn']['slabs'] == [{'overMin': 45, 'days': 0.5}]
    for d in workdays(4):
        punch_day(hr, demo['ram'], d)                     # 40 late, 25 after the 15-minute grace: 100 in the month
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 200
    ln = line_of(report(hr), demo['ram'])
    assert (ln['totalLate'], ln['graceIn'], ln['netLate'], ln['inDays'], ln['calculatedDays']) == (100, 45, 55, 0.5, 0.5)
    # His own month grace of 60 minutes: net 40, no penalty; his own day grace of 0: every minute counts.
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'monthGraceInMin': 60}).status == 200
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 200
    ln = line_of(report(hr), demo['ram'])
    assert (ln['netLate'], ln['calculatedDays']) == (40, 0)
    assert report(hr, onlyWithPenalty='true')['lines'] == []
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'monthGraceInMin': 60, 'dayGraceInMin': 0}).status == 200
    post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M})
    ln = line_of(report(hr), demo['ram'])
    assert ln['totalLate'] == 160
    # Ram in HR never edits or sends his own line.
    ram_hr = s['login'](['hr'], demo['ram']).token
    r = patch(ram_hr, f"/attendance-tools/penalties/lines/{ln['id']}", {'overrideDays': 0, 'note': 'my own line'})
    assert r.status == 403 and r.body['error'] == 'someone else must edit your own late penalty'
    r = post(ram_hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M, 'employeeIds': [demo['ram']]})
    assert r.status == 403
    assert post(ram_hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M}).body['skipped'] == 1


def test_calculation_needs_a_rigo_policy_switched_on(demo, s):
    hr = s['hr']
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M}).status == 409   # off
    policy(hr, lateCount=3, penaltyDays=0.5)                                                          # the count rule
    r = post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M})
    assert r.status == 409 and 'Progressive' in r.body['error']
    # the count rule keeps its live preview
    assert 'run' not in get(hr, '/attendance-tools/penalties', {'bsYear': Y, 'bsMonth': M}).body
    policy(hr, style='cutoff')
    assert post(hr, '/attendance-tools/penalties/calculate', {'bsYear': 2090, 'bsMonth': 1}).status == 409   # not started
    assert post(hr, '/attendance-tools/penalties/apply', {'bsYear': Y, 'bsMonth': M}).status == 409          # not calculated
