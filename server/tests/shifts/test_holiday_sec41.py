"""
The Labour Act Sec 41 check of a holiday calendar (audit 07 H1, section 6 item 3): per employee and BS year, at least 13
paid public holidays (14 for women) including May Day, and Women's Day for women. The minimum is the Labour Act rule
labour.public_holiday_min in the HR modules' scheme (hajiri/people/labour.py): shipped approved, proposed pending on
upgraded installs (migration labour_public_holiday_min), used only once approved.
"""
from __future__ import annotations

import importlib
import json
from datetime import date

import pytest
from django.apps import apps
from django.db import connection
from django.test import Client

from hajiri.core import audit_chain
from hajiri.db.models import Branch, Company, Holiday, RuleVersion
from hajiri.payroll.rule_schemas import rule_value_issues
from hajiri.payroll.rules import STATUTORY_KEYS
from hajiri.payroll.seeds import RULES
from hajiri.payroll.services import approve_rule_version
from hajiri.people import labour
from hajiri.shifts import sec41
from tests.support.sql import execute, one
from tests.support.sql import rows as sql_rows
from tests.web.factories import bearer, make_employee

proposal = importlib.import_module('hajiri.db.migrations.0025_labour_public_holiday_min')
SHIPPED = next(r for r in labour.SHIPPED if r['key'] == sec41.RULE_KEY)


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


def migrate(step) -> None:
    """Run a step of the migration the way `migrate` does, with a schema editor on the default connection."""
    with connection.schema_editor() as editor:
        step(apps, editor)


def test_the_minimum_is_a_labour_act_rule_shipped_with_its_source_and_what_needs_confirmation(db):
    assert sec41.RULE_KEY in labour.KEYS and sec41.RULE_KEY in STATUTORY_KEYS
    assert SHIPPED in RULES                                                   # payroll's seeds ship it approved
    assert SHIPPED['value'] == {'total': 13, 'female': 14, 'required': ['may_day'], 'requiredFemale': ['womens_day']}
    assert (SHIPPED['source'], SHIPPED['fromAd'], SHIPPED['toAd']) == ('https://faolex.fao.org/docs/pdf/NEP225978.pdf', '2017-09-04', None)
    assert 'Sec 41(1)' in SHIPPED['note'] and 'labour lawyer' in SHIPPED['note']
    assert labour.META[sec41.RULE_KEY]['section'] == 'Sec 41' and 'weekly day off' in labour.META[sec41.RULE_KEY]['confirm']
    assert rule_value_issues(sec41.RULE_KEY, SHIPPED['value']) == []
    for bad in ({'total': 13}, {'total': -1, 'female': 14}, {'total': 13, 'female': 14, 'required': 'may_day'},
                {'total': 13, 'female': 14, 'requiredFemale': ['Women Day']}, [13, 14]):
        assert rule_value_issues(sec41.RULE_KEY, bad), bad
    # The migration keeps its own copy of the value, the same as shipped.
    assert proposal.VALUE == SHIPPED['value'] and proposal.SOURCE == SHIPPED['source']


def test_the_upgrade_proposes_it_pending_and_the_check_waits_for_approval(api, demo):
    hr = api(['hr'])
    hr('post', '/holidays/import-default', {'bsYear': 2083})
    execute('DELETE FROM rule_version WHERE rule_key = %s', [sec41.RULE_KEY])    # an install seeded before this release
    start = one('SELECT coalesce(max(id), 0)::bigint AS n FROM audit_log')['n']
    migrate(proposal.forward)
    migrate(proposal.forward)                                                        # idempotent
    pending = RuleVersion.objects.get(rule_key=sec41.RULE_KEY)
    assert (pending.approved_at, pending.value, pending.note.startswith(proposal.PROPOSED)) == (None, SHIPPED['value'], True)
    # One audit entry, written through hj_audit_append after the cut-over: it carries its keyed MAC and the chain verifies.
    trail = sql_rows("SELECT row_id, row_mac FROM audit_log WHERE id > %s AND table_name = 'rule_version' AND actor_id IS NULL "
                 "AND after->>'source' = 'migration labour_public_holiday_min'", [start])
    assert [r['row_id'] for r in trail] == [str(pending.pk)] and audit_chain.MAC_RE.match(trail[0]['row_mac'] or '')
    assert audit_chain.verify_chain(from_id=start).ok
    waiting = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (waiting['rule'], waiting['ruleIssue']) == (None, 'missing') and {r['ok'] for r in waiting['employees']} == {None}
    approve_rule_version(str(pending.pk), actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    done = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (done['rule']['total'], done['rule']['citation'], done['rule']['versionId'], done['summary']['ok']) == (
        13, 'Labour Act 2074 Sec 41', str(pending.pk), 2)
    assert 'weekly day off' in done['rule']['confirm']
    # Going back removes only a proposal that is still pending; a fresh install gets none.
    migrate(proposal.backward)
    assert RuleVersion.objects.filter(rule_key=sec41.RULE_KEY).count() == 1
    execute('DELETE FROM rule_version')
    migrate(proposal.forward)
    assert RuleVersion.objects.count() == 0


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
    # Whole numbers stored as text are read as numbers; a value without the women's minimum cannot be used.
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value={'total': '30', 'female': '31'})
    as_text = _rows(hr('get', '/holiday-calendars/2083/sec41').json())
    assert (as_text['E002']['required'], as_text['E002']['ok'], as_text['E001']['required']) == (30, True, 31)
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value={'total': 13})
    bad = hr('get', '/holiday-calendars/2083/sec41').json()
    assert (bad['rule'], bad['ruleIssue'], bad['summary']['ok']) == (None, 'malformed', 0)
    RuleVersion.objects.filter(rule_key='labour.public_holiday_min').update(value=SHIPPED['value'], approved_at=None)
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
