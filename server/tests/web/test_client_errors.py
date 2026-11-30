"""POST /api/v1/client-errors (UX-001): a crash in the React app becomes one log line, never a stored row."""
from __future__ import annotations

import json
import logging

import pytest
from django.test import Client

from empora.web import client_errors
from tests.web.factories import make_company, signed_in_client

URL = '/api/v1/client-errors'


@pytest.fixture(autouse=True)
def fresh_limits():
    client_errors.reset_limits()
    yield
    client_errors.reset_limits()


def _post(client, body):
    return client.post(URL, data=json.dumps(body), content_type='application/json')


def _lines(caplog):
    return [json.loads(r.getMessage().split(' ', 2)[2]) for r in caplog.records if r.name == 'empora.client']


def test_an_anonymous_report_is_logged(db, caplog):
    caplog.set_level(logging.WARNING, logger='empora.client')
    r = _post(Client(), {'reference': 'E-7KQ2MD', 'message': "Cannot read properties of undefined (reading 'length')",
                         'path': '/login', 'kind': 'render'})
    assert r.status_code == 204
    [line] = _lines(caplog)
    assert line['reference'] == 'E-7KQ2MD' and line['path'] == '/login' and line['user'] is None


def test_a_signed_in_report_names_the_account_and_company(db, caplog):
    caplog.set_level(logging.WARNING, logger='empora.client')
    company = make_company('CRSH', 'Crash Pvt. Ltd.')
    client, user = signed_in_client(company, roles=['employee'])
    assert _post(client, {'reference': 'E-1', 'message': 'boom', 'path': '/me/leave'}).status_code == 204
    [line] = _lines(caplog)
    assert line['user'] == str(user.id) and line['company'] == str(company.id)


def test_texts_are_shortened_and_control_characters_removed(db, caplog):
    caplog.set_level(logging.WARNING, logger='empora.client')
    _post(Client(), {'reference': 'E-2', 'message': 'line one\nline two\x1b[31m' + 'x' * 2000, 'stack': 's' * 9000})
    [line] = _lines(caplog)
    assert '\x1b' not in line['message'] and len(line['message']) == 500 and len(line['stack']) == 4000
    assert line['message'].startswith('line one\nline two ')


def test_one_sender_cannot_fill_the_log(db, caplog):
    caplog.set_level(logging.WARNING, logger='empora.client')
    client = Client()
    for i in range(client_errors.PER_SENDER + 5):
        assert _post(client, {'reference': f'E-{i}', 'message': 'again'}).status_code == 204
    assert len(_lines(caplog)) == client_errors.PER_SENDER


def test_a_body_over_the_limit_is_refused(db):
    r = _post(Client(), {'message': 'x' * (client_errors.MAX_BYTES + 10)})
    assert r.status_code in (400, 413)
