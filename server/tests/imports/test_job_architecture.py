"""
Job architecture (docs/rigo-parity/10-admin.md AD-11): levels with Rigo's job type, job families, job titles open to
several levels with a family, category and order, the import of both from Rigo's sheets, the warning for a person whose
level is not one of their title's levels, and the employee list filters.
"""
import json

import pytest
from django.test import Client

from empora.core.errors import BadRequestError, ConflictError, ForbiddenError
from empora.db.models import Designation, DesignationLevel, Employee, JobFamily, JobLevel
from empora.employees import service as employees
from empora.imports import service
from empora.people import job_architecture as ja
from empora.people import lists
from empora.people import service as people
from tests.web.factories import make_company, make_user

from .conftest import csv_of, upload

J = 'application/json'


def _levels(w, *names):
    return [str(JobLevel.objects.create(company_id=w.company_id, code=n[:20], name_en=n, rank=i + 1).id)
            for i, n in enumerate(names)]


def test_a_title_sits_on_several_levels_with_its_family_category_and_order(w):
    mid, senior, officer = _levels(w, 'Mid Level', 'Senior Level', 'Officer')
    fam = ja.create_family(w.hr, {'nameEn': 'Finance', 'code': 'FIN'})
    t = people.create_designation(w.hr, {'code': 'MGR', 'nameEn': 'Manager', 'levelIds': [senior, mid],
                                         'familyId': fam['id'], 'category': 'administration', 'sortOrder': 3})
    assert t['level_ids'] == [mid, senior]            # in rank order
    assert (t['job_family_id'], t['category'], t['sort_order']) == (fam['id'], 'administration', 3)
    t = people.update_designation(w.hr, t['id'], {'levelIds': [officer]})
    assert t['level_ids'] == [officer] and t['category'] == 'administration'
    row = next(d for d in people.structure(w.hr)['designations'] if d['id'] == t['id'])
    assert row['level_ids'] == [officer] and row['job_family_id'] == fam['id']
    assert ja.list_families(w.hr)['items'] == [{'id': fam['id'], 'code': 'FIN', 'name_en': 'Finance', 'active': True, 'titles': 1}]


def test_levels_and_families_of_another_company_are_refused(w):
    other = make_company('OTHER', 'Other Ltd')
    foreign = JobLevel.objects.create(company_id=other.id, code='X', name_en='Elsewhere')
    fam = JobFamily.objects.create(company_id=other.id, name_en='Elsewhere')
    with pytest.raises(BadRequestError):
        people.create_designation(w.hr, {'code': 'T1', 'nameEn': 'Title', 'levelIds': [str(foreign.id)]})
    with pytest.raises(BadRequestError):
        people.create_designation(w.hr, {'code': 'T2', 'nameEn': 'Title 2', 'familyId': str(fam.id)})
    other_hr = make_user(other, roles=('hr',))
    assert ja.list_families(other_hr)['items'][0]['name_en'] == 'Elsewhere'
    assert all(i['name_en'] != 'Elsewhere' for i in ja.list_families(w.hr)['items'])
    with pytest.raises(Exception):
        ja.update_family(w.hr, str(fam.id), {'nameEn': 'Mine'})


def test_a_level_or_family_in_use_cannot_be_deleted_and_a_disabled_one_stays_on_records(w):
    used, free = _levels(w, 'Officer', 'Spare')
    Employee.objects.filter(pk=w.sita).update(job_level='Officer')
    with pytest.raises(ConflictError):
        ja.delete_level(w.hr, used)
    ja.delete_level(w.hr, free)
    assert not JobLevel.objects.filter(pk=free).exists()
    lists.update_item(w.hr, 'levels', used, {'active': False, 'jobType': 'clerical'})
    assert Employee.objects.get(pk=w.sita).job_level_ref_id is not None
    item = next(i for i in lists.list_items(w.hr, 'levels')['items'] if i['id'] == used)
    assert (item['active'], item['job_type']) == (False, 'clerical')

    fam = ja.create_family(w.hr, {'nameEn': 'Operations'})
    people.create_designation(w.hr, {'code': 'OP', 'nameEn': 'Operator', 'familyId': fam['id']})
    with pytest.raises(ConflictError):
        ja.delete_family(w.hr, fam['id'])
    with pytest.raises(ConflictError):
        ja.create_family(w.hr, {'nameEn': ' operations '})
    spare = ja.create_family(w.hr, {'nameEn': 'Spare'})
    ja.delete_family(w.hr, spare['id'])
    with pytest.raises(ForbiddenError):
        ja.create_family(w.employee, {'nameEn': 'Nope'})


def test_the_api_for_families_and_level_delete(w):
    c = Client()
    hr = {'HTTP_AUTHORIZATION': f'Bearer {w.hr_token}'}
    r = c.post('/api/v1/people/structure/families', json.dumps({'nameEn': 'Sales'}), content_type=J, **hr)
    assert r.status_code == 201
    fid = r.json()['item']['id']
    assert c.patch(f'/api/v1/people/structure/families/{fid}', json.dumps({'active': False}), content_type=J,
                   **hr).json()['item']['active'] is False
    assert c.delete(f'/api/v1/people/structure/families/{fid}', **hr).status_code == 204
    (lid,) = _levels(w, 'Temporary')
    assert c.delete(f'/api/v1/people/structure/levels/{lid}', **hr).status_code == 204
    emp = {'HTTP_AUTHORIZATION': f'Bearer {w.employee_token}'}
    assert c.post('/api/v1/people/structure/families', json.dumps({'nameEn': 'X'}), content_type=J, **emp).status_code == 403


