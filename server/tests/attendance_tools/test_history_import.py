"""Attendance history import: Rigo's day codes for past dates, as imported results. Codes and halves and hours are read
as Rigo writes them; future dates and dates of a locked or calculated payroll period are refused; importing a day again
replaces that day's imported result and nothing else; no penalty, deduction, leave posting, approval or notification is
created; the reports and a person's days show the imported days."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from empora.attendance.imported import parse_code, status_of
from empora.core.clock import npt_today
from empora.db.models import (AttendanceDay, AuditLog, ImportedAttendanceDay, LatePenaltyLine, LeaveLedger,
                              NotificationOutbox, PayrollPeriod, PayrollRun)
from empora.reports import service
from tests.punch.api import get, post
from tests.support.sql import execute, one

LEAVE = {'AL', 'SL'}
BASE = '/attendance-tools/history-import'


def sh(code):
    c, s = parse_code(code, LEAVE)
    return c, {k: str(v.normalize()) for k, v in s.items() if v}


def test_codes_are_read_as_rigo_writes_them():
    assert sh('P') == ('P', {'present': '1'})
    assert sh('ABS') == ('ABS', {'absent': '1'})
    assert sh('upl') == ('UPL', {'upl': '1'})
    assert sh('AL') == ('AL', {'leave': '1'})
    assert sh('WH') == ('WH', {}) and sh('NH') == ('NH', {}) and sh('NH P') == ('NH P', {})
    # A half of leave is half present; a half day on its own is half present and half absent.
    assert sh('AL/2') == ('AL/2', {'leave': '0.5', 'present': '0.5'})
    assert sh('P/2') == ('P/2', {'present': '0.5', 'absent': '0.5'})
    assert sh('UPL/2 AL/2') == ('UPL/2 AL/2', {'upl': '0.5', 'leave': '0.5'})
    assert sh('SL/2 ABS/2') == ('SL/2 ABS/2', {'leave': '0.5', 'absent': '0.5'})
    # Hourly leave is a share of the day; the rest is present.
    assert sh('AL(0.183)') == ('AL(0.183)', {'leave': '0.183', 'present': '0.817'})
    assert parse_code('', LEAVE) is None and parse_code('-', LEAVE) is None
    for bad in ('XX', 'AL AL', 'AL/2 AL/2 P', 'WH AL', 'WH/2', 'AL(1.5)', 'AL(0)'):
        with pytest.raises(ValueError):
            parse_code(bad, LEAVE)
    assert status_of(*[sh_ for sh_ in (parse_code('WH P', LEAVE))]) == 'WeeklyOff'
    assert status_of(*parse_code('AL/2', LEAVE)) == 'HalfDayLeave'
    assert status_of(*parse_code('UPL', LEAVE)) == 'OnLeave'


@pytest.fixture
def s(demo, login_as):
    leave = one('SELECT code FROM leave_type WHERE company_id = %s ORDER BY code LIMIT 1', [demo['company_id']])['code']
    return {'hr': login_as(['hr']).token, 'sita': login_as(['employee'], demo['sita']).token, 'leave': leave}


def check(hr, csv, **extra):
    r = post(hr, f'{BASE}/check', {'csv': csv, **extra})
    assert r.status == 200, r.body
    return r.body


def apply(hr, csv, reason='Rigo history', **extra):
    return post(hr, f'{BASE}/import', {'csv': csv, 'reason': reason, **extra})


def wide(s, *lines):
    return ('EID,Employee Name,2026-09-20,2026-09-21,2026-09-22,2026-09-23,P,Leave,ABS,UPL,DED\r\n'
            + ''.join(line + '\r\n' for line in lines)).replace('LV', s['leave'])


def test_preview_then_apply_writes_only_imported_days(demo, s):
    hr = s['hr']
    csv = wide(s, 'E001,Sita,P,LV/2,UPL,WH,1.5,0.5,0,1,1', 'E002,Ram,P,P,ABS,NH P,2,0,1,0,1')
    pre = check(hr, csv)
    assert pre['valid'] == 2 and pre['invalid'] == 0 and pre['days'] == 8 and pre['people'] == 2 and not pre['warnings']
    assert pre['rows'][0]['totals'] == {'present': '1.5', 'leave': '0.5', 'absent': '0', 'upl': '1', 'travel': '0'}
    assert ImportedAttendanceDay.objects.count() == 0                         # the preview writes nothing

    before = (AttendanceDay.objects.count(), LatePenaltyLine.objects.count(), LeaveLedger.objects.count(),
              NotificationOutbox.objects.count())
    r = apply(hr, csv, filename='kartik.csv')
    assert r.status == 201, r.body
    assert (r.body['people'], r.body['days'], r.body['replaced'], r.body['from'], r.body['to']) == (2, 8, 0, '2026-09-20',
                                                                                                     '2026-09-23')
    assert ImportedAttendanceDay.objects.count() == 8
    after = (AttendanceDay.objects.count(), LatePenaltyLine.objects.count(), LeaveLedger.objects.count(),
             NotificationOutbox.objects.count())
    assert after == before                                                    # no result, penalty, posting or notice
    assert AuditLog.objects.filter(table_name='attendance_import_batch', action='import').count() == 1
    b = get(hr, f'{BASE}/batches').body['batches']
    assert len(b) == 1 and b[0]['days'] == 8 and b[0]['filename'] == 'kartik.csv'


def test_importing_a_day_again_replaces_only_that_day(demo, s):
    hr = s['hr']
    assert apply(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,', 'E002,Ram,P,P,P,P,,,,,')).status == 201
    sita = lambda d: ImportedAttendanceDay.objects.get(employee_id=demo['sita'], local_date=d)    # noqa: E731
    ids = {d: sita(d).id for d in ('2026-09-20', '2026-09-22')}
    # The second file corrects Sita's 21 Sep only (blank cells leave the other days alone).
    redo = 'EID,2026-09-21\r\nE001,ABS\r\n'
    pre = check(hr, redo)
    assert pre['replaces'] == 1
    r = apply(hr, redo)
    assert r.status == 201 and r.body['replaced'] == 1
    assert sita('2026-09-21').code == 'ABS' and sita('2026-09-21').absent == Decimal('1')
    assert {d: sita(d).id for d in ids} == ids                                # other days: the same rows
    assert ImportedAttendanceDay.objects.filter(employee_id=demo['ram']).count() == 4
    assert ImportedAttendanceDay.objects.count() == 8


def test_future_dates_and_closed_periods_are_refused(demo, s):
    hr = s['hr']
    future = npt_today().replace(year=npt_today().year + 1).isoformat()
    c = check(hr, f'EID,{future}\r\nE001,P\r\n')
    assert c['invalid'] == 1 and 'future' in c['rows'][0]['errors'][0]
    assert apply(hr, f'EID,{future}\r\nE001,P\r\n').status == 400

    company = demo['company_id']
    period = PayrollPeriod.objects.create(company_id=company, bs_year=2083, bs_month=6, start_ad=date(2026, 9, 17),
                                          end_ad=date(2026, 10, 17), days=31)
    assert check(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,'))['invalid'] == 0       # an open period takes them

    run = PayrollRun.objects.create(company_id=company, period=period, status=PayrollRun.Status.COMPUTED)
    c = check(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,'))
    assert c['invalid'] == 1 and 'already calculated' in c['rows'][0]['errors'][0]
    assert apply(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,')).status == 400
    run.status = PayrollRun.Status.CANCELLED
    run.save()
    assert check(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,'))['invalid'] == 0       # a cancelled run no longer closes it

    PayrollPeriod.objects.filter(pk=period.pk).update(attendance_locked_at='2026-10-20T00:00:00Z',
                                                      attendance_cutoff=date(2026, 9, 21))
    c = check(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,'))
    assert c['invalid'] == 1 and 'locked' in c['rows'][0]['errors'][0]
    assert not any('2026-09-22' in e or '2026-09-23' in e for e in c['rows'][0]['errors'])   # after the cut-off: open
    assert ImportedAttendanceDay.objects.count() == 0


def test_row_checks(demo, s):
    hr = s['hr']
    csv = wide(s, 'E001,Sita,P,ZZ,P,P,,,,,', 'E999,Nobody,P,P,P,P,,,,,', 'E002,Ram,P,P,P,P,,,,,', 'E002,Ram,P,P,P,P,,,,,')
    c = check(hr, csv)
    errs = [r['errors'] for r in c['rows']]
    assert 'not a day code' in errs[0][0] and 'no employee with EID E999' in errs[1][0] and len(errs[2]) == 1
    assert c['invalid'] == 3 and apply(hr, csv).status == 400
    assert check(hr, 'Name\r\nRam\r\n')['errors']
    # Totals that disagree with the days are a warning, not a refusal.
    w = check(hr, wide(s, 'E001,Sita,P,P,P,P,9,0,0,0,0'))
    assert w['invalid'] == 0 and 'P in the file is 9' in w['warnings'][0]
    # Cells before the join date are skipped with a warning.
    execute("UPDATE employee SET join_date = '2026-09-22' WHERE id = %s", [demo['sita']])
    j = check(hr, wide(s, 'E001,Sita,P,P,P,P,,,,,'))
    assert j['rows'][0]['days'] == 2 and j['invalid'] == 0 and 'before the employee joined' in j['rows'][0]['warnings'][0]


def test_long_layout_day_numbers_and_bs_headers(demo, s):
    hr = s['hr']
    c = check(hr, 'EID,Date,Code\r\nE001,2083-06-04,P\r\nE001,2083-06-05,AL/2\r\n'.replace('AL', s['leave']))
    assert c['valid'] == 1 and c['days'] == 2 and c['rows'][0]['from'] == '2026-09-20'
    # Day numbers need the BS month; "M/D" headers need the BS year.
    assert check(hr, 'EID,1,2\r\nE001,P,P\r\n')['errors']
    d = check(hr, 'EID,4,5\r\nE001,P,P\r\n', bsYear=2083, bsMonth=6)
    assert d['valid'] == 1 and d['rows'][0]['from'] == '2026-09-20'
    m = check(hr, 'EID,06/04\r\nE001,P\r\n', bsYear=2083)
    assert m['rows'][0]['from'] == '2026-09-20'


def test_only_attendance_staff_and_never_your_own_row(demo, s, login_as):
    assert post(s['sita'], f'{BASE}/check', {'csv': 'EID,2026-09-20\r\nE001,P\r\n'}).status == 403
    own = login_as(['hr'], demo['ram']).token
    c = check(own, 'EID,2026-09-20\r\nE002,P\r\n')
    assert c['invalid'] == 1 and 'another HR user' in c['rows'][0]['errors'][0]
    assert get(s['hr'], f'{BASE}/template').status == 200


def test_reports_and_days_show_the_imported_days(demo, s):
    hr = s['hr']
    # A calculated day exists for the 20th; the import stands for it.
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash)
               VALUES (%s, '2026-09-20', 1, 'Absent', 'h')""", [demo['sita']])
    assert apply(hr, wide(s, 'E001,Sita,P,LV/2,UPL,WH,,,,,'.replace('LV', s['leave']))).status == 201
    days = get(hr, '/attendance/days', {'employeeId': demo['sita'], 'from': '2026-09-20', 'to': '2026-09-23'}).body['days']
    by = {d['local_date']: d for d in days}
    assert [by[f'2026-09-2{n}']['status'] for n in range(0, 4)] == ['Present', 'HalfDayLeave', 'OnLeave', 'WeeklyOff']
    assert all(by[k]['imported'] for k in by) and by['2026-09-21']['code'] == f"{s['leave']}/2"
    sit = next(r for r in service.attendance_report(_user(hr), 'attendance-matrix',
                                                      {'from': '2026-09-20', 'to': '2026-09-23'}).rows
               if r.get('emp_code') == 'E001')
    assert [sit[f'd2026-09-{n}'] for n in range(20, 24)] == ['P', f"{s['leave']}/2", 'UPL', 'WH']
    assert (sit['t_present'], sit['t_leave'], sit['t_upl']) == ('1.5', '0.5', '1')


def _user(token):
    from empora.core import auth
    return auth.resolve_session(token)
