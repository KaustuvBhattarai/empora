"""The late penalty report's period (AT-18): a custom date range for the payroll month besides the BS month, kept on
recalculation, at most 62 days, never overlapping another month's period; the report gives every date of the period
for the day-by-day In/Out grid."""
from __future__ import annotations

from datetime import date, timedelta

from engines.bs_calendar import bs_month_bounds

from empora.db.models import AuditLog, LatePenaltyRun
from tests.punch.api import post

from .test_late_penalty_stored import M, Y, policy, punch_day, report, s  # noqa: F401  (s is the fixture)

START = date.fromisoformat(bs_month_bounds(Y, M)['startAd'])
END = date.fromisoformat(bs_month_bounds(Y, M)['endAd'])


def calc(hr, **body):
    return post(hr, '/attendance-tools/penalties/calculate', {'bsYear': Y, 'bsMonth': M, **body})


def test_custom_period_counts_its_own_days(demo, s):
    hr = s['hr']
    policy(hr)
    before = (START - timedelta(days=3))
    while before.weekday() == 5:
        before -= timedelta(days=1)
    inside = START + timedelta(days=2)
    while inside.weekday() == 5:
        inside += timedelta(days=1)
    for d in (before, inside):
        punch_day(hr, demo['ram'], d.isoformat())          # 40 minutes late on both

    # The BS month counts only the day inside it.
    assert calc(hr).status == 200
    body = report(hr)
    assert body['period'] == {'from': START.isoformat(), 'to': END.isoformat(), 'monthStart': START.isoformat(),
                              'monthEnd': END.isoformat()}
    ram = next(x for x in body['lines'] if x['employeeId'] == demo['ram'])
    assert [d['date'] for d in ram['days'] if d['in']] == [inside.isoformat()]

    # A custom period from a week before the month to its 20th counts both, and every date is in the grid.
    frm, to = START - timedelta(days=7), START + timedelta(days=19)
    r = calc(hr, **{'from': frm.isoformat(), 'to': to.isoformat()})
    assert r.status == 200, r.body
    assert (r.body['from'], r.body['to'], r.body['calculatedTill']) == (frm.isoformat(), to.isoformat(), to.isoformat())
    body = report(hr)
    assert body['run']['from'] == frm.isoformat() and body['period']['to'] == to.isoformat()
    assert body['dates'][0]['date'] == frm.isoformat() and body['dates'][-1]['date'] == to.isoformat()
    assert len(body['dates']) == (to - frm).days + 1
    ram = next(x for x in body['lines'] if x['employeeId'] == demo['ram'])
    assert sorted(d['date'] for d in ram['days'] if d['in']) == sorted([before.isoformat(), inside.isoformat()])

    # Recalculating without dates keeps the period.
    assert calc(hr).body['from'] == frm.isoformat()
    run = LatePenaltyRun.objects.get(bs_year=Y, bs_month=M)
    assert (run.period_from, run.period_to) == (frm, to)
    a = AuditLog.objects.filter(table_name='late_penalty_run', action='calculate_late_penalty').latest('id')
    assert a.after['from'] == frm.isoformat()


def test_period_limits(demo, s):
    hr = s['hr']
    policy(hr)
    assert calc(hr, **{'from': END.isoformat(), 'to': START.isoformat()}).status == 400
    assert calc(hr, **{'from': START.isoformat(), 'to': (START + timedelta(days=62)).isoformat()}).status == 400
    # The next month's period may not take days this month's period already counts.
    assert calc(hr, **{'from': START.isoformat(), 'to': END.isoformat()}).status == 200
    nxt = post(hr, '/attendance-tools/penalties/calculate',
               {'bsYear': Y, 'bsMonth': M + 1, 'from': (END - timedelta(days=2)).isoformat(),
                'to': (END + timedelta(days=20)).isoformat()})
    assert nxt.status == 409 and 'overlaps' in nxt.body['error']
