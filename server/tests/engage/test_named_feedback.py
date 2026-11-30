"""EV-23: named employee feedback (Rigo's Employee Feedback, "Voices"). Suggestions stay anonymous until HR lets
employees send one with their name; the sender is stored only when the employee chooses it. HR filters by the period it
arrived in, the sender's branch and whether it has been answered."""
from __future__ import annotations

import pytest

from empora.core.clock import npt_today
from empora.db.models import Branch, EmployeeAssignment, Suggestion

from .test_api_engage import Api, add_days


@pytest.fixture
def w(world):
    world.api = {k: Api(getattr(world, k)) for k in ('hr', 'sita', 'ram', 'foreign_hr')}
    return world


def test_named_suggestions_are_off_until_hr_switches_them_on(w):
    hr, sita, ram = w.api['hr'], w.api['sita'], w.api['ram']
    assert sita.get('/values').json()['namedSuggestions'] is False
    r = sita.post('/suggestions', {'body': 'Please fix the lift', 'named': True})
    assert r.status_code == 400 and 'anonymous' in r.json()['error']
    assert Suggestion.objects.count() == 0

    # Only HR switches it on; saving one setting keeps the other.
    assert hr.put('/settings', {'kudosMonthlyLimit': 3}).json() == {'ok': True}
    assert sita.put('/settings', {'namedSuggestions': True}).status_code == 403
    assert hr.put('/settings', {'namedSuggestions': True}).json() == {'ok': True}
    got = sita.get('/values').json()
    assert got['namedSuggestions'] is True and got['kudosMonthlyLimit'] == 3
    assert hr.put('/settings', {}).status_code == 400

    assert sita.post('/suggestions', {'category': 'workplace', 'body': 'Please fix the lift', 'named': True}).status_code == 201
    assert ram.post('/suggestions', {'body': 'A quiet room would help'}).status_code == 201
    rows = {s['body']: s for s in hr.get('/suggestions').json()['suggestions']}
    assert rows['Please fix the lift']['sender'] == {'id': w.sita_id, 'name': 'Sita Sharma', 'empCode': 'E001'}
    # Anonymous stays anonymous: nothing about the sender is stored.
    assert rows['A quiet room would help']['sender'] is None
    assert Suggestion.objects.get(body='A quiet room would help').sender_employee_id is None
    # The public answers never name anyone.
    sid = rows['Please fix the lift']['id']
    hr.patch(f'/suggestions/{sid}', {'reply': 'Booked for Sunday.', 'isPublic': True})
    assert 'sender' not in sita.get('/suggestions/public').json()['suggestions'][0]


def test_hr_filters_by_period_branch_and_responded(w):
    hr, sita, ram = w.api['hr'], w.api['sita'], w.api['ram']
    hr.put('/settings', {'namedSuggestions': True})
    other = Branch.objects.create(company=w.co, code='PKR', name_en='Pokhara').id
    EmployeeAssignment.objects.filter(employee_id=w.ram_id).update(branch_id=other)
    sita.post('/suggestions', {'body': 'Named from head office', 'named': True})
    ram.post('/suggestions', {'body': 'Named from Pokhara', 'named': True})
    ram.post('/suggestions', {'body': 'Anonymous from somewhere'})
    old = Suggestion.objects.get(body='Anonymous from somewhere')
    Suggestion.objects.filter(pk=old.pk).update(received_on=add_days(npt_today().isoformat(), -40))

    def bodies(**q):
        r = hr.get('/suggestions', q)
        assert r.status_code == 200, r.json()
        return sorted(s['body'] for s in r.json()['suggestions'])

    assert bodies(branchId=w.branch) == ['Named from head office']
    assert bodies(branchId=str(other)) == ['Named from Pokhara']
    since = add_days(npt_today().isoformat(), -7)
    assert bodies(**{'from': since}) == ['Named from Pokhara', 'Named from head office']
    assert bodies(to=add_days(npt_today().isoformat(), -30)) == ['Anonymous from somewhere']
    sid = next(s['id'] for s in hr.get('/suggestions').json()['suggestions'] if s['body'] == 'Named from Pokhara')
    hr.patch(f'/suggestions/{sid}', {'reply': 'Thank you.'})
    assert bodies(responded='yes') == ['Named from Pokhara']
    assert bodies(responded='no') == ['Anonymous from somewhere', 'Named from head office']
    assert hr.get('/suggestions', {'responded': 'maybe'}).status_code == 400
    # Another company's HR sees none of it.
    assert w.api['foreign_hr'].get('/suggestions', {'branchId': w.branch}).json()['suggestions'] == []
