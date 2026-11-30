"""EV-21: pulse surveys and their analytics (Rigo's Pulse Survey Options, Employee Engagement Summary, Employee
Engagement Index, Survey Response and Red Flags). A pulse opens weekly on the company's pulse day; nothing is asked
until HR publishes one. Figures follow Rigo's bands; red flags and the per-person index need named answers; an
anonymous pulse shows nothing below its minimum group, or before a round closes."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from empora.db.models import NotificationOutbox, Survey, SurveyResponse
from empora.engage import pulse as P
from empora.engage import services as S
from empora.engage.surveys import run_survey_jobs

from .test_api_engage import Api, add_days

AREA_QS = [
    {'kind': 'rating', 'prompt': 'How happy are you at work this week?', 'area': 'happiness'},
    {'kind': 'rating', 'prompt': 'Would you recommend working here?', 'area': 'ambassadorship'},
    {'kind': 'rating', 'prompt': 'Do you see a future for yourself here?', 'area': 'growth'},
    {'kind': 'rating', 'prompt': 'How satisfied are you with your job?', 'area': 'satisfaction'},
    {'kind': 'text', 'prompt': 'Anything else?', 'required': False},
]


@pytest.fixture
def w(world):
    world.api = {k: Api(getattr(world, k)) for k in ('hr', 'sita', 'ram', 'foreign_hr')}
    world.x = [Api(e.user) for e in world.extra]
    return world


def _weekday(ad: str) -> int:
    return date.fromisoformat(ad).isoweekday()


def _pulse(hr, today, *, anonymous, min_group=3):
    r = hr.post('/surveys', {'kind': 'pulse', 'title': 'Weekly pulse', 'anonymous': anonymous, 'minGroup': min_group,
                             'opensOn': today, 'closesOn': add_days(today, 4), 'questions': AREA_QS})
    assert r.status_code == 201, r.json()
    sid = r.json()['id']
    assert hr.post(f'/surveys/{sid}/publish').status_code == 200
    return sid


def _answer(api, sid, *ratings):
    qs = api.get(f'/surveys/{sid}').json()['questions']
    body = {'answers': [{'questionId': q['id'], 'value': v} for q, v in zip(qs[:4], ratings)]}
    r = api.post(f'/surveys/{sid}/respond', body)
    assert r.status_code == 201, r.json()


def test_a_pulse_opens_weekly_on_the_pulse_day_and_asks_no_one_until_published(w):
    hr = w.api['hr']
    today = S.npt_today()
    wd = _weekday(add_days(today, 3))                     # a pulse day three days from now
    assert hr.put('/settings', {'pulseWeekday': 8}).status_code == 400
    assert hr.put('/settings', {'pulseWeekday': wd}).json() == {'ok': True}
    assert w.api['sita'].get('/values').json()['pulseWeekday'] == wd
    bad = hr.post('/surveys', {'kind': 'pulse', 'title': 'P', 'opensOn': today, 'closesOn': add_days(today, 9),
                               'questions': AREA_QS})
    assert bad.status_code == 400
    no_area = hr.post('/surveys', {'kind': 'pulse', 'title': 'P', 'opensOn': today, 'closesOn': today,
                                   'questions': [{'kind': 'rating', 'prompt': 'Mood?'}]})
    assert no_area.status_code == 400
    text_area = hr.post('/surveys', {'kind': 'pulse', 'title': 'P', 'opensOn': today, 'closesOn': today,
                                     'questions': [*AREA_QS[:1], {'kind': 'text', 'prompt': 'Why?', 'area': 'wellness'}]})
    assert text_area.status_code == 400

    r = hr.post('/surveys', {'kind': 'pulse', 'title': 'Weekly pulse', 'opensOn': today, 'closesOn': add_days(today, 2),
                             'questions': AREA_QS})
    assert r.status_code == 201, r.json()
    sid = r.json()['id']
    s = Survey.objects.get(pk=sid)
    # Moved to the pulse day, same length, repeating weekly; the questions keep their areas.
    assert (s.opens_on.isoformat(), s.closes_on.isoformat(), s.recurrence) == (add_days(today, 3), add_days(today, 5), 'weekly')
    assert [q['area'] for q in hr.get(f'/surveys/{sid}').json()['questions']] == [
        'happiness', 'ambassadorship', 'growth', 'satisfaction', None]

    # A draft asks no one, whatever the day.
    run_survey_jobs(add_days(today, 3))
    assert not NotificationOutbox.objects.filter(template='engage.survey_open').exists()
    assert hr.post(f'/surveys/{sid}/publish').json() == {'notified': 0}      # it opens later
    run_survey_jobs(add_days(today, 2))
    assert not NotificationOutbox.objects.filter(template='engage.survey_open').exists()
    out = run_survey_jobs(add_days(today, 3))
    assert out['opened'] == 1
    sent = NotificationOutbox.objects.filter(template='engage.survey_open')
    assert sent.count() >= 7 and set(sent.values_list('title', flat=True)) == {'Pulse check'}
    # After it closes, the next round opens a week later, again on the pulse day.
    out = run_survey_jobs(add_days(today, 6))
    assert out['closed'] == 1 and out['started'] == 1
    nxt = Survey.objects.filter(series_id=sid).get()
    assert nxt.kind == 'pulse' and nxt.opens_on.isoformat() == add_days(today, 10) and nxt.opens_on.isoweekday() == wd
    assert [q.area for q in nxt.survey_questions.order_by('position')][:2] == ['happiness', 'ambassadorship']


def test_named_pulse_scores_index_and_red_flags(w):
    hr, sita, ram = w.api['hr'], w.api['sita'], w.api['ram']
    today = S.npt_today()
    hr.put('/settings', {'pulseWeekday': _weekday(today)})
    # Nothing yet: no figures, and no named pulse means no per-person view.
    empty = hr.get('/pulse/summary').json()
    assert empty['engagement']['value'] is None and empty['named'] is False and empty['risks'] is None
    assert hr.get('/pulse/red-flags').json() == {'from': empty['from'], 'to': empty['to'], 'named': False, 'flags': [],
                                                 'threshold': 40}
    sid = _pulse(hr, today, anonymous=False)
    _answer(sita, sid, 5, 5, 4, 5)
    _answer(ram, sid, 1, 1, 2, 1)                       # low on everything
    _answer(w.x[0], sid, 4, 4, 4, 3)
    s = hr.get('/pulse/summary').json()
    ratings = [5, 5, 4, 5, 1, 1, 2, 1, 4, 4, 4, 3]
    assert s['named'] is True and s['responses'] == 3
    assert s['engagement']['value'] == P.index_of(ratings) == pytest.approx(56.25, abs=0.1)
    assert s['engagement']['band'] == 'low'
    assert s['favourable'] == {'value': pytest.approx(58.3, abs=0.1), 'band': 'low'}
    # Satisfaction: the satisfaction and happiness areas only.
    assert s['satisfaction']['value'] == P.index_of([5, 5, 1, 1, 4, 3])
    # Ram is low on the turnover areas (three answers); burnout has one answer each, under the two a flag needs.
    assert s['risks'] == {'turnover': 1, 'burnout': 0, 'isolation': 0}
    assert len(s['trend']) == 12 and s['trend'][-1]['engagement'] == s['engagement']['value']

    areas = {a['area']: a for a in hr.get('/pulse/areas').json()['areas']}
    assert areas['happiness']['average'] == pytest.approx(10 / 3, abs=0.01) and areas['happiness']['responses'] == 3
    assert 'wellness' not in areas

    idx = hr.get('/pulse/index').json()
    assert idx['named'] is True
    by_code = {p['employee']['empCode']: p for p in idx['people']}
    assert by_code['E002']['index'] == P.index_of([1, 1, 2, 1]) and by_code['E002']['band'] == 'low'
    assert by_code['E001']['responses'] == 1 and by_code['E001']['prompts'] == 1 and by_code['E001']['responseRate'] == 100
    assert by_code['E104']['responses'] == 0 and by_code['E104']['prompts'] == 1 and by_code['E104']['index'] is None
    flags = hr.get('/pulse/red-flags').json()['flags']
    assert [f['employee']['empCode'] for f in flags] == ['E002']
    assert [(r['risk'], r['answers']) for r in flags[0]['risks']] == [('turnover', 3)]
    # Filters: the other department has no answers.
    assert hr.get('/pulse/summary', {'orgUnitId': w.dept_b}).json()['responses'] == 0
    assert hr.get('/pulse/summary', {'from': today, 'to': add_days(today, -1)}).status_code == 400
    # HR only, and only the company's.
    assert sita.get('/pulse/summary').status_code == 403
    assert w.api['foreign_hr'].get('/pulse/summary').json()['responses'] == 0


def test_anonymous_pulse_hides_small_groups_and_open_rounds_and_flags_no_one(w):
    hr = w.api['hr']
    today = S.npt_today()
    hr.put('/settings', {'pulseWeekday': _weekday(today)})
    sid = _pulse(hr, today, anonymous=True, min_group=3)
    _answer(w.api['sita'], sid, 5, 5, 5, 5)
    _answer(w.api['ram'], sid, 1, 1, 1, 1)
    _answer(w.x[0], sid, 3, 3, 3, 3)
    # Open: nothing counts yet (a live figure would show one person's answer by difference).
    assert hr.get('/pulse/summary').json()['responses'] == 0
    Survey.objects.filter(pk=sid).update(status=Survey.Status.CLOSED)
    s = hr.get('/pulse/summary').json()
    assert s['responses'] == 3 and s['hidden'] is False and s['engagement']['value'] == 50.0
    # A department with fewer responses than the minimum group shows no figure.
    one = SurveyResponse.objects.filter(survey_id=sid).order_by('id').first()
    SurveyResponse.objects.filter(pk=one.pk).update(org_unit_id=w.dept_b)
    for unit in (w.dept_a, w.dept_b):
        small = hr.get('/pulse/summary', {'orgUnitId': unit}).json()
        assert small['hidden'] is True and small['engagement']['value'] is None and small['responses'] in (1, 2)
    Survey.objects.filter(pk=sid).update(min_group=4)
    hidden = hr.get('/pulse/summary').json()
    assert hidden['hidden'] is True and hidden['engagement']['value'] is None and hidden['favourable']['value'] is None
    assert all(a['average'] is None for a in hr.get('/pulse/areas').json()['areas'])
    # No names: no per-person index and no red flags.
    assert hr.get('/pulse/index').json()['named'] is False and hr.get('/pulse/red-flags').json()['flags'] == []
    assert hidden['risks'] is None


def test_bands_follow_rigo():
    assert [P.band('engagement', v) for v in (64.9, 65, 79.9, 80)] == ['low', 'medium', 'medium', 'high']
    assert [P.band('favourable', v) for v in (69.9, 70, 84.9, 85)] == ['low', 'medium', 'medium', 'high']
    assert [P.band('satisfaction', v) for v in (69.9, 70, 79.9, 80)] == ['low', 'medium', 'medium', 'high']
    assert P.band('engagement', None) is None
    assert P.snap_to_weekday('2026-11-30', 1) == '2026-11-30'          # a Monday
    assert P.snap_to_weekday('2026-12-01', 1) == (date(2026, 11, 30) + timedelta(days=7)).isoformat()
