"""Identity documents with their scans and the professional licence register (docs/rigo-parity CH-12)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from empora.db.models import EmployeeDocument
from empora.documents.licences import add_period
from empora.workflow import services as wf

from .test_api import call
from .world import build, upload

pytestmark = pytest.mark.django_db


def doc_for(w, employee_id: str, code: str, expiry: str | None = None) -> str:
    body = {'categoryId': w.category(w.hr, code), 'title': code, 'fileId': upload(w.hr), **({'expiryDate': expiry} if expiry else {})}
    r = call(w.hr, 'post', f'/api/v1/documents/employee/{employee_id}', body)
    assert r.status_code == 201, r.json()
    return r.json()['id']


def save_ids(w, body: dict) -> dict:
    """HR's ID edit: a request (maker-checker) that a second HR user approves."""
    r = call(w.hr, 'put', f'/api/v1/people/{w.sita_id}/profile/ids', body)
    assert r.status_code == 202, r.json()
    rid = r.json()['request']['id']
    item = next(i for i in wf.inbox_for(w.hr2) if i['objectId'] == rid)
    assert wf.decide(w.hr2, item['instanceId'], 'approve') == 'approved'
    return r.json()['request']


def test_rigos_document_types_are_there_and_the_old_codes_stay():
    w = build()
    codes = {c['code'] for c in call(w.hr, 'get', '/api/v1/documents/categories').json()['categories']}
    assert {'citizenship', 'pan_card', 'photo', 'passport', 'driving_licence', 'other', 'national_id', 'professional_licence',
            'ssf', 'aadhar_card', 'indian_pan_card', 'increment_letter'} <= codes


def test_each_id_holds_its_number_dates_and_scan():
    w = build()
    today = npt_today()
    soon = (today + timedelta(days=20)).isoformat()
    cit = doc_for(w, w.sita_id, 'citizenship')
    lic = doc_for(w, w.sita_id, 'driving_licence', (today + timedelta(days=400)).isoformat())
    body = {'citizenshipNo': '27-01-75-01234', 'citizenshipDistrict': 'Kaski', 'citizenshipIssuedOn': '2015-06-16',
            'citizenshipDocId': cit, 'licenceNo': '01-06-00012345', 'licenceCategories': ['car', 'scooter'],
            'licenceIssuedOn': '2020-01-01', 'licenceExpiry': soon, 'licenceDocId': lic,
            'passportIssueDistrict': 'Kathmandu', 'passportIssuedOn': '2022-02-02'}
    changes = {c['field']: c['to'] for c in save_ids(w, body)['summary']['changes']}
    assert (changes['citizenshipDocId'], changes['licenceCategories']) == ('Attached', 'scooter, car')
    ids = call(w.sita, 'get', f'/api/v1/people/{w.sita_id}/profile').json()['profile']['ids']
    assert (ids['citizenshipDistrict'], ids['citizenshipIssuedOn'], ids['citizenshipDocId']) == ('Kaski', '2015-06-16', cit)
    assert ids['citizenshipNo'] != '27-01-75-01234'            # masked
    assert ids['licenceCategories'] == ['scooter', 'car']       # Rigo's order
    assert (ids['licenceIssuedOn'], ids['licenceDocId'], ids['passportIssueDistrict']) == ('2020-01-01', lic, 'Kathmandu')
    # The licence's scan carries the licence's expiry, so the document expiry list shows it.
    assert EmployeeDocument.objects.get(pk=lic).expiry_date.isoformat() == soon
    expiring = call(w.hr, 'get', '/api/v1/documents/queue').json()['expiring']
    assert lic in [d['id'] for d in expiring]
    # The scan can be opened by the person.
    assert call(w.sita, 'get', f'/api/v1/documents/{cit}/file').status_code == 200
    # Saving the same again changes nothing.
    assert call(w.hr, 'put', f'/api/v1/people/{w.sita_id}/profile/ids', body).status_code == 409
    # Someone else's document, or a vehicle Rigo does not have, is refused.
    ram_doc = doc_for(w, w.ram_id, 'citizenship')
    r = call(w.hr, 'put', f'/api/v1/people/{w.sita_id}/profile/ids', {'citizenshipDocId': ram_doc})
    assert r.status_code == 400 and 'documents' in r.json()['error']
    assert call(w.hr, 'put', f'/api/v1/people/{w.sita_id}/profile/ids', {'licenceCategories': ['tractor']}).status_code == 400


