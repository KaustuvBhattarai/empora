"""Team Today, which the executive dashboard reuses, shows who punched remotely on a day. punch_event is partitioned by
month on punched_at, so the remote check carries a punched_at window: PostgreSQL reads only the months that can hold
the day's punches instead of probing every partition once per employee (PERF-003)."""
import json
import re

from django.db import connection
from django.test.utils import CaptureQueriesContext

from engines.attendance import local_date_of, local_time_ms
from empora.attendance import api
from empora.attendance.repo import from_ms
from tests.core.punches import DEVICE
from tests.support.sql import one


def _punch(employee_id, on, hhmm, *, local_date=None, remote=False):
    """A punch at `on` `hhmm` Nepal time. punch_event refuses updates, so the day it counts for (`local_date`, e.g. a
    night shift's last punch after midnight) and the remote flag are written when it is inserted."""
    at = local_time_ms(on, hhmm)
    device_local = f'{on} {hhmm}:00'
    r = one("""INSERT INTO punch_event (device_id, device_sn, vendor, device_user_pin, employee_id, punched_at, device_local_time,
                 local_date, direction, verify_mode, source, idempotency_key, raw)
               VALUES (%s, 'DEMO-01', 'zkteco', '1', %s, %s, %s, %s, 'unknown', 'fingerprint', 'zkteco', %s, %s::jsonb)
               RETURNING id""",
            [DEVICE, employee_id, from_ms(at), device_local, local_date or local_date_of(at),
             f'today-{employee_id}-{device_local}', json.dumps({'remote': True}) if remote else None])
    return str(r['id'])


def _remote_by_code(user, d):
    return {r['emp_code']: r['remote'] for r in api.today(user, {'date': d})['rows']}


def test_a_remote_punch_counts_on_its_own_day_including_after_midnight(demo, login_as):
    hr = login_as(['hr']).user
    _punch(demo['sita'], '2026-09-22', '02:00', local_date='2026-09-21', remote=True)  # a night shift's last punch
    _punch(demo['ram'], '2026-09-20', '23:30', remote=True)
    _punch(demo['ram'], '2026-09-21', '09:55')
    assert _remote_by_code(hr, '2026-09-21') == {'E001': True, 'E002': False}
    assert _remote_by_code(hr, '2026-09-20') == {'E001': False, 'E002': True}


def test_the_remote_check_reads_only_the_months_around_the_day(demo, login_as):
    hr = login_as(['hr']).user
    with CaptureQueriesContext(connection) as ctx:
        api.today(hr, {'date': '2026-09-21'})
    sql = next(q['sql'] for q in ctx.captured_queries if 'punch_event' in q['sql'])
    with connection.cursor() as c:
        c.execute(f'EXPLAIN {sql}')
        plan = '\n'.join(r[0] for r in c.fetchall())
    months = set(re.findall(r'punch_event_\d{4}_\d{2}', plan))
    assert months and len(months) <= 2, months
    assert months <= {'punch_event_2026_08', 'punch_event_2026_09', 'punch_event_2026_10'}, months
