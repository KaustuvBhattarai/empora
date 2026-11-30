"""
Personal information as Rigo keeps it (docs/rigo-parity CH-10): marital status apart from the tax status, the address
details, family ID numbers kept encrypted, health and ethnicity for HR only, Nepal's address list, and the imports
that carry them (Basic information, Selective, Employee address, Employee family).
"""
from __future__ import annotations

import pytest
from django.test import Client

from engines.nepal_divisions import divisions, province_of, wards_of

from empora.core.errors import ForbiddenError, ValidationError
from empora.db.models import AuditLog, Employee, EmployeeFamily
from empora.imports import service
from empora.people import service as people

from .conftest import csv_of, upload


def tax_and_civil(emp_id):
    return Employee.objects.filter(pk=emp_id).values_list('marital_status', 'civil_status').get()


def test_marital_status_is_kept_apart_from_the_tax_status(w):
    people.save_section(w.hr, w.sita, 'personal', {'civilStatus': 'married'})
    assert tax_and_civil(w.sita) == ('couple', 'married')
    # Widowed: single for tax, unless HR sets couple; saving the same marital status again keeps HR's choice.
    people.save_section(w.hr, w.sita, 'personal', {'civilStatus': 'widow'})
    assert tax_and_civil(w.sita) == ('single', 'widow')
    people.save_section(w.hr, w.sita, 'personal', {'maritalStatus': 'couple'})
    people.save_section(w.hr, w.sita, 'personal', {'civilStatus': 'widow', 'gender': 'female'})
    assert tax_and_civil(w.sita) == ('couple', 'widow')
    hist = list(people.history(w.hr, w.sita))
    assert {'Marital status', 'Tax status'} <= {h['field'] for h in hist}
    assert people.profile(w.hr, w.sita)['profile']['personal']['civilStatus'] == 'widow'


def test_address_details(w):
    perm = {'country': 'Nepal', 'province': 'Madhesh', 'district': 'Parsa', 'municipality': 'Birgunj Metropolitan City',
            'ward': 12, 'street': 'Adarsha Nagar', 'street2': 'Near the clock tower'}
    people.save_section(w.hr, w.sita, 'contact', {'permanentAddress': perm, 'sameAddress': True, 'addressType': 'family',
                                                  'geoLocation': '27.0104, 84.8770', 'correspondence': 'permanent'})
    c = people.profile(w.hr, w.sita)['profile']['contact']
    assert c['temporaryAddress'] == perm and c['sameAddress'] is True
    assert (c['addressType'], c['geoLocation'], c['correspondence']) == ('family', '27.0104,84.8770', 'permanent')
    with pytest.raises(ValidationError):
        people.save_section(w.hr, w.sita, 'contact', {'geoLocation': 'Birgunj'})


def test_family_id_numbers_are_encrypted_masked_and_revealed_with_an_audit_entry(w):
    members = [{'name': 'Hari Rai', 'relation': 'father', 'nationality': 'Nepali', 'citizenshipNo': '35-01-71-00123',
                'nationalId': '123-456-789-0', 'insuranceEligible': True, 'note': 'Retired teacher'},
               {'name': 'Gita Rai', 'relation': 'spouse', 'isNominee': True, 'nomineeShare': 100,
                'nomineeAddress': {'province': 'Bagmati', 'district': 'Lalitpur', 'municipality': 'Godawari Municipality',
                                   'ward': 5, 'street': 'Lele'}}]
    people.save_section(w.hr, w.sita, 'family', {'members': members})
    row = EmployeeFamily.objects.filter(employee_id=w.sita, relation='father').values('citizenship_no_enc', 'national_id_enc').get()
    assert b'00123' not in bytes(row['citizenship_no_enc']) and row['national_id_enc']
    shown = people.profile(w.hr, w.sita)['profile']['family']['members']
    father = next(m for m in shown if m['relation'] == 'father')
    assert (father['citizenshipNo'], father['nationalId']) == ('•••• 0123', '•••• 89-0')
    assert father['insuranceEligible'] is True and father['nationality'] == 'Nepali'
    assert next(m for m in shown if m['relation'] == 'spouse')['nomineeAddress']['ward'] == 5

    before = AuditLog.objects.filter(action='read_sensitive', row_id=w.sita).count()
    revealed = people.profile(w.hr, w.sita, reveal=True)['profile']['family']['members']
    assert next(m for m in revealed if m['relation'] == 'father')['citizenshipNo'] == '35-01-71-00123'
    assert AuditLog.objects.filter(action='read_sensitive', row_id=w.sita).count() == before + 1

    # Saving the list back with the masked numbers keeps them; a masked number that matches nobody must be typed again.
    shown[0]['note'] = 'Retired'
    people.save_section(w.hr, w.sita, 'family', {'members': shown})
    again = people.profile(w.hr, w.sita, reveal=True)['profile']['family']['members']
    assert next(m for m in again if m['relation'] == 'father')['citizenshipNo'] == '35-01-71-00123'
    with pytest.raises(ValidationError):
        people.save_section(w.hr, w.sita, 'family', {'members': [{'name': 'Someone Else', 'relation': 'brother',
                                                                  'citizenshipNo': '•••• 9999'}]})


