"""Sandwich leave exception dates (LV-1), as RigoHR's Sandwich Leave Exception: on a date HR excepted, for everyone or
for one person, a day off is never charged as leave by a new request, inside it, next to it or between two leaves.
Saturday is the weekly off: 29 Aug 2026 is a Saturday."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from empora.db.models import AuditLog, LeaveRequest
from tests.support.sql import one

from .helpers import world  # noqa: F401 (fixture)
from .test_sandwich_policy import _cell, _policy, _preview, _set

L = '/api/v1/leave'
SAT = '2026-08-29'


def _except(w, frm, to, who=None, note='Teej week: no sandwich'):
    body = {'from': frm, 'to': to, 'note': note, **({'employeeId': w.demo[who]} if who else {})}
    r = w.hr.post(f'{L}/sandwich-exceptions', body)
    assert r.status_code == 201, r.content[:300]
    return r.json()['id']


def test_an_exception_date_is_never_charged_inside_the_leave(world):
    w = world
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(True)}))
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 3          # Fri, Sat off charged, Sun
    # An exception for someone else changes nothing for Sita.
    _except(w, SAT, SAT, who='ram')
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30')['days'] == 3
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-30', who='ram')['days'] == 2
    # One for everyone: the Saturday stays a day off, and the popup says why.
    _except(w, '2026-08-25', SAT)
    p = _preview(w, 'HOME', '2026-08-28', '2026-08-30')
    assert (p['days'], p['chargedOffDays'], p['exceptionDays'], p['excludedDays']) == (2, [], [SAT], [SAT])
    assert next(r for r in p['clubbing'] if r['date'] == SAT)['record'] == 'Day off (sandwich exception)'
    assert 'sandwich exception' in p['explanation']
    # A working day inside the exception is still a leave day.
    assert _preview(w, 'HOME', '2026-08-27', '2026-08-28')['days'] == 2


def test_days_off_before_after_and_between_two_leaves_are_not_charged_on_an_exception(world):
    w = world
    _set(w, 'HOME', _policy(weeklyOff={'before': _cell(True), 'after': _cell(True), 'between': _cell(True)}))
    assert _preview(w, 'HOME', '2026-08-28', '2026-08-28')['chargedOffDays'] == [SAT]           # Friday: Saturday after
    LeaveRequest.objects.create(employee_id=w.demo['sita'], leave_type_id=w.t('HOME'), from_date=date(2026, 8, 28),
                                to_date=date(2026, 8, 28), days_requested=Decimal(1), status='approved', bridge_days=Decimal(0))
    bridged = _preview(w, 'HOME', '2026-08-30', '2026-08-30')['bridge']                          # Sunday: the gap is bridged
    assert bridged and (bridged['days'], bridged['from'], bridged['to']) == (1, SAT, SAT)
    _except(w, SAT, SAT, who='sita')
    p = _preview(w, 'HOME', '2026-08-30', '2026-08-30')
    assert p['bridge'] is None and p['days'] == 1
    assert _preview(w, 'HOME', '2026-09-04', '2026-09-04')['chargedOffDays'] == ['2026-09-05']   # other Saturdays still


def test_event_leave_does_not_count_a_day_off_on_an_exception(world):
    w = world
    from empora.leave import sandwich
    t = one("SELECT * FROM leave_type WHERE id = %s", [w.t('MOURNING')])
    _set(w, 'MOURNING', sandwich.recommended(t))
    assert _preview(w, 'MOURNING', '2026-08-27', '2026-08-31')['days'] == 5                     # calendar days
    _except(w, SAT, SAT)
    p = _preview(w, 'MOURNING', '2026-08-27', '2026-08-31')
    assert (p['days'], p['exceptionDays']) == (4, [SAT])


def test_requests_made_before_keep_their_days(world):
    w = world
    _set(w, 'HOME', _policy(weeklyOff={'between': _cell(True)}))
    assert w.hr.post(f'{L}/adjust', {'employeeId': w.demo['sita'], 'leaveTypeId': w.t('HOME'), 'deltaDays': 10,
                                     'reason': 'opening balance', 'kind': 'allocation'}).status_code == 201
    made = w.sita.post(f'{L}/requests', {'leaveTypeId': w.t('HOME'), 'from': '2026-08-28', 'to': '2026-08-30', 'reason': 'family'})
    assert made.status_code == 201, made.json()
    _except(w, SAT, SAT)
    lr = LeaveRequest.objects.get(pk=made.json()['id'])
    assert lr.days_requested == 3 and [d.isoformat() for d in lr.charged_off_days] == [SAT]


def test_hr_lists_adds_and_removes_exceptions_with_an_audit(world):
    w = world
    ex = w.hr.post(f'{L}/sandwich-exceptions', {'from': SAT, 'to': SAT, 'note': '   '})
    assert ex.status_code == 400
    assert w.hr.post(f'{L}/sandwich-exceptions', {'from': SAT, 'to': '2026-08-28', 'note': 'x'}).status_code == 400
    assert w.hr.post(f'{L}/sandwich-exceptions', {'from': '2026-01-01', 'to': '2027-06-01', 'note': 'x'}).status_code == 400
    assert w.hr.post(f'{L}/sandwich-exceptions', {'from': SAT, 'to': SAT}).status_code == 400          # note required
    gone = '00000000-0000-7000-8000-000000000001'
    assert w.hr.post(f'{L}/sandwich-exceptions', {'from': SAT, 'to': SAT, 'note': 'x', 'employeeId': gone}).status_code == 404
    # Employees and managers do not see or change them.
    assert w.sita.get(f'{L}/sandwich-exceptions').status_code == 403
    assert w.ram.post(f'{L}/sandwich-exceptions', {'from': SAT, 'to': SAT, 'note': 'x'}).status_code == 403

    everyone = _except(w, SAT, '2026-08-30')
    mine = _except(w, '2026-10-01', '2026-10-03', who='sita', note='Dashain')
    rows = w.hr.get(f'{L}/sandwich-exceptions').json()['exceptions']
    assert [(r['id'], r['appliesTo'], r['from'], r['to']) for r in rows] == [
        (mine, 'employee', '2026-10-01', '2026-10-03'), (everyone, 'all', SAT, '2026-08-30')]
    assert rows[0]['empCode'] == 'E001' and rows[0]['note'] == 'Dashain' and rows[0]['enteredBy']
    assert [r['id'] for r in w.hr.get(f'{L}/sandwich-exceptions', {'from': '2026-09-01'}).json()['exceptions']] == [mine]
    assert [r['id'] for r in w.hr.get(f'{L}/sandwich-exceptions', {'employeeId': w.demo['ram']}).json()['exceptions']] == [everyone]

    assert w.hr.c.delete(f'{L}/sandwich-exceptions/{mine}', **w.hr.h).status_code == 200
    assert w.hr.c.delete(f'{L}/sandwich-exceptions/{mine}', **w.hr.h).status_code == 404
    logged = list(AuditLog.objects.filter(table_name='leave_sandwich_exception').order_by('id').values_list('action', 'row_id'))
    assert logged == [('create', everyone), ('create', mine), ('delete', mine)]
