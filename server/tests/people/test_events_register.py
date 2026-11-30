"""
The employee events register (EV-9), as RigoHR's Employee Events: every employee's career events and the career
changes waiting for a second HR user, by state (waiting, scheduled, applied, declined, cancelled), with the category,
reason, effective date and before and after values; filters, paging, a CSV, and the event's document.
"""
import csv
import io
from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from tests.people.conftest import PDF, Api, build_world, upload
from tests.support.sql import execute, one
from tests.web.factories import set_safeguards


def plus(n: int) -> str:
    return (npt_today() + timedelta(days=n)).isoformat()


@pytest.fixture
def w(db):
    w = build_world(join_days_ago=400)
    cid = w.company.id
    w.designation = str(one("INSERT INTO designation (company_id, code, name_en) VALUES (%s, 'SUP', 'Supervisor') RETURNING id",
                            [cid])['id'])
    w.branch2 = str(one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'BRT', 'Birgunj') RETURNING id", [cid])['id'])
    execute("UPDATE employee SET designation = 'Operator' WHERE id = %s", [w.sita_id])
    return w


def rows(api, **q):
    return api.get('/people/events', **q).json()


def test_events_of_every_employee_by_state_with_before_and_after(w):
    hr = Api(w.hr)
    file_id = upload(w.hr, 'career_event', PDF, 'order.pdf')
    r = hr.post(f'/people/{w.sita_id}/career', {'kind': 'promotion', 'effectiveDate': plus(0), 'fileId': file_id,
                                                 'details': {'designationId': w.designation, 'reason': 'Annual review'}})
    assert r.status_code == 201, r.json()
    promo = r.json()['event']['id']
    r = hr.post(f'/people/{w.ram_id}/career', {'kind': 'transfer', 'effectiveDate': plus(10), 'details': {'branchId': w.branch2}})
    assert r.status_code == 201 and r.json()['event']['status'] == 'scheduled'
    moved = r.json()['event']['id']

    applied = rows(hr, state='applied')
    assert applied['counts'] == {'waiting': 0, 'scheduled': 1, 'applied': 1, 'declined': 0, 'cancelled': 0}
    ev = next(x for x in applied['events'] if x['id'] == promo)
    assert (ev['name'], ev['event'], ev['categoryLabel'], ev['reason'], ev['state']) == (
        'Sita Sharma', 'Promotion', 'Position change', 'Annual review', 'applied')
    assert {'label': 'Designation', 'from': 'Operator', 'to': 'Supervisor'} in ev['changes']
    assert ev['file']['filename'] == 'order.pdf'
    # The document opens from the event.
    f = hr.get(f'/people/events/{promo}/file')
    assert f.status_code == 200 and f.content.startswith(b'%PDF')
    assert hr.get(f'/people/events/{moved}/file').status_code == 404

    scheduled = rows(hr, state='scheduled')['events']
    assert [x['id'] for x in scheduled] == [moved]
    assert scheduled[0]['changes'] == [{'label': 'Branch', 'from': 'Kathmandu', 'to': 'Birgunj'}]

    # A cancelled event is under Cancelled.
    assert hr.post(f'/people/{w.ram_id}/career/{moved}/cancel').status_code in (200, 204)
    assert [x['id'] for x in rows(hr, state='cancelled')['events']] == [moved]


