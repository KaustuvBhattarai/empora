"""05 §6.3: bulk roster assignment. The roster page's "Assign in bulk" sends one PUT /shifts/roster for the chosen people
times the chosen days (one shift or Off; no patterns or rotations, which belong to the Part 2 scheduling generator). The
change is all or nothing: a day payroll has locked, or the sender's own row, refuses the whole body and writes nothing."""
from __future__ import annotations

from datetime import date, timedelta

from empora.db.models import RecomputeQueue, Roster

from .test_api_contract import _lock, api  # noqa: F401  (api is a fixture)

WEEK = [(date(2026, 11, 16) + timedelta(days=i)).isoformat() for i in range(5)]      # Monday to Friday


def _cells(people, days, shift):
    return [{'employeeId': e, 'localDate': d, 'shiftId': shift} for e in people for d in days]


def test_one_shift_for_several_people_over_a_date_range(api, demo):  # noqa: F811
    hr = api(['hr'])
    night = hr('post', '', {'code': 'NIGHT', 'nameEn': 'Night', 'start': '22:00', 'end': '06:00'}).json()['id']
    people = [demo['sita'], demo['ram']]
    RecomputeQueue.objects.filter(employee_id__in=people).delete()

    _lock(demo['ram'], WEEK[2])
    refused = hr('put', '/roster', {'rows': _cells(people, WEEK, night)})
    assert refused.status_code == 409 and refused.json() == {'error': f'attendance for {WEEK[2]} is locked by payroll'}
    assert not Roster.objects.filter(employee_id__in=people).exists()                 # nothing half-applied

    days = [d for d in WEEK if d != WEEK[2]]
    ok = hr('put', '/roster', {'rows': _cells([demo['sita']], WEEK, night) + _cells([demo['ram']], days, None)})
    assert ok.status_code == 200 and ok.json() == {'upserted': 9}
    assert Roster.objects.filter(employee_id=demo['sita'], shift_id=night).count() == 5
    assert Roster.objects.filter(employee_id=demo['ram'], shift_id__isnull=True).count() == 4      # rostered off
    assert RecomputeQueue.objects.filter(employee_id__in=people).count() == 9

    # Assigning again replaces the cells rather than adding to them.
    again = hr('put', '/roster', {'rows': _cells([demo['sita']], WEEK, None)})
    assert again.json() == {'upserted': 5}
    assert Roster.objects.filter(employee_id=demo['sita']).count() == 5
    assert not Roster.objects.filter(employee_id=demo['sita'], shift_id=night).exists()


def test_a_manager_cannot_include_their_own_row_in_a_bulk_change(api, demo):  # noqa: F811
    from empora.db.models import EmployeeAssignment
    EmployeeAssignment.objects.filter(employee_id=demo['sita']).update(manager_id=demo['ram'])
    ram = api(['manager'], demo['ram'])
    r = ram('put', '/roster', {'rows': _cells([demo['sita'], demo['ram']], WEEK[:2], None)})
    assert r.status_code == 403
    assert not Roster.objects.filter(employee_id__in=[demo['sita'], demo['ram']]).exists()
    assert ram('put', '/roster', {'rows': _cells([demo['sita']], WEEK[:2], None)}).json() == {'upserted': 2}
