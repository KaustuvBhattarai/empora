"""
Rigo's Core HR dashboard on the Overview (docs/rigo-parity CH-21): each number equals the list it opens, the request
rows add up to every pending approval, and the group scope adds up the companies the person may see.
"""
import uuid
from datetime import timedelta

import pytest

from empora.core.errors import ForbiddenError
from empora.dashboard import services as dash
from empora.db.models import EmployeeAssignment, ProfileChangeRequest, WorkerCategory, WorkflowInstance
from empora.employees import service as emp_svc
from empora.relations import services as rel
from tests.multicompany.conftest import World, world  # noqa: F401  (the fixture)
from tests.support.sql import execute


@pytest.fixture
def hr(login_as):
    return login_as(['hr'])


def count(user, **q):
    return len(emp_svc.list_employees(user, q))


def test_each_number_equals_the_list_it_opens(demo, hr):
    today = dash.npt_today()
    con = WorkerCategory.objects.create(company_id=demo['company_id'], code='CON', name_en='Contract')
    EmployeeAssignment.objects.filter(employee_id=demo['sita']).update(worker_category_id=con.pk)
    execute("UPDATE employee SET gender = 'female', civil_status = 'single', join_date = %s, contract_end = %s WHERE id = %s",
            [today - timedelta(days=3), today + timedelta(days=12), demo['sita']])
    execute("UPDATE employee SET gender = 'male', civil_status = 'married', probation_end = %s WHERE id = %s",
            [today + timedelta(days=30), demo['ram']])
    w = dash.workforce_for(hr.user, {})
    assert w['scope'] == 'company'
    slices = {j['key']: j for j in w['jobStatus']}
    assert slices[str(con.pk)]['count'] == count(hr.user, status='active', workerCategoryId=str(con.pk)) == 1
    assert slices['probation']['label'] == 'Probation'
    assert slices['probation']['count'] == count(hr.user, status='active', jobStatus='probation')
    if 'unset' in slices:
        assert slices['unset']['count'] == count(hr.user, status='active', jobStatus='unset')
    assert sum(j['count'] for j in w['jobStatus']) == w['org']['employees'] == count(hr.user, status='active')
    assert w['gender']['female'] == count(hr.user, status='active', gender='female')
    assert w['marital']['married'] == count(hr.user, status='active', civilStatus='married')
    last = w['last30']
    assert last['hires'] == count(hr.user, joinedFrom=last['from'], joinedTo=last['to']) >= 1
    assert last['separated'] == count(hr.user, exitedFrom=last['from'], exitedTo=last['to'])
    ending = rel.list_milestones(hr.user, {'kind': 'contract_end', 'days': '30'})['milestones']
    assert w['next30']['contractsExpiring'] == len(ending) == 1


def test_the_request_rows_add_up_to_every_pending_approval(demo, hr):
    cid = demo['company_id']
    for kind in ('leave_request', 'leave_request', 'ot_request', 'shift_swap'):
        WorkflowInstance.objects.create(company_id=cid, object_type=kind, object_id=uuid.uuid4(), steps=[])
    for section in ('bank', 'contact'):
        pcr = ProfileChangeRequest.objects.create(company_id=cid, employee_id=demo['sita'], requested_by_id=hr.user.id,
                                                  section=section, payload_enc=b'x')
        WorkflowInstance.objects.create(company_id=cid, object_type='profile_change', object_id=pcr.pk, steps=[])
    rows = {r['key']: r for r in dash.workforce_for(hr.user, {})['requests']}
    pending = WorkflowInstance.objects.filter(company_id=cid, state='pending').count()
    assert sum(r['count'] for k, r in rows.items() if k != 'grievance') == pending
    assert (rows['leave']['count'], rows['overtime']['count']) == (2, 1)
    assert (rows['dataChange']['count'], rows['criticalDataChange']['count']) == (1, 1)
    assert rows['other']['count'] >= 1 and 'shift_swap' in rows['other']['kinds']
    assert rows['allowance']['count'] == 0


def test_the_group_scope_adds_up_the_companies_the_person_may_see(world: World):
    _, ghr = world.session(world.ghr)
    g = dash.workforce_for(ghr, {'scope': 'group'})
    # Alpha has 4 active people and Beta 3; Gamma, outside the group, is never counted.
    assert (g['scope'], g['companies'], g['org']['employees']) == ('group', 2, 7)
    _, solo = world.session(world.solo)
    with pytest.raises(ForbiddenError):
        dash.workforce_for(solo, {'scope': 'group'})
    assert world.signed_in(world.ghr).get('/api/v1/dashboard/workforce', {'scope': 'group'}).status_code == 200
    assert world.signed_in(world.solo).get('/api/v1/dashboard/workforce').json()['org']['employees'] == 4
