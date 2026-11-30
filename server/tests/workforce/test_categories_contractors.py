"""Industrial baseline §2: worker categories, labour suppliers and the engagement type on the dated assignment, and
what they decide in leave, overtime and payroll (docs/industrial-baseline.md)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.db import IntegrityError, transaction

from empora.core.auth import resolve_session
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError
from empora.db.models import EmployeeAssignment, LeaveType, WorkerCategory
from empora.leave.services import create_request
from empora.workforce import eligibility
from tests.web.factories import make_company, make_employee, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))[0]


def _post(c, url, body, status=201):
    r = c.post(url, body, content_type=J)
    assert r.status_code == status, r.content
    return r.json()


def test_starter_categories_are_added_once_with_neutral_settings(co, hr):
    first = _post(hr, '/api/v1/workforce/worker-categories/starter', {}, 200)['categories']
    assert [c['code'] for c in first] == sorted(['PERM', 'TEMP', 'CASUAL', 'TRAINEE', 'APPR', 'SUB'])
    assert all(c['payroll_eligible'] and c['ot_eligible'] is None and c['leave_codes'] is None for c in first)
    again = _post(hr, '/api/v1/workforce/worker-categories/starter', {}, 200)['categories']
    assert len(again) == 6


def test_category_rules(co, hr):
    LeaveType.objects.create(company=co, code='SL', name_en='Sick', paid=True)
    r = hr.post('/api/v1/workforce/worker-categories', {'code': 'CAS', 'nameEn': 'Casual', 'leaveCodes': ['XX']},
                content_type=J)
    assert r.status_code == 400 and 'XX' in r.json()['error']
    cat = _post(hr, '/api/v1/workforce/worker-categories',
                {'code': 'CAS', 'nameEn': 'Casual', 'leaveCodes': ['sl'], 'otEligible': False})['category']
    assert cat['leave_codes'] == ['SL'] and cat['ot_eligible'] is False
    assert hr.post('/api/v1/workforce/worker-categories', {'code': 'CAS', 'nameEn': 'Again'},
                   content_type=J).status_code == 409
    emp = make_employee(co)
    EmployeeAssignment.objects.filter(employee=emp).update(worker_category_id=cat['id'])
    assert hr.delete(f"/api/v1/workforce/worker-categories/{cat['id']}").status_code == 409
    staff = signed_in_client(co, roles=('employee',))[0]
    assert staff.get('/api/v1/workforce/worker-categories').status_code == 403
    att = signed_in_client(co, roles=('attendance_admin',))[0]
    assert att.get('/api/v1/workforce/worker-categories').status_code == 200
    assert att.post('/api/v1/workforce/worker-categories', {'code': 'Z', 'nameEn': 'Z'}, content_type=J).status_code == 403


def test_contractor_master_and_licence_state(co, hr):
    today = npt_today()
    r = hr.post('/api/v1/workforce/contractors', {'code': 'S1', 'name': 'Supplier', 'pan': '12AB'}, content_type=J)
    assert r.status_code == 400
    assert hr.post('/api/v1/workforce/contractors', {'code': 'S1', 'name': 'S', 'licenceValidFrom': '2026-05-01',
                                                     'licenceValidTo': '2026-04-01'}, content_type=J).status_code == 400
    sup = _post(hr, '/api/v1/workforce/contractors', {
        'code': 'S1', 'name': 'Everest Manpower', 'pan': '123456789', 'licenceNo': 'DoL-77',
        'licenceValidFrom': (today - timedelta(days=300)).isoformat(),
        'licenceValidTo': (today + timedelta(days=10)).isoformat()})['contractor']
    assert sup['payroll_included'] is False and sup['licence_state'] == 'expiring' and sup['status'] == 'active'
    listed = hr.get('/api/v1/workforce/contractors').json()['contractors']
    assert listed[0]['code'] == 'S1' and listed[0]['workers'] == 0
    upd = hr.patch(f"/api/v1/workforce/contractors/{sup['id']}",
                   {'licenceValidTo': (today - timedelta(days=1)).isoformat()}, content_type=J).json()['contractor']
    assert upd['licence_state'] == 'expired'
    # Payroll and attendance administrators see who the supplier is, not its licence, PAN or contacts (SEC-A-18).
    for role in ('payroll_admin', 'attendance_admin'):
        [row] = signed_in_client(co, roles=(role,))[0].get('/api/v1/workforce/contractors').json()['contractors']
        assert row == {'id': sup['id'], 'code': 'S1', 'name': 'Everest Manpower', 'kind': 'labour_supplier', 'payroll_included': False,
                       'status': 'active', 'workers': 0}, role


def test_engagement_follows_the_supplier_and_the_database_requires_one(co, hr):
    sup = _post(hr, '/api/v1/workforce/contractors', {'code': 'S1', 'name': 'Everest Manpower'})['contractor']
    cat = _post(hr, '/api/v1/workforce/worker-categories', {'code': 'CAS', 'nameEn': 'Casual'})['category']
    emp = make_employee(co, since=date(2025, 1, 1))
    url = f'/api/v1/workforce/employees/{emp.id}/placement'
    r = hr.put(url, {'from': npt_today().isoformat(), 'engagementType': 'contract_labour'}, content_type=J)
    assert r.status_code == 400 and 'labour supplier' in r.json()['error']
    r = hr.put(url, {'from': npt_today().isoformat(), 'contractorId': sup['id'], 'workerCategoryId': cat['id']},
               content_type=J)
    assert r.status_code == 200, r.content
    body = r.json()
    cur = body['current']
    assert cur['engagementType'] == 'contract_labour' and cur['contractor']['code'] == 'S1'
    assert cur['workerCategory']['code'] == 'CAS'
    assert body['warnings'] == ['no licence validity is recorded for Everest Manpower']
    # Back to direct: the supplier is cleared on the new period.
    r = hr.put(url, {'from': (npt_today() + timedelta(days=5)).isoformat(), 'engagementType': 'direct'}, content_type=J)
    last = r.json()['periods'][-1]
    assert last['engagementType'] == 'direct' and last['contractorId'] is None and last['workerCategoryId'] == cat['id']
    with pytest.raises(IntegrityError), transaction.atomic():
        EmployeeAssignment.objects.filter(employee=emp).update(engagement_type='contract_labour', contractor_id=None)


def test_contract_labour_is_distinguishable_in_lists_and_headcount(co, hr):
    sup = _post(hr, '/api/v1/workforce/contractors', {'code': 'S1', 'name': 'Everest Manpower'})['contractor']
    direct = make_employee(co, name='Direct Worker')
    supplied = make_employee(co, name='Supplied Worker')
    EmployeeAssignment.objects.filter(employee=supplied).update(engagement_type='contract_labour', contractor_id=sup['id'])
    rows = {r['name_en']: r for r in hr.get('/api/v1/employees').json()['employees']}
    assert rows['Supplied Worker']['engagement_type'] == 'contract_labour'
    assert rows['Supplied Worker']['contractor_id'] == sup['id']
    assert rows['Direct Worker']['engagement_type'] == 'direct' and direct
    hc = hr.get('/api/v1/workforce/headcount').json()
    assert hc['contractLabour'] == 1 and hc['direct'] >= 2
    assert any(r['contractor'] == 'Everest Manpower' and r['people'] == 1 for r in hc['rows'])


def test_category_limits_leave_types_and_overrides_overtime(co):
    sl = LeaveType.objects.create(company=co, code='SL', name_en='Sick', paid=True)
    hl = LeaveType.objects.create(company=co, code='HL', name_en='Home', paid=True)
    cat = WorkerCategory.objects.create(company=co, code='TRN', name_en='Trainee', leave_codes=['SL'], ot_eligible=False)
    emp = make_employee(co, since=date(2025, 1, 1), ot_eligible=True)
    EmployeeAssignment.objects.filter(employee=emp).update(worker_category=cat)
    hr_client, _ = signed_in_client(co, roles=('hr',))
    user = resolve_session(hr_client.cookies['empora_session'].value)
    day = (npt_today() + timedelta(days=20)).isoformat()
    with pytest.raises(BadRequestError) as e:
        create_request(user, {'employeeId': str(emp.id), 'leaveTypeId': str(hl.id), 'from': day, 'to': day})
    assert "worker category" in str(e.value)
    assert eligibility.leave_allowed(emp.id, day, 'SL') and not eligibility.leave_allowed(emp.id, day, 'HL')
    assert eligibility.ot_eligible(emp.id, day, True) is False
    other = make_employee(co, ot_eligible=True)
    assert eligibility.ot_eligible(other.id, day, True) is True and eligibility.leave_allowed(other.id, day, 'HL')
    assert sl


def test_payroll_leaves_out_contract_labour_and_unpaid_categories(co):
    from empora.db.models import Contractor
    sup = Contractor.objects.create(company=co, code='S1', name='Everest Manpower')
    paid_sup = Contractor.objects.create(company=co, code='S2', name='Paid Supplier', payroll_included=True)
    unpaid = WorkerCategory.objects.create(company=co, code='VOL', name_en='Volunteer', payroll_eligible=False)
    a, b, c, d = (make_employee(co, since=date(2025, 1, 1)) for _ in range(4))
    EmployeeAssignment.objects.filter(employee=a).update(engagement_type='contract_labour', contractor=sup)
    EmployeeAssignment.objects.filter(employee=b).update(engagement_type='contract_labour', contractor=paid_sup)
    EmployeeAssignment.objects.filter(employee=c).update(worker_category=unpaid)
    rows = [{'id': str(e.id), 'exit_date': None} for e in (a, b, c, d)]
    out = eligibility.payroll_exclusions(co.id, rows, npt_today())
    assert out == {str(a.id): 'contract labour of Everest Manpower, paid by the supplier',
                   str(c.id): 'Volunteer: not paid through payroll'}
