"""The no-shift classification (SEC-C-05; docs/payroll-corrections.md §2): an employed person's working day that nothing
schedules is Unscheduled; a rostered day off, a day outside employment and every scheduled day keep their status; a
locked day is never rewritten."""
from empora.attendance.service import recompute_day
from empora.db.models import AttendanceDay
from tests.support.sql import execute


def status(emp, d):
    return AttendanceDay.objects.filter(employee_id=emp, local_date=d).order_by('-version').values_list('status', flat=True).first()


def test_working_days_with_nothing_scheduled_are_unscheduled(demo):
    ram, sita = demo['ram'], demo['sita']
    execute("UPDATE employee SET join_date = '2026-01-01' WHERE id IN (%s, %s)", [ram, sita])
    execute('DELETE FROM shift_assignment WHERE employee_id = %s', [ram])
    execute("INSERT INTO roster (employee_id, local_date, shift_id) VALUES (%s, '2026-09-02', NULL), (%s, '2026-09-03', %s)",
            [ram, ram, demo['shift_id']])

    assert recompute_day(ram, '2026-09-01').day.status == 'Unscheduled'       # Tuesday, nothing scheduled
    assert recompute_day(ram, '2026-09-05').day.status == 'WeeklyOff'         # Saturday, his weekly off
    assert recompute_day(ram, '2026-09-02').day.status == 'WeeklyOff'         # a roster "Off" cell: a rest day (time-leave)
    assert recompute_day(ram, '2026-09-03').day.status == 'Absent'            # rostered on the GEN shift, no punches
    assert recompute_day(ram, '2025-12-30').day.status == 'OffShift'          # before he joined
    assert recompute_day(sita, '2026-09-01').day.status == 'Absent'           # her shift assignment
    assert status(ram, '2026-09-01') == 'Unscheduled'


def test_old_off_shift_days_are_reclassified_unless_locked(demo):
    ram = demo['ram']
    execute("UPDATE employee SET join_date = '2026-01-01' WHERE id = %s", [ram])
    execute('DELETE FROM shift_assignment WHERE employee_id = %s', [ram])
    execute("""INSERT INTO attendance_day (employee_id, local_date, version, status, inputs_hash, locked_at)
               VALUES (%s, '2026-09-08', 1, 'OffShift', 'old', NULL), (%s, '2026-09-09', 1, 'OffShift', 'old', now())""", [ram, ram])
    r = recompute_day(ram, '2026-09-08')
    assert (r.day.status, r.version, r.changed) == ('Unscheduled', 2, True)
    frozen = recompute_day(ram, '2026-09-09')
    assert frozen.locked and status(ram, '2026-09-09') == 'OffShift'
