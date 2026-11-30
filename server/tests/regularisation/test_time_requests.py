"""Time requests with a check-in and a check-out on several days, HR's Assign Time and proxy filing (AT-6), and the
recorded punches on the approval card (SS-17), as RigoHR's Time Request and Assign Time screens work at HKU."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from empora.attendance.service import recompute_day
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError
from empora.db.models import ApprovalFlow
from empora.regularisation import services
from empora.workflow import service as wf
from tests.core.punches import insert_punch
from tests.regularisation.test_regularisation import npt, workday_ago
from tests.support.sql import execute, one, rows
from tests.web.factories import audit_actions


def _next(d: str, n: int = 1) -> str:
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def _line(d, inn=None, out=None, **kw):
    return {'localDate': d, 'inTime': inn, 'outTime': out, 'inNote': kw.pop('inNote', 'forgot' if inn else None),
            'outNote': kw.pop('outNote', 'forgot' if out else None), **kw}


def _punches(employee_id, source='regularisation'):
    return rows("""SELECT local_date::text AS d, to_char(punched_at AT TIME ZONE 'Asia/Kathmandu', 'HH24:MI') AS t, direction, raw
                     FROM punch_event WHERE employee_id = %s AND source = %s ORDER BY punched_at""", [employee_id, source])


def _approve(login, request_id, reason=None):
    inst = one('SELECT workflow_instance_id FROM regularisation_request WHERE id = %s', [request_id])['workflow_instance_id']
    return wf.decide(login.user, str(inst), 'approve', reason=reason)


@pytest.fixture
def two_levels(demo):
    """Hulas's chain for time requests: the line manager (L1), then HR (L2)."""
    return ApprovalFlow.objects.create(company_id=demo['company_id'], object_type='regularisation_request', name='Time',
                                       steps=[{'role': 'manager'}, {'kind': 'role', 'role': 'hr'}])


# ---------------------------------------------------------------- one request, both times (B3)

def test_one_request_with_a_check_in_and_a_check_out_makes_two_punches_on_approval(demo, reg):
    d = workday_ago(2)
    out = services.create_request(reg['sita'].user, {'lines': [_line(d, '09:20', '17:40')], 'reason': 'device was down'})
    assert out['status'] == 'pending'
    rr = one('SELECT kind, initiated_by, punch_time, reason, local_date::text AS d FROM regularisation_request WHERE id = %s',
             [out['id']])
    assert rr == {'kind': 'missed_punch', 'initiated_by': 'self', 'punch_time': None, 'reason': 'device was down', 'd': d}
    _approve(reg['ram'], out['id'])
    assert [(p['d'], p['t'], p['direction']) for p in _punches(demo['sita'])] == [(d, '09:20', 'in'), (d, '17:40', 'out')]
    line = one('SELECT in_punch_id, out_punch_id FROM regularisation_line WHERE request_id = %s', [out['id']])
    assert line['in_punch_id'] and line['out_punch_id']
    day = recompute_day(demo['sita'], d).day
    assert day.status == 'Present'


def test_the_check_in_and_the_check_out_of_a_day_can_wait_in_two_requests_but_not_twice(demo, reg):
    d = workday_ago(2)
    services.create_request(reg['sita'].user, {'localDate': d, 'kind': 'missed_punch', 'punchTime': npt(d, '09:30'),
                                               'punchDirection': 'in', 'reason': 'forgot'})
    # B3: the missing check-out of the same day is no longer refused while the check-in waits.
    assert services.create_request(reg['sita'].user, {'lines': [_line(d, out='18:00')]})['status'] == 'pending'
    with pytest.raises(ConflictError, match='a request waiting for approval already gives the check-in for'):
        services.create_request(reg['sita'].user, {'lines': [_line(d, '09:00', '18:00')]})
    with pytest.raises(ConflictError, match='already gives the check-out'):
        services.create_request(reg['sita'].user, {'localDate': d, 'kind': 'missed_punch', 'punchTime': npt(d, '18:05'),
                                                   'punchDirection': 'out', 'reason': 'forgot'})


def test_line_rules(demo, reg):
    d = workday_ago(2)

    def bad(lines, match, **kw):
        with pytest.raises(BadRequestError, match=match):
            services.create_request(reg['sita'].user, {'lines': lines, **kw})
    bad([_line(d, '18:00', '09:00')], 'must be after the check-in; switch on Next day')
    bad([_line(d)], 'give a check-in or a check-out time for')
    bad([_line(d, '09:00'), _line(d, out='18:00')], 'is in the request twice')
    bad([_line(d, '09:00', inNote='')], 'give a note for the check-in on')
    bad([_line(d, out='18:00', outNote=' ')], 'give a note for the check-out on')
    bad([_line(_next(services.npt_today()), '09:00')], 'cannot regularise a future date')
    # A reason for the whole request stands in for the notes.
    assert services.create_request(reg['sita'].user, {'lines': [_line(d, '09:00', inNote=None)],
                                                      'reason': 'device down'})['status'] == 'pending'


