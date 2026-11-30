"""Industrial baseline §3: rotation patterns, crews and applying them to the roster (docs/industrial-baseline.md)."""
from __future__ import annotations

from collections import Counter
from datetime import date, time, timedelta

import pytest

from empora.attendance.weekly_off import is_weekly_off, roster_cell
from empora.db.models import AttendanceDay, CrewMember, RecomputeQueue, Roster, Shift
from tests.web.factories import make_company, make_employee, signed_in_client

pytestmark = pytest.mark.django_db
J = 'application/json'
START = date(2030, 3, 3)      # a Sunday, far from today so nothing is locked


@pytest.fixture
def co():
    return make_company('PLANT', 'Plant Pvt. Ltd.')


@pytest.fixture
def hr(co):
    return signed_in_client(co, roles=('hr',))[0]


@pytest.fixture
def shifts(co):
    return {code: Shift.objects.create(company=co, code=code, name_en=code, start_time=time(s), end_time=time(e))
            for code, s, e in (('M', 6, 14), ('A', 14, 22), ('N', 22, 6))}


def _post(c, url, body, status=201):
    r = c.post(url, body, content_type=J)
    assert r.status_code == status, r.content
    return r.json()


def _four_crews(hr, shifts, co, per_crew=1):
    m, a, n = (str(shifts[k].id) for k in 'MAN')
    pattern = _post(hr, '/api/v1/workforce/shift-patterns',
                    {'code': '4C8', 'name': 'Four crews, eight days', 'days': [m, m, a, a, n, n, None, None]})['pattern']
    crews, people = [], {}
    for i, code in enumerate('ABCD'):
        crew = _post(hr, '/api/v1/workforce/crews', {'code': code, 'name': f'Crew {code}', 'patternId': pattern['id'],
                                                     'anchorDate': (START - timedelta(days=2 * i)).isoformat()})['crew']
        members = [make_employee(co, since=date(2025, 1, 1)) for _ in range(per_crew)]
        _post(hr, f"/api/v1/workforce/crews/{crew['id']}/members",
              {'employeeIds': [str(e.id) for e in members], 'from': START.isoformat()}, 200)
        crews.append(crew)
        people[code] = members
    return pattern, crews, people


def test_a_pattern_needs_real_shifts_and_a_used_one_is_kept(co, hr, shifts):
    other = Shift.objects.create(company=make_company('OTHER'), code='X', name_en='X', start_time=time(9), end_time=time(17))
    r = hr.post('/api/v1/workforce/shift-patterns', {'code': 'BAD', 'name': 'Bad', 'days': [str(other.id), None]},
                content_type=J)
    assert r.status_code == 400
    pattern, crews, _ = _four_crews(hr, shifts, co)
    assert pattern['cycle_days'] == 8 and pattern['days'][6] is None
    assert hr.delete(f"/api/v1/workforce/shift-patterns/{pattern['id']}").status_code == 409
    r = hr.delete(f"/api/v1/shifts/{shifts['M'].id}")
    assert r.status_code == 409 and 'rotation pattern' in r.json()['error']
    listed = hr.get('/api/v1/workforce/crews').json()['crews']
    assert [c['code'] for c in listed] == ['A', 'B', 'C', 'D'] and listed[0]['pattern_code'] == '4C8'
    r = hr.get('/api/v1/workforce/shift-patterns')
    assert r.status_code == 200, r.content
    assert [(p['code'], p['crews']) for p in r.json()['patterns']] == [('4C8', 4)]


