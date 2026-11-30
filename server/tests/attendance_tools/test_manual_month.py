"""The manual attendance record (AT-21): only employees whose ATT Mode is Manual are listed and may have a record;
Deducted days at most the month's days; the CSV with Rigo's columns; a locked month no longer changes; audited."""
from __future__ import annotations

import pytest

from engines.bs_calendar import bs_month_bounds

from empora.db.models import AuditLog, ManualAttendanceMonth
from tests.punch.api import get, post, put

Y, M = 2083, 5
DAYS = bs_month_bounds(Y, M)['days']


@pytest.fixture
def s(demo, login_as):
    hr = login_as(['hr']).token
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'attendanceMode': 'manual'}).status == 200
    return {'hr': hr, 'sita': login_as(['employee'], demo['sita']).token}


def month(hr, **q):
    r = get(hr, '/attendance-tools/manual-month', {'bsYear': Y, 'bsMonth': M, **q})
    assert r.status == 200, r.body
    return r.body


def test_only_manual_employees_are_listed_and_recorded(demo, s):
    hr = s['hr']
    assert get(s['sita'], '/attendance-tools/manual-month', {'bsYear': Y, 'bsMonth': M}).status == 403
    body = month(hr)
    assert body['period']['monthDays'] == DAYS and not body['period']['locked']
    assert [r['employeeId'] for r in body['rows']] == [demo['ram']] and body['rows'][0]['record'] is None

    refused = put(hr, '/attendance-tools/manual-month', {'employeeId': demo['sita'], 'bsYear': Y, 'bsMonth': M, 'deductedDays': 2})
    assert refused.status == 400 and refused.body['details']['code'] == 'not_manual'
    too_many = put(hr, '/attendance-tools/manual-month', {'employeeId': demo['ram'], 'bsYear': Y, 'bsMonth': M, 'deductedDays': DAYS + 1})
    assert too_many.status == 400

    r = put(hr, '/attendance-tools/manual-month', {'employeeId': demo['ram'], 'bsYear': Y, 'bsMonth': M, 'deductedDays': 2,
                                                   'presentDays': 27.5, 'unpaidLeaveDays': 2})
    assert r.status == 200, r.body
    rec = r.body['row']['record']
    assert rec['deductedDays'] == 2 and rec['payDays'] == DAYS - 2 and rec['presentDays'] == 27.5 and rec['absentDays'] == 0
    assert AuditLog.objects.filter(table_name='manual_attendance_month', action='create').exists()
    assert month(hr)['counts'] == {'people': 1, 'recorded': 1}

    # Saving again changes the record in place.
    assert put(hr, '/attendance-tools/manual-month', {'employeeId': demo['ram'], 'bsYear': Y, 'bsMonth': M,
                                                      'deductedDays': 1.5}).status == 200
    row = ManualAttendanceMonth.objects.get(employee_id=demo['ram'])
    assert str(row.deducted_days) == '1.50' and str(row.present_days) == '0.00'


def test_csv_with_rigo_columns(demo, s):
    hr = s['hr']
    assert get(hr, '/attendance-tools/manual-month/template').status == 200
    ram = get(hr, f"/attendance-tools/rules/{demo['ram']}").body['row']['empCode']
    sita = get(hr, f"/attendance-tools/rules/{demo['sita']}").body['row']['empCode']
    csv = f'EID,Employee Name,Deducted days,Present days\r\n{ram},Ram,3,28\r\n{sita},Sita,1,30\r\n'
    c = post(hr, '/attendance-tools/manual-month/check', {'bsYear': Y, 'bsMonth': M, 'csv': csv})
    assert c.status == 200 and c.body['valid'] == 1 and c.body['invalid'] == 1
    assert 'ATT Mode Auto' in c.body['rows'][1]['errors'][0]
    assert post(hr, '/attendance-tools/manual-month/import', {'bsYear': Y, 'bsMonth': M, 'csv': csv}).status == 400
    good = f'EID,Deducted days\r\n{ram},3\r\n'
    r = post(hr, '/attendance-tools/manual-month/import', {'bsYear': Y, 'bsMonth': M, 'csv': good, 'filename': 'kartik.csv'})
    assert r.status == 200 and r.body['saved'] == 1
    assert month(hr)['rows'][0]['record']['deductedDays'] == 3
    bad = post(hr, '/attendance-tools/manual-month/check', {'bsYear': Y, 'bsMonth': M, 'csv': 'Name\r\nRam\r\n'})
    assert bad.body['errors']


def test_a_locked_month_no_longer_changes(demo, s, monkeypatch):
    from empora.attendance_tools import services
    monkeypatch.setattr(services, 'month_locked', lambda *a: True)
    r = put(s['hr'], '/attendance-tools/manual-month', {'employeeId': demo['ram'], 'bsYear': Y, 'bsMonth': M, 'deductedDays': 1})
    assert r.status == 409
    assert month(s['hr'])['period']['locked']