def test_a_night_shift_check_out_on_the_next_day(demo, reg):
    d = workday_ago(3)
    out = services.create_request(reg['sita'].user, {'lines': [_line(d, '18:00', '06:00', outNextDay=True)]})
    _approve(reg['ram'], out['id'])
    assert [(p['d'], p['t'], p['direction']) for p in _punches(demo['sita'])] == [(d, '18:00', 'in'), (_next(d), '06:00', 'out')]
    row = services.list_requests(reg['hr'].user, {'employeeId': demo['sita']})[0]
    assert row['lines'][0]['out_next_day'] is True and row['initiated_by'] == 'self'


def test_the_device_record_is_kept_with_each_day(demo, reg):
    d = workday_ago(2)
    insert_punch(demo['sita'], d, '09:42')
    recompute_day(demo['sita'], d)
    out = services.create_request(reg['sita'].user, {'lines': [_line(d, out='18:00')]})
    line = one("""SELECT to_char(device_in AT TIME ZONE 'Asia/Kathmandu', 'HH24:MI') AS device_in, device_out
                    FROM regularisation_line WHERE request_id = %s""", [out['id']])
    assert line == {'device_in': '09:42', 'device_out': None}


def test_the_monthly_cap_counts_each_day_of_a_time_request(demo, reg):
    execute("""UPDATE company_setting SET value = value || '{"regularisationMonthlyCap": 2}'
                WHERE company_id = %s AND key = 'attendance.policy'""", [demo['company_id']])
    days = sorted({workday_ago(i) for i in range(1, 4)})
    same_month = [x for x in days if x[:7] == days[-1][:7]]
    if len(same_month) < 3:
        pytest.skip('needs three working days in one month')
    with pytest.raises(BadRequestError, match='monthly limit of 2 corrections reached'):
        services.create_request(reg['sita'].user, {'lines': [_line(x, '09:00') for x in same_month]})
    assert services.create_request(reg['sita'].user, {'lines': [_line(x, '09:00') for x in same_month[:2]]})['status'] == 'pending'


# ---------------------------------------------------------------- HR's Assign Time and the proxy (B4)

def test_an_assignment_covering_three_days_writes_every_punch_at_once_and_lists_them_as_admin(demo, reg):
    days = [workday_ago(4), workday_ago(3), workday_ago(2)]
    code, out = services.assign_time(reg['hr'].user, {'employeeId': demo['sita'],
                                                      'lines': [_line(x, '09:30', '17:30') for x in days]})
    assert (code, out['status']) == (201, 'approved')
    rr = one('SELECT status, initiated_by, workflow_instance_id, created_by, decided_at FROM regularisation_request WHERE id = %s',
             [out['id']])
    assert (rr['status'], rr['initiated_by'], rr['workflow_instance_id']) == ('approved', 'admin', None)
    assert str(rr['created_by']) == reg['hr'].user_id and rr['decided_at'] is not None
    ps = _punches(demo['sita'])
    assert [(p['d'], p['t']) for p in ps] == [(x, t) for x in days for t in ('09:30', '17:30')]
    assert ps[0]['raw'] == {'requestId': out['id'], 'assignedBy': reg['hr'].user_id}
    assert audit_actions(out['id']) == ['assign']
    for x in days:
        assert one('SELECT status FROM attendance_day WHERE employee_id = %s AND local_date = %s ORDER BY version DESC LIMIT 1',
                   [demo['sita'], x])['status'] == 'Present'
    # Listed with "Admin", one line a day; nothing waits in anyone's inbox.
    page = services.request_page(reg['hr'].user, {'stage': 'approved', 'initiatedBy': 'admin'})
    assert page['total'] == 1
    r = page['requests'][0]
    assert r['stage'] == 'approved' and r['initiated_by'] == 'admin' and r['created_by_name']
    assert [x['local_date'] for x in r['lines']] == days
    assert not [i for i in wf.inbox_for(reg['ram'].user) if i['objectType'] == 'regularisation_request']


def test_assign_time_is_hr_only_and_never_for_ones_own_attendance(demo, reg, login_as):
    d = workday_ago(2)
    with pytest.raises(ForbiddenError, match='requires role'):
        services.assign_time(reg['ram'].user, {'employeeId': demo['sita'], 'lines': [_line(d, '09:00')]})
    from empora.db.models import Company
    from tests.web.factories import make_employee
    me = make_employee(Company.objects.get(pk=demo['company_id']))
    hr_me = login_as(['hr'], str(me.id))
    with pytest.raises(ForbiddenError, match='someone else must add punches to your own attendance'):
        services.assign_time(hr_me.user, {'employeeId': str(me.id), 'lines': [_line(d, '09:00')]})


