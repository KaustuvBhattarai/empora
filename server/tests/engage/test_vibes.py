"""EV-22: vibes analytics and moderation (Rigo's Employee Appreciations: Top Rank, Trending, Legends, the person view;
Appreciation Feeds: filters and Pending Review). Top 10 per value follows the period and the branch; with review on,
a custom kudos stays hidden until HR publishes it."""
from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from empora.core.clock import NPT, npt_today
from empora.db.models import Branch, EmployeeAssignment, Kudos, NotificationOutbox

from .test_api_engage import Api


@pytest.fixture
def w(world):
    world.api = {k: Api(getattr(world, k)) for k in ('hr', 'sita', 'ram', 'foreign_hr')}
    world.x = [Api(e.user) for e in world.extra]
    return world


def _give(api, to, value_id, message='Thanks for the help'):
    r = api.post('/kudos', {'recipientIds': to, 'valueId': value_id, 'message': message})
    assert r.status_code == 201, r.json()
    return r.json()


def _days_ago(kid, n):
    at = datetime.combine(npt_today() - timedelta(days=n), time(11), NPT)
    Kudos.objects.filter(pk=kid).update(created_at=at)


def test_top_rank_follows_the_period_and_the_branch(w):
    hr, sita, ram = w.api['hr'], w.api['sita'], w.api['ram']
    v1, v2 = [v['id'] for v in hr.get('/values').json()['values'][:2]]
    pokhara = Branch.objects.create(company=w.co, code='PKR', name_en='Pokhara').id
    EmployeeAssignment.objects.filter(employee_id=w.extra[1].id).update(branch_id=pokhara)
    _give(sita, [w.ram_id], v1)
    _give(ram, [w.extra[0].id], v1)
    old = _give(w.x[0], [w.sita_id], v2)['id']
    _days_ago(old, 40)
    _give(sita, [w.extra[1].id], v1)

    week = hr.get('/kudos/leaderboard', {'period': '7d'}).json()
    assert week['total'] == 3 and week['label'] == 'Last 7 days'
    tile = {v['id']: v for v in week['values']}
    assert tile[v1]['count'] == 3 and tile[v2]['count'] == 0
    assert {p['employeeId'] for p in tile[v1]['received']} == {w.ram_id, w.extra[0].id, w.extra[1].id}
    assert [(p['employeeId'], p['count']) for p in tile[v1]['given']][0] == (w.sita_id, 2)
    assert [p['employeeId'] for p in week['trending']] and week['legends'][0]['count'] >= 1

    branch = hr.get('/kudos/leaderboard', {'period': '7d', 'branchId': str(pokhara)}).json()
    assert branch['total'] == 1
    assert [p['employeeId'] for p in {v['id']: v for v in branch['values']}[v1]['received']] == [w.extra[1].id]
    assert branch['given'] == []                        # Sita, who gave it, sits in Head Office
    year = hr.get('/kudos/leaderboard', {'period': 'year'}).json()
    assert year['total'] == 4 and {v['id']: v for v in year['values']}[v2]['count'] == 1
    assert hr.get('/kudos/leaderboard', {'period': 'lastyear'}).json()['total'] == 0
    assert hr.get('/kudos/leaderboard', {'period': 'decade'}).status_code == 400
    # Legends count all time, in the same filters.
    assert {p['employeeId'] for p in year['legends']} == {w.ram_id, w.extra[0].id, w.extra[1].id, w.sita_id}

    # The person view: HR, or the person themself.
    me = hr.get(f'/kudos/person/{w.ram_id}', {'period': '7d'}).json()
    assert (me['received'], me['given']) == (1, 1)
    mine = {v['id']: v for v in me['byValue']}[v1]
    assert (mine['received'], mine['given']) == (1, 1)
    assert me['kudos'][0]['from'] == 'Sita Sharma'
    assert ram.get(f'/kudos/person/{w.ram_id}').status_code == 200
    assert sita.get(f'/kudos/person/{w.ram_id}').status_code == 403
    assert w.api['foreign_hr'].get(f'/kudos/person/{w.ram_id}').status_code == 404

    # The feed's filters: sender, receiver, value, day and the receiver's branch.
    def ids(**q):
        return [k['id'] for k in hr.get('/kudos', q).json()['kudos']]
    assert len(ids(senderId=w.sita_id)) == 2 and len(ids(receiverId=w.sita_id)) == 1 and len(ids(valueId=v2)) == 1
    today = npt_today().isoformat()
    assert len(ids(**{'from': today})) == 3 and ids(to=(npt_today() - timedelta(days=30)).isoformat()) == [old]
    assert len(ids(branchId=str(pokhara))) == 1


def test_custom_kudos_wait_for_hr_when_review_is_on(w):
    hr, sita, ram = w.api['hr'], w.api['sita'], w.api['ram']
    v1 = hr.get('/values').json()['values'][0]['id']
    # Off by default: a custom message posts at once.
    assert 'pending' not in _give(sita, [w.ram_id], v1, 'You saved the launch')
    assert sita.put('/settings', {'reviewCustomKudos': True}).status_code == 403
    assert hr.put('/settings', {'reviewCustomKudos': True, 'kudosPresets': ['Great teamwork!', ' ', 'Great teamwork!']}
                  ).json() == {'ok': True}
    got = sita.get('/values').json()
    assert got['reviewCustomKudos'] is True and got['kudosPresets'] == ['Great teamwork!']

    before = NotificationOutbox.objects.filter(template='engage.kudos', channel='in_app').count()
    preset = _give(sita, [w.ram_id], v1, 'great teamwork!')
    assert 'pending' not in preset
    assert NotificationOutbox.objects.filter(template='engage.kudos', channel='in_app').count() == before + 1
    custom = _give(sita, [w.ram_id], v1, 'You fixed payroll on a Saturday')
    assert custom['pending'] is True
    assert NotificationOutbox.objects.filter(template='engage.kudos', channel='in_app').count() == before + 1     # no one told yet

    def feed_ids(api):
        return {i['id']: i for i in api.get('/feed').json()['items'] if i['type'] == 'kudos'}
    assert custom['id'] not in feed_ids(ram)
    mine = feed_ids(sita)[custom['id']]
    assert mine['pending'] is True
    assert [k['id'] for k in hr.get('/kudos', {'status': 'pending'}).json()['kudos']] == [custom['id']]
    assert sita.get('/kudos', {'status': 'pending'}).status_code == 403
    assert hr.get('/kudos/leaderboard', {'period': '7d'}).json()['total'] == 2
    # Others cannot react to it while it waits.
    assert ram.post('/reactions', {'targetType': 'kudos', 'targetId': custom['id'], 'emoji': 'love'}).status_code == 404

    assert sita.post(f"/kudos/{custom['id']}/publish").status_code == 403
    assert w.api['foreign_hr'].post(f"/kudos/{custom['id']}/publish").status_code == 404
    assert hr.post(f"/kudos/{custom['id']}/publish").json() == {'ok': True}
    assert hr.post(f"/kudos/{custom['id']}/publish").status_code == 409
    assert NotificationOutbox.objects.filter(template='engage.kudos', channel='in_app', payload__kudosId=custom['id']).count() == 1
    assert 'pending' not in feed_ids(ram)[custom['id']]
    assert hr.get('/kudos/leaderboard', {'period': '7d'}).json()['total'] == 3
    k = Kudos.objects.get(pk=custom['id'])
    assert (k.status, str(k.published_by_id)) == ('published', str(w.hr.id))
