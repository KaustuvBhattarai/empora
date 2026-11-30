"""/api/v1/dashboard/executive and /me as the React Overview (DashboardPage.jsx) and Home (HomePage.jsx) pages call
them through client.js (the session cookie, no CSRF token), compared key by key with dashboard/routes.ts at 65a9079."""
import re
from datetime import timedelta

import pytest
from django.test import Client

from empora.attendance.service import recompute_day
from empora.core.clock import npt_today
from empora.dashboard.services import NOT_SCHEDULED
from empora.db.models import AttendanceDay, Company, Employee
from tests.core.punches import insert_punch
from tests.support.sql import execute
from tests.web.factories import make_user, sign_in

ISO_Z = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$')


def browser(user):
    c = Client(enforce_csrf_checks=True)
    sign_in(c, user)
    return c


def latest_working_day(employee_id):
    """The latest day before today on which the employee was scheduled to work.

    The trend reports null for a day nobody was scheduled (a weekly off or a holiday), so the test cannot assume that
    yesterday was a working day."""
    for back in range(1, 15):
        day = (npt_today() - timedelta(days=back)).isoformat()
        recompute_day(employee_id, day)
        status = (AttendanceDay.objects.filter(employee_id=employee_id, local_date=day)
                  .order_by('-version').values_list('status', flat=True).first())
        if status not in NOT_SCHEDULED:
            return day
    raise AssertionError('no working day in the last two weeks')


@pytest.fixture
def company(demo):
    return Company.objects.get(pk=demo['company_id'])


def test_overview_page_reads_every_field_of_the_executive_dashboard(demo, company):
    worked = latest_working_day(demo['sita'])
    insert_punch(demo['sita'], worked, '10:00', '1')
    insert_punch(demo['sita'], worked, '18:00', '1')
    recompute_day(demo['sita'], worked)
    execute("UPDATE device SET last_seen_at = NULL WHERE id = %s", [demo['device_id']])
    c = browser(make_user(company, roles=['hr']))
    r = c.get('/api/v1/dashboard/executive')
    assert r.status_code == 200
    b = r.json()
    assert set(b) == {'date', 'tiles', 'trend', 'needsAttention', 'otMinutesThisMonth', 'lastPayrollRun', 'approvalsForYou',
                      'arrivals', 'workforce', 'daily'}
    assert b['date'] == npt_today().isoformat()
    assert isinstance(b['approvalsForYou'], int) and set(b['arrivals']) == {'shifts', 'marks', 'notIn'}
    assert [t['key'] for t in b['tiles']] == ['headcount', 'present', 'late', 'absent', 'pendingApprovals', 'exceptions']
    assert all(set(t) == {'key', 'label', 'value'} and isinstance(t['value'], int) for t in b['tiles'])
    point = next(p for p in b['trend'] if p['date'] == worked)
    assert set(point) == {'date', 'presentPct'} and isinstance(point['presentPct'], float)
    off = next(n for n in b['needsAttention'] if n['kind'] == 'device_offline')
    assert set(off) == {'kind', 'label', 'since'} and off['since'] is None   # never seen: null, as the TS row
    assert isinstance(b['otMinutesThisMonth'], int)
    w = b['workforce']
    assert set(w) == {'org', 'gender', 'marital', 'last30', 'next30', 'jobStatus', 'requests', 'birthdays', 'anniversaries', 'events'}
    assert set(w['org']) == {'employees', 'branches', 'departments', 'units'}
    # A request row names the approval kinds it counts; a job status slice that is a worker category carries its id
    # (CH-21: the lists they open).
    assert all(set(r) == {'key', 'label', 'count', 'kinds'} for r in w['requests'])
    assert all(set(r) in ({'key', 'label', 'count'}, {'key', 'label', 'count', 'categoryId'}) for r in w['jobStatus'])
    assert all(set(p) == {'employeeId', 'name', 'designation', 'date', 'bsLabel', 'daysAway', 'years'} for p in w['anniversaries']['people'])
    # The Overview's trend lines and ring of the day: two weeks up to today, oldest first, whole numbers only.
    assert [p['date'] for p in b['daily']][-1] == b['date'] and len(b['daily']) == 14
    assert all(set(p) == {'date', 'present', 'late', 'absent', 'onLeave', 'scheduled'} for p in b['daily'])
    assert all(isinstance(p[k], int) for p in b['daily'] for k in ('present', 'late', 'absent', 'onLeave', 'scheduled'))
    assert next(p for p in b['daily'] if p['date'] == worked)['present'] == 1


def test_home_page_reads_every_field_of_the_employee_home(demo, company):
    today = npt_today().isoformat()
    user = make_user(company, roles=['employee'], employee=Employee.objects.get(pk=demo['sita']))
    execute("""INSERT INTO regularisation_request (employee_id, local_date, kind, reason, status, created_by)
               VALUES (%s, %s, 'wfh', 'delivery', 'pending', %s)""", [demo['sita'], today, user.id])
    c = browser(user)
    r = c.get('/api/v1/dashboard/me')
    assert r.status_code == 200
    b = r.json()
    assert set(b) == {'date', 'today', 'month', 'leaveBalances', 'unreadNotifications', 'pendingRequests', 'workFromHome'}
    assert b['date'] == today
    m = b['month']
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', m['from']) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', m['to'])
    assert isinstance(m['byStatus'], dict) and isinstance(m['lateMin'], int) and isinstance(m['otMin'], int)
    assert re.fullmatch(r'-?\d+\.\d{2}', b['leaveBalances'][0]['balance'])           # numeric(8,2)::text
    req = b['pendingRequests'][0]
    assert set(req) == {'kind', 'id', 'created_at', 'detail'}
    assert req['kind'] == 'regularisation' and req['detail'] == f'{today} wfh' and ISO_Z.match(req['created_at'])
    assert isinstance(b['unreadNotifications'], int)
    assert set(b['workFromHome']) == {'allowed', 'approvedToday'}
