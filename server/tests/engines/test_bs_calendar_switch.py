"""A calendar correction switches the month table while other threads of the process convert dates (waitress runs 8):
each conversion sees the old table or the new one, never an emptied or half-rebuilt table (ARC-012)."""
import sys
import threading

import engines.bs_calendar as bs


def _with_a_day_moved(table, year):
    """The table with one day moved between two neighbouring months of `year` (the year's length stays)."""
    months = list(table[year])
    i = next(i for i in range(11) if months[i] < 32 and months[i + 1] > 29)
    months[i] += 1
    months[i + 1] -= 1
    return {**table, year: tuple(months)}, i + 1


def test_conversions_during_a_switch_see_one_whole_table():
    before = dict(bs.BS_MONTH_DAYS)
    shipped = bs.shipped_month_days()
    year = 2083                              # after the anchor (2082-01-01), so its AD dates move with the change
    moved, month = _with_a_day_moved(shipped, year)
    days = [bs.BsDate(year, m, d) for m in (month, month + 1) for d in (1, 15, 29)]
    answers = []
    for table in (shipped, moved):
        bs.use_month_days(table)
        answers.append({x: bs.bs_to_ad(x) for x in days})
    assert answers[0] != answers[1]
    allowed = {x: {answers[0][x], answers[1][x]} for x in days}
    problems, stop = [], threading.Event()

    def convert():
        while not stop.is_set() and not problems:
            for x in days:
                try:
                    ad = bs.bs_to_ad(x)
                    if ad not in allowed[x]:
                        problems.append(f'{x} -> {ad}')
                    bs.ad_to_bs(ad)
                    bs.days_in_bs_month(year, month)
                except bs.BsRangeError as e:
                    problems.append(f'{x}: {e}')

    switch_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)              # switch threads as often as possible, to land inside a switch
    threads = [threading.Thread(target=convert) for _ in range(4)]
    try:
        for t in threads:
            t.start()
        for _ in range(400):
            bs.use_month_days(moved)
            bs.use_month_days(shipped)
            if problems:
                break
    finally:
        stop.set()
        for t in threads:
            t.join(10)
        sys.setswitchinterval(switch_interval)
        bs.use_month_days(before)
    assert problems == []
    assert bs.BS_MONTH_DAYS == before
