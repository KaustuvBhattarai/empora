"""
Anonymous survey answers cannot be tied to the person who gave them (SEC-B-15/A-24): who answered lives in
survey_participation (one sorted list of keys per survey), what was answered in survey_response (no key, no employee,
no day of answering). Breakdowns never show a group below the minimum, not even by subtraction. Synthetic data only.
"""
from datetime import date, timedelta

import pytest
from django.apps import apps
from django.db import connection

from hajiri.core import audit_chain
from hajiri.core.clock import npt_today
from hajiri.core.crypto import field_cipher
from hajiri.db.models import Survey, SurveyParticipation, SurveyResponse
from hajiri.engage.surveys import breakdown, respondent_key
from tests.support.migrations import migration_module
from tests.support.sql import one, rows

migration = migration_module('survey_participation')


def make_survey(company_id, anonymous=True, **kw):
    today = npt_today()
    return Survey.objects.create(company_id=company_id, title='Pulse', anonymous=anonymous, min_group=3,
                                 status='published', opens_on=today - timedelta(days=3), closes_on=today + timedelta(days=3),
                                 respondent_key_version=0, **kw)


def test_a_response_carries_no_key_no_employee_and_no_day(demo, login_as):
    from hajiri.engage import services
    from hajiri.core.errors import ConflictError
    s = make_survey(demo['company_id'])
    from hajiri.db.models import SurveyQuestion
    q = SurveyQuestion.objects.create(survey=s, position=1, kind='rating', prompt='How is it going?', required=True)
    sita = login_as(['employee'], demo['sita'])
    services.respond(sita.user, str(s.id), {'answers': [{'questionId': str(q.id), 'value': 4}]})
    with pytest.raises(ConflictError):
        services.respond(sita.user, str(s.id), {'answers': [{'questionId': str(q.id), 'value': 1}]})
    [r] = SurveyResponse.objects.filter(survey=s).values('respondent_key', 'employee_id', 'submitted_on')
    assert r == {'respondent_key': None, 'employee_id': None, 'submitted_on': s.opens_on}
    key = respondent_key(field_cipher(), str(s.id), sita.user_id, 0)
    assert SurveyParticipation.objects.get(survey=s).keys == [key]
    assert services.has_answered(Survey.objects.get(pk=s.pk), sita.user_id)
    assert [x['answered'] for x in services.open_surveys_for(sita.user) if x['id'] == str(s.id)] == [True]


def test_participation_keys_stay_sorted_whatever_the_order_of_answers(demo):
    from hajiri.engage.surveys import record_participation
    s = make_survey(demo['company_id'])
    for k in ('k0:ccc', 'k0:aaa', 'k0:bbb'):
        record_participation(demo['company_id'], str(s.id), k)
    assert SurveyParticipation.objects.get(survey=s).keys == ['k0:aaa', 'k0:bbb', 'k0:ccc']


def test_no_group_below_the_minimum_can_be_derived_by_subtraction():
    # One person alone in Finance: pooling would show the overall figure minus Sales and Ops, i.e. that person.
    groups = {'Sales': [5, 4, 4], 'Ops': [3, 3, 2, 2], 'Finance': [1]}
    # Finance (1) alone is too small, so the smallest shown group (Sales, 3) joins it: Other groups = 4.
    assert breakdown(groups, 3, False) == [{'group': 'Ops', 'responses': 4, 'average': 2.5},
                                           {'group': 'Other groups', 'responses': 4, 'average': 3.5}]
    # Nothing left to pool with: no breakdown.
    assert breakdown({'Sales': [5, 4, 4], 'Finance': [1]}, 3, False) == []
    # Every group large enough: all shown, nothing pooled.
    assert {r['group'] for r in breakdown({'A': [1, 2, 3], 'B': [4, 5, 5]}, 3, False)} == {'A', 'B'}


def migrate_forward():
    with connection.schema_editor() as editor:
        migration.forward(apps, editor)


def test_the_upgrade_moves_keys_apart_and_empties_them_for_anonymous_surveys(demo):
    anon, named = make_survey(demo['company_id']), make_survey(demo['company_id'], anonymous=False)
    SurveyParticipation.objects.filter(survey__in=[anon, named]).delete()
    for s, keys in ((anon, ['k0:zz', 'k0:aa']), (named, ['k0:mm'])):
        for i, k in enumerate(keys):
            SurveyResponse.objects.create(survey=s, respondent_key=k, submitted_on=date(2026, 11, 10 + i),
                                          employee_id=None if s.anonymous else demo['sita'])
    start = one('SELECT coalesce(max(id), 0)::bigint AS n FROM audit_log')['n']
    migrate_forward()
    migrate_forward()                     # running it again changes nothing
    assert SurveyParticipation.objects.get(survey=anon).keys == ['k0:aa', 'k0:zz']
    assert SurveyParticipation.objects.get(survey=named).keys == ['k0:mm']
    assert set(SurveyResponse.objects.filter(survey=anon).values_list('respondent_key', 'submitted_on')) == {(None, anon.opens_on)}
    assert list(SurveyResponse.objects.filter(survey=named).values_list('respondent_key', flat=True)) == ['k0:mm']
    trail = rows("SELECT row_id, after, row_mac FROM audit_log WHERE id > %s AND action = 'anonymise_responses' ORDER BY id",
                 [start])
    assert sorted(t['row_id'] for t in trail) == sorted([str(anon.id), str(named.id)])      # once each
    assert next(t for t in trail if t['row_id'] == str(anon.id))['after'] == {
        'source': 'migration 0036', 'participants': 2, 'keysEmptied': 2, 'anonymous': True}
    assert 'k0:' not in str([t['after'] for t in trail])
    # Written through hj_audit_append: each row carries its keyed MAC and the chain verifies.
    assert all(audit_chain.MAC_RE.match(t['row_mac'] or '') for t in trail)
    assert audit_chain.verify_chain(from_id=start).ok
