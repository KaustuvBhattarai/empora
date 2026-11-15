"""SEC-C-03 (rest): attendance one person enters by hand in a day, manual punches and uploads together, is limited;
past the limits the change waits for a different HR user (the WP3 maker-checker pattern), and only an administrator
changes the limits, with a reason to weaken them that is audited and sent to the other administrators."""
from __future__ import annotations

from datetime import date, timedelta

from hajiri.db.models import (
    AttendanceChangeRequest, AttendanceUpload, AuditLog, NotificationOutbox, PunchEvent, WorkflowInstance,
)
from tests.punch.api import Browser
from tests.support.sql import one

LIMITS = {'enabled': True, 'rows': 20, 'employees': 10, 'days': 5}


def _workdays(n: int) -> list[str]:
    """n recent past weekdays other than Saturday (the demo weekly off), oldest first."""
    out, d = [], date.today() - timedelta(days=3)
    while len(out) < n:
        if d.weekday() != 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def _limits(admin: Browser, **change):
    p = admin.get('/attendance-tools/policy').body['policy']
    r = admin.put('/attendance-tools/policy', {**p, 'secondApproval': {**p['secondApproval'], **change},
                                               'reason': 'tightened for the test run'})
    assert r.status == 200, r.body
    return r


def _instance(rid: str) -> str:
    return str(WorkflowInstance.objects.get(object_type='attendance_change_request', object_id=rid).id)


def test_only_an_administrator_changes_the_limits_and_weakening_needs_a_reason(demo, login_as):
    hr = Browser(login_as(['hr']).token)
    admin_login = login_as(['admin'])
    admin = Browser(admin_login.token)
    other_admin = login_as(['admin'])
    policy = hr.get('/attendance-tools/policy').body['policy']
    assert policy['secondApproval'] == LIMITS                      # on, with the defaults, for a company that never saved it
    # HR saves the rest of the rules unchanged; a body without the limits keeps them.
    assert hr.put('/attendance-tools/policy', {**policy, 'blockAfterMin': 10}).status == 200
    assert hr.put('/attendance-tools/policy', {'blockAfterMin': 5}).body['policy']['secondApproval'] == LIMITS
    no = hr.put('/attendance-tools/policy', {**policy, 'secondApproval': {**LIMITS, 'rows': 10}})
    assert no.status == 403 and no.body['error'] == ("only an administrator can change 'Second person for bulk and "
                                                     "manual attendance changes'")
    # Tightening needs no reason; switching off or raising does.
    assert admin.put('/attendance-tools/policy', {**policy, 'secondApproval': {**LIMITS, 'rows': 10}}).status == 200
    raise_ = admin.put('/attendance-tools/policy', {**policy, 'secondApproval': {**LIMITS, 'rows': 50}})
    assert raise_.status == 400 and 'give a reason of at least 10 characters' in raise_.body['error']
    off = admin.put('/attendance-tools/policy', {**policy, 'secondApproval': {**LIMITS, 'enabled': False},
                                                 'reason': 'one-off migration of last month'})
    assert off.status == 200 and off.body['policy']['secondApproval']['enabled'] is False
    entry = AuditLog.objects.filter(table_name='company_setting', actor_id=admin_login.user_id).latest('id')
    assert entry.after['_safeguards']['weakened'] is True and entry.after['_safeguards']['reason'] == 'one-off migration of last month'
    told = NotificationOutbox.objects.filter(user_id=other_admin.user_id, template='settings.safeguard_changed').latest('id')
    assert 'one-off migration of last month' in told.body and admin_login.user_id not in [
        str(u) for u in NotificationOutbox.objects.filter(template='settings.safeguard_changed').values_list('user_id', flat=True)]


def test_manual_punches_past_the_limit_wait_for_a_second_hr_user(demo, login_as):
    admin = Browser(login_as(['admin']).token)
    _limits(admin, rows=2)
    maker_login = login_as(['hr'])
    maker = Browser(maker_login.token)
    checker_login = login_as(['hr'])
    checker = Browser(checker_login.token)
    d1, d2 = _workdays(2)
    body = {'employeeId': demo['ram'], 'reason': 'card reader was down'}
    assert maker.post('/punch/manual', {**body, 'localDate': d1, 'time': '09:00', 'direction': 'in'}).status == 201
    assert maker.post('/punch/manual', {**body, 'localDate': d1, 'time': '18:00', 'direction': 'out'}).status == 201
    held = maker.post('/punch/manual', {**body, 'localDate': d2, 'time': '09:05', 'direction': 'in'})
    assert held.status == 202 and held.body['pending'] is True and held.body['duplicate'] is False
    assert held.body['message'].startswith('This punch would bring the attendance you entered by hand today to more than 2 rows')
    assert not PunchEvent.objects.filter(employee_id=demo['ram'], local_date=d2).exists()      # nothing changes yet
    statuses = sorted(AttendanceChangeRequest.objects.filter(requested_by_id=maker_login.user_id).values_list('status', flat=True))
    assert statuses == ['applied', 'applied', 'pending']

    inst = _instance(held.body['requestId'])
    mine = maker.post(f'/workflow/{inst}/approve', {})
    # The workflow's maker rule (register_makers, shared with HR's own actions) refuses before the handler would.
    assert mine.status == 403 and 'you made this request' in mine.body['error']
    ok = checker.post(f'/workflow/{inst}/approve', {})
    assert ok.status == 200 and ok.body['state'] == 'approved'
    p = PunchEvent.objects.get(employee_id=demo['ram'], local_date=d2)
    assert p.source == 'manual' and p.raw['enteredBy'] == maker_login.user_id and p.raw['approvedBy'] == checker_login.user_id
    r = AttendanceChangeRequest.objects.get(pk=held.body['requestId'])
    assert r.status == 'approved' and str(r.decided_by_id) == checker_login.user_id and r.result['punchId'] == str(p.id)
    a = AuditLog.objects.filter(table_name='punch_event', action='manual_punch', row_id=str(p.id)).get()
    assert str(a.actor_id) == checker_login.user_id and a.after['requestedBy'] == maker_login.user_id
    assert NotificationOutbox.objects.filter(user_id=maker_login.user_id, template='attendance_change_request.approved').exists()
    # The maker sees it in the list; a decided change cannot be withdrawn.
    listed = maker.get('/attendance-tools/change-requests', {'status': 'approved'}).body['requests']
    assert [(x['id'], x['mine'], x['rows'], x['punch']['localDate']) for x in listed] == [(r.id.__str__(), True, 1, d2)]
    assert maker.post(f"/attendance-tools/change-requests/{r.id}/cancel").status == 409


