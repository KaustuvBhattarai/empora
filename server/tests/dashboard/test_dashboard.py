"""Port of apps/api/test/dashboard.test.ts, the dashboard cases of security-authz.test.ts and roles-flows.test.ts,
and the Overview page (DashboardPage.tsx)."""
import re
from datetime import datetime, timezone

import pytest
from django.test import Client

from tests.support.sql import execute, one
from empora.core.errors import BadRequestError, ForbiddenError
from empora.dashboard import services as dash
from tests.core.punches import insert_punch
from tests.web.factories import sign_in


@pytest.fixture
def hr(login_as):
    return login_as(['hr'])


@pytest.fixture
def emp(login_as, demo):
    return login_as(['employee'], demo['sita'])


def client_for(login):
    c = Client()
    sign_in(c, login.email)
    return c


def test_executive_dashboard_has_at_most_6_tiles_a_trend_and_a_needs_attention_list(demo, hr, emp):
    execute("UPDATE device SET last_seen_at = now() - interval '10 minutes' WHERE id = %s", [demo['device_id']])
    r = dash.executive(hr.user)
    assert len(r['tiles']) <= 6
    assert next(t for t in r['tiles'] if t['key'] == 'headcount')['value'] == 2
    assert isinstance(r['trend'], list)
    assert any(n['kind'] == 'device_offline' for n in r['needsAttention'])
    assert r['lastPayrollRun'] is None
    with pytest.raises(ForbiddenError):
        dash.executive(emp.user)


def test_employee_home_shows_today_month_summary_balances_and_pending_requests(demo, hr, emp):
    r = dash.me(emp.user)
    assert r['today'] is None and r['unreadNotifications'] == 0 and r['pendingRequests'] == []
    assert 'HOME' in [b['code'] for b in r['leaveBalances']]
    assert re.fullmatch(r'\d{4}-\d{2}', r['month']['bs'])
    with pytest.raises(BadRequestError, match='not linked to an employee'):
        dash.me(hr.user)


def test_the_manager_dashboard_does_not_show_payroll_totals(demo, hr, login_as):
    ram_mgr = login_as(['manager'], demo['ram'])
    execute("""INSERT INTO payroll_period (company_id, bs_year, bs_month, start_ad, end_ad, days)
               VALUES (%s, 2083, 1, '2026-04-14', '2026-05-14', 31)""", [demo['company_id']])
    execute("""INSERT INTO payroll_run (company_id, period_id, run_type) SELECT %s, id, 'regular' FROM payroll_period
                WHERE company_id = %s AND bs_year = 2083 AND bs_month = 1""", [demo['company_id'], demo['company_id']])
    with pytest.raises(ForbiddenError):                  # the Overview is for HR and executives (SEC-A-27 note 6)
        dash.executive(ram_mgr.user)
    run = dash.executive(hr.user)['lastPayrollRun']
    assert run is not None and run['bs_month'] == 1 and run['headcount'] == 0 and run['net'] == '0'


def test_executive_reads_the_dashboard(demo, login_as):
    ex = login_as(['executive'])
    assert dash.executive(ex.user)['date']
    assert client_for(ex).get('/overview').status_code == 200


def test_tiles_count_todays_attendance_and_attention_lists_unmapped_punches(demo, hr):
    today = dash.npt_today().isoformat()
    from empora.attendance.service import recompute_day
    insert_punch(demo['sita'], today, '10:30')
    recompute_day(demo['sita'], today)
    insert_punch(None, today, '09:00', '42')
    r = dash.executive(hr.user, today)
    tiles = {t['key']: t['value'] for t in r['tiles']}
    assert tiles['present'] + tiles['absent'] >= 1
    assert tiles['late'] == 1
    assert {'kind': 'unmapped_punches', 'label': '1 punches from unknown PINs', 'count': 1} in r['needsAttention']