def test_four_crews_cover_every_shift_every_day_and_off_days_are_weekly_offs(co, hr, shifts):
    _, _, people = _four_crews(hr, shifts, co)
    end = START + timedelta(days=27)
    dry = _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': end.isoformat()}, 200)
    assert dry['dryRun'] and dry['written'] == 4 * 28 and not Roster.objects.exists()
    done = _post(hr, '/api/v1/workforce/rotations/apply',
                 {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    assert done['written'] == 112 and done['skipped'] == {'own': 0, 'notAllowed': 0, 'locked': 0, 'manual': 0}
    by_day: dict = {}
    for r in Roster.objects.all().values('local_date', 'shift__code', 'source'):
        assert r['source'] == 'pattern'
        by_day.setdefault(r['local_date'], []).append(r['shift__code'])
    assert len(by_day) == 28 and all(Counter(v) == Counter(['M', 'A', 'N', None]) for v in by_day.values())
    # Each person works 6 days in 8 (42 hours a week on average with 8-hour shifts): crew A starts the 28 days on day
    # 0 of its cycle, so 3 full cycles (18 working days) and days 0 to 3 of the next (4 more).
    a = people['A'][0]
    assert Roster.objects.filter(employee=a, shift__isnull=False).count() == 22
    off = Roster.objects.filter(employee=a, shift__isnull=True).values_list('local_date', flat=True).first()
    assert is_weekly_off(off.isoformat(), [6], roster_cell(str(a.id), off.isoformat()))
    work_sat = next(d for d in (START + timedelta(days=i) for i in range(28)) if d.weekday() == 5
                    and Roster.objects.filter(employee=a, local_date=d, shift__isnull=False).exists())
    assert not is_weekly_off(work_sat.isoformat(), [6], roster_cell(str(a.id), work_sat.isoformat()))
    assert RecomputeQueue.objects.filter(employee=a).count() == 28
    again = _post(hr, '/api/v1/workforce/rotations/apply',
                  {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    assert again['written'] == 0 and again['unchanged'] == 112


def test_reapplying_keeps_hand_edits_locked_days_and_ones_own_row(co, hr, shifts):
    _, crews, people = _four_crews(hr, shifts, co)
    end = START + timedelta(days=7)
    _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    a, b = people['A'][0], people['B'][0]
    # A hand edit on the roster page is 'manual'.
    r = hr.put('/api/v1/shifts/roster', {'rows': [{'employeeId': str(a.id), 'localDate': START.isoformat(),
                                                    'shiftId': str(shifts['N'].id)}]}, content_type=J)
    assert r.status_code == 200, r.content
    assert Roster.objects.get(employee=a, local_date=START).source == 'manual'
    AttendanceDay.objects.create(employee=b, local_date=START + timedelta(days=1), version=1, status='Absent',
                                 inputs_hash='x', locked_at='2030-04-01T00:00:00Z')
    Roster.objects.filter(employee=b, local_date=START + timedelta(days=1)).delete()
    Roster.objects.filter(employee__in=[a, b]).exclude(source='manual').update(shift=None)    # make the pattern rows stale
    again = _post(hr, '/api/v1/workforce/rotations/apply',
                  {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    assert again['skipped']['manual'] == 1 and again['skipped']['locked'] == 1
    assert Roster.objects.get(employee=a, local_date=START).shift_id == shifts['N'].id
    assert not Roster.objects.filter(employee=b, local_date=START + timedelta(days=1)).exists()
    over = _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': end.isoformat(),
                                                           'dryRun': False, 'overwriteManual': True}, 200)
    assert over['written'] == 1 and Roster.objects.get(employee=a, local_date=START).source == 'pattern'
    # HR in a crew does not roster themselves.
    client, me = signed_in_client(co, roles=('hr',))
    _post(client, f"/api/v1/workforce/crews/{crews[2]['id']}/members", {'employeeIds': [me.employee_id],
                                                                        'from': START.isoformat()}, 200)
    mine = _post(client, '/api/v1/workforce/rotations/apply',
                 {'from': START.isoformat(), 'to': end.isoformat(), 'crewIds': [crews[2]['id']]}, 200)
    assert mine['skipped']['own'] == 8


def test_moving_crews_and_leaving_every_crew(co, hr, shifts):
    _, crews, people = _four_crews(hr, shifts, co)
    end = START + timedelta(days=15)
    a = people['A'][0]
    _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    move = START + timedelta(days=4)
    _post(hr, f"/api/v1/workforce/crews/{crews[1]['id']}/members", {'employeeIds': [str(a.id)], 'from': move.isoformat()}, 200)
    spans = sorted((m.valid.lower, m.valid.upper, m.crew_id) for m in CrewMember.objects.filter(employee=a))
    assert spans[0][1] == move and spans[1][0] == move and str(spans[1][2]) == crews[1]['id']
    leave = START + timedelta(days=10)
    _post(hr, f"/api/v1/workforce/crews/{crews[1]['id']}/members/remove", {'employeeIds': [str(a.id)],
                                                                           'from': leave.isoformat()}, 200)
    res = _post(hr, '/api/v1/workforce/rotations/apply',
                {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}, 200)
    assert res['removed'] == (end - leave).days + 1
    assert not Roster.objects.filter(employee=a, local_date__gte=leave).exists()
    assert Roster.objects.filter(employee=a, local_date__lt=leave).count() == 10
    # Taken out from before the range: the membership is gone altogether, and so are the pattern cells, even when
    # only another crew is applied. A cell set by hand stays.
    b = people['B'][0]
    Roster.objects.filter(employee=b, local_date=end).update(source='manual')
    _post(hr, f"/api/v1/workforce/crews/{crews[1]['id']}/members/remove", {'employeeIds': [str(b.id)],
                                                                           'from': START.isoformat()}, 200)
    assert not CrewMember.objects.filter(employee=b).exists()
    res = _post(hr, '/api/v1/workforce/rotations/apply', {'from': START.isoformat(), 'to': end.isoformat(),
                                                          'crewIds': [crews[3]['id']], 'dryRun': False}, 200)
    assert res['removed'] == 15 and list(Roster.objects.filter(employee=b).values_list('local_date', flat=True)) == [end]


def test_apply_rules(co, hr, shifts):
    _four_crews(hr, shifts, co)
    r = hr.post('/api/v1/workforce/rotations/apply', {'from': '2030-03-10', 'to': '2030-03-01'}, content_type=J)
    assert r.status_code == 400
    r = hr.post('/api/v1/workforce/rotations/apply', {'from': '2030-01-01', 'to': '2030-06-30'}, content_type=J)
    assert r.status_code == 400 and 'at most' in r.json()['error']
    staff = signed_in_client(co, roles=('manager',))[0]
    assert staff.post('/api/v1/workforce/rotations/apply', {'from': '2030-03-03', 'to': '2030-03-04'},
                      content_type=J).status_code == 403


def _approve_swap(co, requester, colleague, day):
    """An approved shift swap, applied as the workflow applies it (field/services.apply_swap_decision)."""
    from types import SimpleNamespace

    from empora.db.models import ShiftSwap
    from empora.field.services import apply_swap_decision
    s = ShiftSwap.objects.create(company=co, requester=requester, colleague=colleague, local_date=day, status='pending')
    apply_swap_decision(str(s.pk), 'approved', SimpleNamespace(actor_id=None))


def test_an_approved_swap_survives_a_rotation_reapply(co, hr, shifts):
    """B9 (SS-1): the swapped cells are set by hand, so re-applying the rotation keeps them unless HR asks to replace
    cells set by hand, and the preview shows that first."""
    from empora.db.models import AuditLog
    _, _, people = _four_crews(hr, shifts, co)
    end = START + timedelta(days=7)
    body = {'from': START.isoformat(), 'to': end.isoformat()}
    _post(hr, '/api/v1/workforce/rotations/apply', {**body, 'dryRun': False}, 200)
    a, b = people['A'][0], people['B'][0]
    before = {e: Roster.objects.get(employee=e, local_date=START).shift_id for e in (a, b)}
    assert before[a] != before[b]
    _approve_swap(co, a, b, START)
    swapped = {e: Roster.objects.get(employee=e, local_date=START) for e in (a, b)}
    assert (swapped[a].shift_id, swapped[b].shift_id) == (before[b], before[a])
    assert {swapped[a].source, swapped[b].source} == {'manual'}
    assert AuditLog.objects.filter(action='shift_swap', table_name='roster').count() == 1

    again = _post(hr, '/api/v1/workforce/rotations/apply', {**body, 'dryRun': False}, 200)
    assert again['skipped']['manual'] == 2
    assert {e: Roster.objects.get(employee=e, local_date=START).shift_id for e in (a, b)} == {a: before[b], b: before[a]}

    preview = _post(hr, '/api/v1/workforce/rotations/apply', {**body, 'overwriteManual': True}, 200)
    assert preview['written'] == 2 and {(c['employeeId'], c['date']) for c in preview['cells']} == {
        (str(a.id), START.isoformat()), (str(b.id), START.isoformat())}
    _post(hr, '/api/v1/workforce/rotations/apply', {**body, 'dryRun': False, 'overwriteManual': True}, 200)
    assert {e: Roster.objects.get(employee=e, local_date=START).shift_id for e in (a, b)} == before


def test_a_swapped_cell_is_not_removed_as_stale_when_its_person_leaves_the_crew(co, hr, shifts):
    """B9 (SS-1): taking someone out of their crew removes their rotation cells, not the swap they agreed."""
    _, crews, people = _four_crews(hr, shifts, co)
    end = START + timedelta(days=7)
    body = {'from': START.isoformat(), 'to': end.isoformat(), 'dryRun': False}
    _post(hr, '/api/v1/workforce/rotations/apply', body, 200)
    a, b = people['A'][0], people['B'][0]
    _approve_swap(co, a, b, START)
    CrewMember.objects.filter(employee=a).delete()
    done = _post(hr, '/api/v1/workforce/rotations/apply', body, 200)
    assert done['removed'] > 0
    assert Roster.objects.get(employee=a, local_date=START).source == 'manual'
    assert not Roster.objects.filter(employee=a, local_date=START + timedelta(days=1)).exists()