def test_a_change_waiting_for_the_second_hr_user_shows_waiting_then_declined(w):
    set_safeguards(w.company, maker_checker=True)
    hr = Api(w.hr)
    file_id = upload(w.hr, 'career_event', PDF, 'transfer.pdf')
    r = hr.post(f'/people/{w.peer_id}/career', {'kind': 'transfer', 'effectiveDate': plus(3), 'fileId': file_id,
                                                 'details': {'branchId': w.branch2, 'reason': 'Plant needs'}})
    assert r.status_code == 202 and r.json()['pending'] is True
    req = r.json()['requestId']
    waiting = rows(hr, state='waiting')
    assert waiting['counts']['waiting'] == 1
    x = waiting['events'][0]
    assert (x['id'], x['source'], x['state'], x['event'], x['reason'], x['effectiveDate']) == (
        req, 'request', 'waiting', 'Transfer', 'Plant needs', plus(3))
    assert x['changes'] == [{'label': 'Branch', 'from': 'Kathmandu', 'to': 'Birgunj'}]
    assert hr.get(f'/people/events/{req}/file').content.startswith(b'%PDF')

    inst = one("SELECT id FROM workflow_instance WHERE object_id = %s", [req])['id']
    assert Api(w.hr2).post(f'/workflow/{inst}/reject', {'reason': 'Not now'}).status_code == 200
    declined = rows(hr, state='declined')
    assert declined['counts']['waiting'] == 0 and declined['counts']['declined'] == 1
    assert declined['events'][0]['decisionReason'] == 'Not now'

    # Approved, it becomes the event, with its document.
    file_id = upload(w.hr, 'career_event', PDF, 'again.pdf')
    r = hr.post(f'/people/{w.peer_id}/career', {'kind': 'transfer', 'effectiveDate': plus(0), 'fileId': file_id,
                                                 'details': {'branchId': w.branch2}})
    inst = one("SELECT id FROM workflow_instance WHERE object_id = %s", [r.json()['requestId']])['id']
    assert Api(w.hr2).post(f'/workflow/{inst}/approve').status_code == 200
    applied = rows(hr, state='applied')['events']
    assert len(applied) == 1 and applied[0]['file']['filename'] == 'again.pdf'
    assert hr.get(f"/people/events/{applied[0]['id']}/file").status_code == 200


def test_filters_paging_and_the_csv(w):
    hr = Api(w.hr)
    for n in range(3):
        hr.post(f'/people/{w.sita_id}/career', {'kind': 'note', 'effectiveDate': plus(-n), 'note': f'note {n}'})
    hr.post(f'/people/{w.ram_id}/career', {'kind': 'transfer', 'effectiveDate': plus(0), 'details': {'branchId': w.branch2}})
    assert rows(hr, state='applied')['total'] == 4
    page = rows(hr, state='applied', pageSize=2, page=2)
    assert page['total'] == 4 and len(page['events']) == 2
    assert {x['name'] for x in rows(hr, state='applied', employeeId=w.ram_id)['events']} == {'Ram Bahadur'}
    assert [x['kind'] for x in rows(hr, state='applied', category='transfer')['events']] == ['transfer']
    assert len(rows(hr, state='applied', **{'from': plus(-1), 'to': plus(0)})['events']) == 3
    # The place on the event's date: the transfer is under the branch it moved Ram to.
    assert [x['kind'] for x in rows(hr, state='applied', branchId=w.branch2)['events']] == ['transfer']

    res = hr.get('/people/events.csv', state='applied', category='transfer')
    assert res.status_code == 200 and 'employee-events-applied.csv' in res['Content-Disposition']
    data = list(csv.DictReader(io.StringIO(res.content.decode('utf-8-sig'))))
    assert list(data[0]) == ['Employee code', 'Employee', 'Event category', 'Event', 'Event reason', 'Effective date (BS)',
                             'Effective date (AD)', 'Before', 'After', 'State', 'Requested by', 'Requested on (BS)', 'Requested on (AD)']
    assert (data[0]['Employee code'], data[0]['Before'], data[0]['After'], data[0]['State']) == (
        'E002', 'Branch: Kathmandu', 'Branch: Birgunj', 'Applied')
    assert data[0]['Effective date (BS)'] and data[0]['Effective date (BS)'] != data[0]['Effective date (AD)']


def test_only_hr_and_only_their_company(w):
    Api(w.hr).post(f'/people/{w.sita_id}/career', {'kind': 'note', 'effectiveDate': plus(0)})
    assert Api(w.ram).get('/people/events').status_code == 403
    assert Api(w.ram).get('/people/events.csv').status_code == 403
    foreign = rows(Api(w.foreign_hr), state='applied')
    assert foreign['events'] == [] and foreign['counts']['applied'] == 0
    ev = rows(Api(w.hr), state='applied')['events'][0]['id']
    assert Api(w.foreign_hr).get(f'/people/events/{ev}/file').status_code == 404
    # Someone else's upload, or one for another purpose, is not attached.
    other = upload(w.hr2, 'career_event', PDF)
    r = Api(w.hr).post(f'/people/{w.sita_id}/career', {'kind': 'note', 'effectiveDate': plus(0), 'fileId': other})
    assert r.status_code == 403
