"""Industrial baseline §4: working-time warnings on the roster (docs/industrial-baseline.md). Warnings only."""
from __future__ import annotations

from datetime import date, time, timedelta

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone

from empora.core import audit_chain
from empora.db.models import Roster, RuleVersion, Shift
from empora.payroll.rule_schemas import rule_value_issues
from empora.payroll.seeds import RULES
from tests.support.migrations import migration_module
from tests.support.sql import one, rows
from tests.web.factories import make_company, make_employee, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
START = date(2030, 3, 3)      # a Sunday
END = START + timedelta(days=27)
proposal = migration_module('working_time_rule_proposed')


def _approved_rule():
    r = next(x for x in RULES if x['key'] == 'labour.working_time')
    RuleVersion.objects.filter(rule_key='labour.working_time').delete()
    return RuleVersion.objects.create(rule_key=r['key'], jurisdiction='NP', valid_from_ad=r['fromAd'], valid_from_bs=r['fromBs'],
                                      value=r['value'], source_url=r['source'], note=r['note'], approved_at=timezone.now(),
                                      approval_source='seed')


@pytest.fixture
def co():
    _approved_rule()
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))[0]


@pytest.fixture
def shifts(co):
    out = {code: Shift.objects.create(company=co, code=code, name_en=code, start_time=time(s), end_time=time(e))
           for code, s, e in (('M', 6, 14), ('A', 14, 22), ('N', 22, 6), ('D12', 7, 19))}
    out['D13'] = Shift.objects.create(company=co, code='D13', name_en='D13', start_time=time(6), end_time=time(19))
    return out


def _post(c, url, body, status=200):
    r = c.post(url, body, content_type=J)
    assert r.status_code == status, r.content
    return r.json()


def _crews(hr, co, tag, days, anchors, *, gender='male'):
    """One pattern (shift ids or None), a crew per anchor offset with one member each; returns the members."""
    pattern = _post(hr, '/api/v1/workforce/shift-patterns', {'code': tag, 'name': tag, 'days': days}, 201)['pattern']
    people = []
    for i, offset in enumerate(anchors):
        crew = _post(hr, '/api/v1/workforce/crews', {'code': f'{tag}{i}', 'name': f'Crew {i}', 'patternId': pattern['id'],
                                                     'anchorDate': (START - timedelta(days=offset)).isoformat()}, 201)['crew']
        e = make_employee(co, since=date(2025, 1, 1), gender=gender)
        _post(hr, f"/api/v1/workforce/crews/{crew['id']}/members", {'employeeIds': [str(e.id)], 'from': '2029-01-01'})
        people.append(e)
    return people


def _report(hr, **q):
    r = hr.get('/api/v1/workforce/working-time', {'from': START.isoformat(), 'to': END.isoformat(), **q})
    assert r.status_code == 200, r.content
    return r.json()


def test_four_crews_on_eight_hours_fit_and_three_crews_without_relief_do_not(co, hr, shifts):
    m, a, n = (str(shifts[k].id) for k in 'MAN')
    _crews(hr, co, 'FOUR', [m, m, a, a, n, n, None, None], [0, 2, 4, 6])
    four = _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': END.isoformat()})
    assert four['workingTime']['statutoryStatus'] == 'approved' and four['warnings'] == []
    assert set(four['warningCounts'].values()) == {0}
    # Three crews each on one shift every day (audit 08 §2.4): 56 h a week and no weekly day off.
    three = _crews(hr, co, 'THREE', [m], [0])
    _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': END.isoformat(), 'dryRun': False})
    rep = _report(hr)
    mine = [w for w in rep['warnings'] if w['employeeId'] == str(three[0].id)]
    kinds = {w['kind'] for w in mine}
    assert kinds == {'consecutive_days', 'weekly_rest', 'weekly_hours'}
    week = next(w for w in mine if w['kind'] == 'weekly_hours')
    assert week['hours'] == 56 and '8 h over the normal 48 h' in week['message'] and week['basis'] == 'Labour Act 2074 Sec 28'
    run = next(w for w in mine if w['kind'] == 'consecutive_days')
    assert run['basis'] == 'Company policy' and 'company limit 6' in run['message']
    assert rep['counts']['weekly_rest'] == 4 and all(w['employeeId'] == str(three[0].id) for w in rep['warnings'])


