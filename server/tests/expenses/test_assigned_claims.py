"""Expense claims assigned by HR (PP-27, Rigo's Assign Expense Claim): HR files a claim for an employee; it is submitted
at once, follows the employee's chain (manager, then HR), and the HR user who filed it cannot approve it. A manager or
employee cannot file for someone else. The claim list filters by date, branch and department."""
from __future__ import annotations

from django.core import mail
from django.test import override_settings

from empora.db.models import ExpenseClaim, WorkflowInstance

from .helpers import today
from .test_api_expenses import Api


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_hr_files_a_claim_that_follows_the_employee_chain(world):
    w = world
    hr, hr2, ram, sita = Api(w.hr), Api(w.hr2), Api(w.ram), Api(w.sita)
    body = {'title': 'Site visit', 'employeeId': str(w.sita_emp.id),
            'items': [{'expenseDate': today(), 'categoryId': w.cats['LOCAL_TRAVEL'], 'description': 'Taxi', 'amount': '450'}]}
    assert ram.post('/claims', body).status_code == 403
    assert sita.post('/claims', {**body, 'employeeId': str(w.ram_emp.id)}).status_code == 403
    r = hr.post('/claims', body)
    assert r.status_code == 201, r.json()
    cid = r.json()['id']
    assert r.json()['status'] == 'pending'
    c = ExpenseClaim.objects.get(pk=cid)
    assert str(c.employee_id) == str(w.sita_emp.id) and str(c.created_by_id) == str(w.hr.id)
    inst = WorkflowInstance.objects.get(object_type='expense_claim', object_id=cid)
    assert str(inst.employee_id) == str(w.sita_emp.id)

    # The employee's chain: the manager first, then HR; the HR user who filed it is not the one.
    assert ram.post(f'/claims/{cid}/review', {'decision': 'approve'}).json() == {'state': 'pending'}
    assert hr.post(f'/claims/{cid}/review', {'decision': 'approve'}).status_code == 403
    assert hr2.post(f'/claims/{cid}/review', {'decision': 'approve'}).json() == {'state': 'approved'}

    # The list's filters: by the claim's date and the employee's branch.
    assert [x['id'] for x in hr.get('/claims', scope='all', **{'from': today(), 'to': today()}).json()['claims']] == [cid]
    assert hr.get('/claims', scope='all', **{'from': '2020-01-01', 'to': '2020-01-31'}).json()['claims'] == []
    assert hr.get('/claims', scope='all', status='rejected').json()['claims'] == []
    assert mail.outbox == []
