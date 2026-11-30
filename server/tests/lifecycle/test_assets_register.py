"""
Assets with employees (docs/rigo-parity/02-core-hr-events.md EV-24): the return treatment (personal use gives the asset
away, disposed retires it), the holder's branch, department and level as filters, the CSV register, and the asset
import that creates each asset and hands it over.
"""
import csv
import io
from datetime import timedelta

import pytest

from empora.core.clock import npt_today
from empora.db.models import Asset, AssetAssignment
from tests.people.conftest import Api, build_world
from tests.support.sql import execute, one
from tests.web.factories import make_employee


@pytest.fixture
def w(db):
    return build_world(join_days_ago=200)


@pytest.fixture
def a(w):
    return {k: Api(getattr(w, k)) for k in ('hr', 'sita', 'ram', 'foreign_hr')}


def _asset(api, tag, holder=None):
    aid = api.post('/lifecycle/assets', {'tag': tag, 'name': f'Laptop {tag}'}).json()['id']
    if holder:
        assert api.post(f'/lifecycle/assets/{aid}/assign', {'employeeId': holder}).status_code == 200
    return aid


def _csv(resp) -> list[dict]:
    return list(csv.DictReader(io.StringIO(resp.content.decode('utf-8-sig'))))


def test_return_treatments(w, a):
    hr = a['hr']
    kept, binned, back = (_asset(hr, t, w.sita_id) for t in ('L-1', 'L-2', 'L-3'))
    assert hr.post(f'/lifecycle/assets/{kept}/return', {'condition': 'good', 'treatment': 'personal_use'}).json() == {'ok': True}
    assert hr.post(f'/lifecycle/assets/{binned}/return', {'condition': 'poor', 'treatment': 'disposed'}).json() == {'ok': True}
    assert hr.post(f'/lifecycle/assets/{back}/return', {'condition': 'good'}).json() == {'ok': True}
    assert hr.post(f'/lifecycle/assets/{back}/return', {'condition': 'good', 'treatment': 'sold'}).status_code == 400
    status = dict(Asset.objects.filter(tag__in=['L-1', 'L-2', 'L-3']).values_list('tag', 'status'))
    assert status == {'L-1': 'given_away', 'L-2': 'retired', 'L-3': 'available'}
    # Personal use closes the hand-over: nothing is held any more, so an exit is not blocked by it.
    assert not AssetAssignment.objects.filter(asset_id=kept, returned_on__isnull=True).exists()
    assert a['sita'].get('/lifecycle/assets/mine').json()['assets'] == []
    hist = hr.get(f'/lifecycle/assets/{kept}/history').json()['history']
    assert [h['return_treatment'] for h in hist] == ['personal_use']
    assert [x['tag'] for x in hr.get('/lifecycle/assets', status='given_away').json()['assets']] == ['L-1']
    audit = one("SELECT after FROM audit_log WHERE table_name = 'asset' AND action = 'return' AND row_id = %s", [kept])
    assert audit['after']['treatment'] == 'personal_use'


def test_filters_by_holder_and_csv(w, a):
    hr = a['hr']
    co = w.company
    unit = one("INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'FIN', 'Finance') RETURNING id",
               [co.id])['id']
    sub = one("INSERT INTO org_unit (company_id, kind, code, name_en, parent_id) VALUES (%s, 'team', 'ACC', 'Accounts', %s) "
              "RETURNING id", [co.id, unit])['id']
    br2 = one("INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'BRT', 'Biratnagar') RETURNING id", [co.id])['id']
    hari = make_employee(co, code='E300', name='Hari Thapa', branch=br2, org_unit=sub, job_level='Officer')
    execute("UPDATE employee SET job_level = 'Assistant' WHERE id = %s", [w.sita_id])
    _asset(hr, 'A-1', w.sita_id)
    _asset(hr, 'A-2', str(hari.id))
    _asset(hr, 'A-3')
    tags = lambda **q: [x['tag'] for x in hr.get('/lifecycle/assets', **q).json()['assets']]  # noqa: E731
    assert tags() == ['A-1', 'A-2', 'A-3']
    assert tags(branchId=w.branch_id) == ['A-1']
    assert tags(branchId=str(br2)) == ['A-2']
    assert tags(orgUnitId=str(unit)) == ['A-2']                  # the units below a department count
    assert tags(jobLevel='officer') == ['A-2']
    body = hr.get('/lifecycle/assets').json()
    assert {'Assistant', 'Officer'} <= set(body['levels'])
    row = next(x for x in body['assets'] if x['tag'] == 'A-2')
    assert (row['branch_name'], row['department_name'], row['job_level']) == ('Biratnagar', 'Accounts', 'Officer')
    assert a['foreign_hr'].get('/lifecycle/assets', branchId=str(br2)).json()['assets'] == []

    r = hr.get('/lifecycle/assets.csv')
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    rows = {x['Asset tag']: x for x in _csv(r)}
    assert set(rows) == {'A-1', 'A-2', 'A-3'}
    assert (rows['A-2']['Employee code'], rows['A-2']['Branch'], rows['A-2']['Department'], rows['A-2']['Status']) == \
        ('E300', 'Biratnagar', 'Accounts', 'With employee')
    assert rows['A-1']['Branch'] == 'Kathmandu' and rows['A-3']['Employee code'] == ''
    assert [x['Asset tag'] for x in _csv(hr.get('/lifecycle/assets.csv', branchId=str(br2)))] == ['A-2']
    assert a['sita'].get('/lifecycle/assets.csv').status_code == 403


