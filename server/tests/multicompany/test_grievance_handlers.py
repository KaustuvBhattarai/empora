"""
SEC-C-06 across companies: the list of people who would handle a grievance (GET /relations/grievances/handlers), and
the people a complainant keeps it away from, only ever name users of the active company.
"""
from __future__ import annotations

import json

from django.test import Client

from tests.web.factories import make_employee, make_user


def call(token, method, path, body=None):
    c = Client()
    kw = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if method == 'get':
        return c.get('/api/v1' + path, body or {}, **kw)
    return getattr(c, method)('/api/v1' + path, json.dumps(body or {}), content_type='application/json', **kw)


def test_grievance_handlers_and_exclusions_stay_in_the_active_company(world):
    w = world
    worker = make_user(w.beta, roles=['employee'], employee=make_employee(w.beta), email='worker@beta.test')
    hr_b = make_user(w.beta, roles=['hr'], employee=make_employee(w.beta), email='hrb@beta.test')
    tok, _ = w.session(worker)
    names = {h['id'] for h in call(tok, 'get', '/relations/grievances/handlers').json()['handlers']}
    assert str(hr_b.id) in names and str(w.admin_c.id) not in names and str(w.solo.id) not in names
    body = {'category': 'harassment', 'subject': 'Shift lead', 'description': 'What happened', 'excludeUserIds': [str(w.admin_c.id)]}
    r = call(tok, 'post', '/relations/grievances', body)
    assert r.status_code == 400 and 'people who work in your company' in r.json()['error']
