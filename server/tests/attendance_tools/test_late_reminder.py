"""The late check-in reminder (AT-14): one batch at the company's time to the people late that day, weekly offs and
public holidays left out unless switched on, the e-mail when on, the placeholders filled, No Late E-Mail and own
Day Grace In from the attendance rules, and the editable message."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from empora.attendance_tools.late_reminder import TEMPLATE, clock, remind_if_due
from empora.attendance_tools.services import extras_policy, save_extras_policy
from empora.core.clock import NPT
from empora.db.models import AuditLog, Employee, NotificationOutbox, ReminderBatch
from tests.punch.api import get, post, put
from tests.support.sql import execute

MONDAY = date(2026, 9, 21)          # a working day for the demo shift (GEN 10:00-18:00, grace in 15)
SATURDAY = date(2026, 9, 19)        # the demo weekly off


def at(day: date, hhmm: str) -> datetime:
    h, m = hhmm.split(':')
    return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=NPT)


def punch_in(hr, emp, day: date, time: str):
    r = post(hr, '/punch/manual', {'employeeId': emp, 'localDate': day.isoformat(), 'time': time, 'direction': 'in',
                                   'reason': 'test data'})
    assert r.status == 201, r.body


@pytest.fixture
def s(demo, login_as):
    company = demo['company_id']
    p = extras_policy(company)
    save_extras_policy(company, {**p, 'secondApproval': {**p['secondApproval'], 'enabled': False}}, None)
    return {'hr': login_as(['hr']).token, 'login': login_as}


def switch_on(hr, **late):
    r = get(hr, '/settings')
    assert r.status == 200, r.body
    value = next(x['value'] for x in r.body['settings'] if x['key'] == 'notifications.policy')
    r = put(hr, '/settings/notifications.policy', {**value, 'lateReminder': {'enabled': True, 'at': '10:30', **late}})
    assert r.status == 200, r.body
    return r.body['value']['lateReminder']


def sent(emp=None, channel='in_app'):
    q = NotificationOutbox.objects.filter(template=TEMPLATE, channel=channel)
    return list(q.filter(employee_id=emp) if emp else q)


def test_defaults_are_rigo_values_and_off():
    from empora.company_settings.service import parse_setting
    assert parse_setting('notifications.policy', {})['lateReminder'] == {
        'enabled': False, 'at': '10:30', 'onWeeklyOff': False, 'onHolidays': False, 'email': True}
    assert clock(9 * 60 + 5) == '9:05 AM' and clock(12 * 60) == '12:00 PM' and clock(0) == '12:00 AM'


def test_one_batch_at_the_time_to_the_people_late_today(demo, s):
    hr = s['hr']
    assert switch_on(hr) == {'enabled': True, 'at': '10:30', 'onWeeklyOff': False, 'onHolidays': False, 'email': True}
    punch_in(hr, demo['ram'], MONDAY, '10:40')          # 40 minutes after the office time: late
    punch_in(hr, demo['sita'], MONDAY, '10:10')         # within the 15 minute grace

    assert remind_if_due(at(MONDAY, '10:29')) == 0      # not before the time
    assert not ReminderBatch.objects.exists()
    assert remind_if_due(at(MONDAY, '10:31')) == 1
    [n] = sent(demo['ram'])
    name = Employee.objects.get(pk=demo['ram']).name_en
    assert n.title == 'Late Check-in Notification'
    assert f'Dear {name},' in n.body and 'at 10:40 AM today, 40 minutes after the office time of 10:00 AM' in n.body
    assert '{' not in n.body and n.payload == {'date': MONDAY.isoformat(), 'checkIn': '10:40 AM', 'officeIn': '10:00 AM',
                                               'lateMin': 40}
    assert len(sent(demo['ram'], 'email')) == 1         # Also send by email
    assert sent(demo['sita']) == []
    batch = ReminderBatch.objects.get()
    assert batch.local_date == MONDAY and batch.sent == 1

    # One batch a day: a later run, or someone late who checks in after the batch, gets nothing more.
    punch_in(hr, demo['sita'], MONDAY + timedelta(days=1), '10:50')
    assert remind_if_due(at(MONDAY, '10:36')) == 0 and len(sent()) == 1
    # The next day's batch goes out at that day's time.
    assert remind_if_due(at(MONDAY + timedelta(days=1), '10:30')) == 1
    assert len(sent(demo['sita'])) == 1


def test_off_no_late_email_own_grace_and_email_switch(demo, s):
    hr = s['hr']
    punch_in(hr, demo['ram'], MONDAY, '10:40')
    punch_in(hr, demo['sita'], MONDAY, '10:40')
    assert remind_if_due(at(MONDAY, '11:00')) == 0       # the reminder is off by default
    assert not ReminderBatch.objects.exists()

    switch_on(hr, email=False)
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'noLateReminder': True}).status == 200
    assert put(hr, f"/attendance-tools/rules/{demo['sita']}", {'dayGraceInMin': 45}).status == 200
    assert remind_if_due(at(MONDAY, '11:00')) == 0       # Ram: No Late E-Mail; Sita: 40 minutes is within her 45
    assert ReminderBatch.objects.get().sent == 0

    day2 = MONDAY + timedelta(days=1)
    punch_in(hr, demo['sita'], day2, '11:00')            # 60 minutes: past her own grace
    assert remind_if_due(at(day2, '11:05')) == 1
    assert len(sent(demo['sita'])) == 1 and sent(demo['sita'], 'email') == []


def test_weekly_off_only_when_switched_on(demo, s):
    hr = s['hr']
    switch_on(hr)
    punch_in(hr, demo['ram'], SATURDAY, '10:40')
    assert remind_if_due(at(SATURDAY, '10:30')) == 0     # Send on weekly off days is off
    next_saturday = SATURDAY + timedelta(days=7)
    punch_in(hr, demo['ram'], next_saturday, '10:40')
    switch_on(hr, onWeeklyOff=True)
    assert remind_if_due(at(next_saturday, '10:30')) == 1
    [n] = sent(demo['ram'])
    assert '40 minutes after the office time of 10:00 AM' in n.body


def test_public_holiday_only_when_switched_on(demo, s):
    hr = s['hr']
    switch_on(hr)
    holidays = (MONDAY + timedelta(days=1), MONDAY + timedelta(days=2))
    for d in holidays:
        execute("INSERT INTO holiday (company_id, local_date, name_en) VALUES (%s, %s, 'Company day')", [demo['company_id'], d])
        punch_in(hr, demo['ram'], d, '10:40')
    assert remind_if_due(at(holidays[0], '10:30')) == 0  # Send on public holidays is off
    switch_on(hr, onHolidays=True)
    assert remind_if_due(at(holidays[1], '10:30')) == 1


def test_the_message_is_editable(demo, s, login_as):
    hr = s['hr']
    emp = login_as(['employee'], demo['sita']).token
    assert get(emp, '/notifications/templates/late_check_in').status == 403
    assert get(hr, '/notifications/templates/nope').status == 404
    t = get(hr, '/notifications/templates/late_check_in')
    assert t.status == 200, t.body
    assert t.body['subject'] == 'Late Check-in Notification' and not t.body['custom']
    assert t.body['placeholders'] == ['EmployeeName', 'CheckInTime', 'OfficeInTime', 'LateMinutes', 'CompanyName']
    assert t.body['default']['body'] == t.body['body']

    bad = put(hr, '/notifications/templates/late_check_in', {'subject': 'Late', 'body': 'Hi {EmployeeName} {Salary}'})
    assert bad.status == 400 and bad.body['details']['unknown'] == ['Salary']
    r = put(hr, '/notifications/templates/late_check_in',
            {'subject': 'Late today, {EmployeeName}', 'body': '{CheckInTime} vs {OfficeInTime}: {LateMinutes} min. {CompanyName}'})
    assert r.status == 200 and r.body['custom']
    assert AuditLog.objects.filter(table_name='notification_template', row_id='late_check_in').exists()

    switch_on(hr)
    punch_in(hr, demo['ram'], MONDAY, '10:40')
    assert remind_if_due(at(MONDAY, '10:30')) == 1
    [n] = sent(demo['ram'])
    name = Employee.objects.get(pk=demo['ram']).name_en
    assert n.title == f'Late today, {name}'
    assert n.body.startswith('10:40 AM vs 10:00 AM: 40 min. ') and '{' not in n.body


def test_nothing_without_an_explicit_on_from_hr(demo, s, settings):
    """Rigo already sends this e-mail to HKU's staff: Empora sends nothing, records no batch and queues no mail for a
    company that has not switched the reminder on in Settings, whatever else is saved, and no migration turns it on."""
    from pathlib import Path

    from django.core import mail

    from empora.attendance_tools.late_reminder import is_on, rule_of
    from empora.core.settings_store import get_setting, put_setting
    from empora.db.models import Company

    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    hr, cid = s['hr'], demo['company_id']
    punch_in(hr, demo['ram'], MONDAY, '10:40')
    punch_in(hr, demo['sita'], MONDAY, '11:30')

    def nothing_sent():
        for t in ('10:30', '11:00', '23:59'):
            assert remind_if_due(at(MONDAY, t)) == 0
        assert not ReminderBatch.objects.exists()
        assert not NotificationOutbox.objects.filter(template=TEMPLATE).exists()   # neither in-app nor e-mail
        assert getattr(mail, 'outbox', []) == []

    assert all(not is_on(rule_of(get_setting(str(c), 'notifications.policy')))
               for c in Company.objects.values_list('pk', flat=True))             # as created and migrated
    nothing_sent()

    r = get(hr, '/settings')                     # saved by HR with Rigo's values but not switched on
    value = next(x['value'] for x in r.body['settings'] if x['key'] == 'notifications.policy')
    r = put(hr, '/settings/notifications.policy',
            {**value, 'lateReminder': {'at': '10:30', 'email': True, 'onWeeklyOff': True, 'onHolidays': True}})
    assert r.status == 200 and r.body['value']['lateReminder']['enabled'] is False
    nothing_sent()

    for not_on in ('true', 1, 'on', None):       # anything stored that is not an explicit on
        put_setting(cid, 'notifications.policy', {**value, 'lateReminder': {'enabled': not_on, 'at': '10:30'}})
        nothing_sent()

    migrations = Path(__file__).resolve().parents[2] / 'empora' / 'db' / 'migrations'
    assert not [p.name for p in migrations.glob('*.py') if 'lateReminder' in p.read_text()]
