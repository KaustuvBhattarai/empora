"""The Auto OT Rule per employee (AT-23): the person's own overtime threshold, rounding, caps and multiplier over the
company's attendance policy, read when the day is calculated. Others keep the company rule."""
from __future__ import annotations

import pytest

from empora.attendance.service import with_employee_ot
from empora.attendance_tools.services import extras_policy, save_extras_policy
from empora.db.models import OtSlip
from engines.attendance import DEFAULT_POLICY
from tests.punch.api import get, post, put
from tests.support.sql import execute

DAY = '2026-09-21'                  # a Monday: a working day for the demo shift GEN 10:00-18:00


@pytest.fixture
def s(demo, login_as):
    company = demo['company_id']
    p = extras_policy(company)
    save_extras_policy(company, {**p, 'secondApproval': {**p['secondApproval'], 'enabled': False}}, None)
    hr = login_as(['hr']).token
    execute('UPDATE employee SET ot_eligible = true WHERE company_id = %s', [company])
    r = get(hr, '/settings')
    value = next(x['value'] for x in r.body['settings'] if x['key'] == 'attendance.policy')
    assert put(hr, '/settings/attendance.policy', {**value, 'requirePreapproval': False}).status == 200
    return {'hr': hr}


def work(hr, emp, out='18:45'):
    for t, direction in (('10:00', 'in'), (out, 'out')):
        r = post(hr, '/punch/manual', {'employeeId': emp, 'localDate': DAY, 'time': t, 'direction': direction, 'reason': 'test data'})
        assert r.status == 201, r.body


def detected(emp):
    return OtSlip.objects.filter(employee_id=emp, local_date=DAY).values_list('detected_min', flat=True).first()


def test_own_threshold_gives_no_slip_and_others_keep_the_company_rule(demo, s):
    hr = s['hr']
    r = put(hr, f"/attendance-tools/rules/{demo['ram']}", {'otPolicy': {'otMinThresholdMin': 60}})
    assert r.status == 200, r.body
    assert r.body['row']['rule']['otPolicy'] == {'otMinThresholdMin': 60}
    work(hr, demo['ram'])
    work(hr, demo['sita'])
    assert detected(demo['sita']) == 45                  # the company rule: 30 minutes, rounded down to 15
    assert detected(demo['ram']) is None                 # 45 minutes is under his own 60


def test_own_multiplier_and_cap_and_back_to_the_company(demo, s):
    hr = s['hr']
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'otPolicy': {'otCapDayMin': 30, 'multiplier': 2}}).status == 200
    work(hr, demo['ram'], '19:00')
    slip = OtSlip.objects.get(employee_id=demo['ram'], local_date=DAY)
    assert slip.detected_min == 30 and str(slip.multiplier) == '2.000'

    # Statutory limits: never above 4 hours a day, never below 1.5 times.
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'otPolicy': {'otCapDayMin': 300}}).status == 400
    assert put(hr, f"/attendance-tools/rules/{demo['ram']}", {'otPolicy': {'multiplier': 1.2}}).status == 400
    # An empty rule is the company's.
    r = put(hr, f"/attendance-tools/rules/{demo['ram']}", {'otPolicy': {}})
    assert r.status == 200 and r.body['row']['rule']['otPolicy'] is None


def test_merge_keeps_the_company_values_it_does_not_set():
    p = with_employee_ot(DEFAULT_POLICY, {'otRoundingMin': 30, 'otCapWeekMin': 5000})
    assert p.ot.rounding_min == 30 and p.ot.min_threshold_min == DEFAULT_POLICY.ot.min_threshold_min
    assert p.ot.cap_week_min == 1440                     # never above the statutory 24 hours a week
    assert with_employee_ot(DEFAULT_POLICY, None) is DEFAULT_POLICY