def test_someone_whose_level_is_not_one_of_their_titles_levels_is_flagged_and_lists_filter(w):
    mid, senior, officer = _levels(w, 'Mid Level', 'Senior Level', 'Officer')
    fam = ja.create_family(w.hr, {'nameEn': 'Finance'})
    mgr = people.create_designation(w.hr, {'code': 'MGR', 'nameEn': 'Manager', 'levelIds': [mid, senior], 'familyId': fam['id']})
    free = people.create_designation(w.hr, {'code': 'FREE', 'nameEn': 'Any level'})
    Employee.objects.filter(pk=w.sita).update(designation_ref_id=mgr['id'], designation='Manager', job_level='Officer')
    Employee.objects.filter(pk=w.ram).update(designation_ref_id=mgr['id'], designation='Manager', job_level='Mid Level')
    assert ja.level_mismatch(w.company_id) == {w.sita}
    Employee.objects.filter(pk=w.ram).update(designation_ref_id=free['id'], job_level='Officer')
    assert ja.level_mismatch(w.company_id) == {w.sita}       # a title without levels flags nobody
    flagged = employees.list_employees(w.hr, {'levelMismatch': True})
    assert [str(e['id']) for e in flagged] == [w.sita]
    in_family = employees.list_employees(w.hr, {'jobFamilyId': fam['id']})
    assert [str(e['id']) for e in in_family] == [w.sita]
    by_level = employees.list_employees(w.hr, {'jobLevel': 'Officer'})
    assert {str(e['id']) for e in by_level} == {w.sita, w.ram}


def test_rigos_levels_and_titles_import_with_codes_orders_types_and_levels(w):
    sheet = [['Level Code', 'Level Name', 'Rank', 'Job Type'], ['SL', 'Senior Level', '10', 'Non-Clerical'],
             ['ML', 'Mid Level', '20', 'Clerical'], ['OP15', 'Operator', '15', ''], ['OP40', 'Operator II', '40', '-']]
    job = upload(w.hr, 'level', csv_of(sheet))['job']
    assert (job['ok'], job['issues']) == (4, 0)
    service.apply(w.hr, job['id'])
    assert dict(JobLevel.objects.filter(company_id=w.company_id).values_list('code', 'job_type')) == {
        'SL': 'non_clerical', 'ML': 'clerical', 'OP15': None, 'OP40': None}
    ja.create_family(w.hr, {'nameEn': 'Management', 'code': 'MG'})
    titles = [['Job Title Code', 'Job Title', 'Levels', 'Job Family', 'Category', 'Order'],
              ['SS-1', 'Manager', 'ML; Senior Level', 'MG', 'Administration', '5'],
              ['O27', 'Operator', 'OP15,OP40,ML', '', '-', '7'],
              ['G23', 'Guard', 'Nowhere', '', 'Clerical', '']]
    job = upload(w.hr, 'job_title', csv_of(titles))['job']
    rows = service.get_job(w.hr, job['id'])['rows']
    assert (job['ok'], job['issues']) == (2, 1)
    assert any('no level "Nowhere"' in str(i) for i in rows[2]['issues'])
    service.apply(w.hr, job['id'])
    mgr = Designation.objects.get(company_id=w.company_id, code='SS-1')
    assert (mgr.category, mgr.sort_order, mgr.job_family.code) == ('administration', 5, 'MG')
    op = Designation.objects.get(company_id=w.company_id, code='O27')
    assert sorted(DesignationLevel.objects.filter(designation=op).values_list('job_level__code', flat=True)) == ['ML', 'OP15', 'OP40']
    # The same sheet again changes nothing.
    job = upload(w.hr, 'job_title', csv_of(titles[:3]))['job']
    assert job['unchanged'] == 2


def test_reports_filter_and_group_by_level_and_job_family(w):
    from empora.reports import service as reports
    from empora.reports.people import people_filter_options, people_report
    _levels(w, 'Mid Level')
    fin = ja.create_family(w.hr, {'nameEn': 'Finance'})
    ops = ja.create_family(w.hr, {'nameEn': 'Operations'})
    t_fin = people.create_designation(w.hr, {'code': 'ACC', 'nameEn': 'Accountant', 'familyId': fin['id'], 'category': 'technical'})
    t_ops = people.create_designation(w.hr, {'code': 'SUP', 'nameEn': 'Supervisor', 'familyId': ops['id']})
    Employee.objects.filter(pk=w.sita).update(designation_ref_id=t_fin['id'], designation='Accountant', job_level='Mid Level')
    Employee.objects.filter(pk=w.ram).update(designation_ref_id=t_ops['id'], designation='Supervisor', job_level='Mid Level')
    # The headcount report is filtered by family and has level and family columns to group by.
    table = people_report(w.hr, 'headcount-on-date', {'jobFamilyId': [fin['id']]})
    assert {(r['level'], r['job_family']) for r in table.rows} == {('Mid Level', 'Finance')}
    assert sum(r['headcount'] for r in table.rows) == 1
    both = people_report(w.hr, 'headcount-on-date', {})
    assert {r['job_family'] for r in both.rows} >= {'Finance', 'Operations'}
    assert [f['name'] for f in people_filter_options(w.hr)['jobFamilies']] == ['Finance', 'Operations']
    # The report builder lists people with the family and category of their title.
    run = reports.run_adhoc(w.hr, {'dataset': 'employees', 'columns': ['emp_code', 'job_family', 'job_category'],
                                   'filters': [{'column': 'job_family', 'op': 'eq', 'value': 'Finance'}]})
    assert [(r['job_family'], r['job_category']) for r in run['rows']] == [('Finance', 'Technical')]
