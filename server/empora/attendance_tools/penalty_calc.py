"""
The late penalty maths of Rigo's two penalty policies (AT-3), as pure functions over one employee's month of day facts.
No I/O: late_penalty.py reads the days from the stored attendance days and calls these.

A day fact (one counted working day) is {'date', 'late', 'early', 'hasIn', 'hasOut'}: `late` is the minutes the first
check-in came after the expected start, `early` the minutes the last check-out came before the expected end (0 when on
time or not known).

Progressive Penalty Policy ("penalty increases based on total late minute slabs after grace time"):
- a check-in within the day's grace counts 0 minutes; a later one counts its minutes after the grace (countFrom
  'afterGrace') or from the shift start ('shiftStart');
- the month's total less the monthly grace is the net (with "Exclude month grace time from penalty", the monthly grace
  only forgives a month that stays within it; past it every minute counts);
- the highest slab the net is above gives the check-in penalty days; check-out the same, when switched on; the total is
  the two added.

Direct Cut-Off Penalty Policy ("penalty starts if late for more than x number of instances in a month"):
- a check-in later than the grace is a late check-in; later than the forced penalty start (check-in time + N minutes)
  a very late check-in, which deducts the cut-off days that day;
- with the check-out rule on: a check-out earlier than its grace is an early check-out when its regular penalty is on,
  and earlier than its forced penalty start (check-out time - N minutes) a very early check-out, which deducts the
  cut-off days that day when its cut-off penalty is on;
- a day with no check-out deducts the incomplete-attendance days;
- a day is irregular when it has a late check-in or an early check-out; the highest slab of irregular days reached in
  the month deducts its days;
- two penalties on the same day: "Take the highest penalty" charges the day once, at the larger of its deductions, and
  a day charged a cut-off or incomplete deduction is not counted again as an irregular day; "Add both penalties" sums
  the day's deductions and still counts the day as irregular.
"""
from __future__ import annotations

from decimal import Decimal

ZERO = Decimal('0')


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def slab_days(value: int | float, slabs: list[dict], key: str) -> Decimal:
    """Days of the highest slab whose threshold `value` reaches (Progressive: above `overMin`; Direct Cut-Off: at least
    `count` irregular days); 0 below every slab."""
    best: tuple[float, Decimal] | None = None
    for s in slabs or []:
        threshold = s[key]
        hit = value > threshold if key == 'overMin' else value >= threshold
        if hit and (best is None or threshold > best[0]):
            best = (threshold, _d(s['days']))
    return best[1] if best else ZERO


def day_minutes(raw: int, grace: int, count_from: str) -> int:
    """Progressive: the minutes one check-in (or check-out) counts after the day's grace."""
    if raw <= grace:
        return 0
    return raw if count_from == 'shiftStart' else raw - grace


def _net(total: int, month_grace: int, exclude: bool) -> int:
    if exclude:
        return total if total > month_grace else 0
    return max(0, total - month_grace)


def progressive(days: list[dict], rule: dict, grace: dict) -> dict:
    """The Progressive policy over a month. `grace` = {'dayIn', 'dayOut', 'monthIn', 'monthOut'} (the person's own or
    the policy's)."""
    cin, cout = rule['checkIn'], rule['checkOut']
    count_from = rule.get('countFrom') or 'afterGrace'
    grid, total_late, total_early = [], 0, 0
    for d in days:
        i = day_minutes(d['late'], grace['dayIn'], count_from) if cin['enabled'] else 0
        o = day_minutes(d['early'], grace['dayOut'], count_from) if cout['enabled'] else 0
        total_late += i
        total_early += o
        grid.append({'date': d['date'], 'in': i, 'out': o})
    net_late = _net(total_late, grace['monthIn'], bool(cin.get('excludeMonthlyGrace'))) if cin['enabled'] else 0
    net_early = _net(total_early, grace['monthOut'], bool(cout.get('excludeMonthlyGrace'))) if cout['enabled'] else 0
    in_days = slab_days(net_late, cin.get('slabs') or [], 'overMin') if cin['enabled'] else ZERO
    out_days = slab_days(net_early, cout.get('slabs') or [], 'overMin') if cout['enabled'] else ZERO
    return {'grid': grid, 'totalLate': total_late, 'totalEarly': total_early, 'graceIn': grace['monthIn'],
            'graceOut': grace['monthOut'], 'netLate': net_late, 'netEarly': net_early, 'inDays': in_days,
            'outDays': out_days, 'days': in_days + out_days,
            'breakdown': {'lateDays': sum(1 for g in grid if g['in'] > 0), 'earlyDays': sum(1 for g in grid if g['out'] > 0)}}


