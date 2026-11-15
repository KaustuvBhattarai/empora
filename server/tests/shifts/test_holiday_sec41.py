"""
The Labour Act Sec 41 check of a holiday calendar (audit 07 H1, section 6 item 3): per employee and BS year, at least 13
paid public holidays (14 for women) including May Day, and Women's Day for women; the minimum is the approved rule
version labour.public_holiday_min (migration labour_public_holiday_min).
"""
from __future__ import annotations

import json
from datetime import date

import pytest
from django.test import Client

from hajiri.db.models import Branch, Company, Holiday, RuleVersion
from hajiri.shifts import sec41
from tests.web.factories import bearer, make_employee


@pytest.fixture
def api(demo, login_as):
    def make(roles, employee_id=None):
        login = login_as(roles, employee_id)
        c, h = Client(), bearer(login.token)

        def call(method, path, body=None, **query):
            url = f'/api/v1/shifts{path}'
            if method == 'get':
                return c.get(url, query, **h)
            return getattr(c, method)(url, json.dumps(body if body is not None else {}), content_type='application/json', **h)
        return call
    return make


def _rows(report):
    return {r['empCode']: r for r in report['employees']}


def test_the_rule_is_shipped_approved(db):
    rule = RuleVersion.objects.get(rule_key='labour.public_holiday_min', valid_from_ad='2017-09-04')
    assert rule.value == sec41.SHIPPED == {'total': 13, 'female': 14, 'required': ['may_day'], 'requiredFemale': ['womens_day']}
    assert (rule.approval_source, rule.approved_at is not None, rule.valid_to_ad) == ('seed', True, None)
    assert 'Sec 41(1)' in rule.note


def test_a_calendar_without_enough_days_or_without_may_day_is_flagged(api, demo):
    hr = api(['hr'])
    empty = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (empty['rule']['total'], empty['rule']['female'], str(empty['from']), str(empty['to'])) == (13, 14, '2026-04-14', '2027-04-13')
    rows = _rows(empty)
    assert (rows['E002']['days'], rows['E002']['required'], rows['E002']['missing'], rows['E002']['ok']) == (0, 13, ['may_day'], False)
    assert (rows['E001']['required'], rows['E001']['missing']) == (14, ['may_day', 'womens_day'])
    assert empty['summary'] == {'employees': 2, 'short': 2, 'missingRequired': 2, 'ok': 0}
    # The official list (still a draft: checked as if published) gives 33 days to men, 35 to women (Teej, Women's Day).
    hr('post', '/holidays/import-default', {'bsYear': 2083})
    full = _rows(hr('get', '/holiday-calendars/2083/sec41').json())
    assert (full['E002']['days'], full['E002']['ok'], full['E001']['days'], full['E001']['ok']) == (33, True, 35, True)
    # Four of the men's days are Saturdays, their weekly day off (Martyrs' Day among them): counted, and shown.
    assert (full['E002']['onWeeklyOff'], full['E001']['onWeeklyOff']) == (4, 4)
    # Without the Labour Day holiday, May Day is missing however many days there are.
    may_day = Holiday.objects.get(company_id=demo['company_id'], catalog_key='buddha_jayanti_may_day')
    hr('delete', f'/holidays/{may_day.id}', {'reason': 'check'})
    after = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (_rows(after)['E002']['days'], _rows(after)['E002']['missing'], _rows(after)['E002']['ok']) == (32, ['may_day'], False)
    assert after['summary'] == {'employees': 2, 'short': 0, 'missingRequired': 2, 'ok': 0}
    # A company holiday on 1 May is May Day; one marked as not counting toward Sec 41 is not.
    r = hr('post', '/holidays', {'localDate': '2026-05-01', 'nameEn': 'Labour Day', 'countsTowardSec41': False})
    assert _rows(hr('get', '/holiday-calendars/2083/sec41').json())['E002']['missing'] == ['may_day']
    hr('patch', f"/holidays/{r.json()['id']}", {'countsTowardSec41': True})
    assert _rows(hr('get', '/holiday-calendars/2083/sec41').json())['E002']['ok'] is True


def test_the_minimum_comes_from_the_approved_rule(api, demo):
    hr = api(['hr'])
    hr('post', '/holidays/import-default', {'bsYear': 2083})
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value={'total': 34, 'female': 36})
    rows = _rows(hr('get', '/holiday-calendars/2083/sec41').json())
    assert (rows['E002']['required'], rows['E002']['ok'], rows['E001']['required'], rows['E001']['ok']) == (34, False, 36, False)
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value={'total': '13'})
    bad = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (bad['rule'], bad['ruleIssue'], bad['summary']['ok']) == (None, 'malformed', 0)
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value=sec41.SHIPPED, approved_at=None)
    unset = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (unset['rule'], unset['ruleIssue']) == (None, 'missing') and {r['ok'] for r in unset['employees']} == {None}
    assert api(['employee'], demo['sita'])('get', '/holiday-calendars/2083/sec41').status_code == 403
    assert hr('get', '/holiday-calendars/1999/sec41').status_code == 404


def test_a_late_joiner_is_checked_for_the_whole_year_at_their_branch(api, demo):
    """Someone who joined mid-year is checked for what the calendar gives at their branch all year (the nearest
    assignment), not reported short because branch holidays fell before they joined."""
    hr = api(['hr'])
    company = Company.objects.get(pk=demo['company_id'])
    other = Branch.objects.create(company=company, code='PKR', name_en='Pokhara')
    make_employee(company, code='E900', name='Hari Late', gender='male', branch=demo['branch_id'],
                  since=date(2026, 10, 1), join_date=date(2026, 10, 1))
    hr('post', '/holidays', {'localDate': '2026-05-15', 'nameEn': 'Branch foundation day', 'branchId': demo['branch_id']})
    hr('post', '/holidays', {'localDate': '2026-05-20', 'nameEn': 'Pokhara day', 'branchId': str(other.id)})
    rows = _rows(hr('get', '/holiday-calendars/2083/sec41').json())
    assert (rows['E900']['days'], rows['E002']['days'], rows['E900']['required']) == (1, 1, 13)