def test_import_creates_and_assigns(w, a):
    hr = a['hr']
    _asset(hr, 'OLD-1')
    given = (npt_today() - timedelta(days=10)).isoformat()          # after Sita joined (200 days ago)
    sheet = ('Asset Tag,Asset Name,Asset Type,Serial No,Condition,Purchase Date,Cost,Employee Code,Assigned On\r\n'
             f'IMP-1,Dell Latitude,Laptop,SN1,Good,2025-04-01,"85,000",E001,{given}\r\n'
             'IMP-2,Nokia 105,Phone,,new,,,,\r\n'
             'OLD-1,Duplicate,Laptop,,,,,,\r\n'
             'IMP-3,Bad person,Laptop,,,,,E999,\r\n'
             'IMP-4,Bad condition,Laptop,,shiny,,,,\r\n')
    dry = hr.client.post('/api/v1/lifecycle/assets/import?dryRun=true', sheet, content_type='text/csv', **hr.headers)
    assert dry.status_code == 200, dry.content
    d = dry.json()
    assert (d['total'], d['ok'], d['imported'], d['assigned']) == (5, 2, 0, 1)
    assert {i['row']: i['tag'] for i in d['issues']} == {4: 'OLD-1', 5: 'IMP-3', 6: 'IMP-4'}
    assert 'already exists' in d['issues'][0]['message'] and 'E999' in d['issues'][1]['message']
    assert not Asset.objects.filter(tag='IMP-1').exists()

    r = hr.post('/lifecycle/assets/import', {'csv': sheet})
    assert r.status_code == 200 and r.json()['imported'] == 2
    rows = {x['tag']: x for x in hr.get('/lifecycle/assets').json()['assets']}
    one_ = rows['IMP-1']
    assert (one_['status'], one_['emp_code'], one_['assigned_on'], one_['type_name'], one_['cost'], one_['serial']) == \
        ('assigned', 'E001', given, 'Laptop', '85000.00', 'SN1')
    assert (rows['IMP-2']['status'], rows['IMP-2']['condition'], rows['IMP-2']['type_name']) == ('available', 'new', 'Phone')
    assert [x['tag'] for x in a['sita'].get('/lifecycle/assets/mine').json()['assets']] == ['IMP-1']
    assert one("SELECT count(*) AS n FROM audit_log WHERE table_name = 'asset' AND action = 'import'")['n'] == 1
    # A second run finds the tags taken; BS dates are read when asked for.
    again = hr.post('/lifecycle/assets/import', {'csv': sheet}).json()
    assert again['imported'] == 0 and len(again['issues']) == 5
    bs = hr.client.post('/api/v1/lifecycle/assets/import?dates=bs', 'tag,name,purchase_date\r\nBS-1,Printer,2082-01-01\r\n',
                        content_type='text/csv', **hr.headers)
    assert bs.json()['imported'] == 1
    assert str(Asset.objects.get(tag='BS-1').purchase_date) == '2025-04-14'
    assert hr.post('/lifecycle/assets/import', {'csv': 'serial\r\nX\r\n'}).status_code == 400
    assert a['sita'].post('/lifecycle/assets/import', {'csv': sheet}).status_code == 403
