"""The late penalty maths of Rigo's two policies (AT-3): Progressive and Direct Cut-Off, with HKU's values."""
from __future__ import annotations

from decimal import Decimal

from empora.attendance_tools.penalty_calc import cutoff, day_minutes, progressive, slab_days
from empora.attendance_tools.serializers import CutoffIn, ProgressiveIn
from empora.core.validation import plain, validate

PROGRESSIVE = plain(validate(ProgressiveIn, {}))      # Rigo's Progressive: 15 a day, 45 a month, above 45 = 0.5
CUTOFF = plain(validate(CutoffIn, {}))                # HKU's Direct Cut-Off


def day(n, late=0, early=0, has_out=True):
    return {'date': f'2026-10-{n:02d}', 'late': late, 'early': early, 'hasIn': True, 'hasOut': has_out}


def grace_p(day_in=15, day_out=15, month_in=45, month_out=45):
    return {'dayIn': day_in, 'dayOut': day_out, 'monthIn': month_in, 'monthOut': month_out}


def grace_c(day_in=15, day_out=15):
    return {'dayIn': day_in, 'dayOut': day_out, 'monthIn': 0, 'monthOut': 0}


def test_slabs_take_the_highest_reached():
    minutes = [{'overMin': 45, 'days': 0.5}, {'overMin': 120, 'days': 1}]
    assert slab_days(45, minutes, 'overMin') == 0
    assert slab_days(46, minutes, 'overMin') == Decimal('0.5')
    assert slab_days(500, minutes, 'overMin') == 1
    counts = CUTOFF['slabs']
    assert slab_days(3, counts, 'count') == 0
    assert slab_days(4, counts, 'count') == Decimal('0.5')
    assert slab_days(11, counts, 'count') == Decimal('0.5')
    assert day_minutes(15, 15, 'afterGrace') == 0 and day_minutes(25, 15, 'afterGrace') == 10
    assert day_minutes(25, 15, 'shiftStart') == 25


def test_progressive_hulas_rule_net_39_is_nothing_and_net_73_is_half_a_day():
    # minutes after the 15-minute daily grace: 20 + 30 + 34 = 84, less the 45-minute monthly grace = 39
    r = progressive([day(1, 35), day(2, 45), day(3, 49), day(4, 10)], PROGRESSIVE, grace_p())
    assert (r['totalLate'], r['netLate'], r['inDays'], r['days']) == (84, 39, 0, 0)
    assert [g['in'] for g in r['grid']] == [20, 30, 34, 0]
    # 84 + 34 = 118, net 73: above the 45-minute slab
    r = progressive([day(1, 35), day(2, 45), day(3, 49), day(4, 49)], PROGRESSIVE, grace_p())
    assert (r['netLate'], r['inDays'], r['days']) == (73, Decimal('0.5'), Decimal('0.5'))
    # counted from the shift start, a late day counts all its minutes
    r = progressive([day(1, 35), day(2, 45)], {**PROGRESSIVE, 'countFrom': 'shiftStart'}, grace_p())
    assert (r['totalLate'], r['netLate']) == (80, 35)


def test_progressive_check_out_adds_its_own_days():
    rule = {**PROGRESSIVE, 'checkOut': {**PROGRESSIVE['checkOut'], 'enabled': True}}
    r = progressive([day(1, 75, 75), day(2, 30, 40)], rule, grace_p())
    # in: 60 + 15 = 75, net 30 -> 0; out: 60 + 25 = 85, net 40 -> 0
    assert (r['inDays'], r['outDays']) == (0, 0)
    r = progressive([day(1, 75, 120), day(2, 30, 40)], rule, grace_p())
    assert (r['netEarly'], r['outDays'], r['days']) == (85, Decimal('0.5'), Decimal('0.5'))
    # check-out off: early minutes are not counted at all
    assert progressive([day(1, 0, 120)], PROGRESSIVE, grace_p())['totalEarly'] == 0


def test_progressive_own_grace_and_the_monthly_grace_as_a_threshold():
    days = [day(1, 50), day(2, 50)]                      # 35 + 35 = 70 after the daily grace
    assert progressive(days, PROGRESSIVE, grace_p())['netLate'] == 25
    assert progressive(days, PROGRESSIVE, grace_p(month_in=90))['netLate'] == 0
    assert progressive(days, PROGRESSIVE, grace_p(day_in=0))['totalLate'] == 100
    exclude = {**PROGRESSIVE, 'checkIn': {**PROGRESSIVE['checkIn'], 'excludeMonthlyGrace': True}}
    assert progressive(days, exclude, grace_p())['netLate'] == 70          # past the grace, every minute counts
    assert progressive([day(1, 50)], exclude, grace_p())['netLate'] == 0    # within it, nothing


