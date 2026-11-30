"""
Levels, units and locations as managed lists (docs/rigo-parity CH-3): people keep Rigo's text, the list item follows it;
the Level import; levels sorted by rank in the report builder.
"""
from __future__ import annotations

from django.test import Client

from empora.db.models import Employee, JobLevel, WorkLocation
from empora.imports import service
from empora.people import lists
from empora.reports import service as reports

from .conftest import csv_of, upload


def ids(emp_id):
    return Employee.objects.filter(pk=emp_id).values('job_level', 'job_level_ref_id', 'business_unit_ref_id',
                                                       'work_location', 'work_location_ref_id').get()


def test_items_follow_the_texts_people_have(w):
    Employee.objects.filter(pk=w.sita).update(job_level='Officer', work_location='Factory')
    Employee.objects.filter(pk=w.ram).update(job_level=' officer ')
    out = lists.list_items(w.hr, 'levels')
    assert out == {'items': [], 'unlisted': [{'text': ' officer ', 'count': 1}, {'text': 'Officer', 'count': 1}]}

    # Adding the item links everyone whose text names it (case and outer spaces aside); their text stays as it was.
    lvl = lists.create_item(w.hr, 'levels', {'code': 'OFF', 'nameEn': 'Officer', 'rank': 5})
    assert ids(w.sita)['job_level_ref_id'] == ids(w.ram)['job_level_ref_id'] and str(ids(w.sita)['job_level_ref_id']) == lvl['id']
    assert ids(w.ram)['job_level'] == ' officer '
    out = lists.list_items(w.hr, 'levels')
    assert out['unlisted'] == [] and out['items'][0]['headcount'] == 2

    # Renaming it renames it on the people who have it.
    lists.update_item(w.hr, 'levels', lvl['id'], {'nameEn': 'Senior Officer'})
    assert ids(w.sita)['job_level'] == ids(w.ram)['job_level'] == 'Senior Officer'
    # A person's text that names no item clears the link.
    Employee.objects.filter(pk=w.sita).update(job_level='Director')
    assert ids(w.sita)['job_level_ref_id'] is None

    loc = lists.create_item(w.hr, 'locations', {'code': 'FAC', 'nameEn': 'Factory', 'branchId': w.branch_id})
    assert str(ids(w.sita)['work_location_ref_id']) == loc['id']
    assert WorkLocation.objects.get(pk=loc['id']).branch_id is not None

    # Levels in rank order (none last); codes and names are unique.
    lists.create_item(w.hr, 'levels', {'code': 'DIR', 'nameEn': 'Director', 'rank': 1})
    lists.create_item(w.hr, 'levels', {'code': 'HLP', 'nameEn': 'Helper'})
    assert [i['name_en'] for i in lists.list_items(w.hr, 'levels')['items']] == ['Director', 'Senior Officer', 'Helper']
    c = Client()
    hr = {'HTTP_AUTHORIZATION': f'Bearer {w.hr_token}'}
    r = c.post('/api/v1/people/structure/levels', {'code': 'DIR', 'nameEn': 'Other'}, content_type='application/json', **hr)
    assert r.status_code == 409
    r = c.post('/api/v1/people/structure/business-units', {'code': 'HKU', 'nameEn': 'HKU'}, content_type='application/json', **hr)
    assert r.status_code == 201
    emp = {'HTTP_AUTHORIZATION': f'Bearer {w.employee_token}'}
    assert c.post('/api/v1/people/structure/levels', {'code': 'X', 'nameEn': 'X'}, content_type='application/json',
                  **emp).status_code == 403
    got = c.get('/api/v1/people/structure/levels', **emp).json()
    assert len(got['items']) == 3 and got['unlisted'] == []


def test_level_import_and_reports_by_rank(w):
    sheet = [['Level Code', 'Level Name', 'Rank'], ['L1', 'Director', '1'], ['', 'Officer', '5'], ['', 'Assistant', '9']]
    job = upload(w.hr, 'level', csv_of(sheet))['job']
    assert (job['ok'], job['issues']) == (3, 0)
    service.apply(w.hr, job['id'])
    assert list(JobLevel.objects.filter(company_id=w.company_id).order_by('rank').values_list('code', 'name_en', 'rank')) == [
        ('L1', 'Director', 1), ('Officer', 'Officer', 5), ('Assistant', 'Assistant', 9)]
    job = upload(w.hr, 'level', csv_of(sheet))['job']
    assert job['unchanged'] == 3
    service.cancel(w.hr, job['id'])

    # The basic import keeps a level that is not in the list, and says so.
    basic = [['EID', 'Name', 'Join date', 'Level'], ['E101', 'Hari Rai', '2026-01-01', 'Officer'],
             ['E102', 'Gita Rai', '2026-01-01', 'Trainee']]
    job = upload(w.hr, 'basic', csv_of(basic))['job']
    rows = service.get_job(w.hr, job['id'])['rows']
    assert rows[0]['warnings'] == [] and rows[1]['warnings'] == [
        'Level "Trainee" is not in the list of levels (Employees › Org structure); it is kept as given']
    service.apply(w.hr, job['id'])
    assert Employee.objects.filter(company_id=w.company_id, emp_code='E102').values_list('job_level', flat=True).get() == 'Trainee'

    Employee.objects.filter(pk=w.sita).update(job_level='Assistant')
    Employee.objects.filter(pk=w.ram).update(job_level='Director')
    out = reports.run_adhoc(w.hr, {'dataset': 'employees', 'columns': ['emp_code', 'job_level', 'level_rank'],
                                   'sort': {'column': 'level_rank'}})
    assert [(r['emp_code'], r['level_rank']) for r in out['rows']][:3] == [('E002', 1), ('E101', 5), ('E001', 9)]
