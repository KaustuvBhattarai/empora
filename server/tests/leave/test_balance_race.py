"""SEC-A-12: the leave balance is checked under a lock on the employee row, in the transaction that files the request,
and again when the request is approved. Parallel requests that together exceed the balance: only those within it are
accepted."""
from __future__ import annotations

import json
import threading

import pytest
from django.db import connection
from django.test import Client

from hajiri.db.models import LeaveLedger, LeaveRequest
from hajiri.leave.service import ledger_balance, pending_days

from .helpers import instance_of, type_id

L = '/api/v1/leave'
WEEKDAYS = ['2026-12-14', '2026-12-15', '2026-12-16', '2026-12-17', '2026-12-18', '2026-12-21']   # Monday to Monday


@pytest.mark.django_db(transaction=True)
def test_six_parallel_requests_only_those_within_the_balance_are_accepted(demo, login_as):
    sita = login_as(['employee'], demo['sita'])
    home = type_id(demo['company_id'], 'HOME')
    LeaveLedger.objects.create(employee_id=demo['sita'], leave_type_id=home, effective_date='2026-11-01', delta_days=3,
                               reason='adjustment', note='opening balance for the race')
    codes: list[int] = []
    errors: list[str] = []
    barrier = threading.Barrier(len(WEEKDAYS))

    def go(day):
        try:
            barrier.wait()
            body = json.dumps({'leaveTypeId': home, 'from': day, 'to': day, 'reason': 'race'})
            r = Client().post(f'{L}/requests', body, content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {sita.token}')
            codes.append(r.status_code)
            if r.status_code != 201:
                errors.append(r.json()['error'])
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(d,)) for d in WEEKDAYS]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(codes) == [201, 201, 201, 400, 400, 400], codes
    assert all(e.startswith('You have 0.0 days of Home leave left') for e in errors), errors
    assert LeaveRequest.objects.filter(employee_id=demo['sita'], status='pending').count() == 3
    assert pending_days(demo['sita'], home) == 3 and ledger_balance(demo['sita'], home) == 3


def test_approval_checks_the_balance_again(world):
    sita, home = world.demo['sita'], world.t('HOME')
    LeaveLedger.objects.create(employee_id=sita, leave_type_id=home, effective_date='2026-11-01', delta_days=2,
                               reason='adjustment', note='opening')
    r = world.sita.post(f'{L}/requests', {'leaveTypeId': home, 'from': '2026-12-14', 'to': '2026-12-15'})
    assert r.status_code == 201
    # The days went away after the request was filed (an HR correction, an expiry, a year-end lapse).
    LeaveLedger.objects.create(employee_id=sita, leave_type_id=home, effective_date='2026-11-20', delta_days=-1,
                               reason='adjustment', note='correction')
    a = world.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {})
    assert a.status_code == 409
    assert a.json()['error'] == ('only 1.0 day(s) of Home leave are left, so this request for 2 cannot be approved; '
                                 'reject it or ask HR to correct the balance first')
    assert LeaveRequest.objects.get(pk=r.json()['id']).status == 'pending'
    assert ledger_balance(sita, home) == 1
    # Rejecting still works, and with the balance restored the approval goes through.
    LeaveLedger.objects.create(employee_id=sita, leave_type_id=home, effective_date='2026-11-21', delta_days=1,
                               reason='adjustment', note='restored')
    assert world.ram.post(f"/api/v1/workflow/{instance_of(r.json()['id'])}/approve", {}).json()['state'] == 'approved'
    assert ledger_balance(sita, home) == 0