def test_arrivals_are_measured_against_the_shift_each_person_works(demo, hr, login_as):
    """05 §6.2 #25: with a morning and a day shift, each arrival is placed on its own shift's lane (start, grace,
    late count), not on the company's first shift."""
    from empora.attendance.service import recompute_day
    today = dash.npt_today().isoformat()
    morning = str(one("""INSERT INTO shift (company_id, code, name_en, start_time, end_time, grace_in_min)
                         VALUES (%s, 'MOR', 'Morning', '06:00', '14:00', 5) RETURNING id""", [demo['company_id']])['id'])
    execute("UPDATE employee SET weekly_off_days = '{}' WHERE company_id = %s", [demo['company_id']])
    execute('UPDATE shift_assignment SET shift_id = %s WHERE employee_id = %s', [morning, demo['ram']])
    insert_punch(demo['ram'], today, '06:20', '2')
    insert_punch(demo['sita'], today, '09:58', '1')
    recompute_day(demo['ram'], today)
    recompute_day(demo['sita'], today)
    a = dash.executive(hr.user, today)['arrivals']
    lanes = {x['code']: x for x in a['shifts']}
    assert [x['code'] for x in a['shifts']] == ['MOR', 'GEN']                      # in start-time order
    assert lanes['MOR'] | {} == {'id': morning, 'code': 'MOR', 'name': 'Morning', 'start': '06:00', 'end': '14:00',
                                 'graceMin': 5, 'expected': 1, 'arrived': 1, 'late': 1}
    assert (lanes['GEN']['start'], lanes['GEN']['graceMin'], lanes['GEN']['arrived'], lanes['GEN']['late']) == ('10:00', 15, 1, 0)
    by_name = {m['name']: m for m in a['marks']}
    assert by_name['Ram Thapa']['shiftId'] == morning and by_name['Ram Thapa']['lateMin'] > 0
    assert by_name['Sita Sharma']['shiftId'] == demo['shift_id'] and by_name['Sita Sharma']['lateMin'] == 0
    assert [m['name'] for m in a['marks']] == ['Ram Thapa', 'Sita Sharma']        # earliest first
    assert a['notIn'] == 0
    # The same people as Team today: a manager sees only the people they manage and themselves.
    ram_mgr = login_as(['manager'], demo['ram'])
    assert [m['name'] for m in dash.arrivals_today(ram_mgr.user, today)['marks']] == ['Ram Thapa']


def test_approvals_for_you_is_the_approvals_list_the_number_opens(demo, hr, login_as):
    from empora.workflow.service import inbox_for
    sita = login_as(['employee'], demo['sita'])
    execute("""INSERT INTO regularisation_request (employee_id, local_date, kind, reason, status, created_by)
               VALUES (%s, %s, 'wfh', 'delivery', 'pending', %s)""", [demo['sita'], dash.npt_today().isoformat(), sita.user.id])
    for who in (hr, login_as(['executive'])):
        d = dash.executive(who.user)
        assert d['approvalsForYou'] == len(inbox_for(who.user))


def test_arrivals_ribbon_geometry_follows_arrivals_ribbon_tsx():
    at = lambda hhmm: datetime.fromisoformat(f'2026-10-26T{hhmm}:00+05:45').astimezone(timezone.utc)  # noqa: E731
    team = [{'name_en': 'Sita', 'first_in': at('09:58'), 'late_min': 0}, {'name_en': 'Ram', 'first_in': at('10:20'), 'late_min': 5},
            {'name_en': 'Hari', 'first_in': None, 'late_min': None}]
    r = dash.arrivals_ribbon(team, '10:00', 15)
    # from = floor((min(540, 598, 620) - 10) / 30) * 30 = 510; to = ceil((max(660, ...) + 10) / 30) * 30 = 690
    assert r['hours'][0] == {'left': 0.0, 'label': '08:30'} and r['hours'][-1]['label'] == '11:30'
    assert r['shift_left'] == round(90 / 180 * 100, 3) and r['grace_width'] == round(15 / 180 * 100, 3)
    assert [m['late'] for m in r['marks']] == [False, True]
    assert r['marks'][1]['title'] == 'Ram, 10:20 (late)'
    assert r['height'] == 3 * 11 + 8


