"""
Rigo's Extra Work Hours with pay (docs/rigo-parity/09-payroll-reports.md PR-25): for a date range, each person's paid
overtime by overtime type, with the days, the time and the pay of each type and in total.

- The overtime: slips posted by a locked run (status posted), by the day the hours were worked (local_date). The range
  is given in AD, or in BS with calendar=bs.
- The types: the overtime types (PS-18; Rigo's Overtime Types, for example Casual worker, Festival Overtime and
  Saturdays at HKU) of the slips that had one when the run paid them (the day's approved request, else the automatic
  rule that found it; payslip inputs_snapshot otSlips[].otTypeId). Overtime with no type keeps its day type in place of
  one: Working day, Weekly off and Holiday, each paid at its own ot.multiplier. Only the types with overtime in the
  range get columns, the overtime types first, in their order.
- The pay of typed overtime: the amount the run paid for the type (inputs_snapshot otTypes[].amount, on the type's
  earning), shared among that payslip's slips of the type by minutes. Minutes of the type the run paid from a manual
  attendance record (no slip, no day) keep their share out of the report.
- The pay of overtime with no type: the OT line of the payslip that paid the slip, less what typed overtime put on it,
  shared among that payslip's untyped slips by what each was worth (minutes x the day type's multiplier, plus night
  minutes x the night premium rate). One-time OT on the line goes with it; on a payslip with typed slips only, it is
  shared among them by minutes. Every share is to the paisa, the remainder going to the largest shares, so a payslip's
  slips add up exactly to what it paid for overtime and each person's pay equals the overtime lines paid for the
  overtime in the range.
- The shared filters (PR-11) apply to the paying payslip's saved placement; branch and department are those of the
  person's latest paying payslip in the range.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_DOWN, localcontext

from django.db.models import F

from engines.bs_calendar import BsDate, BsRangeError, bs_to_ad
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_fixed

from empora.core.audit import audit
from empora.core.bsdate import bs_range
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError
from empora.core.validation import plain, validate
from empora.db.models import OtSlip, OtType, PayslipLine

from .pay_lines import _require, with_csv
from .queries import locked_payslips
from .report_scope import scoped, slip_placements
from .rules import approved_value

TYPES = [('working', 'Working day'), ('weekly_off', 'Weekly off'), ('holiday', 'Holiday')]
DATE = r'^\d{4}-\d{2}-\d{2}$'
CENT = D('0.01')


def _hhmm(minutes: int) -> str:
    return f'{minutes // 60}:{minutes % 60:02d}'


def _dates(qy: dict) -> tuple[str, str]:
    """The range as AD dates; BS dates (calendar=bs) are converted."""
    out = []
    for k in ('from', 'to'):
        v = qy[k]
        try:
            out.append(bs_to_ad(BsDate(*(int(x) for x in v.split('-')))) if qy['calendar'] == 'bs' else date.fromisoformat(v).isoformat())
        except (ValueError, TypeError, BsRangeError) as e:
            raise BadRequestError(f"{k} is not a {'BS' if qy['calendar'] == 'bs' else 'AD'} date") from e
    if out[0] > out[1]:
        raise BadRequestError('the range ends before it starts')
    return out[0], out[1]


def _shares(total: D, weights: dict[str, D]) -> dict[str, D]:
    """`total` split by `weights` to the paisa, adding up exactly (the largest remainders take the odd paisa)."""
    if not weights:
        return {}
    w = sum(weights.values(), D(0))
    if not w:
        weights, w = {k: D(1) for k in weights}, D(len(weights))
    exact = {k: total * v / w for k, v in weights.items()}
    out = {k: v.quantize(CENT, rounding=ROUND_DOWN) for k, v in exact.items()}
    left = int(((total - sum(out.values(), D(0))) / CENT).to_integral_value())
    for k in sorted(exact, key=lambda k: (-(exact[k] - out[k]), k))[:max(0, left)]:
        out[k] += CENT
    return out


def _multipliers(end_ad: str, cache: dict) -> dict:
    if end_ad not in cache:
        cache[end_ad] = approved_value('ot.multiplier', end_ad) or {}
    return cache[end_ad]


def extra_hours(user, query: dict) -> dict:
    """GET /payroll/reports/extra-hours?from=&to=[&calendar=bs]: paid overtime per person and overtime type."""
    from .serializers import ExtraHoursQueryIn
    company_id = _require(user)
    qy = plain(validate(ExtraHoursQueryIn, query))
    from_ad, to_ad = _dates(qy)
    found = list(OtSlip.objects.for_company(company_id).filter(
        status=OtSlip.Status.POSTED, local_date__range=(from_ad, to_ad), posted_payslip_id__isnull=False, approved_min__gt=0)
        .values('id', 'employee_id', 'local_date', 'day_type', 'approved_min', 'posted_payslip_id'))
    pay_qs = scoped(company_id, locked_payslips().filter(run__company_id=company_id,
                                                         id__in={s['posted_payslip_id'] for s in found}), qy, to_ad=to_ad)
    payslips = {str(p['id']): p for p in pay_qs.values(
        'id', 'employee_id', ot=F('inputs_snapshot__otSlips'), ot_types=F('inputs_snapshot__otTypes'),
        placement=F('inputs_snapshot__placement'),
        end_ad=F('run__period__end_ad'), designation=F('employee__designation'), job_level=F('employee__job_level'),
        name=F('employee__name_en'), emp_code=F('employee__emp_code'))}
    found = [s for s in found if str(s['posted_payslip_id']) in payslips]
    ot_line = {str(k): D(0) for k in payslips}
    for pid, amount in (PayslipLine.objects.for_company(company_id).filter(payslip_id__in=list(payslips), component_code='OT')
                        .values_list('payslip_id', 'amount')):
        ot_line[str(pid)] += D(amount)
    # Every slip each payslip paid, from the record kept at calculation (else the slips posted to it), with its worth.
    paid_by: dict[str, list[dict]] = {}
    snapless = [pid for pid, p in payslips.items() if not isinstance(p['ot'], list)]
    for s in (OtSlip.objects.for_company(company_id).filter(posted_payslip_id__in=snapless, status=OtSlip.Status.POSTED)
              .values('id', 'approved_min', 'day_type', 'posted_payslip_id')):
        paid_by.setdefault(str(s['posted_payslip_id']), []).append({'id': str(s['id']), 'min': s['approved_min'], 'dayType': s['day_type']})
    cache: dict = {}
    pay: dict[str, D] = {}
    kind: dict[str, str] = {}      # slip id -> its overtime type id, else its day type
    type_names: dict[str, str] = {}
    with localcontext(ENGINE_CONTEXT):
        for pid, p in payslips.items():
            slips = p['ot'] if isinstance(p['ot'], list) else paid_by.get(pid, [])
            typed_paid = [t for t in (p['ot_types'] if isinstance(p['ot_types'], list) else []) if t.get('otTypeId')]
            mult = _multipliers(str(p['end_ad']), cache)
            residual = ot_line[pid]
            for t in typed_paid:
                tid = str(t['otTypeId'])
                type_names.setdefault(tid, t.get('name') or tid)
                if t.get('code') == 'OT':
                    residual -= D(t['amount'])
                mine = {str(sl['id']): D(int(sl['min'])) for sl in slips if str(sl.get('otTypeId') or '') == tid}
                rest = D(int(t.get('minutes') or 0)) - sum(mine.values(), D(0))
                pay.update({k: v for k, v in _shares(D(t['amount']), {**mine, **({'~': rest} if rest > 0 else {})}).items()
                            if k != '~'})
            for sl in slips:
                kind[str(sl['id'])] = str(sl['otTypeId']) if sl.get('otTypeId') else sl['dayType']
            untyped = {str(sl['id']): D(int(sl['min'])) * D(str(mult.get(sl['dayType'], 1)))
                       + D(int(sl.get('nightMin') or 0)) * D(str(sl.get('nightRate') or 0)) for sl in slips if not sl.get('otTypeId')}
            if not untyped and residual:
                untyped = {str(sl['id']): D(int(sl['min'])) for sl in slips}
            for k, v in _shares(residual, untyped).items():
                pay[k] = pay.get(k, D(0)) + v
        for t in OtType.objects.for_company(company_id).filter(pk__in=list(type_names)).values('id', 'name'):
            type_names[str(t['id'])] = t['name']
        order = {str(i): n for n, i in enumerate(OtType.objects.for_company(company_id).filter(pk__in=list(type_names))
                                                 .order_by('sort_order', 'name').values_list('id', flat=True))}
        places = slip_placements(company_id, list(payslips.values()))
        people: dict[str, dict] = {}
        for s in sorted(found, key=lambda s: (s['local_date'], str(s['id']))):
            p = payslips[str(s['posted_payslip_id'])]
            eid = str(s['employee_id'])
            row = people.setdefault(eid, {'employeeId': eid, 'name': p['name'], 'empCode': p['emp_code'], '_end': '',
                                          '_types': {}})
            if str(p['end_ad']) >= row['_end']:
                place = places[str(p['id'])]
                row.update(_end=str(p['end_ad']), branch=place['branch'] or '', department=place['department'] or '')
            t = row['_types'].setdefault(kind.get(str(s['id']), s['day_type']), {'days': set(), 'min': 0, 'pay': D(0)})
            t['days'].add(s['local_date'])
            t['min'] += int(s['approved_min'])
            t['pay'] += pay.get(str(s['id']), D(0))
        seen = {k for r in people.values() for k in r['_types']}
        used = ([(k, type_names[k]) for k in sorted((k for k in seen if k in type_names),
                                                    key=lambda k: (order.get(k, len(order)), collate_key(type_names[k])))]
                + [(k, label) for k, label in TYPES if k in seen])
        rows, grand = [], {'days': 0, 'min': 0, 'pay': D(0), **{k: {'days': 0, 'min': 0, 'pay': D(0)} for k, _ in used}}
        for r in sorted(people.values(), key=lambda r: (collate_key(r['empCode'] or ''), collate_key(r['name'] or ''))):
            types = r.pop('_types')
            r.pop('_end')
            days = len(set().union(*(t['days'] for t in types.values())))
            minutes = sum(t['min'] for t in types.values())
            total = sum((t['pay'] for t in types.values()), D(0))
            for k, _ in used:
                t = types.get(k, {'days': set(), 'min': 0, 'pay': D(0)})
                r.update({f'd:{k}': len(t['days']), f't:{k}': _hhmm(t['min']), f'p:{k}': to_fixed(t['pay'], 2)})
                g = grand[k]
                g.update(days=g['days'] + len(t['days']), min=g['min'] + t['min'], pay=g['pay'] + t['pay'])
            r.update(days=days, time=_hhmm(minutes), pay=to_fixed(total, 2))
            grand.update(days=grand['days'] + days, min=grand['min'] + minutes, pay=grand['pay'] + total)
            rows.append(r)
        footer = ([{'_kind': 'total', 'name': 'Grand Total',
                    **{f: v for k, _ in used for f, v in ((f'd:{k}', grand[k]['days']), (f't:{k}', _hhmm(grand[k]['min'])),
                                                          (f'p:{k}', to_fixed(grand[k]['pay'], 2)))},
                    'days': grand['days'], 'time': _hhmm(grand['min']), 'pay': to_fixed(grand['pay'], 2)}] if rows else [])
    columns = [{'key': 'empCode', 'header': 'EID'}, {'key': 'name', 'header': 'Employee Name'},
               {'key': 'branch', 'header': 'Branch'}, {'key': 'department', 'header': 'Department'}]
    for k, label in used:
        columns += [{'key': f'd:{k}', 'header': f'{label} days', 'days': True},
                    {'key': f't:{k}', 'header': f'{label} time'},
                    {'key': f'p:{k}', 'header': f'{label} pay', 'money': True}]
    columns += [{'key': 'days', 'header': 'Total days', 'days': True}, {'key': 'time', 'header': 'Total time'},
                {'key': 'pay', 'header': 'Total pay', 'money': True}]
    if qy['format'] == 'csv':
        audit('export', 'payroll_extra_hours', actor_id=user.id, after={'from': from_ad, 'to': to_ad, 'rows': len(rows)})
    return with_csv(qy, {'filename': f'extra-work-hours-{from_ad}-to-{to_ad}', 'title': 'Extra Work Hours',
                         'subtitle': f'Overtime worked {bs_range(from_ad, to_ad)} and paid by locked pay runs',
                         'fromAd': from_ad, 'toAd': to_ad, 'columns': columns, 'rows': rows, 'footer': footer})


__all__ = ['extra_hours']
