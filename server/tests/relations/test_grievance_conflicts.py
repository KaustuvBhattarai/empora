"""
SEC-C-06: a complainant keeps a grievance away from the people it is about.

The filing form lists who would handle it (HR and the grievance committee, by name only, from
GET /relations/grievances/handlers) and sends `excludeUserIds`. Anyone left out is never told about the grievance and
cannot open it; the exclusions must be people of the company and leave at least one handler. The form used to send no
exclusions and had no list to choose from, so an HR user or committee member a grievance was about was told about it
and could read it.

Every test here fails on the code before the fix.
"""
from __future__ import annotations

from django.test import Client

from hajiri.relations import services as S
from tests.support.sql import rows
from tests.web.factories import sign_in

R = '/api/v1/relations'


class Api:
    """A browser tab of the React app (the session cookie), JSON in and out."""

    def __init__(self, user):
        self.c = Client()
        sign_in(self.c, user)

    def get(self, path, **q):
        return self.c.get(R + path, q)

    def post(self, path, body):
        return self.c.post(R + path, body, content_type='application/json')


def _grievance(**extra) -> dict:
    return {'category': 'harassment', 'subject': 'Comments at the gate', 'description': 'What happened, when and who saw it.', **extra}


def test_the_form_lists_the_handlers_and_the_one_left_out_never_hears_of_it(world):
    w = world
    S.set_committee(w.hr, {'userIds': [w.member.id]})
    handlers = Api(w.sita).get('/grievances/handlers')
    assert handlers.status_code == 200
    got = {h['id']: h for h in handlers.json()['handlers']}
    assert set(got) == {w.hr.id, w.hr2.id, w.member.id}
    assert got[w.member.id]['committee'] is True and got[w.hr.id]['committee'] is False
    assert set(got[w.hr.id]) == {'id', 'name', 'committee'}                 # names only, no e-mail or roles
    # Sita keeps it away from HR Two (the person it is about).
    filed = Api(w.sita).post('/grievances', _grievance(excludeUserIds=[w.hr2.id]))
    assert filed.status_code == 201
    gid = filed.json()['id']
    told = {str(r['user_id']) for r in rows("SELECT user_id FROM notification_outbox WHERE template = 'relations.grievance.new'")}
    assert told == {w.hr.id, w.member.id}
    assert Api(w.hr2).get(f'/grievances/{gid}').status_code == 404
    assert gid not in [g['id'] for g in Api(w.hr2).get('/grievances', scope='handle').json()['grievances']]
    assert Api(w.hr).get(f'/grievances/{gid}').status_code == 200


def test_exclusions_must_be_people_of_the_company_and_leave_a_handler(world):
    w = world
    api = Api(w.sita)
    r = api.post('/grievances', _grievance(excludeUserIds=[w.other_hr.id]))
    assert r.status_code == 400 and r.json()['error'] == 'you can only leave out people who work in your company'
    r = api.post('/grievances', _grievance(excludeUserIds=[w.hr.id, w.hr2.id]))
    assert r.status_code == 400 and r.json()['error'].startswith('that leaves nobody to handle your grievance')
    assert rows('SELECT 1 FROM grievance') == []
    # Leaving out yourself means nothing.
    ok = api.post('/grievances', _grievance(excludeUserIds=[w.sita.id]))
    assert ok.status_code == 201
    assert rows('SELECT excluded_user_ids FROM grievance') == [{'excluded_user_ids': []}]


def test_the_handlers_list_needs_an_employee_record(world):
    w = world
    assert Api(w.hr).get('/grievances/handlers').status_code == 400       # an HR account without an employee record
    assert Api(w.ram).get('/grievances/handlers').status_code == 200
