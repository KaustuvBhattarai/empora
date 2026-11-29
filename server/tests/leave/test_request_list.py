"""HR's Leave Requests list (LV-10): the tabs (Request, Pending, Approved, Rejected, All), the filter bar (dates,
employee, leave type, branch, department), sorting, paging and the CSV download."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from hajiri.db.models import LeaveRequest, WorkflowInstance
from tests.support.sql import execute, one

from .helpers import world  # noqa: F401 (fixture)

S = LeaveRequest.Status


def _req(w, emp: str, code: str, d: date, status=S.PENDING, *, step: int | None = 0, days='1', to: date | None = None,
         half=None, hours=None) -> str:
    """A request straight into the table, with a workflow instance at `step` (None: no instance)."""
    lr = LeaveRequest.objects.create(employee_id=emp, leave_type_id=w.t(code), from_date=d, to_date=to or d,
                                     days_requested=Decimal(days), status=status, bridge_days=Decimal(0), half_day=half,
                                     hours=Decimal(hours) if hours else None,
                                     from_time='10:00' if hours else None, to_time='12:00' if hours else None)
    if step is not None:
        inst = WorkflowInstance.objects.create(company_id=w.company, object_type='leave_request', object_id=lr.pk,
                                               employee_id=emp, steps=[{'role': 'manager'}, {'role': 'hr'}],
                                               current_step=step, state=status if status != S.PENDING else 'pending')
        LeaveRequest.objects.filter(pk=lr.pk).update(workflow_instance_id=inst.pk)
    return str(lr.pk)


def _page(w, **q):
    r = w.hr.get('/api/v1/leave/requests', {'scope': 'all', 'page': 1, **q})
    assert r.status_code == 200, r.content[:400]
    return r.json()


def _ids(body):
    return {r['id'] for r in body['requests']}


def test_tabs_split_requests_by_approval_level(world):
    w = world
    fresh = _req(w, w.demo['sita'], 'CASUAL', date(2026, 12, 1))
    halfway = _req(w, w.demo['ram'], 'CASUAL', date(2026, 12, 2), step=1)
    done = _req(w, w.demo['sita'], 'SICK', date(2026, 12, 3), S.APPROVED, step=2)
    no = _req(w, w.demo['ram'], 'SICK', date(2026, 12, 4), S.REJECTED)
    gone = _req(w, w.demo['sita'], 'CASUAL', date(2026, 12, 5), S.CANCELLED)

    assert _ids(_page(w, stage='request')) == {fresh}
    pending = _page(w, stage='pending')
    assert _ids(pending) == {halfway}
    assert pending['requests'][0]['stage'] == 'pending' and pending['requests'][0]['step'] == 1
    assert _ids(_page(w, stage='approved')) == {done}
    assert _ids(_page(w, stage='rejected')) == {no}
    assert _ids(_page(w, stage='all')) == {fresh, halfway, done, no, gone}
    stages = {r['id']: r['stage'] for r in _page(w, stage='all')['requests']}
    assert stages[gone] == 'cancelled' and stages[fresh] == 'request'


def test_filter_bar_dates_employee_type_branch_and_department(world):
    w = world
    a = _req(w, w.demo['sita'], 'CASUAL', date(2026, 12, 1))
    b = _req(w, w.demo['ram'], 'SICK', date(2026, 12, 10), to=date(2026, 12, 12), days='3')
    c = _req(w, w.demo['sita'], 'SICK', date(2027, 1, 5))

    assert _ids(_page(w, stage='all', typeId=w.t('SICK'))) == {b, c}
    assert _ids(_page(w, stage='all', employeeId=w.demo['sita'])) == {a, c}
    # The window keeps requests that overlap it: 11 Dec falls inside b.
    assert _ids(_page(w, stage='all', **{'from': '2026-12-11', 'to': '2026-12-31'})) == {b}

    # Ram moves to a department of his own from 1 Dec, in a second branch: the filters follow the placement on the
    # first day of each request.
    unit = one("""INSERT INTO org_unit (company_id, kind, code, name_en) VALUES (%s, 'department', 'QA', 'Quality')
                  RETURNING id""", [w.company])['id']
    branch = one("""INSERT INTO branch (company_id, code, name_en) VALUES (%s, 'PL', 'Plant') RETURNING id""",
                 [w.company])['id']
    execute("""UPDATE employee_assignment SET org_unit_id = %s, branch_id = %s WHERE employee_id = %s""",
            [unit, branch, w.demo['ram']])
    assert _ids(_page(w, stage='all', orgUnitId=str(unit))) == {b}
    assert _ids(_page(w, stage='all', branchId=str(branch))) == {b}
    row = _page(w, stage='all', employeeId=w.demo['ram'])['requests'][0]
    assert (row['branch_name'], row['department_name']) == ('Plant', 'Quality')


def test_sorting_and_paging_lose_no_rows(world):
    w = world
    start = date(2026, 12, 1)
    made = [_req(w, w.demo['sita'] if i % 2 else w.demo['ram'], 'CASUAL', start + timedelta(days=i)) for i in range(25)]

    seen = []
    for page in (1, 2, 3):
        body = _page(w, stage='request', pageSize=10, page=page, sort='start', dir='asc')
        assert body['total'] == 25 and body['page'] == page and body['pageSize'] == 10
        seen += [r['id'] for r in body['requests']]
    assert seen == made                                   # oldest start first, every row once
    assert _page(w, stage='request', pageSize=10, page=9)['page'] == 3       # past the end: the last page
    newest = _page(w, stage='request', pageSize=5, sort='start', dir='desc')['requests'][0]
    assert newest['id'] == made[-1]


def test_csv_has_every_filtered_row_with_rigo_columns(world):
    w = world
    _req(w, w.demo['sita'], 'CASUAL', date(2026, 12, 1), half='first_half', days='0.5')
    _req(w, w.demo['ram'], 'HOME', date(2026, 12, 2), hours='2', days='0.25')
    _req(w, w.demo['sita'], 'SUBSTITUTE', date(2026, 12, 3))
    _req(w, w.demo['ram'], 'SICK', date(2026, 12, 7), to=date(2026, 12, 9), days='3', status=S.APPROVED, step=2)

    r = w.hr.get('/api/v1/leave/requests', {'scope': 'all', 'stage': 'request', 'format': 'csv'})
    assert r.status_code == 200 and r['Content-Type'].startswith('text/csv')
    rows = list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))
    assert len(rows) == 3                                  # the approved one is in another tab
    by_type = {x['Leave name']: x for x in rows}
    assert by_type['Casual leave']['Leave duration'] == '1/2 day'
    hourly = next(x for x in rows if x['Hours'])
    assert (hourly['Hours'], hourly['Leave duration']) == ('02:00 hrs', '0.25 day')
    sub = next(x for x in rows if x['Add or Deduct'])
    assert sub['Add or Deduct'] == 'Deduct'
    assert rows[0]['Start date (BS)'].startswith('2083-08')     # Mangsir 2083
    assert {x['Status'] for x in rows} == {'Request'}


def test_plain_list_keeps_its_shape(world):
    """Employee and team pages call GET /leave/requests without a page: still {requests: [...]}, no paging keys."""
    w = world
    _req(w, w.demo['sita'], 'CASUAL', date(2026, 12, 1))
    body = w.hr.get('/api/v1/leave/requests', {'scope': 'all'}).json()
    assert set(body) == {'requests'} and len(body['requests']) == 1


def test_non_hr_cannot_list_everyone(world):
    r = world.sita.get('/api/v1/leave/requests', {'scope': 'all', 'page': 1})
    assert r.status_code == 403