def cutoff(days: list[dict], rule: dict, grace: dict) -> dict:
    """The Direct Cut-Off policy over a month. `grace` = {'dayIn', 'dayOut'} (the person's own or the policy's)."""
    cin, cout = rule['checkIn'], rule['checkOut']
    cut_days = _d(rule.get('cutoffDays') or 0)
    incomplete_days = _d(rule.get('incompleteDays') or 0)
    both = rule.get('sameDay') == 'both'
    out_on = bool(cout.get('enabled'))
    grid = []
    counts = {'lateCheckIns': 0, 'veryLateCheckIns': 0, 'earlyCheckOuts': 0, 'veryEarlyCheckOuts': 0, 'incomplete': 0,
              'irregularDays': 0}
    cut_in_total = cut_out_total = incomplete_total = day_total = ZERO
    total_late = total_early = 0
    for d in days:
        late_beyond = d['hasIn'] and d['late'] > grace['dayIn']
        very_late = bool(d['hasIn'] and cin.get('cutoffEnabled', True) and d['late'] > cin['cutoffMin'])
        early_beyond = out_on and d['hasOut'] and d['early'] > grace['dayOut']
        very_early = bool(out_on and d['hasOut'] and cout.get('cutoffEnabled') and d['early'] > cout['cutoffMin'])
        no_out = d['hasIn'] and not d['hasOut']
        late_irr = late_beyond and not very_late
        early_irr = early_beyond and bool(cout.get('regular')) and not very_early
        counts['lateCheckIns'] += int(late_irr)
        counts['veryLateCheckIns'] += int(very_late)
        counts['earlyCheckOuts'] += int(early_beyond and not very_early)
        counts['veryEarlyCheckOuts'] += int(very_early)
        counts['incomplete'] += int(no_out)
        charges = [cut_days if very_late else ZERO, cut_days if very_early else ZERO,
                   incomplete_days if no_out else ZERO]
        charge = sum(charges, ZERO) if both else max(charges)
        if both:
            cut_in_total += charges[0]
            cut_out_total += charges[1]
            incomplete_total += charges[2]
        elif charge > 0:
            # The day's single charge is counted under the first of its deductions that is the largest.
            if charges[0] == charge:
                cut_in_total += charge
            elif charges[1] == charge:
                cut_out_total += charge
            else:
                incomplete_total += charge
        day_total += charge
        # A very late check-in or very early check-out is irregular too; "Take the highest" counts a day already
        # charged only once.
        irregular = late_irr or early_irr or very_late or (very_early and bool(cout.get('regular')))
        if irregular and (both or charge == 0):
            counts['irregularDays'] += 1
        i = d['late'] if late_beyond else 0
        o = d['early'] if early_beyond else 0
        total_late += i
        total_early += o
        grid.append({'date': d['date'], 'in': i, 'out': o, 'inCut': very_late, 'outCut': very_early, 'noOut': no_out,
                     'charge': str(charge)})
    slab = slab_days(counts['irregularDays'], rule.get('slabs') or [], 'count')
    reached = max((s['count'] for s in rule.get('slabs') or [] if counts['irregularDays'] >= s['count']), default=None)
    return {'grid': grid, 'totalLate': total_late, 'totalEarly': total_early, 'graceIn': grace['dayIn'],
            'graceOut': grace['dayOut'], 'netLate': total_late, 'netEarly': total_early,
            'inDays': cut_in_total, 'outDays': cut_out_total, 'days': slab + day_total,
            'breakdown': {**counts, 'slabReached': reached, 'slabDays': str(slab), 'cutoffInDays': str(cut_in_total),
                          'cutoffOutDays': str(cut_out_total), 'incompleteDays': str(incomplete_total)}}
