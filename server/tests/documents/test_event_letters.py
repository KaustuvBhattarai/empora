"""
The event letter queue and the letter log's filters (EV-17), as RigoHR's Employee Event Letters and Letter Generation
History: an applied event whose kind has a template is Not processed; generating its letter (only when HR asks) issues
it with a reference number, keeps the event on the letter and marks the event Processed; many events can be marked
processed at once; the log filters by date, event kind, template, event or other letter, and who issued it.
"""
from __future__ import annotations

import pytest
from django.db import transaction

from empora.core.clock import npt_today
from empora.people.career import record_career_event
from tests.support.sql import one

from .test_api_contract import Apps, a  # noqa: F401 (fixture)
from .world import add_days, outbox

pytestmark = pytest.mark.django_db


def _promote(a: Apps, employee_id: str, name: str) -> str:
    cid = str(a.w.co.id)
    d = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, %s, %s) RETURNING id",
                [cid, name[:3].upper(), name])['id'])
    with transaction.atomic():
        ev = record_career_event(company_id=cid, employee_id=employee_id, kind='promotion', effective_date=npt_today(),
                                 details={'designationId': d, 'reason': 'Annual review'})
    assert ev['status'] == 'applied'
    return ev['id']


def test_event_letter_queue(a: Apps):
    first = _promote(a, a.w.sita_id, 'Supervisor')
    second = _promote(a, a.w.peer_id, 'Team lead')
    # No template for promotions yet: nothing is queued.
    assert a.hr.get('/documents/event-letters').json()['events'] == []
    r = a.hr.post('/documents/templates', {'code': 'promo_letter', 'name': 'Promotion letter', 'subject': 'Promotion',
                                           'body': 'You are promoted to {{event.designation}} from {{event.date}}.',
                                           'careerKind': 'promotion'})
    assert r.status_code == 201, r.json()
    q = a.hr.get('/documents/event-letters').json()
    rows = {e['id']: e for e in q['events']}
    assert set(rows) == {first, second} and q['counts'] == {'pending': 2, 'processed': 0}
    assert rows[first]['stateLabel'] == 'Not processed' and rows[first]['template']['name'] == 'Promotion letter'
    assert {'label': 'Designation', 'from': 'Software Engineer', 'to': 'Supervisor'} in rows[first]['changes']
    assert q['kinds'] == [{'value': 'promotion', 'label': 'Promotion'}]
    mails = outbox('letter.issued')
    # Generating issues the letter with a reference number and marks the event processed.
    g = a.hr.post(f'/documents/event-letters/{first}/issue', {})
    assert g.status_code == 201, g.json()
    assert g.json()['refNo'].startswith('HR/')
    html = a.hr.get(f"/documents/letters/{g.json()['id']}/html").content.decode()
    assert 'You are promoted to Supervisor' in html
    q = a.hr.get('/documents/event-letters').json()
    assert [e['id'] for e in q['events']] == [second] and q['counts'] == {'pending': 1, 'processed': 1}
    done = a.hr.get('/documents/event-letters', {'state': 'processed'}).json()['events']
    assert done[0]['letter']['refNo'] == g.json()['refNo'] and done[0]['stateLabel'] == 'Processed'
    # The letter is the employee's (one notification for the issued letter, nothing sent for the queue itself).
    assert outbox('letter.issued') > mails
    # Many at once: marked processed without a letter.
    m = a.hr.post('/documents/event-letters/mark-processed', {'ids': [first, second]})
    assert m.json() == {'ok': True, 'count': 1}
    assert a.hr.get('/documents/event-letters').json()['counts'] == {'pending': 0, 'processed': 2}
    # Only HR; and another company's HR sees nothing and cannot generate.
    assert a.sita.get('/documents/event-letters').status_code == 403
    assert a.foreign_hr.get('/documents/event-letters').json()['events'] == []
    assert a.foreign_hr.post(f'/documents/event-letters/{second}/issue', {}).status_code == 404

    # The log: by type, kind, template, issuer and dates.
    a.hr.post('/documents/letters', {'templateId': a.template('experience'), 'employeeId': a.w.sita_id, 'allowMissing': True})
    log = a.hr.get('/documents/letters').json()
    assert {x['id'] for x in log['issuers']} == {str(a.w.hr.id)}
    ev_rows = a.hr.get('/documents/letters', {'type': 'event'}).json()['letters']
    assert [x['id'] for x in ev_rows] == [g.json()['id']] and ev_rows[0]['career_event_id'] == first
    assert g.json()['id'] not in {x['id'] for x in a.hr.get('/documents/letters', {'type': 'other'}).json()['letters']}
    assert [x['id'] for x in a.hr.get('/documents/letters', {'kind': 'promotion'}).json()['letters']] == [g.json()['id']]
    tid = r.json()['id']
    assert [x['id'] for x in a.hr.get('/documents/letters', {'templateId': tid}).json()['letters']] == [g.json()['id']]
    today = npt_today().isoformat()
    assert len(a.hr.get('/documents/letters', {'from': today, 'to': today}).json()['letters']) == 2
    assert a.hr.get('/documents/letters', {'from': add_days(today, 1)}).json()['letters'] == []
    assert a.hr.get('/documents/letters', {'issuedBy': str(a.w.hr2.id)}).json()['letters'] == []