def test_direct_cut_off_hku_irregular_days():
    late = [day(n, 20) for n in range(1, 4)]
    r = cutoff(late, CUTOFF, grace_c())
    assert (r['breakdown']['lateCheckIns'], r['breakdown']['irregularDays'], r['days']) == (3, 3, 0)
    r = cutoff(late + [day(4, 16)], CUTOFF, grace_c())
    assert (r['breakdown']['irregularDays'], r['breakdown']['slabReached'], r['days']) == (4, 4, Decimal('0.5'))
    # 15 minutes is inside the grace
    assert cutoff(late + [day(4, 15)], CUTOFF, grace_c())['days'] == 0
    # every slab is 0.5: eleven irregular days still deduct half a day
    assert cutoff([day(n, 30) for n in range(1, 12)], CUTOFF, grace_c())['days'] == Decimal('0.5')
    # early check-outs count toward the same total
    r = cutoff(late + [day(5, 0, 30)], CUTOFF, grace_c())
    assert (r['breakdown']['earlyCheckOuts'], r['breakdown']['irregularDays'], r['days']) == (1, 4, Decimal('0.5'))
    # one day both late in and early out is one irregular day
    assert cutoff([day(1, 20, 20)], CUTOFF, grace_c())['breakdown']['irregularDays'] == 1


def test_direct_cut_off_forced_cut_off_and_the_same_day_rule():
    very_late = day(9, 130)                              # check-in after shift start + 120 min
    r = cutoff([very_late], CUTOFF, grace_c())
    b = r['breakdown']
    assert (b['veryLateCheckIns'], b['lateCheckIns'], b['cutoffInDays'], r['days']) == (1, 0, '0.5', Decimal('0.5'))
    assert cutoff([day(9, 120)], CUTOFF, grace_c())['breakdown']['veryLateCheckIns'] == 0
    # "Take the highest": a day charged a cut-off is not counted again as irregular (3 + cut-off = 0.5)
    three = [day(n, 20) for n in range(1, 4)]
    r = cutoff(three + [very_late], CUTOFF, grace_c())
    assert (r['breakdown']['irregularDays'], r['days']) == (3, Decimal('0.5'))
    # "Add both": the cut-off day is an irregular day too, and the slab adds to it
    both = {**CUTOFF, 'sameDay': 'both'}
    r = cutoff(three + [very_late], both, grace_c())
    assert (r['breakdown']['irregularDays'], r['days']) == (4, Decimal('1.0'))
    # very late in and very early out on one day: charged once, or both
    worst = [day(10, 130, 130)]
    assert cutoff(worst, CUTOFF, grace_c())['days'] == Decimal('0.5')
    r = cutoff(worst, both, grace_c())
    assert (r['days'], r['breakdown']['cutoffInDays'], r['breakdown']['cutoffOutDays']) == (Decimal('1.0'), '0.5', '0.5')
    # check-out cut-off switched off: a very early check-out is only an early check-out
    no_out_cut = {**CUTOFF, 'checkOut': {**CUTOFF['checkOut'], 'cutoffEnabled': False}}
    r = cutoff([day(10, 0, 130)], no_out_cut, grace_c())
    assert (r['breakdown']['earlyCheckOuts'], r['breakdown']['veryEarlyCheckOuts'], r['days']) == (1, 0, 0)


def test_direct_cut_off_missing_check_out_and_own_grace():
    no_out = [day(n, 0, has_out=False) for n in range(1, 6)]
    r = cutoff(no_out, CUTOFF, grace_c())
    assert (r['breakdown']['incomplete'], r['days']) == (5, 0)        # HKU: no check-out deducts 0
    r = cutoff(no_out[:2], {**CUTOFF, 'incompleteDays': 0.25}, grace_c())
    assert (r['days'], r['breakdown']['incompleteDays']) == (Decimal('0.50'), '0.50')
    # someone's own day grace in of 30 minutes: 20 minutes late is not irregular
    assert cutoff([day(n, 20) for n in range(1, 6)], CUTOFF, grace_c(day_in=30))['days'] == 0
    # check-out rule off: early check-outs are ignored
    off = {**CUTOFF, 'checkOut': {**CUTOFF['checkOut'], 'enabled': False}}
    assert cutoff([day(n, 0, 60) for n in range(1, 6)], off, grace_c())['days'] == 0
