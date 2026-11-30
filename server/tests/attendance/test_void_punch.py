"""AT-24: RigoHR's Delete attendance. HR removes a wrong punch with a reason: a removal row (source 'void') supersedes
it, it no longer pairs, the day is calculated again and the audit names who removed it and why. Locked days and one's
own attendance are refused, and removals count against the daily limits for attendance entered by hand (SEC-C-03).
The demo GEN shift is 10:00-18:00; Sita (E001) and Ram (E002) are on it."""
from __future__ import annotations

from empora.attendance import api
from empora.attendance.repo import live_punches
from empora.attendance.service import recompute_day
from empora.db.models import AttendanceChangeRequest, AuditLog, PunchEvent, WorkflowInstance
from tests.core.punches import insert_punch
from tests.punch.api import Browser
from tests.support.sql import execute, one

D = '2026-09-21'  # a Monday


def _day(emp):
    return one("""SELECT status, first_in, last_out, punch_ids FROM attendance_day WHERE employee_id = %s AND local_date = %s
                  ORDER BY version DESC LIMIT 1""", [emp, D])


def _setup(demo):
    wrong = insert_punch(demo['sita'], D, '09:20')                 # a stray tap before the real clock-in
    insert_punch(demo['sita'], D, '09:58')
    insert_punch(demo['sita'], D, '18:04')
    recompute_day(demo['sita'], D)
    return wrong


def test_a_removed_punch_no_longer_pairs_and_the_audit_says_who_and_why(demo, login_as):
    hr_login = login_as(['hr'])
    hr = Browser(hr_login.token)
    wrong = _setup(demo)
    before = _day(demo['sita'])
    assert wrong in [str(p) for p in before['punch_ids']]
    assert hr.post(f'/attendance/punches/{wrong}/void', {'reason': 'x'}).status == 400          # a reason is needed

    r = hr.post(f'/attendance/punches/{wrong}/void', {'reason': 'Badge tapped by the guard'})
    assert r.status == 201, r.body
    after = _day(demo['sita'])
    assert wrong not in [str(p) for p in after['punch_ids']] and after['first_in'] > before['first_in']
    void = PunchEvent.objects.get(id=r.body['voidId'])
    assert (void.source, str(void.supersedes_id), void.raw['reason']) == ('void', wrong, 'Badge tapped by the guard')
    assert not live_punches().filter(id__in=[wrong, void.id]).exists()
    a = AuditLog.objects.get(table_name='punch_event', action='void_punch', row_id=wrong)
    assert str(a.actor_id) == hr_login.user_id and a.after['reason'] == 'Badge tapped by the guard'
    # The day's list keeps both: the punch marked replaced and the removal row.
    rows = {str(p['id']): p for p in api.punches(hr_login.user, {'employeeId': demo['sita'], 'from': D, 'to': D})}
    assert rows[wrong]['superseded'] is True and rows[str(void.id)]['removed'] is True

    again = hr.post(f'/attendance/punches/{wrong}/void', {'reason': 'Badge tapped by the guard'})
    assert again.status == 409 and 'already replaced or removed' in again.body['error']
    assert hr.post(f'/attendance/punches/{void.id}/void', {'reason': 'Remove the removal'}).status == 400


def test_locked_days_own_attendance_and_other_roles_are_refused(demo, login_as):
    wrong = _setup(demo)
    own = Browser(login_as(['hr'], employee_id=demo['sita']).token)
    r = own.post(f'/attendance/punches/{wrong}/void', {'reason': 'Not my punch'})
    assert r.status == 403 and 'your own attendance' in r.body['error']
    assert Browser(login_as(['manager']).token).post(f'/attendance/punches/{wrong}/void', {'reason': 'Wrong'}).status == 403
    execute('UPDATE attendance_day SET locked_at = now() WHERE employee_id = %s AND local_date = %s', [demo['sita'], D])
    r = Browser(login_as(['hr']).token).post(f'/attendance/punches/{wrong}/void', {'reason': 'Badge tapped by the guard'})
    assert r.status == 409 and 'locked by payroll' in r.body['error']
    assert not PunchEvent.objects.filter(supersedes_id=wrong).exists()


def test_removals_past_the_daily_limit_wait_for_a_second_hr_user(demo, login_as):
    admin = Browser(login_as(['admin']).token)
    p = admin.get('/attendance-tools/policy').body['policy']
    assert admin.put('/attendance-tools/policy', {**p, 'secondApproval': {**p['secondApproval'], 'rows': 1},
                                                  'reason': 'tightened for the test run'}).status == 200
    first = insert_punch(demo['ram'], D, '07:00', pin='2')
    second = insert_punch(demo['ram'], D, '07:10', pin='2')
    maker_login, checker_login = login_as(['hr']), login_as(['hr'])
    maker, checker = Browser(maker_login.token), Browser(checker_login.token)
    assert maker.post(f'/attendance/punches/{first}/void', {'reason': 'Test tap'}).status == 201
    held = maker.post(f'/attendance/punches/{second}/void', {'reason': 'Test tap'})
    assert held.status == 202 and held.body['pending'] is True
    assert held.body['message'].startswith('This removal would bring the attendance you entered by hand today to more than 1 rows')
    assert not PunchEvent.objects.filter(supersedes_id=second).exists()                     # nothing changes yet
    inst = WorkflowInstance.objects.get(object_type='attendance_change_request', object_id=held.body['requestId'])
    ok = checker.post(f'/workflow/{inst.id}/approve', {})
    assert ok.status == 200 and ok.body['state'] == 'approved'
    void = PunchEvent.objects.get(supersedes_id=second)
    assert void.raw['removedBy'] == maker_login.user_id and void.raw['approvedBy'] == checker_login.user_id
    r = AttendanceChangeRequest.objects.get(pk=held.body['requestId'])
    assert r.kind == 'void_punch' and r.status == 'approved' and r.result['voidId'] == str(void.id)
    listed = maker.get('/attendance-tools/change-requests', {'status': 'approved'}).body['requests']
    assert listed[0]['punch']['localDate'] == D and listed[0]['punch']['time'] == '07:10'
