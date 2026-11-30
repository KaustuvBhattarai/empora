"""
Labour Act 2074 rules of the HR modules (empora.people.labour) as statutory rule data, in payroll's scheme: shipped
approved, proposed pending on upgraded installs (migration 0022), checked like every rule version, applied only once
approved, and the date arithmetic the HR modules rely on.
"""
from datetime import date, timedelta

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone

from empora.core import audit_chain
from empora.core.clock import npt_today
from empora.core.errors import ValidationError
from empora.db.models import RuleVersion
from empora.payroll.rule_schemas import rule_value_issues
from empora.payroll.rules import STATUTORY_KEYS
from empora.payroll.seeds import RULES
from empora.payroll.services import approve_rule_version, create_rule_version
from empora.people import labour
from tests.support.labour import seed_labour_rules, withdraw_labour_rules
from tests.support.migrations import migration_module
from tests.support.sql import execute, one, rows

proposals = migration_module('labour_rules_proposed')
KEYS = ['labour.notice_days', 'labour.probation_months', 'labour.show_cause_days', 'labour.discipline_months',
        'labour.resignation_accept_days', 'labour.retirement_age']
# The Sec 41 minimum read by the holiday calendar check, in the same scheme (tests/shifts/test_holiday_sec41.py).
HOLIDAY_MIN = 'labour.public_holiday_min'


@pytest.fixture
def rules(db):
    seed_labour_rules()


def _version(key: str, value, *, start: date, approved: bool = True) -> RuleVersion:
    return RuleVersion.objects.create(
        rule_key=key, jurisdiction='NP', valid_from_ad=start, valid_from_bs='2083-08-01', value=value,
        source_url='https://example.test/gazette', note='Test version', approved_at=timezone.now() if approved else None,
        approval_source=RuleVersion.ApprovalSource.CLI if approved else None)


def test_the_rules_are_in_payrolls_scheme_and_shipped_with_their_source():
    assert sorted(labour.KEYS) == sorted(KEYS + [HOLIDAY_MIN]) and labour.KEYS <= STATUTORY_KEYS
    shipped = {r['key']: r for r in RULES if r['key'] in labour.KEYS}
    assert sorted(shipped) == sorted(KEYS + [HOLIDAY_MIN])
    for r in shipped.values():
        assert r['source'] == 'https://faolex.fao.org/docs/pdf/NEP225978.pdf' and r['fromAd'] == '2017-09-04' and r['note']
        assert rule_value_issues(r['key'], r['value']) == []
    assert shipped['labour.retirement_age']['value'] == {'age': 58} and 'reported to raise it to 60' in shipped['labour.retirement_age']['note']
    # The migration keeps its own copy of the values, the same as shipped.
    assert {n['key']: n['value'] for n in proposals.NEW_RULES} == {k: shipped[k]['value'] for k in KEYS}


def test_a_value_empora_cannot_use_is_refused_when_the_version_is_added(db):
    bad = {'labour.notice_days': {'tiers': [{'upTo': {'fortnights': 2}, 'days': 1}, {'days': 30, 'upTo': {'years': 1}}]},
           'labour.probation_months': {'months': 0}, 'labour.show_cause_days': {'days': 'seven'},
           'labour.discipline_months': {'startWithin': 2}, 'labour.resignation_accept_days': {'days': 2.5},
           'labour.retirement_age': {'age': 20}}
    for key, value in bad.items():
        assert rule_value_issues(key, value), key
    issues = rule_value_issues('labour.notice_days', bad['labour.notice_days'])
    assert [i['path'] for i in issues] == ['value.tiers.0.upTo', 'value.tiers.1.upTo']
    with pytest.raises(ValidationError):
        create_rule_version({'ruleKey': 'labour.retirement_age', 'validFromAd': '2026-12-01', 'validFromBs': '2083-08-15',
                             'value': {'age': 20}, 'sourceUrl': 'https://example.test'}, actor_id=None)


