"""LV-7: holiday groups (a holiday for some branches or people only) and festivals of several days entered once."""
from __future__ import annotations

import json
from datetime import date

import pytest
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import Client

from empora.db.models import Branch, EmployeeAssignment
from empora.shifts.holiday_rules import holiday_dates
from tests.support.sql import one
from tests.web.factories import bearer

DAY = '2026-12-14'


@pytest.fixture
def call(demo, login_as):
    def make(roles):
        client, headers = Client(), bearer(login_as(roles).token)

        def go(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return client.get(url, query, **headers)
            return getattr(client, method)(url, json.dumps(body or {}), content_type='application/json', **headers)
        return go
    return make


@pytest.fixture
def factory(demo):
    """A second branch with Ram placed in it (Sita stays at the head office)."""
    b = Branch.objects.create(company_id=demo['company_id'], code='FAC', name_en='Factory')
    EmployeeAssignment.objects.filter(employee_id=demo['ram']).update(branch=b)
    return b


def _is_off(demo, who, lo, hi=None):
    return holiday_dates(demo['company_id'], {'id': demo[who], 'gender': 'female' if who == 'sita' else 'male'}, lo, hi or lo)


def _group(hr, factory, name='Factory group'):
    r = hr('post', '/holiday-groups', {'name': name, 'branchIds': [str(factory.pk)]})
    assert r.status_code == 201, r.json()
    return r.json()['id']


def test_a_holiday_for_the_factory_group_is_a_holiday_only_for_people_placed_there(call, demo, factory):
    hr = call(['hr'])
    gid = _group(hr, factory)
    made = hr('post', '/holidays', {'localDate': DAY, 'nameEn': 'Factory day', 'groupId': gid})
    assert made.status_code == 201, made.json()
    assert _is_off(demo, 'ram', DAY) == {DAY}
    assert _is_off(demo, 'sita', DAY) == set()          # expected at work
    listed = next(h for h in hr('get', '/holidays', **{'from': DAY, 'to': DAY}).json()['holidays'])
    assert listed['group']['name'] == 'Factory group' and listed['series_days'] == 1


def test_someone_transferred_into_the_factory_gets_its_holidays_from_the_transfer_date(call, demo, factory):
    hr = call(['hr'])
    EmployeeAssignment.objects.filter(employee_id=demo['ram']).update(branch=demo['branch_id'])
    gid = _group(hr, factory)
    assert hr('post', '/holidays', {'localDate': '2026-12-10', 'to': '2026-12-20', 'nameEn': 'Factory break', 'groupId': gid}).status_code == 201
    keep = EmployeeAssignment.objects.filter(employee_id=demo['ram']).values('employee_id', 'valid', 'employment_type',
                                                                               'manager_id', 'org_unit_id').get()
    EmployeeAssignment.objects.filter(employee_id=demo['ram']).update(valid=DateRange(keep['valid'].lower, date(2026, 12, 15), '[)'))
    EmployeeAssignment.objects.create(employee_id=keep['employee_id'], employment_type=keep['employment_type'],
                                      manager_id=keep['manager_id'], org_unit_id=keep['org_unit_id'], branch=factory,
                                      valid=DateRange(date(2026, 12, 15), None, '[)'))
    got = _is_off(demo, 'ram', '2026-12-10', '2026-12-20')
    assert got == {f'2026-12-{d}' for d in range(15, 21)}


def test_a_festival_entered_once_gives_one_item_and_three_holiday_days(call, demo):
    hr = call(['hr'])
    made = hr('post', '/holidays', {'localDate': '2026-12-14', 'to': '2026-12-16', 'nameEn': 'Big festival'})
    assert made.status_code == 201, made.json()
    assert made.json()['days'] == 3 and len(made.json()['ids']) == 3
    rows = hr('get', '/holidays', **{'from': '2026-12-14', 'to': '2026-12-16'}).json()['holidays']
    assert len(rows) == 3 and len({r['series_id'] for r in rows}) == 1 and {r['series_days'] for r in rows} == {3}
    assert _is_off(demo, 'sita', '2026-12-14', '2026-12-16') == {'2026-12-14', '2026-12-15', '2026-12-16'}
    # cancel one day, then the whole series
    assert hr('delete', f"/holidays/{rows[0]['id']}", {}).status_code == 200
    assert len(_is_off(demo, 'sita', '2026-12-14', '2026-12-16')) == 2
    assert hr('delete', f"/holidays/{rows[1]['id']}", {'wholeSeries': True}).json()['cancelled'] == 2
    assert _is_off(demo, 'sita', '2026-12-14', '2026-12-16') == set()


def test_a_series_must_be_forward_and_at_most_a_month(call):
    hr = call(['hr'])
    assert hr('post', '/holidays', {'localDate': '2026-12-14', 'to': '2026-12-10', 'nameEn': 'Back'}).status_code == 400
    assert hr('post', '/holidays', {'localDate': '2026-12-01', 'to': '2027-02-01', 'nameEn': 'Long'}).status_code == 400


def test_changing_group_members_changes_who_gets_the_holiday(call, demo, factory):
    hr = call(['hr'])
    gid = _group(hr, factory)
    hr('post', '/holidays', {'localDate': DAY, 'nameEn': 'Factory day', 'groupId': gid})
    assert _is_off(demo, 'sita', DAY) == set()
    # name Sita herself in the group
    assert hr('patch', f'/holiday-groups/{gid}', {'name': 'Factory group', 'branchIds': [str(factory.pk)],
                                                   'employeeIds': [demo['sita']]}).status_code == 200
    assert _is_off(demo, 'sita', DAY) == {DAY}
    groups = hr('get', '/holiday-groups').json()['groups']
    assert groups[0]['holidayCount'] == 1 and [e['id'] for e in groups[0]['employees']] == [demo['sita']]


def test_group_rules_names_unique_deleting_and_roles(call, demo, factory):
    hr = call(['hr'])
    gid = _group(hr, factory)
    assert hr('post', '/holiday-groups', {'name': 'factory GROUP'}).status_code == 409
    assert hr('post', '/holiday-groups', {'name': 'X', 'branchIds': ['00000000-0000-7000-8000-00000000dead']}).status_code == 404
    made = hr('post', '/holidays', {'localDate': DAY, 'nameEn': 'Factory day', 'groupId': gid}).json()
    assert hr('delete', f'/holiday-groups/{gid}').status_code == 409          # still used
    assert hr('delete', f"/holidays/{made['id']}", {}).status_code == 200
    assert hr('delete', f'/holiday-groups/{gid}').status_code == 200
    assert hr('get', '/holiday-groups').json()['groups'] == []
    assert call(['employee'])('get', '/holiday-groups').status_code == 403
    assert one('SELECT count(*) AS n FROM holiday_group')['n'] == 0


def test_a_holiday_cannot_name_a_group_of_another_company(call, demo):
    hr = call(['hr'])
    r = hr('post', '/holidays', {'localDate': DAY, 'nameEn': 'Odd', 'groupId': '00000000-0000-7000-8000-00000000dead'})
    assert r.status_code == 400 and 'holiday group' in r.json()['error']