def test_an_employee_asks_for_their_citizenship_with_its_scan():
    w = build()
    cats = call(w.sita, 'get', '/api/v1/documents/categories').json()['categories']
    cat = next(c['id'] for c in cats if c['code'] == 'citizenship')
    doc = call(w.sita, 'post', f'/api/v1/documents/employee/{w.sita_id}',
               {'categoryId': cat, 'title': 'Citizenship', 'fileId': upload(w.sita)}).json()['id']
    r = call(w.sita, 'post', '/api/v1/people/me/change-requests',
             {'section': 'ids', 'value': {'citizenshipDistrict': 'Kaski', 'citizenshipDocId': doc}})
    assert r.status_code == 201, r.json()
    changes = {c['field']: c for c in r.json()['request']['summary']['changes']}
    assert changes['citizenshipDocId']['to'] == 'Attached'


def test_professional_licences_and_their_register():
    w = build()
    assert call(w.sita, 'post', '/api/v1/documents/licence-types', {'name': 'Nepal Engineering Council'}).status_code == 403
    r = call(w.hr, 'post', '/api/v1/documents/licence-types', {'name': 'Nepal Engineering Council'})
    assert r.status_code == 201, r.json()
    nec = r.json()['id']
    assert call(w.hr, 'post', '/api/v1/documents/licence-types', {'name': ' nepal engineering council'}).status_code == 409
    assert [t['name'] for t in call(w.sita, 'get', '/api/v1/documents/licence-types').json()['types']] == [
        'Nepal Engineering Council']

    issued = add_period(npt_today(), -12, 'month') + timedelta(days=21)        # a year's licence ending in about 20 days
    body = {'employeeId': w.sita_id, 'typeId': nec, 'number': 'NEC-12345 Civil', 'issuedOn': issued.isoformat(),
            'validFor': 1, 'validUnit': 'year'}
    r = call(w.hr, 'post', '/api/v1/documents/licences', body)
    assert r.status_code == 400 and r.json()['error'] == 'upload the licence'
    r = call(w.hr, 'post', '/api/v1/documents/licences', {**body, 'validFor': None, 'fileId': upload(w.hr)})
    assert r.status_code == 400 and 'expiry' in r.json()['error']
    r = call(w.hr, 'post', '/api/v1/documents/licences', {**body, 'fileId': upload(w.hr)})
    assert r.status_code == 201, r.json()
    lic = r.json()['id']
    expires = add_period(issued, 1, 'year')
    rows = call(w.hr, 'get', '/api/v1/documents/licences').json()['licences']
    assert [(x['id'], x['typeName'], x['empCode'], x['expiresOn'], x['state']) for x in rows] == [
        (lic, 'Nepal Engineering Council', 'E002', expires.isoformat(), 'expiring')]
    doc = rows[0]['documentId']
    assert rows[0]['filename'] == 'doc.pdf'
    # The licence's scan is in the document expiry list (and so its reminders).
    assert doc in [d['id'] for d in call(w.hr, 'get', '/api/v1/documents/queue').json()['expiring']]
    assert len(call(w.hr, 'get', '/api/v1/documents/licences', {'expiring': 30}).json()['licences']) == 1
    assert call(w.hr, 'get', '/api/v1/documents/licences', {'q': 'sita'}).json()['licences'][0]['id'] == lic

    # The person sees their own; nobody else's.
    assert [x['id'] for x in call(w.sita, 'get', '/api/v1/documents/licences').json()['licences']] == [lic]
    assert call(w.peer, 'get', '/api/v1/documents/licences').json()['licences'] == []
    assert call(w.sita, 'get', '/api/v1/documents/licences', {'employeeId': w.ram_id}).status_code == 403
    assert call(w.foreign_hr, 'get', '/api/v1/documents/licences').json()['licences'] == []
    assert call(w.foreign_hr, 'patch', f'/api/v1/documents/licences/{lic}', body).status_code in (400, 404)

    # Renewed: a new expiry moves the scan's expiry too.
    later = (npt_today() + timedelta(days=400)).isoformat()
    r = call(w.hr, 'patch', f'/api/v1/documents/licences/{lic}', {**body, 'validFor': None, 'expiresOn': later})
    assert r.status_code == 200, r.json()
    assert EmployeeDocument.objects.get(pk=doc).expiry_date.isoformat() == later
    assert call(w.hr, 'get', '/api/v1/documents/licences').json()['licences'][0]['state'] == 'valid'

    # Removed from the register; the scan stays among the documents.
    assert call(w.hr, 'delete', f'/api/v1/documents/licences/{lic}').status_code == 200
    assert call(w.hr, 'get', '/api/v1/documents/licences').json()['licences'] == []
    assert EmployeeDocument.objects.filter(pk=doc, deleted_at__isnull=True).exists()