def test_backward_rotation_long_shifts_and_women_at_night(co, hr, shifts):
    m, n, d12, d13 = (str(shifts[k].id) for k in ('M', 'N', 'D12', 'D13'))
    nights = _crews(hr, co, 'NM', [n, m, None, None, None, None, None], [0])     # a night then a morning: no rest
    longs = _crews(hr, co, 'LONG', [d12, d13, None, None, None, None], [0])
    women = _crews(hr, co, 'NN', [n, n, None, None, None, None, None, None], [0], gender='female')
    _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': END.isoformat(), 'dryRun': False})
    rep = _report(hr)
    by = lambda e, kind: [w for w in rep['warnings'] if w['employeeId'] == str(e.id) and w['kind'] == kind]  # noqa: E731
    rest = by(nights[0], 'rest')
    assert len(rest) == 4 and rest[0]['restHours'] == 0 and 'company minimum 11 h' in rest[0]['message']
    daily = {w['message'].split(' ')[0]: w for w in by(longs[0], 'daily_hours')}
    assert '4 h over the normal 8 h day' in daily['D12']['message'] and 'cap' not in daily['D12']['message']
    assert 'beyond the 4 h daily overtime cap' in daily['D13']['message'] and daily['D13']['basis'] == 'Labour Act 2074 Sec 28, 30(1)'
    night = by(women[0], 'night_transport')
    assert len(night) == 1 and night[0]['days'] == 8 and 'begins at 22:00' in night[0]['message']
    assert not by(nights[0], 'night_transport')                                 # a man on the same shift
    # Company policy: a shorter minimum rest and no night check.
    r = hr.put('/api/v1/settings/workforce.working_time', {'minRestHours': 0, 'maxConsecutiveDays': 6,
                                                            'nightTransportCheck': False}, content_type=J)
    assert r.status_code == 200, r.content
    rep = _report(hr)
    assert rep['limits']['policy']['minRestHours'] == 0 and rep['counts']['rest'] == 0 and rep['counts']['night_transport'] == 0


def test_statutory_checks_wait_for_an_approved_rule_version(co, hr, shifts):
    _crews(hr, co, 'ONE', [str(shifts['M'].id)], [0])
    _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': END.isoformat(), 'dryRun': False})
    RuleVersion.objects.filter(rule_key='labour.working_time').update(approved_at=None, approval_source=None)
    rep = _report(hr)
    assert rep['limits']['statutoryStatus'] == 'pending' and rep['limits']['statutory'] is None
    assert {w['kind'] for w in rep['warnings']} == {'consecutive_days'}
    RuleVersion.objects.filter(rule_key='labour.working_time').delete()
    assert _report(hr)['limits']['statutoryStatus'] == 'missing'


def test_report_rules(co, hr, shifts):
    for q in ({'to': (START - timedelta(days=1)).isoformat()}, {'to': (START + timedelta(days=70)).isoformat()}):
        r = hr.get('/api/v1/workforce/working-time', {'from': START.isoformat(), **q})
        assert r.status_code == 400
    other = make_company('OTHER')
    r = hr.get('/api/v1/workforce/working-time', {'from': START.isoformat(), 'to': END.isoformat(),
                                                  'branchId': '00000000-0000-7000-8000-000000000000'})
    assert r.status_code == 404
    staff = signed_in_client(co, roles=('manager',))[0]
    assert staff.get('/api/v1/workforce/working-time', {'from': START.isoformat(), 'to': END.isoformat()}).status_code == 403
    assert other.id


def migrate(step) -> None:
    """Run a step of the migration the way `migrate` does, with a schema editor on the default connection."""
    with connection.schema_editor() as editor:
        step(apps, editor)


def test_rule_value_is_checked_and_the_upgrade_proposes_it_pending():
    assert rule_value_issues('labour.working_time', {'dailyHours': 8, 'weeklyHours': 48, 'otDayMin': 240, 'otWeekMin': 1440,
                                                      'weeklyRestDays': 1}) == []
    bad = rule_value_issues('labour.working_time', {'dailyHours': 0, 'weeklyHours': 48, 'otDayMin': 2.5, 'otWeekMin': 1440})
    assert {i['path'] for i in bad} == {'value.dailyHours', 'value.otDayMin', 'value.weeklyRestDays'}
    RuleVersion.objects.all().delete()
    migrate(proposal.forward)
    assert not RuleVersion.objects.exists()                     # a fresh install: the seeds ship it approved
    RuleVersion.objects.create(rule_key='min_wage', jurisdiction='NP', valid_from_ad='2025-07-17', value={'total': '1'})
    start = one('SELECT coalesce(max(id), 0)::bigint AS n FROM audit_log')['n']
    migrate(proposal.forward)
    migrate(proposal.forward)                                   # idempotent
    v = RuleVersion.objects.get(rule_key='labour.working_time')
    assert v.approved_at is None and v.value['weeklyHours'] == 48 and v.note.startswith('Proposed by the upgrade')
    trail = rows("SELECT row_mac FROM audit_log WHERE id > %s AND table_name = 'rule_version' AND row_id = %s "
                 "AND actor_id IS NULL", [start, str(v.pk)])
    # Written through hj_audit_append after the 0019 cut-over: the row carries its keyed MAC and the chain verifies.
    assert len(trail) == 1 and audit_chain.MAC_RE.match(trail[0]['row_mac'] or '')
    assert audit_chain.verify_chain(from_id=start).ok
    migrate(proposal.backward)
    assert not RuleVersion.objects.filter(rule_key='labour.working_time').exists()
    assert Roster.objects.count() == 0