def test_health_and_ethnicity_are_for_hr_only(w, login_as):
    me = w.sita
    own_login = login_as(['employee'], employee_id=me)
    people.save_section(w.hr, me, 'health', {'height': '5-10', 'weightKg': 72.5, 'birthmark': 'Mole on the left cheek',
                                             'healthStatus': 'health_issue', 'healthCondition': 'Asthma'})
    people.save_section(w.hr, me, 'ethnicity', {'ethnicity': 'Newa (Newar)'})
    hr_view = people.profile(w.hr, me)['profile']
    assert hr_view['health']['weightKg'] == 72.5 and hr_view['ethnicity']['ethnicity'] == 'Newa (Newar)'
    own = people.profile(own_login.user, me)['profile']
    assert 'health' not in own and 'ethnicity' not in own
    assert not {'Height', 'Weight (kg)', 'Birthmark', 'Health status', 'Health condition', 'Ethnicity'} & {
        h['field'] for h in people.history(own_login.user, me)}
    with pytest.raises(ForbiddenError):
        people.request_change(own_login.user, {'section': 'health', 'value': {'height': '6'}})
    c = Client()
    r = c.get(f'/api/v1/people/{me}/profile', HTTP_AUTHORIZATION=f'Bearer {own_login.token}')
    assert r.status_code == 200 and 'health' not in r.json()['profile']


def test_nepal_divisions():
    d = divisions()['provinces']
    assert [p['name'] for p in d] == ['Koshi', 'Madhesh', 'Bagmati', 'Gandaki', 'Lumbini', 'Karnali', 'Sudurpashchim']
    assert sum(len(p['districts']) for p in d) == 77
    assert sum(len(x['localBodies']) for p in d for x in p['districts']) == 753
    assert province_of(' kathmandu ') == 'Bagmati' and province_of('Nawalparasi West') == 'Lumbini' and province_of('X') is None
    assert wards_of('Parsa', 'Birgunj') == wards_of('Parsa', 'Birgunj Metropolitan City') == 32
    assert wards_of('Kathmandu', 'Budhanilkantha Municipality') == 13


def test_divisions_endpoint(w):
    r = Client().get('/api/v1/reference/nepal-divisions', HTTP_AUTHORIZATION=f'Bearer {w.employee_token}')
    assert r.status_code == 200 and len(r.json()['provinces']) == 7
    assert Client().get('/api/v1/reference/nepal-divisions').status_code in (401, 403)


