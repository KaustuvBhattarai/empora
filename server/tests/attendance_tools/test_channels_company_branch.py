"""Check-in channels per company and per branch (AD-6): the person's own switch, else the branch's, else the company's
attendance policy. Terminal and kiosk punches are not affected."""
from __future__ import annotations

import pytest

from empora.attendance_tools.rules import effective
from empora.db.models import Branch, EmployeeAssignment
from tests.punch.api import get, patch, punch, put
from tests.support.sql import execute

INSIDE = {'lat': 27.7173, 'lng': 85.3241, 'accuracyM': 20}


@pytest.fixture
def w(demo, login_as):
    return {'hr': login_as(['hr']).token, 'sita': login_as(['employee'], demo['sita']).token}


def _branch_of(demo):
    return str(EmployeeAssignment.objects.filter(employee_id=demo['sita']).order_by('-valid').values_list('branch_id', flat=True).first())


def test_company_web_off_mobile_on(demo, w):
    assert put(w['hr'], '/settings/attendance.policy', {'webClockIn': False, 'mobileClockIn': True}).status == 200
    r = punch(w['sita'], {**INSIDE, 'source': 'web'})
    assert r.status == 403 and r.body['details'] == {'code': 'channel_off', 'channel': 'web'}
    assert r.body['error'].startswith('Clocking in from a browser is off')
    assert punch(w['sita'], {**INSIDE, 'source': 'mobile'}).status == 201


def test_a_branch_switch_overrides_the_company(demo, w):
    branch = _branch_of(demo)
    put(w['hr'], '/settings/attendance.policy', {'webClockIn': True, 'mobileClockIn': True})
    Branch.objects.filter(pk=branch).update(web_clock_in=False)
    assert effective(demo['company_id'], demo['sita'], branch)['webClockIn'] is False
    assert punch(w['sita'], {**INSIDE, 'source': 'web'}).status == 403
    # Branch On beats company Off.
    put(w['hr'], '/settings/attendance.policy', {'webClockIn': False, 'mobileClockIn': True})
    Branch.objects.filter(pk=branch).update(web_clock_in=True)
    assert punch(w['sita'], {**INSIDE, 'source': 'web'}).status == 201


def test_a_person_switch_beats_the_branch_and_company(demo, w):
    branch = _branch_of(demo)
    put(w['hr'], '/settings/attendance.policy', {'webClockIn': False, 'mobileClockIn': False})
    Branch.objects.filter(pk=branch).update(mobile_clock_in=False)
    put(w['hr'], f"/attendance-tools/rules/{demo['sita']}", {'mobileClockIn': True})
    assert punch(w['sita'], {**INSIDE, 'source': 'mobile'}).status == 201
    assert punch(w['sita'], {**INSIDE, 'source': 'web'}).status == 403


def test_a_company_that_never_saved_the_policy_allows_both(demo):
    execute("DELETE FROM company_setting WHERE company_id = %s AND key = 'attendance.policy'", [demo['company_id']])
    eff = effective(demo['company_id'], demo['sita'], _branch_of(demo))
    assert eff['webClockIn'] is True and eff['mobileClockIn'] is True


def test_the_branch_form_saves_the_channels(demo, w):
    branch = _branch_of(demo)
    r = patch(w['hr'], f'/people/structure/branches/{branch}', {'webClockIn': False, 'mobileClockIn': None})
    assert r.status == 200
    row = Branch.objects.get(pk=branch)
    assert row.web_clock_in is False and row.mobile_clock_in is None
    structure = get(w['hr'], '/people/structure').body['branches']
    mine = next(b for b in structure if b['id'] == branch)
    assert mine['web_clock_in'] is False and mine['mobile_clock_in'] is None