def test_a_locked_day_is_refused_line_by_line(demo, reg):
    days = [workday_ago(4), workday_ago(3), workday_ago(2)]
    for x in days[:2]:
        recompute_day(demo['sita'], x)
        execute('UPDATE attendance_day SET locked_at = now() WHERE employee_id = %s AND local_date = %s', [demo['sita'], x])
    with pytest.raises(ConflictError) as e:
        services.assign_time(reg['hr'].user, {'employeeId': demo['sita'], 'lines': [_line(x, '08:00') for x in days]})
    assert e.value.details == {'lockedDates': days[:2]}
    assert 'are locked by payroll' in e.value.message
    assert one('SELECT count(*) AS n FROM regularisation_request WHERE employee_id = %s', [demo['sita']])['n'] == 0
    assert services.assign_time(reg['hr'].user, {'employeeId': demo['sita'], 'lines': [_line(days[2], '08:00')]})[0] == 201


def test_a_proxy_request_waits_for_level_one_and_then_level_two(demo, reg, two_levels):
    d = workday_ago(2)
    # HR's "Send for approval instead": filed for Sita, it follows her chain (B4: no longer half-approved by HR).
    out = services.create_request(reg['hr'].user, {'employeeId': demo['sita'], 'lines': [_line(d, '09:00', '18:00')]})
    assert out['status'] == 'pending'
    assert one('SELECT initiated_by FROM regularisation_request WHERE id = %s', [out['id']])['initiated_by'] == 'manager'
    assert services.request_page(reg['hr'].user, {'stage': 'request'})['total'] == 1
    assert _approve(reg['ram'], out['id']) == 'pending'                     # L1, the line manager
    assert services.request_page(reg['hr'].user, {'stage': 'request'})['total'] == 0
    pending = services.request_page(reg['hr'].user, {'stage': 'pending'})
    assert pending['total'] == 1 and pending['requests'][0]['step'] == 1 and pending['requests'][0]['total_steps'] == 2
    assert _punches(demo['sita']) == []
    assert _approve(reg['hr'], out['id']) == 'approved'                     # L2, HR
    assert len(_punches(demo['sita'])) == 2


def test_the_old_on_behalf_body_is_a_proxy_too(demo, reg):
    d = workday_ago(2)
    out = services.create_request(reg['hr'].user, {'employeeId': demo['sita'], 'localDate': d, 'kind': 'missed_punch',
                                                   'punchTime': npt(d, '10:00'), 'punchDirection': 'in', 'reason': 'device'})
    assert out['status'] == 'pending'
    assert one('SELECT initiated_by FROM regularisation_request WHERE id = %s', [out['id']])['initiated_by'] == 'manager'


def test_an_assignment_past_the_days_limits_waits_for_a_second_hr_user(demo, reg, login_as):
    from empora.attendance_tools.services import default_extras, save_extras_policy
    save_extras_policy(demo['company_id'], {**default_extras(), 'secondApproval': {'enabled': True, 'rows': 3,
                                                                                    'employees': 10, 'days': 5}},
                       reg['hr'].user_id)
    hr2 = login_as(['hr'])
    days = [workday_ago(3), workday_ago(2)]
    code, out = services.assign_time(reg['hr'].user, {'employeeId': demo['sita'],
                                                      'lines': [_line(x, '08:00', '17:00') for x in days]})
    assert code == 202 and out['pending'] is True and 'This time assignment' in out['message']
    assert _punches(demo['sita']) == []
    assert one('SELECT count(*) AS n FROM regularisation_request WHERE employee_id = %s', [demo['sita']])['n'] == 0
    inst = wf.instance_for_object('attendance_change_request', out['requestId'])
    card = wf.summarise(inst)
    assert card['kind'] == 'time_request' and card['from'] == days[0] and card['to'] == days[1]
    assert card['employeeName'] == 'Sita Sharma' and len(card['lines']) == 2
    with pytest.raises(ForbiddenError):
        wf.decide(reg['hr'].user, inst['id'], 'approve')
    assert wf.decide(hr2.user, inst['id'], 'approve') == 'approved'
    rr = one("SELECT id, status, initiated_by, created_by FROM regularisation_request WHERE employee_id = %s", [demo['sita']])
    assert (rr['status'], rr['initiated_by'], str(rr['created_by'])) == ('approved', 'admin', reg['hr'].user_id)
    ps = _punches(demo['sita'])
    assert len(ps) == 4 and ps[0]['raw']['approvedBy'] == hr2.user_id and ps[0]['raw']['assignedBy'] == reg['hr'].user_id


# ---------------------------------------------------------------- the Time Requests list

