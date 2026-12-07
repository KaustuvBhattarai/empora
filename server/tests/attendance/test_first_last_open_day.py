"""First and last scan (a terminal that also opens doors: lifts, restrooms, other floors): the first scan of the day is
the clock-in and the last scan the clock-out. Until the day's window closes there is no clock-out yet; the worker's
closeOpenDays job closes the day once it has."""
from engines.attendance import local_time_ms

from empora.attendance.jobs import close_open_days
from empora.attendance.repo import from_ms
from empora.attendance.service import enqueue_recompute
from empora.core import clock
from empora.worker import registry
from empora.worker.tasks import auto_clock_out, run_once
from tests.core.punches import insert_punch
from tests.support.sql import execute, one

D = '2026-09-22'


def at(hhmm, day_offset=0):
    return from_ms(local_time_ms(D, hhmm, day_offset))


def first_last(demo):
    execute("UPDATE shift SET pairing_mode = 'first_last' WHERE company_id = %s", [demo['company_id']])
    execute("UPDATE shift_version SET pairing_mode = 'first_last' WHERE shift_id IN (SELECT id FROM shift WHERE company_id = %s)",
            [demo['company_id']])


def day(emp):
    return one("SELECT status, first_in, last_out, worked_min, flags FROM v_attendance_latest "
               "WHERE employee_id = %s AND local_date = %s", [emp, D])


def kinds(d):
    return {f['kind'] for f in d['flags'] or []}


def compute(emp, monkeypatch, when):
    monkeypatch.setattr(clock, 'now', lambda: when)
    enqueue_recompute([(emp, D)], 't')
    run_once(['queue'])
    return day(emp)


def test_scans_during_the_day_never_clock_out_and_the_last_one_does_once_the_day_closes(demo, monkeypatch):
    first_last(demo)
    ram = demo['ram']
    for i, hhmm in enumerate(('10:05', '10:05', '12:10', '12:20', '15:00')):  # in, a double scan, lift and back, restroom
        insert_punch(ram, D, hhmm, '2', key_prefix=f'fl{i}')
    d = compute(ram, monkeypatch, at('15:30'))
    assert d['status'] == 'Incomplete'
    assert d['first_in'] == at('10:05') and d['last_out'] is None
    assert 'DayOpen' in kinds(d) and not kinds(d) & {'MissingOut', 'UnpairedPunch', 'EarlyOut'}

    # Leaving: the last scan of the day. Still no clock-out while the window is open.
    insert_punch(ram, D, '18:20', '2', key_prefix='fl-out')
    d = compute(ram, monkeypatch, at('18:30'))
    assert d['last_out'] is None and 'DayOpen' in kinds(d)

    # The job leaves the day alone until its window closes, then the last scan becomes the clock-out.
    assert close_open_days(at('20:00')) == 0
    monkeypatch.setattr(clock, 'now', lambda: at('03:00', 1))
    assert close_open_days(at('03:00', 1)) == 1
    run_once(['queue'])
    d = day(ram)
    assert d['status'] == 'Present'
    assert (d['first_in'], d['last_out']) == (at('10:05'), at('18:20'))
    assert 'DayOpen' not in kinds(d)
    assert close_open_days(at('03:05', 1)) == 0


def test_an_open_day_is_not_clocked_out_automatically(demo, monkeypatch):
    first_last(demo)
    execute("""UPDATE company_setting SET value = value || '{"autoClockOutAfterMin": 60}' WHERE company_id = %s AND key = 'attendance.policy'""",
            [demo['company_id']])
    insert_punch(demo['ram'], D, '10:05', '2', key_prefix='fl-auto')
    d = compute(demo['ram'], monkeypatch, at('19:00'))
    assert 'DayOpen' in kinds(d)
    assert auto_clock_out(at('19:30')) == 0


def test_close_open_days_runs_on_the_worker():
    assert 'closeOpenDays' in {j.name for j in registry.periodic_jobs()}
