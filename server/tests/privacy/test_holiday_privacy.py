"""
Optional-holiday elections can reveal a religious observance: the employee and HR see which holiday someone takes,
their manager sees only that they are off, and the employee's data export lists their elections. Synthetic data only.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from empora.db.models import EmployeeAssignment, Holiday, HolidayElection
from tests.devices.jsonapi import Api

TODAY = datetime(2026, 11, 16, 6, 0, tzinfo=timezone.utc)      # a Monday in Nepal
WEDNESDAY, THURSDAY = '2026-11-18', '2026-11-19'
S = '/api/v1/shifts'


@pytest.fixture
def today(monkeypatch):
    from empora.core import clock
    monkeypatch.setattr(clock, 'now', lambda: TODAY)


@pytest.fixture
def people(demo, login_as, today):
    """Sita reports to Ram; Sita takes an optional festival on Wednesday and not the one on Thursday."""
    EmployeeAssignment.objects.filter(employee_id=demo['sita']).update(manager_id=demo['ram'])
    cid = demo['company_id']
    taken = Holiday.objects.create(company_id=cid, local_date=WEDNESDAY, name_en='Community festival', optional=True)
    Holiday.objects.create(company_id=cid, local_date=THURSDAY, name_en='Another festival', optional=True)
    sita = Api(login_as(['employee'], demo['sita']).token)
    assert sita.post(f'{S}/holiday-elections', {'holidayId': str(taken.id)}).status_code == 201
    return {'sita': sita, 'ram': Api(login_as(['manager'], demo['ram']).token), 'hr': Api(login_as(['hr']).token),
            'holiday': taken, 'election': HolidayElection.objects.get(employee_id=demo['sita'], holiday=taken)}


def test_a_manager_sees_a_day_off_not_which_holiday(demo, people):
    week = {'from': WEDNESDAY, 'to': THURSDAY, 'employeeId': demo['sita']}
    r = people['ram'].get(f'{S}/calendar', week)
    assert r.status_code == 200
    days = {d['date']: d['holidays'] for d in r.json()['days']}
    assert [(h['name_en'], h['optional'], h['elected'], h['applies']) for h in days[WEDNESDAY]] == [
        ('Day off', False, False, True)]
    assert days[THURSDAY] == []                                   # a holiday she does not take is left out
    assert 'festival' not in json.dumps(r.json())
    # The employee and HR see the names.
    for who in ('sita', 'hr'):
        mine = {d['date']: d['holidays'] for d in people[who].get(f'{S}/calendar', week).json()['days']}
        assert [(h['name_en'], h['elected']) for h in mine[WEDNESDAY]] == [('Community festival', True)]


def test_only_the_employee_and_hr_see_or_change_elections(demo, people):
    ram, hr, sita = people['ram'], people['hr'], people['sita']
    r = ram.get(f'{S}/holiday-elections', {'employeeId': demo['sita']})
    assert r.status_code == 403 and 'festival' not in r.content.decode()
    assert ram.post(f'{S}/holiday-elections', {'holidayId': str(people['holiday'].id),
                                               'employeeId': demo['sita']}).status_code == 403
    assert ram.delete(f"{S}/holiday-elections/{people['election'].id}").status_code == 403
    assert ram.get(f"{S}/holidays/{people['holiday'].id}/elections").status_code == 403
    assert HolidayElection.objects.get(pk=people['election'].pk).withdrawn_at is None
    for api in (sita, hr):
        listed = api.get(f'{S}/holiday-elections', {'employeeId': demo['sita']}).json()['holidays']
        assert [(h['nameEn'], h['elected']) for h in listed if h['localDate'] == WEDNESDAY] == [('Community festival', True)]


def test_the_employee_export_lists_their_elections(demo, people):
    body = people['sita'].get('/api/v1/biometrics/dsar', {'employeeId': demo['sita']}).json()
    [row] = body['records']['optionalHolidays']
    assert (row['holiday__name_en'], row['holiday__local_date'], row['withdrawn_at']) == ('Community festival', WEDNESDAY,
                                                                                          None)