def test_home_pending_requests_are_newest_first_capped_at_20_and_balances_sum_own_ledger(demo, emp):
    from datetime import date, timedelta
    from decimal import Decimal

    from empora.db.models import LeaveLedger, LeaveRequest, LeaveType, OtRequest, RegularisationRequest
    from empora.devices import biometrics as bio
    sita, ram = demo['sita'], demo['ram']
    lt = LeaveType.objects.get(company_id=emp.user.company_id, code='HOME')
    t0 = datetime(2026, 9, 1, 4, 0, tzinfo=timezone.utc)
    LeaveRequest.objects.create(employee_id=sita, leave_type=lt, from_date=date(2026, 9, 10), to_date=date(2026, 9, 11),
                                days_requested=2, created_at=t0)
    RegularisationRequest.objects.create(employee_id=sita, local_date=date(2026, 9, 3), kind='missed_punch', reason='x',
                                         created_at=t0 + timedelta(hours=1))
    OtRequest.objects.create(employee_id=sita, local_date=date(2026, 9, 4), requested_min=90, created_at=t0 + timedelta(hours=2))
    OtRequest.objects.create(employee_id=sita, local_date=date(2026, 9, 5), requested_min=30, status='approved',
                             created_at=t0 + timedelta(hours=3))
    OtRequest.objects.create(employee_id=ram, local_date=date(2026, 9, 5), requested_min=30, created_at=t0)
    r = dash.me(emp.user)
    assert [(p['kind'], p['detail']) for p in r['pendingRequests']] == [
        ('ot', '2026-09-04 90 min'), ('regularisation', '2026-09-03 missed_punch'), ('leave', '2026-09-10 to 2026-09-11')]
    for i in range(25):
        OtRequest.objects.create(employee_id=sita, local_date=date(2026, 8, 1), requested_min=i + 1,
                                 created_at=t0 - timedelta(days=i + 1))
    assert len(dash.me(emp.user)['pendingRequests']) == 20

    # Balances add up the employee's own ledger only, as numeric(8,2) text.
    before = {b['code']: Decimal(b['balance']) for b in dash.me(emp.user)['leaveBalances']}
    LeaveLedger.objects.create(employee_id=sita, leave_type=lt, effective_date=date(2026, 9, 1), delta_days=Decimal('1.5'),
                               reason='adjustment')
    LeaveLedger.objects.create(employee_id=ram, leave_type=lt, effective_date=date(2026, 9, 1), delta_days=Decimal('9'),
                               reason='adjustment')
    after = {b['code']: b['balance'] for b in dash.me(emp.user)['leaveBalances']}
    assert Decimal(after['HOME']) == before['HOME'] + Decimal('1.5') and after['HOME'].endswith('.50')

    # The DSAR export lists every request, oldest first, with the same columns for every kind.
    reqs = bio.dsar(emp.user, {'employeeId': sita})['requests']
    assert [q['kind'] for q in reqs[-4:]] == ['leave', 'regularisation', 'overtime', 'overtime']
    assert reqs[-4]['from_date'] == '2026-09-10' and reqs[-4]['to_date'] == '2026-09-11'
    assert reqs[-3]['from_date'] == reqs[-3]['to_date'] == '2026-09-03'
    assert [q['created_at'] for q in reqs] == sorted(q['created_at'] for q in reqs)


def test_workforce_counts_people_movements_requests_and_job_status_as_rigos_hr_dashboard(demo, hr):
    from datetime import date, timedelta
    today = dash.npt_today()
    t = today.isoformat()
    execute("UPDATE employee SET gender = 'female', civil_status = 'single', join_date = %s, contract_end = %s, "
            "business_unit = 'Foods' WHERE id = %s",
            [today - timedelta(days=3), today + timedelta(days=10), demo['sita']])
    execute("UPDATE employee SET gender = 'male', civil_status = 'married', business_unit = 'Foods', join_date = '2020-01-01' "
            "WHERE id = %s", [demo['ram']])
    # The units tile counts the company's list of units (CH-3).
    execute("INSERT INTO business_unit (company_id, code, name_en) SELECT company_id, 'FOODS', 'Foods' FROM employee WHERE id = %s",
            [demo['ram']])
    w = dash.executive(hr.user, t)['workforce']
    assert w['org']['employees'] == 2 and w['org']['units'] == 1 and w['org']['branches'] >= 1
    assert w['gender'] == {'female': 1, 'male': 1, 'other': 0, 'unknown': 0}
    assert w['marital'] == {'single': 1, 'married': 1, 'divorced': 0, 'widow': 0, 'widower': 0, 'unknown': 0}
    assert w['last30']['hires'] == 1 and w['next30']['contractsExpiring'] == 1
    assert sum(j['count'] for j in w['jobStatus']) == 2
    # Rigo's ten words in Rigo's order (Grievance last), Empora's own kinds (with Rigo's Additional SSF and Children
    # education fee, PP-3 and PP-4) and Other before it.
    assert [r['label'] for r in w['requests']] == [
        'Leave', 'Allowance', 'Overtime', 'Time', 'Advance', 'Data change', 'Critical data change', 'Travel',
        'Travel settlement', 'Expense claim', 'Letter request', 'Additional SSF change', 'Children education fee', 'Other',
        'Grievance']
    for k in ('birthdays', 'anniversaries'):
        assert set(w[k]) == {'today', 'tomorrow', 'week', 'all', 'people'}
    assert set(w['events']) == {'scheduled', 'separationRequests'}
    assert isinstance(date.fromisoformat(t), date)