def test_time_requests_list_filters_and_csv(demo, reg):
    d = workday_ago(2)
    mine = services.create_request(reg['sita'].user, {'lines': [_line(d, '09:20', '17:40')]})
    services.create_request(reg['sita'].user, {'localDate': d, 'kind': 'wfh', 'reason': 'worked from home'})
    services.assign_time(reg['hr'].user, {'employeeId': demo['ram'], 'lines': [_line(d, '08:00'), _line(workday_ago(3), '08:00')]})
    hr = reg['hr'].user
    assert services.request_page(hr, {'stage': 'all'})['total'] == 3
    assert services.request_page(hr, {'stage': 'all', 'kind': 'missed_punch'})['total'] == 2
    assert services.request_page(hr, {'stage': 'all', 'initiatedBy': 'self'})['total'] == 2
    today = services.npt_today()
    assert services.request_page(hr, {'stage': 'all', 'requestedFrom': today, 'requestedTo': today})['total'] == 3
    assert services.request_page(hr, {'stage': 'all', 'requestedTo': _next(today, -1)})['total'] == 0
    # A multi-day request is found by any of its days.
    assert services.request_page(hr, {'stage': 'all', 'from': workday_ago(3), 'to': workday_ago(3)})['total'] == 1
    page = services.request_page(hr, {'stage': 'request', 'page': '1', 'pageSize': '1'})
    assert (page['total'], page['pageSize'], len(page['requests'])) == (2, 1, 1)
    row = next(r for r in services.request_page(hr, {'stage': 'request'})['requests'] if str(r['id']) == mine['id'])
    assert row['stage'] == 'request' and row['step'] == 0 and row['total_steps'] == 1
    res = services.requests_csv(hr, {'stage': 'all', 'kind': 'missed_punch'})
    text = res.content.decode('utf-8-sig')
    head, *body = [x for x in text.splitlines() if x]
    assert head.startswith('Employee name,EID,Request on,Branch,Department,Requested for (BS),Requested for (AD),Initiated By,'
                           'Device in,Requested in,Device out,Requested out')
    assert len(body) == 3                                                   # a row a day
    assert any(',Admin,' in x for x in body) and any(',09:20,' in x and ',17:40,' in x and ',Self,' in x for x in body)


# ---------------------------------------------------------------- the approval card shows what was recorded (SS-17)

def test_the_approval_card_shows_the_days_recorded_punches(demo, reg, login_as):
    d = workday_ago(2)
    insert_punch(demo['sita'], d, '09:12')
    recompute_day(demo['sita'], d)
    out = services.create_request(reg['sita'].user, {'lines': [_line(d, '09:00', '18:00', inNote='client visit')]})
    item = next(i for i in wf.inbox_for(reg['ram'].user) if i['objectId'] == out['id'])
    s = item['summary']
    assert s['lines'][0]['inNote'] == 'client visit' and s['to_date'] == d and s['initiatedBy'] == 'self'
    rec = s['recorded'][0]
    assert rec['localDate'] == d and rec['status'] == 'Incomplete'
    assert [(p['source'], p['sourceLabel']) for p in rec['punches']] == [('zkteco', 'terminal')]
    # Someone outside the approval scope sees neither the card nor the request.
    from empora.db.models import Company
    from tests.web.factories import make_employee
    other = login_as(['manager'], str(make_employee(Company.objects.get(pk=demo['company_id'])).id))
    assert not [i for i in wf.inbox_for(other.user) if i['objectId'] == out['id']]
    from empora.core.errors import NotFoundError
    with pytest.raises(NotFoundError):
        wf.detail(other.user, item['instanceId'])


def test_the_forms_read_the_device_record_only_for_people_in_scope(demo, reg, login_as):
    d = workday_ago(2)
    insert_punch(demo['sita'], d, '09:12')
    recompute_day(demo['sita'], d)
    for who in ('sita', 'ram', 'hr'):                                       # herself, her manager, HR
        out = services.recorded_for(reg[who].user, {'employeeId': demo['sita'], 'from': d})
        assert [(x['localDate'], len(x['punches'])) for x in out['days']] == [(d, 1)]
    assert services.recorded_for(reg['sita'].user, {'from': d})['days'][0]['punches'][0]['sourceLabel'] == 'terminal'
    from empora.db.models import Company
    from tests.web.factories import make_employee
    other = login_as(['employee'], str(make_employee(Company.objects.get(pk=demo['company_id'])).id))
    with pytest.raises(ForbiddenError):
        services.recorded_for(other.user, {'employeeId': demo['sita'], 'from': d})
    with pytest.raises(BadRequestError, match='at most 31 days'):
        services.recorded_for(reg['hr'].user, {'employeeId': demo['sita'], 'from': workday_ago(40), 'to': d})