def test_imports_keep_rigo_marital_status_and_address(w):
    basic = [['EID', 'Name', 'Join date', 'Marital status', 'Tax paid as'], ['E201', 'Ram Thapa', '2026-01-01', 'Widower', ''],
             ['E202', 'Sita Thapa', '2026-01-01', 'Divorced', 'Couple'], ['E203', 'Hari Thapa', '2026-01-01', 'Married', '']]
    job = upload(w.hr, 'basic', csv_of(basic))['job']
    assert job['issues'] == 0, service.get_job(w.hr, job['id'])['rows']
    service.apply(w.hr, job['id'])
    got = dict(Employee.objects.filter(company_id=w.company_id, emp_code__in=['E201', 'E202', 'E203'])
               .values_list('emp_code', 'civil_status'))
    assert got == {'E201': 'widower', 'E202': 'divorced', 'E203': 'married'}
    assert dict(Employee.objects.filter(company_id=w.company_id, emp_code__in=['E201', 'E202', 'E203'])
                .values_list('emp_code', 'marital_status')) == {'E201': 'single', 'E202': 'couple', 'E203': 'couple'}

    # Selective: a changed marital status sets the tax status when the sheet has no Tax paid as column.
    sel = [['EID', 'Marital status'], ['E203', 'Divorced'], ['E202', 'Divorced']]
    job = upload(w.hr, 'selective', csv_of(sel), {'category': 'personal', 'fields': ['marital_status']})['job']
    rows = service.get_job(w.hr, job['id'])['rows']
    assert rows[0]['changes'] == [{'label': 'Tax paid as', 'from': 'Couple', 'to': 'Single'},
                                  {'label': 'Marital status', 'from': 'Married', 'to': 'Divorced'}]
    assert rows[1]['status'] == 'unchanged'           # already divorced: HR's couple stays
    service.apply(w.hr, job['id'])
    assert Employee.objects.filter(company_id=w.company_id, emp_code='E203').values_list('marital_status', flat=True).get() == 'single'

    # Employee address, with the Address Report's columns: kept as given, with warnings where Nepal's list disagrees.
    addr = [['EID', 'Permanent Province', 'Permanent District', 'Permanent Local Body', 'Permanent Ward No',
             'Permanent House No / Locality', 'Current Local Body', 'Current Ward No', 'Current Address Type'],
            ['E201', 'Madhesh', 'Parsa', 'Birgunj Metropolitan City', '35', 'Ghantaghar', 'Kalaiya', '4', 'The house is on rent']]
    job = upload(w.hr, 'address', csv_of(addr))['job']
    row = service.get_job(w.hr, job['id'])['rows'][0]
    assert row['status'] == 'ok', row
    assert row['warnings'] == ['Permanent ward 35 is more than the 32 wards of Birgunj Metropolitan City; it is kept as given']
    service.apply(w.hr, job['id'])
    e = Employee.objects.filter(company_id=w.company_id, emp_code='E201').values('permanent_address', 'temporary_address',
                                                                                 'address_type').get()
    assert e['permanent_address'] == {'province': 'Madhesh', 'district': 'Parsa', 'municipality': 'Birgunj Metropolitan City',
                                      'ward': 35, 'street': 'Ghantaghar'}
    assert e['temporary_address'] == {'municipality': 'Kalaiya', 'ward': 4} and e['address_type'] == 'rent'
    job = upload(w.hr, 'address', csv_of(addr))['job']
    assert job['unchanged'] == 1
    service.cancel(w.hr, job['id'])


def test_family_import_keeps_id_numbers_and_nominee_address(w):
    sheet = [['EID', 'Name', 'Relation', 'Nationality', 'Citizenship No', 'National ID No', 'Health Insurance', 'Nominee',
              'Province', 'District', 'Local Body', 'Ward No', 'House Number and Locality'],
             ['E001', 'Maya Rai', 'Wife', 'Nepali', '27-01-75-01234', '', 'Yes', 'Yes', 'Koshi', 'Morang',
              'Biratnagar Metropolitan City', '7', 'Tinpaini'],
             ['E001', 'Bikash Rai', 'Sibling', '', '', '987-654-321-0', 'No', '', '', '', '', '', '']]
    job = upload(w.hr, 'family', csv_of(sheet))['job']
    assert (job['ok'], job['issues']) == (2, 0), service.get_job(w.hr, job['id'])['rows']
    stored = service.get_job(w.hr, job['id'])['rows']
    assert '27-01-75-01234' not in str(stored)
    service.apply(w.hr, job['id'])
    fam = people.profile(w.hr, w.sita, reveal=True)['profile']['family']['members']
    maya = next(m for m in fam if m['name'] == 'Maya Rai')
    assert (maya['relation'], maya['citizenshipNo'], maya['insuranceEligible'], maya['nomineeShare']) == (
        'spouse', '27-01-75-01234', True, 100)
    assert maya['nomineeAddress'] == {'province': 'Koshi', 'district': 'Morang', 'municipality': 'Biratnagar Metropolitan City',
                                      'ward': 7, 'street': 'Tinpaini'}
    assert next(m for m in fam if m['name'] == 'Bikash Rai')['relation'] == 'sibling'
    job = upload(w.hr, 'family', csv_of(sheet))['job']
    assert job['unchanged'] == 2
    service.cancel(w.hr, job['id'])
