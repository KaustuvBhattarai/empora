"""
The employees page (UX-008, PERF-004): one sorted page with the total instead of the whole company, and the filtered
list as a streamed, audited CSV. Without paging parameters the answer keeps its old shape for the pickers.
"""
import pytest

from empora.db.models import AuditLog
from tests.people.conftest import Api, build_world
from tests.support.sql import execute
from tests.web.factories import make_employee


@pytest.fixture
def world(db):
    return build_world()


def _codes(resp) -> list[str]:
    return [e['emp_code'] for e in resp.json()['employees']]


def test_without_paging_the_whole_list_comes_back_as_before(world):
    r = Api(world.hr).get('/employees')
    assert r.status_code == 200
    assert set(r.json()) == {'employees'}
    assert _codes(r) == ['E001', 'E002', 'E077']


def test_one_page_with_the_total(world):
    api = Api(world.hr)
    first = api.get('/employees', page=1, pageSize=2)
    assert first.status_code == 200
    body = first.json()
    assert (body['total'], body['page'], body['pageSize']) == (3, 1, 2)
    assert _codes(first) == ['E001', 'E002']
    assert _codes(api.get('/employees', page=2, pageSize=2)) == ['E077']
    # A page past the end (a filter narrowed the list) shows the last one.
    late = api.get('/employees', page=9, pageSize=2).json()
    assert (late['page'], [e['emp_code'] for e in late['employees']]) == (2, ['E077'])


def test_sorted_by_the_column_asked_for(world):
    api = Api(world.hr)
    assert _codes(api.get('/employees', page=1, sort='name')) == ['E077', 'E002', 'E001']
    assert _codes(api.get('/employees', page=1, sort='name', order='desc')) == ['E001', 'E002', 'E077']
    assert _codes(api.get('/employees', page=1, sort='code', order='desc')) == ['E077', 'E002', 'E001']
    # Equal join dates fall back to the code, so the order is the same on every page.
    assert _codes(api.get('/employees', page=1, sort='joined')) == ['E001', 'E002', 'E077']
    assert _codes(api.get('/employees', page=1, sort='joined', order='desc')) == ['E077', 'E001', 'E002']


def test_no_join_date_sorts_last_either_way(world):
    execute('UPDATE employee SET join_date = NULL WHERE id = %s', [world.sita_id])
    api = Api(world.hr)
    assert _codes(api.get('/employees', page=1, sort='joined'))[-1] == 'E001'
    assert _codes(api.get('/employees', page=1, sort='joined', order='desc'))[-1] == 'E001'


def test_a_manager_pages_through_their_own_people_only(world):
    body = Api(world.ram).get('/employees', page=1, pageSize=50).json()
    assert body['total'] == 2
    assert {e['emp_code'] for e in body['employees']} == {'E001', 'E002'}


@pytest.mark.parametrize('params', [{'page': 0}, {'page': 1, 'pageSize': 500}, {'page': 1, 'sort': 'salary'},
                                    {'page': 1, 'order': 'up'}, {'format': 'xlsx'}])
def test_bad_paging_values_are_refused(world, params):
    assert Api(world.hr).get('/employees', **params).status_code == 400


def _csv(resp) -> list[list[str]]:
    import csv
    import io
    text = b''.join(resp.streaming_content).decode('utf-8')
    assert text.startswith('﻿')
    return list(csv.reader(io.StringIO(text[1:])))


def test_the_csv_is_streamed_filtered_sorted_and_audited(world):
    make_employee(world.company, code='E100', name='=HYPERLINK("http://x")', branch=world.branch_id)
    r = Api(world.hr).get('/employees', format='csv', sort='name', order='desc', search='r')
    assert r.status_code == 200
    assert r.streaming
    assert r['Content-Type'].startswith('text/csv')
    assert 'filename="employees.csv"' in r['Content-Disposition']
    rows = _csv(r)
    header, body = rows[0], rows[1:]
    assert header[:2] == ['Employee code', 'Name'] and 'Branch' in header
    assert not {'SSF ID', 'PAN', 'Bank account'} & set(header)
    names = [row[1] for row in body]
    assert names == ['Sita Sharma', 'Ram Bahadur', 'Peer Person', '\'=HYPERLINK("http://x")']
    assert body[0][header.index('Branch')] == 'Kathmandu'
    log = AuditLog.objects.filter(action='export', table_name='employee').latest('id')
    assert log.after['rows'] == 4
    assert log.after['filters'] == {'search': 'r', 'sort': 'name', 'order': 'desc'}


def test_the_csv_follows_the_same_scope_as_the_list(world):
    assert Api(world.sita).get('/employees', format='csv').status_code == 403
    rows = _csv(Api(world.ram).get('/employees', format='csv'))
    assert sorted(r[0] for r in rows[1:]) == ['E001', 'E002']
    foreign = _csv(Api(world.foreign_hr).get('/employees', format='csv'))
    assert foreign[1:] == []


def test_a_pan_lookup_export_is_noted_without_the_number(world):
    r = Api(world.hr).get('/employees', format='csv', pan='123456789')
    assert r.status_code == 200
    _csv(r)
    log = AuditLog.objects.filter(action='export', table_name='employee').latest('id')
    assert log.after.get('panLookup') is True
    assert '123456789' not in str(log.after)
