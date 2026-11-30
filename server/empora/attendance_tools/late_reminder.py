"""
The late check-in reminder (AT-14), as Rigo's Reminders › Automation › Late check-ins: "Notify employees who checked
in past their designated time, in one batch at a fixed time."

Setting notifications.policy.lateReminder: enabled, at (Send at, HH:MM Nepal time), onWeeklyOff (Send on weekly off
days), onHolidays (Send on public holidays), email (Also send by email). The in-app notification is always sent.
Off for every company until HR switches it on in Settings (is_on): Rigo's 10:30, e-mail, subject and placeholders are
only the pre-filled values for then. Nothing is sent, and no batch is recorded, while it is off.

The worker checks every 5 minutes (jobs.py). Once the time has come, one batch per company and day goes out
(reminder_batch) to everyone whose first check-in today was late:
- a working day: the day's late minutes after the shift's grace, measured against the person's own Day Grace In
  when their attendance rules set one (as the late penalty calculation does);
- a weekly off or a public holiday, only when that switch is on: the check-in against the shift's start and grace.
Left out: people on leave (whole or half day) or working from home, on approved travel, with No Late E-Mail in their
attendance rules (rules.no_late_reminder_ids), and exited staff. Someone who checks in after the batch went out gets
no reminder that day.

The message is the company's late_check_in template (notifications/templates.py) with {EmployeeName},
{CheckInTime}, {OfficeInTime}, {LateMinutes} (minutes after the office time) and {CompanyName} filled in.

Public interface: KIND, TEMPLATE, rule_of(policy), is_on(rule), late_people(company_id, day, rule), send_batch(company_id, day, rule),
remind_if_due(now)
"""
from __future__ import annotations

from datetime import date, datetime

from django.db import IntegrityError, transaction
from django.db.models import F

from engines.attendance import local_date_of
from empora.attendance.repo import latest_days, to_ms
from empora.core.clock import NPT, now as _now
from empora.core.settings_store import get_setting
from empora.db.models import AttendanceDay, Company, ReminderBatch, TravelRequest
from empora.notifications.service import notify, user_id_for_employee
from empora.notifications.templates import render, template_for

from .rules import no_late_reminder_ids, rules_by_employee

KIND = 'late_check_in'
TEMPLATE = 'attendance.late_check_in'
DEFAULT = {'enabled': False, 'at': '10:30', 'onWeeklyOff': False, 'onHolidays': False, 'email': True}
Day = AttendanceDay.Status
NOT_REMINDED = (Day.ON_LEAVE, Day.HALF_DAY_LEAVE, Day.WFH)
TRAVELLING = (TravelRequest.Status.APPROVED, TravelRequest.Status.SETTLING, TravelRequest.Status.SETTLED)


def rule_of(policy: dict | None) -> dict:
    """The lateReminder part of a notifications.policy value, with the defaults filled in."""
    return {**DEFAULT, **((policy or {}).get('lateReminder') or {})}


def is_on(rule: dict) -> bool:
    """Only an explicit "on" saved by HR in Settings sends anything: the reminder is off for every company, existing or
    new, until then, and no migration or default turns it on. Rigo's values are only the pre-filled settings."""
    return rule.get('enabled') is True


def _hhmm(text: str) -> int:
    h, _, m = (text or '').partition(':')
    return int(h or 0) * 60 + int(m or 0)


def clock(minutes: int) -> str:
    """Minutes after midnight as Rigo shows a time: 9:47 AM."""
    h, m = divmod(minutes % (24 * 60), 60)
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def late_people(company_id: str, day: date, rule: dict) -> list[dict]:
    """Who checked in late on the day, with the figures the message shows."""
    rows = list(latest_days().for_company(company_id)
                .filter(local_date=day, first_in__isnull=False, shift__isnull=False, employee__status='active')
                .exclude(status__in=NOT_REMINDED)
                .values('employee_id', 'status', 'first_in', 'late_min', name=F('employee__name_en'),
                        start=F('shift__start_time'), grace=F('shift__grace_in_min')))
    if not rows:
        return []
    skip = no_late_reminder_ids(company_id)
    travelling = {str(e) for e in TravelRequest.objects.for_company(company_id)
                  .filter(status__in=TRAVELLING, from_date__lte=day, to_date__gte=day).values_list('employee_id', flat=True)}
    rows = [r for r in rows if str(r['employee_id']) not in skip and str(r['employee_id']) not in travelling]
    own = rules_by_employee(company_id, [r['employee_id'] for r in rows])
    out = []
    for r in rows:
        emp = str(r['employee_id'])
        t = r['first_in'].astimezone(NPT)
        check_in = t.hour * 60 + t.minute
        office = r['start'].hour * 60 + r['start'].minute
        shift_grace = r['grace'] or 0
        if r['status'] in (Day.WEEKLY_OFF, Day.HOLIDAY):
            if not rule['onHolidays' if r['status'] == Day.HOLIDAY else 'onWeeklyOff']:
                continue
            late = max(0, check_in - office)
            past_grace = late > shift_grace
        else:
            late = r['late_min'] + shift_grace if r['late_min'] > 0 else 0
            past_grace = r['late_min'] > 0
        grace = own[emp]['dayGraceInMin']
        if grace is not None:
            past_grace = late > grace
        if not past_grace:
            continue
        out.append({'employeeId': emp, 'name': r['name'], 'checkIn': clock(check_in), 'officeIn': clock(office),
                    'lateMin': int(late)})
    return out


def send_batch(company_id: str, day: date, rule: dict) -> int:
    """Send the day's batch (call inside a transaction); 0 when it already went out."""
    try:
        with transaction.atomic():
            batch = ReminderBatch.objects.create(company_id=company_id, kind=KIND, local_date=day)
    except IntegrityError:
        return 0
    people = late_people(company_id, day, rule)
    t = template_for(company_id, KIND)
    company = Company.objects.filter(pk=company_id).values_list('name_en', flat=True).first() or ''
    for p in people:
        values = {'EmployeeName': p['name'], 'CheckInTime': p['checkIn'], 'OfficeInTime': p['officeIn'],
                  'LateMinutes': p['lateMin'], 'CompanyName': company}
        notify(company_id=company_id, user_id=user_id_for_employee(p['employeeId']), employee_id=p['employeeId'],
               template=TEMPLATE, title=render(t['subject'], values), body=render(t['body'], values),
               payload={'date': day.isoformat(), 'checkIn': p['checkIn'], 'officeIn': p['officeIn'],
                        'lateMin': p['lateMin']},
               channels=('email',) if rule['email'] else ())
    ReminderBatch.objects.for_company(company_id).filter(pk=batch.pk).update(sent=len(people))
    return len(people)


def remind_if_due(now: datetime | None = None) -> int:
    """Each company with the reminder on whose time has come today and whose batch has not gone out: send it."""
    now = now or _now()
    today = date.fromisoformat(local_date_of(to_ms(now)))
    t = now.astimezone(NPT)
    npt_min = t.hour * 60 + t.minute
    sent = 0
    for cid in Company.objects.values_list('pk', flat=True):
        cid = str(cid)
        rule = rule_of(get_setting(cid, 'notifications.policy'))
        if not is_on(rule) or npt_min < _hhmm(rule['at']):
            continue
        if ReminderBatch.objects.for_company(cid).filter(kind=KIND, local_date=today).exists():
            continue
        with transaction.atomic():
            sent += send_batch(cid, today, rule)
    return sent