def test_an_upload_past_the_limits_waits_and_splitting_a_file_does_not_avoid_it(demo, login_as):
    admin = Browser(login_as(['admin']).token)
    _limits(admin, rows=3)
    maker_login = login_as(['hr'])
    maker = Browser(maker_login.token)
    checker = Browser(login_as(['hr']).token)
    days = _workdays(4)
    head = 'emp_code,date_ad,in_time,out_time,note\n'
    first = head + ''.join(f'E001,{d},09:00,18:00,offline\n' for d in days[:2])
    second = head + ''.join(f'E001,{d},09:00,18:00,offline\n' for d in days[2:])
    ok = maker.post('/attendance-tools/upload/import', {'csv': first, 'reason': 'device outage', 'filename': 'a.csv'})
    assert ok.status == 201 and ok.body['rows'] == 2
    held = maker.post('/attendance-tools/upload/import', {'csv': second, 'reason': 'device outage', 'filename': 'b.csv'})
    assert held.status == 202 and held.body['pending'] is True
    assert (held.body['rows'], held.body['employees'], held.body['days']) == (2, 1, 2)
    assert 'more than 3 rows' in held.body['message']
    assert AttendanceUpload.objects.filter(company_id=demo['company_id']).count() == 1
    assert not PunchEvent.objects.filter(employee_id=demo['sita'], local_date__in=days[2:]).exists()
    # The person withdraws it, or a second HR user approves it; here, approval imports the file as sent.
    ok2 = checker.post(f"/workflow/{_instance(held.body['requestId'])}/approve", {})
    assert ok2.status == 200 and ok2.body['state'] == 'approved'
    assert PunchEvent.objects.filter(employee_id=demo['sita'], local_date__in=days[2:]).count() == 4
    up = AttendanceUpload.objects.get(company_id=demo['company_id'], filename='b.csv')
    assert str(up.uploaded_by_id) == maker_login.user_id and up.rows_total == 2
    r = AttendanceChangeRequest.objects.get(pk=held.body['requestId'])
    assert r.status == 'approved' and r.result['uploadId'] == str(up.id)


def test_the_maker_withdraws_and_nobody_else_is_explained(demo, login_as):
    from hajiri.core.users import user_ids_with_role
    admin = Browser(login_as(['admin']).token)
    _limits(admin, rows=1)
    maker_login = login_as(['hr'])
    maker = Browser(maker_login.token)
    d1, d2 = _workdays(2)
    body = {'employeeId': demo['ram'], 'reason': 'card reader was down', 'time': '09:00', 'direction': 'in'}
    assert maker.post('/punch/manual', {**body, 'localDate': d1}).status == 201
    held = maker.post('/punch/manual', {**body, 'localDate': d2})
    assert held.status == 202
    rid = held.body['requestId']
    other = Browser(login_as(['hr']).token)
    assert other.post(f'/attendance-tools/change-requests/{rid}/cancel').status == 403
    assert maker.post(f'/attendance-tools/change-requests/{rid}/cancel').body == {'ok': True}
    assert AttendanceChangeRequest.objects.get(pk=rid).status == 'cancelled'
    assert WorkflowInstance.objects.get(object_type='attendance_change_request', object_id=rid).state == 'cancelled'

    # A company where nobody but the maker could approve: the refusal says what to do.
    lone_company = one("INSERT INTO company (name_en, code) VALUES ('Lone Co', 'LONE') RETURNING id")['id']
    emp = one("INSERT INTO employee (company_id, emp_code, name_en) VALUES (%s, 'L1', 'Lone Worker') RETURNING id",
              [lone_company])['id']
    lone_hr = Browser(login_as(['hr'], company_id=str(lone_company)).token)
    lone_admin = Browser(login_as(['admin'], company_id=str(lone_company)).token)
    p = lone_admin.get('/attendance-tools/policy').body['policy']
    assert lone_admin.put('/attendance-tools/policy', {**p, 'secondApproval': {**LIMITS, 'rows': 1}}).status == 200
    from hajiri.db.models import AppUser
    AppUser.objects.filter(company_id=lone_company, roles__contains=['admin']).update(status='disabled')
    assert len(user_ids_with_role(str(lone_company), 'hr')) == 1
    lone = {'employeeId': str(emp), 'reason': 'card reader was down', 'time': '09:00', 'direction': 'in'}
    assert lone_hr.post('/punch/manual', {**lone, 'localDate': d1}).status == 201
    refused = lone_hr.post('/punch/manual', {**lone, 'localDate': d2})
    assert refused.status == 409 and refused.body['error'].startswith('nobody else can approve this attendance change')
    assert not AttendanceChangeRequest.objects.filter(company_id=lone_company, status='pending').exists()
