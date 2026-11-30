"""LV-15: the company's weekly off rule and per-employee overrides by date (attendance/weekly_off_setup.py), as the
resolver (attendance/weekly_off.py) and the rest of the app read them."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.test import Client

from empora.attendance.weekly_off import weekly_off_days_of, weekly_offs
from empora.core.clock import npt_today
from empora.db.models import Employee, RecomputeQueue
from tests.support.sql import one
from tests.web.factories import bearer

W = '/api/v1/attendance/weekly-off'
# 2026-12-04 is a Friday, 05 a Saturday, 16 a Wednesday, 18 a Friday.
FRI, SAT = 5, 6


@pytest.fixture
def call(demo, login_as):
    def make(roles):
        client, headers = Client(), bearer(login_as(roles).token)

        def go(method, path, body=None, **query):
            url = f'{W}{path}'
            if method == 'get':
                return client.get(url, query, **headers)
            return getattr(client, method)(url, json.dumps(body or {}), content_type='application/json', **headers)
        return go
    return make


def _off(who, *days):
    got = weekly_offs([who], list(days))
    return {d for (_e, d), v in got.items() if v}


def test_before_any_rule_the_employee_record_decides_and_nothing_is_stored(call, demo):
    hr = call(['hr'])
    body = hr('get', '/company').json()
    assert body['seeded'] is False and body['rules'] == [] and body['current']['days'] == [SAT]
    assert one('SELECT count(*) AS n FROM company_weekly_off')['n'] == 0
    assert _off(demo['sita'], '2026-12-04', '2026-12-05') == {'2026-12-05'}


def test_a_company_change_applies_from_its_date_to_everyone_without_an_override(call, demo):
    hr = call(['hr'])
    r = hr('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [FRI, SAT], 'note': 'Six-day week ends'})
    assert r.status_code == 201, r.json()
    assert _off(demo['sita'], '2026-11-27', '2026-11-28') == {'2026-11-28'}              # before: Saturday only
    assert _off(demo['sita'], '2026-12-04', '2026-12-05') == {'2026-12-04', '2026-12-05'}
    assert _off(demo['ram'], '2026-12-04') == {'2026-12-04'}
    body = hr('get', '/company').json()
    assert [x['effectiveFrom'] for x in body['rules']] == ['2026-12-01', '2000-01-01'] and body['seeded'] is True
    # the same date again replaces the rule instead of adding one
    hr('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [SAT]})
    assert len(hr('get', '/company').json()['rules']) == 2
    assert _off(demo['sita'], '2026-12-04') == set()


def test_changing_one_persons_weekly_off_from_a_date_leaves_earlier_days_as_they_were(call, demo):
    hr = call(['hr'])
    r = hr('post', '/employees', {'employeeId': demo['sita'], 'effectiveFrom': '2026-12-15', 'days': [3], 'note': 'Wednesday'})
    assert r.status_code == 201, r.json()
    assert _off(demo['sita'], '2026-12-12', '2026-12-14') == {'2026-12-12'}              # before: Saturday
    assert _off(demo['sita'], '2026-12-16', '2026-12-18', '2026-12-19') == {'2026-12-16'}
    assert _off(demo['ram'], '2026-12-19') == {'2026-12-19'}                            # others unchanged
    # a later company change does not touch the override
    hr('post', '/company', {'effectiveFrom': '2027-01-01', 'days': [FRI, SAT]})
    assert _off(demo['sita'], '2027-01-01', '2027-01-06') == {'2027-01-06'}
    assert _off(demo['ram'], '2027-01-01') == {'2027-01-01'}


def test_people_whose_record_differs_keep_their_days_when_the_company_first_sets_a_rule(call, demo):
    Employee.objects.filter(pk=demo['ram']).update(weekly_off_days=[4, 6])               # Thursday and Saturday
    Employee.objects.filter(pk=demo['sita']).update(weekly_off_days=[6])
    hr = call(['hr'])
    before = {e: _off(demo[e], '2026-12-02', '2026-12-03', '2026-12-05') for e in ('sita', 'ram')}
    hr('post', '/company', {'effectiveFrom': '2027-06-01', 'days': [FRI]})
    after = {e: _off(demo[e], '2026-12-02', '2026-12-03', '2026-12-05') for e in ('sita', 'ram')}
    assert before == after == {'sita': {'2026-12-05'}, 'ram': {'2026-12-03', '2026-12-05'}}
    rows = hr('get', '/employees').json()['rows']
    assert len(rows) == 1                                                                 # only the one who differs


def test_the_record_follows_the_rule_in_force_today_and_a_recompute_is_queued(call, demo):
    hr = call(['hr'])
    since = (npt_today() - timedelta(days=3)).isoformat()
    r = hr('post', '/employees', {'employeeId': demo['sita'], 'effectiveFrom': since, 'days': [2]})
    assert r.json()['recomputeQueued'] >= 4
    assert list(Employee.objects.get(pk=demo['sita']).weekly_off_days) == [2]
    assert RecomputeQueue.objects.filter(employee_id=demo['sita'], reason='weekly_off_changed').exists()
    assert list(weekly_off_days_of([demo['sita']])[demo['sita']]) == [2]
    # a rule that has not started leaves the record alone
    hr('post', '/employees', {'employeeId': demo['sita'], 'effectiveFrom': (npt_today() + timedelta(days=30)).isoformat(), 'days': [1]})
    assert list(Employee.objects.get(pk=demo['sita']).weekly_off_days) == [2]


def test_editing_the_weekdays_on_the_employee_form_changes_them_from_today_once_rules_exist(call, demo, login_as):
    hr = call(['hr'])
    hr('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [SAT]})
    r = Client().patch(f"/api/v1/employees/{demo['sita']}", json.dumps({'weeklyOffDays': [5, 6]}), content_type='application/json',
                       **bearer(login_as(['hr']).token))
    assert r.status_code == 200, r.content
    today = npt_today().isoformat()
    row = one('SELECT days FROM employee_weekly_off WHERE employee_id = %s AND effective_from = %s', [demo['sita'], today])
    assert row['days'] == [5, 6]


def test_company_rule_history_cannot_be_deleted_but_a_future_rule_can(call, demo):
    hr = call(['hr'])
    hr('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [FRI, SAT]})
    hr('post', '/company', {'effectiveFrom': (npt_today() + timedelta(days=40)).isoformat(), 'days': [SAT]})
    rules = hr('get', '/company').json()['rules']
    future, started = rules[0], next(r for r in rules if r['effectiveFrom'] == '2026-12-01')
    assert hr('delete', f"/company/{started['id']}").status_code == 409
    assert hr('delete', f"/company/{future['id']}").status_code == 200


def test_import_download_and_filters(call, demo):
    hr = call(['hr'])
    sita, ram = (Employee.objects.get(pk=demo[k]).emp_code for k in ('sita', 'ram'))
    bad = hr('post', '/employees/import', {'rows': [{'empCode': sita, 'effectiveFrom': '2026-12-01', 'days': 'Sat, Wed'},
                                                     {'empCode': 'NOPE', 'effectiveFrom': '2026-12-01', 'days': 'Sat'},
                                                     {'empCode': ram, 'effectiveFrom': 'soon', 'days': 'Sat'}]})
    assert bad.status_code == 400 and [x['row'] for x in bad.json()['details']['rows']] == [2, 3]
    assert one('SELECT count(*) AS n FROM employee_weekly_off')['n'] == 0                 # all or nothing
    ok = hr('post', '/employees/import', {'rows': [{'empCode': sita, 'effectiveFrom': '2026-12-01', 'days': 'Sat, Wed', 'note': 'x'},
                                                   {'empCode': ram, 'effectiveFrom': '2026-12-01', 'days': [0, 6]}]})
    assert ok.status_code == 200 and ok.json()['imported'] == 2
    assert _off(demo['sita'], '2026-12-02') == {'2026-12-02'}
    csv_ = hr('get', '/employees', format='csv')
    text = csv_.content.decode('utf-8-sig')
    assert csv_.status_code == 200 and text.splitlines()[0].startswith('EID,Employee name,Branch,Department,Effective from')
    assert 'Wednesday, Saturday' in text
    by_branch = hr('get', '/employees', branchId=demo['branch_id']).json()['rows']
    assert len(by_branch) == 2
    history = hr('get', '/employees', history='true').json()['rows']
    assert len(history) == 2 and all(r['inForce'] for r in history)


def test_the_rules_are_for_hr_and_validated(call, demo):
    emp = call(['employee'])
    assert emp('get', '/company').status_code == 403 and emp('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [6]}).status_code == 403
    hr = call(['hr'])
    assert hr('post', '/company', {'effectiveFrom': '2026-12-01', 'days': [7]}).status_code == 400
    assert hr('post', '/company', {'effectiveFrom': 'x', 'days': [6]}).status_code == 400
    assert hr('post', '/employees', {'employeeId': '00000000-0000-7000-8000-00000000dead', 'effectiveFrom': '2026-12-01',
                                     'days': [6]}).status_code == 404
