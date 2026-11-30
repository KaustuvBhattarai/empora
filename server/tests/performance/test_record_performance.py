"""CH-13: performance and journal on the employee record (Rigo's Profile › Performance and Journal). One employee's
reviews for HR and the manager chain; the journal by date range; HR sees every note, a manager their own."""
from __future__ import annotations

from tests.web.factories import set_features_off

from .test_api_performance import w  # noqa: F401  (the fixture)
from .world import plus_days, today


def test_one_employees_reviews_for_hr_and_the_manager_chain(w):
    hr, sita, ram, hari, other = w.b_hr, w.b_sita, w.b_ram, w.b_hari, w.b_other_hr
    cycle = hr.post('/cycles', {'name': 'Annual 2083', 'periodStart': '2026-01-01', 'periodEnd': plus_days(50)}).json()['id']
    assert hr.post(f'/cycles/{cycle}/launch').status_code == 200
    got = hr.get('/reviews', {'employeeId': w.SITA})
    assert got.status_code == 200
    rows = got.json()['reviews']
    assert [(r['cycle_name'], r['employee_id']) for r in rows] == [('Annual 2083', w.SITA)]
    assert 'period_start' in rows[0] and 'final_rating' in rows[0] and 'rating_labels' in rows[0]
    assert [r['cycle_name'] for r in ram.get('/reviews', {'employeeId': w.SITA}).json()['reviews']] == ['Annual 2083']
    assert hari.get('/reviews', {'employeeId': w.SITA}).status_code == 403     # a colleague
    assert sita.get('/reviews', {'employeeId': w.SITA}).status_code == 403     # their own record goes through /reviews
    assert other.get('/reviews', {'employeeId': w.SITA}).status_code == 404    # another company
    assert hr.get('/reviews', {'employeeId': 'nope'}).status_code == 400
    # The plain lists are unchanged.
    assert [r['employee_id'] for r in sita.get('/reviews').json()['reviews']] == [w.SITA]


def test_the_journal_by_year_and_author(w):
    hr, ram = w.b_hr, w.b_ram
    assert ram.post('/journal', {'employeeId': w.SITA, 'noteDate': '2025-08-01', 'tag': 'improvement', 'note': 'Missed a deadline'}
                    ).status_code == 201
    assert ram.post('/journal', {'employeeId': w.SITA, 'noteDate': today(), 'tag': 'positive', 'note': 'Led the release'}).status_code == 201
    assert hr.post('/journal', {'employeeId': w.SITA, 'noteDate': today(), 'tag': 'neutral', 'note': 'Moved desks'}).status_code == 201
    # HR sees every note, the manager their own.
    assert {e['note'] for e in hr.get('/journal', {'employeeId': w.SITA}).json()['entries']} == {
        'Missed a deadline', 'Led the release', 'Moved desks'}
    assert {e['note'] for e in ram.get('/journal', {'employeeId': w.SITA}).json()['entries']} == {'Missed a deadline', 'Led the release'}
    # A year's range limits the notes to it.
    year = hr.get('/journal', {'employeeId': w.SITA, 'from': '2025-07-17', 'to': '2026-07-16'}).json()['entries']
    assert [e['note'] for e in year] == ['Missed a deadline']


def test_the_record_tab_needs_the_feature(w):
    set_features_off(w.co, 'performance')
    assert w.b_hr.get('/reviews', {'employeeId': w.SITA}).status_code == 404
    assert w.b_hr.get('/journal', {'employeeId': w.SITA}).status_code == 404
