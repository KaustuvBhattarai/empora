"""
Add Employee as Rigo has it (docs/rigo-parity CH-2): gender and date of birth are required, the job status and contract
end, the parents and the photo are saved with the record, and how the person was hired and their appointment letter
show on the record, in field history and in the report builder.
"""
import base64

import pytest

from empora.core.errors import BadRequestError, ValidationError
from empora.db.models import Employee, EmployeeFamily, WorkerCategory
from empora.employees import service as emp
from empora.files import service as files
from empora.people import service as people
from empora.reports import service as reports
from tests.people.conftest import build_world
from tests.support.images import png_bytes
from tests.support.sql import one

BORN = {'gender': 'female', 'dob': '1994-04-14'}


@pytest.fixture
def world(db):
    return build_world()


def category(w, code='CON', name='Contract', company_id=None):
    return str(WorkerCategory.objects.create(company_id=company_id or w.company.id, code=code, name_en=name).pk)


def test_gender_and_date_of_birth_are_required_with_the_reason(world):
    w = world
    with pytest.raises(ValidationError) as e:
        emp.create_employee(w.hr, {'empCode': 'N1', 'nameEn': 'No Details'})
    issues = {i['path']: i['message'] for i in e.value.issues}
    assert 'tax rebate' in issues['gender'] and 'retirement date' in issues['dob']
    with pytest.raises(ValidationError):
        emp.create_employee(w.hr, {'empCode': 'N1', 'nameEn': 'No Birthday', 'gender': 'male'})
    # An edit does not ask for them again (records from an import keep what the sheet had).
    Employee.objects.filter(pk=w.peer_id).update(gender=None, dob=None)
    emp.update_employee(w.hr, w.peer_id, {'phone': '9800000001'})


def test_the_whole_form_is_saved_in_one_go(world):
    w = world
    con = category(w)
    photo = files.upload(w.hr, {'purpose': 'avatar', 'filename': 'me.png',
                                'dataUrl': 'data:image/png;base64,' + base64.b64encode(png_bytes()).decode()})
    new_id = emp.create_employee(w.hr, {
        **BORN, 'empCode': 'A1', 'nameEn': 'Asha Rai', 'civilStatus': 'married', 'joinDate': '2026-07-17',
        'workerCategoryId': con, 'contractEnd': '2027-07-16', 'fatherName': 'Hari Rai', 'motherName': 'Gita Rai',
        'hiringMethod': 'referral', 'hiringReference': 'Ram Bahadur', 'appointmentLetterNo': 'HR/083/17',
        'appointmentLetterDate': '2026-07-10', 'phone': '+977 9841000001', 'personalEmail': 'asha@example.com',
        'workPhone': '+977 01-5550000', 'workExtension': '214', 'workMobile': '+977 9801000002', 'email': 'asha@hulas.test',
        'payMode': 'bank', 'citCode': 'C-17', 'citAmount': '1500', 'photoFileId': photo['id']})
    e = emp.get_employee(w.hr, new_id)
    # The job status and the contract end are on the record without a second edit.
    assert (e['worker_category_id'], e['contract_end'].isoformat()) == (con, '2027-07-16')
    assert (e['hiring_method'], e['hiring_reference'], e['appointment_letter_no'], e['appointment_letter_date'].isoformat()) == \
        ('referral', 'Ram Bahadur', 'HR/083/17', '2026-07-10')
    assert (e['work_extension'], e['work_mobile'], e['civil_status'], e['marital_status']) == ('214', '+977 9801000002', 'married', 'couple')
    # The parents are under Family, the photo is the profile photo.
    fam = people.profile(w.hr, new_id)['profile']['family']['members']
    assert {(f['relation'], f['name']) for f in fam} == {('father', 'Hari Rai'), ('mother', 'Gita Rai')}
    assert str(one('SELECT avatar_file_id FROM employee WHERE id = %s', [new_id])['avatar_file_id']) == photo['id']
    # The report builder has the appointment details in Rigo's words.
    out = reports.run_adhoc(w.hr, {'dataset': 'employees', 'columns': ['emp_code', 'hiring_method', 'hiring_reference',
                                                                       'appointment_letter_no', 'appointment_letter_date',
                                                                       'contract_end', 'work_extension'],
                                   'filters': [{'column': 'emp_code', 'op': 'eq', 'value': 'A1'}]})
    row = out['rows'][0]
    assert (row['hiring_method'], row['appointment_letter_no'], row['work_extension']) == ('Referral', 'HR/083/17', '214')


def test_the_appointment_details_are_edited_with_field_history(world):
    w = world
    emp.update_employee(w.hr, w.peer_id, {'hiringMethod': 'free_competition', 'appointmentLetterNo': 'L-9', 'contractEnd': '2027-01-01'})
    labels = {h['field'] for h in people.history(w.hr, w.peer_id)}
    assert {'Hiring method', 'Appointment letter number', 'Contract end'} <= labels
    emp.update_employee(w.hr, w.peer_id, {'hiringMethod': ''})
    assert Employee.objects.get(pk=w.peer_id).hiring_method is None


def test_a_job_status_or_dates_that_do_not_fit_are_refused(world):
    w = world
    other = category(w, company_id=w.foreign_hr.company_id)
    with pytest.raises(BadRequestError, match='job status does not exist in your company'):
        emp.create_employee(w.hr, {**BORN, 'empCode': 'B1', 'nameEn': 'B', 'workerCategoryId': other})
    with pytest.raises(BadRequestError, match='contract end cannot be before join date'):
        emp.create_employee(w.hr, {**BORN, 'empCode': 'B1', 'nameEn': 'B', 'joinDate': '2026-07-17', 'contractEnd': '2026-07-01'})
    assert not EmployeeFamily.objects.filter(employee__emp_code='B1').exists()
