"""Employee Attendance Check (AT-8): one employee's days with RigoHR's counts, type filter, list columns and CSV."""
from __future__ import annotations

import pytest

from empora.attendance import check
from empora.attendance.service import recompute_day
from empora.core.errors import BadRequestError, ForbiddenError
from tests.core.punches import insert_punch
from tests.support.sql import execute

# Monday 21 to Saturday 26 September 2026; the demo shift is 10:00 to 18:00 and Saturday is the weekly off.
WEEK = ['2026-09-21', '2026-09-22', '2026-09-23', '2026-09-24', '2026-09-25', '2026-09-26']


@pytest.fixture
def week(demo):
    s = demo['sita']
    for d, times in zip(WEEK, (('10:00', '18:00'), ('10:45', '18:00'), ('10:00',), (), ('10:00', '17:00'), ())):
        for t in times:
            insert_punch(s, d, t)
        recompute_day(s, d)
    return {'employeeId': s, 'from': WEEK[0], 'to': WEEK[-1]}


def _status(out):
    return {d['local_date'].isoformat(): d['status'] for d in out['days']}


def test_counts_types_and_columns(demo, login_as, week):
    hr = login_as(['hr']).user
    out = check.check(hr, week)
    assert _status(out) == {'2026-09-21': 'Present', '2026-09-22': 'Present', '2026-09-23': 'Incomplete',
                            '2026-09-24': 'Absent', '2026-09-25': 'Present', '2026-09-26': 'WeeklyOff'}
    assert out['summary'] == {'total': 6, 'present': 3, 'leave': 0, 'absent': 1, 'timeIssue': 1, 'late': 1, 'earlyOut': 1}
    # "Late in" lists only the late days; the counts still cover the whole period.
    late = check.check(hr, {**week, 'type': 'late'})
    assert list(_status(late)) == ['2026-09-22'] and late['summary'] == out['summary']
    assert list(_status(check.check(hr, {**week, 'type': 'time_issue'}))) == ['2026-09-23']
    assert list(_status(check.check(hr, {**week, 'type': 'early_out'}))) == ['2026-09-25']
    assert list(_status(check.check(hr, {**week, 'type': 'absent'}))) == ['2026-09-24']
    days = {d['local_date'].isoformat(): d for d in out['days']}
    assert days['2026-09-26']['day_type'] == 'Weekly off' and days['2026-09-21']['day_type'] == 'Working day'
    assert (days['2026-09-21']['shift_start'], days['2026-09-21']['shift_end'], days['2026-09-21']['office_min']) == (
        '10:00', '18:00', 480)


def test_an_approved_time_request_brings_its_notes_and_fixes_the_day(demo, login_as, week):
    from empora.regularisation import services as reg
    hr = login_as(['hr']).user
    reg.assign_time(hr, {'employeeId': demo['sita'], 'lines': [
        {'localDate': '2026-09-23', 'outTime': '18:00', 'outNote': 'device was down'}]})
    out = check.check(hr, week)
    d = next(x for x in out['days'] if x['local_date'].isoformat() == '2026-09-23')
    assert d['status'] == 'Present' and d['out_note'] == 'device was down' and d['in_note'] is None
    assert out['summary']['timeIssue'] == 0 and out['summary']['present'] == 4


def test_the_download_has_rigos_columns_and_bs_dates(demo, login_as, week):
    hr = login_as(['hr']).user
    res = check.check_csv(hr, {**week, 'type': 'late'})
    head, *body = [x for x in res.content.decode('utf-8-sig').splitlines() if x]
    assert head == ('Date (BS),Date (AD),Day,Employee name,EID,Day type,Shift,Office time,Att. status,Event,Att. state,'
                    'Office hours,Check in,Check out,Work hours,Check-in note,Check-out note')
    assert len(body) == 1
    row = body[0].split(',')
    assert row[0] == '2083-06-06' and row[1] == '2026-09-22' and row[2] == 'Tue' and row[4] == 'E001'
    assert row[8] == 'Present' and row[10].startswith('Late in: ') and row[12] == '10:45' and row[13] == '18:00'


def test_managers_see_only_their_team(demo, login_as, week):
    mgr = login_as(['manager'], demo['ram']).user
    with pytest.raises(ForbiddenError):
        check.check(mgr, week)
    execute('UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s AND upper_inf(valid)',
            [demo['ram'], demo['sita']])
    assert check.check(mgr, week)['summary']['total'] == 6
    me = login_as(['employee'], demo['sita']).user
    assert check.check(me, week)['summary']['total'] == 6
    with pytest.raises(ForbiddenError):
        check.check(me, {**week, 'employeeId': demo['ram']})
    with pytest.raises(BadRequestError, match='at most 366 days'):
        check.check(me, {**week, 'from': '2025-01-01'})