def test_nothing_applies_until_a_rule_is_approved(db):
    assert [labour.rule(k) for k in KEYS] == [None] * 6
    assert labour.notice(date(2026, 1, 1)) is None and labour.notice_shortfall(None, npt_today(), npt_today()) is None
    assert labour.probation_limit(date(2026, 1, 15)) is None and labour.accept_by(date(2026, 11, 1)) is None
    assert labour.earliest_response_due() is None and labour.decide_by(date(2026, 11, 1)) is None
    assert labour.retirement_age() is None
    labour.check_probation_end(date(2026, 1, 15), date(2027, 6, 1))          # no ceiling yet
    seed_labour_rules()
    withdraw_labour_rules()
    assert labour.rule('labour.retirement_age') is None                    # pending versions are never used


@pytest.mark.parametrize('served, days, service', [
    (0, 1, 'service of up to 4 weeks'),
    (28, 1, 'service of up to 4 weeks'),
    (29, 7, 'service of 4 weeks to 1 year'),
    (300, 7, 'service of 4 weeks to 1 year'),
    (800, 30, 'service of more than 1 year'),
])
def test_notice_follows_length_of_service(rules, served, days, service):
    on = date(2026, 11, 16)
    n = labour.notice(on - timedelta(days=served), on)
    assert (n['days'], n['service'], n['citation']) == (days, service, 'Labour Act 2074 Sec 144(1)')


def test_notice_at_one_year_and_without_a_join_date(rules):
    assert labour.notice(date(2025, 11, 16), date(2026, 11, 16))['days'] == 7       # one year is still "four weeks to a year"
    assert labour.notice(date(2025, 11, 16), date(2026, 12, 16))['days'] == 30
    assert labour.notice(None, date(2026, 11, 16))['days'] == 30                    # unknown service: the longest notice
    due = labour.notice_shortfall(date(2026, 1, 1), date(2026, 11, 16), date(2026, 11, 20))
    assert (due['requiredDays'], due['givenDays'], due['shortfallDays']) == (7, 4, 3)
    assert labour.notice_shortfall(date(2026, 1, 1), date(2026, 11, 16), date(2026, 11, 10))['givenDays'] == 0


def test_probation_ends_at_most_six_months_after_joining_in_either_calendar(rules):
    join = date(2026, 1, 15)
    limit = labour.probation_limit(join)
    assert labour.add_months(join, 6) == date(2026, 7, 15) and date(2026, 7, 15) <= limit <= date(2026, 7, 20)
    assert limit == max(labour.add_months(join, 6), labour.add_bs_months(join, 6))
    labour.check_probation_end(join, limit)
    labour.check_probation_end(None, date(2030, 1, 1))
    labour.check_probation_end(join, None)
    with pytest.raises(ValidationError) as e:
        labour.check_probation_end(join, limit + timedelta(days=1), path='extendTo')
    assert e.value.issues == [{'path': 'extendTo', 'message': (
        f'probation can last at most 6 months, so it must end by {limit.isoformat()} (Labour Act 2074 Sec 13)')}]
    labour.check_probation_end(date(2015, 1, 1), date(2016, 1, 1))     # joined before the Act: no rule in force then


def test_month_arithmetic_keeps_to_the_end_of_a_shorter_month():
    assert labour.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert labour.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert labour.add_bs_months(date(1800, 1, 1), 6) is None                       # outside the calendar table
    assert labour.months_later(date(1800, 1, 1), 6) == date(1800, 7, 1)


def test_show_cause_decision_resignation_and_retirement_values(rules):
    assert labour.earliest_response_due(date(2026, 11, 16)) == date(2026, 11, 23)
    assert labour.decide_by(date(2026, 11, 16)) >= date(2027, 2, 16)
    assert labour.accept_by(date(2026, 11, 1)) == date(2026, 11, 16)
    assert labour.retirement_age() == 58
    r = labour.rule('labour.resignation_accept_days')
    assert labour.cite(r, '(3)') == 'Labour Act 2074 Sec 141(3)' and r['versionId'] and r['note'].startswith('Labour Act 2074 Sec 141')


