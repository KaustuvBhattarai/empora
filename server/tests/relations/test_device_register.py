"""
The mobile device register as Rigo's tabs (docs/rigo-parity/01-core-hr-people.md CH-22): All, Change requests,
Registered, Not registered and Terminated; every device a person has had; Reset frees the phone to register again;
removing a device stops clock-ins from it at once.
"""
from __future__ import annotations

import pytest

from empora.core.errors import ForbiddenError
from empora.relations import services as S
from tests.support.sql import execute

from .test_api_relations import Api

TOKEN = 'dev-token-abcdefghijklmnopqrstuvwxyz'


def _register(user, token, label='Phone'):
    r = Api(user).post('/devices/register', {'token': token, 'label': label})
    assert r.status_code == 201, r.content
    return r.json()['id']


def _view(w, view):
    r = Api(w.hr).get('/devices', view=view)
    assert r.status_code == 200, r.content
    return r.json()


def test_register_tabs_history_and_reset(world):
    w = world
    hr = Api(w.hr)
    # Rule off: nobody is covered, so Not registered is empty.
    off = _view(w, 'unregistered')
    assert off['people'] == [] and off['required'] is False
    pol = hr.get('/policy').json()['policy']
    assert hr.put('/policy', {**pol, 'registeredDevicesOnly': True}).status_code == 200

    a = _register(w.sita, TOKEN + 'A', 'Sita phone')
    assert hr.post(f'/devices/{a}/approve').json() == {'ok': True}
    b = _register(w.sita, TOKEN + 'B', 'Sita new phone')          # a second phone while one is approved: a change request
    r = _register(w.ram, TOKEN + 'R', 'Ram phone')                # a first phone: waiting, not a change
    gone = _register(w.outsider, TOKEN + 'O', 'Leaver phone')
    assert hr.post(f'/devices/{gone}/approve').json() == {'ok': True}
    execute("UPDATE employee SET status = 'exited' WHERE emp_code = 'OUT1' AND company_id = %s", [w.company_id])

    ids = lambda v: [d['id'] for d in _view(w, v)['devices']]  # noqa: E731
    assert set(ids('all')) == {a, b, r, gone} and set(ids('all')[:2]) == {b, r}      # waiting ones first
    assert ids('changes') == [b]
    assert ids('registered') == [a]
    assert ids('terminated') == [gone]
    people = _view(w, 'unregistered')
    assert people['required'] is True
    assert {(p['emp_code'], p['waiting']) for p in people['people']} == {('E002', True), ('CM1', False)}
    assert people['counts'] == {'all': 4, 'changes': 1, 'registered': 1, 'unregistered': 2, 'terminated': 1, 'waiting': 2}
    # The old shape still answers without a view.
    assert {d['id'] for d in hr.get('/devices', status='pending').json()['devices']} == {b, r}

    # Removing a device stops clock-ins from it at once.
    S.assert_registered_device(w.company_id, str(w.sita_e.id), TOKEN + 'A')
    assert hr.post(f'/devices/{r}/reset').status_code == 409                     # reset is for an approved device
    assert hr.post(f'/devices/{a}/reset').json() == {'ok': True}
    with pytest.raises(ForbiddenError):
        S.assert_registered_device(w.company_id, str(w.sita_e.id), TOKEN + 'A')
    # Reset frees the phone: the same phone registers again (a plain removal would refuse it).
    again = _register(w.sita, TOKEN + 'A', 'Sita phone')
    assert again != a

    h = hr.get('/devices/history', employeeId=str(w.sita_e.id))
    assert h.status_code == 200
    hist = h.json()
    assert hist['employee']['emp_code'] == 'E001'
    assert {d['id']: (d['status'], d['reset']) for d in hist['devices']} == {
        a: ('revoked', True), b: ('pending', False), again: ('pending', False)}
    assert next(d for d in hist['devices'] if d['id'] == a)['decided_by_name'] == 'HR One'

    assert Api(w.sita).get('/devices/history', employeeId=str(w.sita_e.id)).status_code == 403
    assert Api(w.other_hr).get('/devices/history', employeeId=str(w.sita_e.id)).status_code == 404
    assert Api(w.other_hr).get('/devices', view='registered').json()['devices'] == []
    assert hr.get('/devices', view='nope').status_code == 400
    assert hr.get('/devices/history').status_code == 400