def test_pending_additional_ssf_and_education_fee_are_counted_by_type(demo, hr):
    # Rigo's dashboard counts pending "Additional SSF Change" and "Children Education Fee" requests (PP-3, PP-4).
    import uuid

    from django.db import transaction

    from empora.workflow.service import start_workflow
    with transaction.atomic():
        for kind in ('ssf_additional', 'education_fee', 'education_fee'):
            start_workflow(company_id=demo['company_id'], object_type=kind, object_id=str(uuid.uuid4()), employee_id=demo['sita'],
                           title='Request', body='Waiting')
    rows = {r['key']: r for r in dash.executive(hr.user, dash.npt_today().isoformat())['workforce']['requests']}
    assert rows['additionalSsf']['count'] == 1 and rows['additionalSsf']['label'] == 'Additional SSF change'
    assert rows['educationFee']['count'] == 2 and rows['educationFee']['label'] == 'Children education fee'


def test_workforce_job_status_puts_people_on_probation_first(demo, hr):
    from datetime import timedelta
    today = dash.npt_today()
    execute("UPDATE employee SET probation_end = %s, confirmed_on = NULL WHERE id = %s", [today + timedelta(days=20), demo['sita']])
    w = dash.executive(hr.user, today.isoformat())['workforce']
    assert w['jobStatus'][0] == {'key': 'probation', 'label': 'Probation', 'count': 1}


def test_daily_figures_count_each_days_in_late_absent_and_leave_for_the_overview(demo, hr, emp):
    """The Overview's trend lines and the leave in its ring of the day (dash.daily_figures): two weeks up to today,
    oldest first, counted as the tiles count today; a day without a computed day is all zeros, scheduled included."""
    from datetime import timedelta

    from empora.attendance.service import recompute_day
    today = dash.npt_today()
    one_ago, two_ago = (today - timedelta(days=1)).isoformat(), (today - timedelta(days=2)).isoformat()
    # Every day of the window is a working day: no weekly off and no holiday in it.
    execute("UPDATE employee SET weekly_off_days = '{}' WHERE company_id = %s", [demo['company_id']])
    execute('DELETE FROM holiday WHERE company_id = %s AND local_date BETWEEN %s AND %s',
            [demo['company_id'], today - timedelta(days=14), today])
    insert_punch(demo['sita'], one_ago, '10:40')                     # GEN starts 10:00 with 15 minutes' grace: late
    insert_punch(demo['sita'], one_ago, '18:00')
    recompute_day(demo['sita'], one_ago)
    recompute_day(demo['ram'], one_ago)                              # no punch on a working day: absent
    lt = one("SELECT id FROM leave_type WHERE company_id = %s AND code = 'HOME'", [demo['company_id']])
    execute("""INSERT INTO leave_request (employee_id, leave_type_id, from_date, to_date, days_requested, status, decided_at)
               VALUES (%s, %s, %s, %s, 1, 'approved', now())""", [demo['ram'], lt['id'], two_ago, two_ago])
    recompute_day(demo['ram'], two_ago)

    days = dash.daily_figures(hr.user, today.isoformat())
    assert [d['date'] for d in days] == [(today - timedelta(days=13 - i)).isoformat() for i in range(14)]
    by_date = {d['date']: d for d in days}
    assert by_date[one_ago] == {'date': one_ago, 'present': 1, 'late': 1, 'absent': 1, 'onLeave': 0, 'scheduled': 2}
    assert by_date[two_ago] == {'date': two_ago, 'present': 0, 'late': 0, 'absent': 0, 'onLeave': 1, 'scheduled': 1}
    assert by_date[today.isoformat()] == {'date': today.isoformat(), 'present': 0, 'late': 0, 'absent': 0, 'onLeave': 0,
                                          'scheduled': 0}
    # The same day's figures as the tiles (dash.executive counts them only for today).
    tiles = {t['key']: t['value'] for t in dash.executive(hr.user, one_ago)['tiles']}
    assert (tiles['present'], tiles['late'], tiles['absent']) == (1, 1, 1)
    with pytest.raises(ForbiddenError):                  # company-wide figures, as the rest of the Overview
        dash.daily_figures(emp.user)