def test_a_new_approved_version_applies_from_its_start(rules):
    today = npt_today()
    v = create_rule_version({'ruleKey': 'labour.retirement_age', 'validFromAd': (today + timedelta(days=10)).isoformat(),
                             'validFromBs': '2083-08-15', 'value': {'age': '60'}, 'sourceUrl': 'https://example.test/gazette',
                             'note': 'Confirmed by counsel'}, actor_id=None)
    assert labour.retirement_age(today + timedelta(days=10)) == 58           # pending
    approve_rule_version(v['id'], actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    assert labour.retirement_age() == 58
    r = labour.rule('labour.retirement_age', today + timedelta(days=10))
    assert r['value'] == {'age': 60} and r['versionId'] == v['id'] and r['note'] == 'Confirmed by counsel'


def test_a_stored_value_empora_cannot_use_is_ignored(rules, caplog):
    bad = _version('labour.resignation_accept_days', {'days': 'fifteen'}, start=date(2026, 1, 1))
    assert labour.accept_by(date(2026, 11, 1)) is None
    assert f'approved version {bad.pk} has a value Empora cannot use' in caplog.text


def as_before_the_upgrade():
    """An install seeded before this release: payroll's rule versions, none of these."""
    execute('DELETE FROM rule_version WHERE rule_key = ANY(%s)', [KEYS])


def migrate(step) -> None:
    """Run a step of the migration the way `migrate` does, with a schema editor on the default connection."""
    with connection.schema_editor() as editor:
        step(apps, editor)


def test_the_upgrade_proposes_them_pending_and_nothing_changes_until_approval(db):
    from empora.payroll.seeds import seed_payroll_defaults
    from tests.web.factories import make_company
    seed_payroll_defaults(str(make_company().id))
    as_before_the_upgrade()
    start = one('SELECT coalesce(max(id), 0)::bigint AS n FROM audit_log')['n']
    migrate(proposals.forward)
    migrate(proposals.forward)   # idempotent
    found = list(RuleVersion.objects.filter(rule_key__in=KEYS).values('rule_key', 'approved_at', 'value', 'note'))
    assert sorted(r['rule_key'] for r in found) == sorted(KEYS) and all(r['approved_at'] is None for r in found)
    assert all(r['note'].startswith('Proposed by the upgrade (migration 0022') for r in found)
    trail = rows("SELECT row_mac FROM audit_log WHERE id > %s AND table_name = 'rule_version' AND actor_id IS NULL "
                 "AND after->>'source' = 'migration 0022'", [start])
    assert len(trail) == 6
    # Written through hj_audit_append after the cut-over: each row carries its keyed MAC and the chain verifies.
    assert all(audit_chain.MAC_RE.match(r['row_mac'] or '') for r in trail)
    assert audit_chain.verify_chain(from_id=start).ok
    assert labour.retirement_age() is None and labour.accept_by(date(2026, 11, 1)) is None
    for v in RuleVersion.objects.filter(rule_key__in=KEYS):
        approve_rule_version(str(v.pk), actor_id=None, source=RuleVersion.ApprovalSource.CLI)
    assert labour.retirement_age() == 58 and labour.accept_by(date(2026, 11, 1)) == date(2026, 11, 16)


def test_a_fresh_database_gets_no_proposals_and_going_back_removes_pending_ones(db):
    execute('DELETE FROM rule_version')
    migrate(proposals.forward)
    assert RuleVersion.objects.count() == 0
    _version('tax.schedule', {'x': 1}, start=date(2026, 1, 1))
    migrate(proposals.forward)
    assert RuleVersion.objects.filter(rule_key__in=KEYS).count() == 6
    migrate(proposals.backward)
    assert RuleVersion.objects.filter(rule_key__in=KEYS).count() == 0 and RuleVersion.objects.count() == 1
