"""
Leave year-end (05 §1.2 #12, §6.1 #2, #8; plan §10.6 "carry-forward caps"): carry-forward, the leave type's expiry and
the leave-year setting, applied by one idempotent, audited job that HR first runs as a dry run.

The leave year comes from `leave.policy.leaveYear`: 'fiscal' (default; 1 Shrawan to the end of Ashadh) or
'anniversary' (each employee's year runs from the BS date they joined; someone without a joining date follows the
fiscal year). Labour Act Sec 50 (the leave year) was not retrieved, so this stays a company setting (plan §8, gap G-2).

At the end of an employee's leave year each positive balance is closed with ledger rows (plan §5: a double-entry
ledger), as RigoHR's unused-leave rule does at HKU (LV-3; the caps are the type's, leave/encashment.py):

- carried forward: up to the carry-forward cap (`carry_forward_cap`, else `max_balance`; nothing when the type does
  not carry forward), as a carry_forward pair (out on the last day, in on the first day of the next). With
  `expiry_days`, the carried days lapse that many days into the new year unless they are used first;
- encashed: an encashable type pays out up to its year-end cap (`year_end_encash_cap`; 0 never pays at year end), in
  the type's order (`year_end_order`: carry forward first, as at HKU, or encash first). The days leave the ledger on
  the last day and wait as a pending line (leave_encashment) until HR includes them in a pay run, which pays Leave
  Encashment = days × basic ÷ the company's divisor and marks them paid at lock (leave/encashment_lines.py);
- lapsed: the rest expires on the last day.

HKU: Annual leave 100 days at Ashadh end with CF 90 and encash 20, carry first: 90 carried, 10 encashed, 0 lapsed.
A balance above the caps during the year is kept until the year end (the monthly accrual no longer expires it). An
overdrawn (negative) balance is not touched: it simply runs on into the new year. Someone whose exit date falls on or
before the year end is left out: their leave is settled on leaving (the separation cap, payroll/settlement.py).

Event leave (maternity, mourning: paid days per event, not a balance) and substitute leave (its own 21-day expiry,
Sec 42) are left alone. Each posting's note names the employee, type and year end, so applying twice posts nothing
the second time; leave dated in a closed year that is approved after the job ran stays in the ledger as posted.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum

from engines.bs_calendar import BsDate, ad_to_bs, bs_to_ad, days_in_bs_month, fiscal_year_of

from empora.core.audit import audit
from empora.core.settings_store import get_setting
from empora.core.users import user_ids_with_role
from empora.db.models import Employee, LeaveEncashment, LeaveLedger, LeaveType
from empora.notifications.service import notify

from .encashment import CAP_FIELDS, caps, year_end_days
from .service import Reason, dec, iso, num, out, round2

__all__ = ['leave_year_mode', 'year_end_of', 'preview_year_end', 'apply_year_end', 'expire_carried_leave']

SUBSTITUTE = 'SUBSTITUTE'


def leave_year_mode(company_id: str) -> str:
    """'fiscal' or 'anniversary' (leave.policy.leaveYear)."""
    policy = get_setting(company_id, 'leave.policy') or {}
    return 'anniversary' if isinstance(policy, dict) and policy.get('leaveYear') == 'anniversary' else 'fiscal'


def _bs_anniversary(join: BsDate, year: int) -> date:
    """The AD date of the join day's anniversary in a BS year (a day the month does not have becomes its last day)."""
    return date.fromisoformat(bs_to_ad(BsDate(year, join.month, min(join.day, days_in_bs_month(year, join.month)))))


def year_end_of(mode: str, join_date, as_of: date) -> date | None:
    """The last day of the most recent leave year that ended on or before `as_of`, or None when the employee's first
    leave year has not ended yet."""
    join = date.fromisoformat(iso(join_date)) if join_date else None
    if mode == 'anniversary' and join:
        jb, year = ad_to_bs(join), ad_to_bs(as_of).year
        start = _bs_anniversary(jb, year)
        if start > as_of:
            start = _bs_anniversary(jb, year - 1)
        end = start - timedelta(days=1)
    else:
        end = date.fromisoformat(fiscal_year_of(ad_to_bs(as_of)).start_ad) - timedelta(days=1)
    if join and end < join:
        return None
    return end


ZERO = Decimal(0)
THOUSANDTH = Decimal('0.001')
#: Suffixes of a year end's postings; without one, the posting is a lapse within the caps.
SUFFIXES = (':out', ':in', ':cap', ':encash')


def _key(employee_id, type_id, end: date) -> str:
    return f'year_end:{employee_id}:{type_id}:{end.isoformat()}'


def _types(company_id: str) -> list[dict]:
    return list(LeaveType.objects.for_company(company_id).filter(active=True, event_days__isnull=True).exclude(code=SUBSTITUTE)
                .order_by('sort_order', 'code')
                .values('id', 'code', 'name_en', 'gender_scope', 'expiry_days', *CAP_FIELDS))


def split_balance(balance, t: dict) -> tuple[Decimal, Decimal, Decimal]:
    """(carried, encashed, lapsed) of a balance at the year end, by the type's caps and order (leave/encashment.py).
    Nothing is split from a balance of zero or less."""
    b = Decimal(str(balance)).quantize(THOUSANDTH)
    if b <= 0:
        return ZERO, ZERO, ZERO
    c = caps(t)
    paid = year_end_days(b, c) or ZERO

    def upto(n: Decimal, cap: Decimal | None) -> Decimal:
        return n if cap is None else max(ZERO, min(n, cap))

    room = b - paid if c['order'] == 'encash_first' else b
    carried = upto(room, c['carryCap']) if c['carryForward'] else ZERO
    if c['order'] != 'encash_first':
        paid = min(paid, b - carried)
    return carried, paid, b - carried - paid


def _plan_rows(company_id: str, as_of: date, employee_id: str | None = None) -> tuple[str, list[dict]]:
    mode = leave_year_mode(company_id)
    types = _types(company_id)
    emps = Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
    if employee_id:
        emps = emps.filter(pk=employee_id)
    emps = list(emps.order_by('emp_code', 'id').values('id', 'emp_code', 'name_en', 'gender', 'join_date', 'exit_date'))
    if not types or not emps:
        return mode, []
    ends = {str(e['id']): year_end_of(mode, e['join_date'], as_of) for e in emps}
    done = {n.rsplit(':', 1)[0] if n.endswith(SUFFIXES) else n
            for n in LeaveLedger.objects.filter(employee_id__in=list(ends), note__startswith='year_end:')
            .values_list('note', flat=True)}
    lines = {(str(e), str(t), y): st for e, t, y, st in LeaveEncashment.objects.for_company(company_id)
             .filter(employee_id__in=list(ends)).values_list('employee_id', 'leave_type_id', 'year_end', 'status')}
    rows = []
    for e in emps:
        eid = str(e['id'])
        end = ends[eid]
        # The first leave year has not ended; or the person leaves by the year end (settled on leaving).
        if end is None or (e['exit_date'] and e['exit_date'] <= end):
            continue
        # The balance on the last day, before this year end's own postings (so an applied row still shows).
        sums = dict(LeaveLedger.objects.filter(employee_id=eid, effective_date__lte=end)
                    .exclude(ref_type='year_end', effective_date=end).values('leave_type_id')
                    .annotate(b=Sum('delta_days')).order_by().values_list('leave_type_id', 'b'))
        for t in types:
            if t['gender_scope'] not in (LeaveType.GenderScope.ALL, e['gender']):
                continue
            balance = Decimal(sums.get(t['id']) or 0).quantize(THOUSANDTH)
            if balance <= 0:
                continue
            carried, encashed, lapsed = split_balance(balance, t)
            expires = (end + timedelta(days=1 + t['expiry_days'])) if carried > 0 and t['expiry_days'] else None
            c = caps(t)
            rows.append({'employeeId': eid, 'empCode': e['emp_code'], 'nameEn': e['name_en'], 'leaveTypeId': str(t['id']),
                         'code': t['code'], 'typeName': t['name_en'], 'yearEnd': end.isoformat(),
                         'balance': _n(balance), 'carried': _n(carried), 'encashed': _n(encashed), 'lapsed': _n(lapsed),
                         'carriedExpiresOn': expires.isoformat() if expires else None,
                         'encashable': t['encashable'], 'carryCap': _cap(c['carryCap'] if c['carryForward'] else ZERO),
                         'encashCap': _cap(c['yearEndCap']) if year_end_days(1, c) is not None else 0,
                         'order': c['order'], 'overCap': bool(lapsed > 0 and (t['carry_forward'] or t['encashable'])),
                         'encashmentStatus': lines.get((eid, str(t['id']), end)),
                         'applied': _key(eid, t['id'], end) in done})
    return mode, rows


def _n(x: Decimal):
    return out(float(x))


def _cap(x: Decimal | None):
    return None if x is None else _n(x)


def _summary(mode: str, rows: list[dict]) -> dict:
    todo = [r for r in rows if not r['applied']]

    def total(k: str):
        return _n(sum((Decimal(str(r[k])) for r in todo), ZERO))
    by_type: dict[str, dict] = {}
    for r in todo:
        x = by_type.setdefault(r['leaveTypeId'], {'leaveTypeId': r['leaveTypeId'], 'code': r['code'], 'typeName': r['typeName'],
                                                  'employees': 0, 'balance': ZERO, 'carried': ZERO, 'encashed': ZERO,
                                                  'lapsed': ZERO})
        x['employees'] += 1
        for k in ('balance', 'carried', 'encashed', 'lapsed'):
            x[k] += Decimal(str(r[k]))
    return {'mode': mode, 'employees': len({r['employeeId'] for r in todo}),
            'carriedDays': total('carried'), 'encashedDays': total('encashed'), 'lapsedDays': total('lapsed'),
            'pending': len(todo), 'applied': len(rows) - len(todo),
            'byType': [{**x, **{k: _n(x[k]) for k in ('balance', 'carried', 'encashed', 'lapsed')}} for x in by_type.values()]}


def preview_year_end(company_id: str, as_of: date) -> dict:
    """The dry run: what applying would post for each employee's most recent leave-year end on or before `as_of`, with
    the rows already applied marked. {'asOf', 'summary', 'rows'}."""
    mode, rows = _plan_rows(company_id, as_of)
    return {'asOf': as_of.isoformat(), 'summary': _summary(mode, rows), 'rows': rows}


def _post(row: dict, posted_by: str | None) -> int:
    end = date.fromisoformat(row['yearEnd'])
    key = _key(row['employeeId'], row['leaveTypeId'], end)
    common = {'employee_id': row['employeeId'], 'leave_type_id': row['leaveTypeId'], 'ref_type': 'year_end',
              'posted_by_id': posted_by}
    n = 0
    if row['encashed'] > 0:
        # Paid out: off the balance on the last day, and waiting for a pay run as a pending line (LV-3).
        led = LeaveLedger.objects.create(**common, effective_date=end, delta_days=dec(-row['encashed']),
                                         reason=Reason.ENCASHMENT, note=f'{key}:encash')
        LeaveEncashment.objects.create(company_id=row['companyId'], employee_id=row['employeeId'],
                                       leave_type_id=row['leaveTypeId'], year_end=end, balance=dec(row['balance']),
                                       days=dec(row['encashed']), ledger=led, created_by_id=posted_by)
        n += 1
    if row['carried'] > 0:
        LeaveLedger.objects.create(**common, effective_date=end, delta_days=dec(-row['carried']),
                                   reason=Reason.CARRY_FORWARD, note=f'{key}:out')
        LeaveLedger.objects.create(**common, effective_date=end + timedelta(days=1), delta_days=dec(row['carried']),
                                   reason=Reason.CARRY_FORWARD, note=f'{key}:in',
                                   expires_on=date.fromisoformat(row['carriedExpiresOn']) if row['carriedExpiresOn'] else None)
        n += 2
    if row['lapsed'] > 0:
        LeaveLedger.objects.create(**common, effective_date=end, delta_days=dec(-row['lapsed']), reason=Reason.EXPIRY,
                                   note=f'{key}:cap' if row['overCap'] else key)
        n += 1
    return n


def apply_year_end(company_id: str, as_of: date, *, actor_id: str | None = None, employee_id: str | None = None) -> dict:
    """Post what the dry run shows, once: {'asOf', 'summary', 'postings', 'rows'}. Each employee is closed under a lock
    on their row, after checking again that their year end was not applied in the meantime; one audit entry records
    the run. Carried leave whose expiry has passed lapses in the same run."""
    mode, rows = _plan_rows(company_id, as_of, employee_id)
    postings, done = 0, []
    by_emp: dict[str, list[dict]] = {}
    for r in rows:
        if not r['applied']:
            by_emp.setdefault(r['employeeId'], []).append(r)
    for eid, items in by_emp.items():
        with transaction.atomic():
            list(Employee.objects.select_for_update(no_key=True).filter(pk=eid).values_list('pk', flat=True))
            _, fresh = _plan_rows(company_id, as_of, eid)
            for r in fresh:
                if r['applied']:
                    continue
                postings += _post({**r, 'companyId': str(company_id)}, actor_id)
                done.append(r)
    expired = expire_carried_leave(company_id, as_of)
    summary = _summary(mode, done)
    summary['expiredCarried'] = expired
    audit('year_end', 'leave_ledger', actor_id=actor_id, row_id=str(company_id),
          after={'asOf': as_of.isoformat(), 'mode': mode, 'postings': postings, 'employees': summary['employees'],
                 'carriedDays': summary['carriedDays'], 'encashedDays': summary['encashedDays'],
                 'lapsedDays': summary['lapsedDays'], 'expiredCarried': expired})
    for r in done:
        if r['overCap'] and r['encashable']:
            for user_id in user_ids_with_role(company_id, 'hr'):
                notify(company_id=company_id, user_id=user_id, employee_id=r['employeeId'], template='leave.cap_exceeded',
                       title='Leave balance above the limits at year end',
                       body=f"{r['typeName']}: {r['lapsed']} day(s) above the carry-forward and pay-out limits lapsed at the "
                            f"year end of {r['empCode']}.",
                       payload={'leaveTypeId': r['leaveTypeId'], 'excess': r['lapsed']})
    return {'asOf': as_of.isoformat(), 'summary': summary, 'postings': postings, 'rows': done}


def expire_carried_leave(company_id: str, as_of: date | str) -> int:
    """Carried-forward days not used by their expiry date lapse (`expiry_days`). Leave taken since the carry-in counts
    against the carried days first; the balance never goes below zero because of expiry. Returns rows expired."""
    as_of = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    lapsed = LeaveLedger.objects.filter(reason=Reason.EXPIRY, ref_type='carry_forward', ref_id=OuterRef('pk'))
    due = (LeaveLedger.objects.filter(leave_type__company_id=company_id, reason=Reason.CARRY_FORWARD, delta_days__gt=0,
                                      expires_on__isnull=False, expires_on__lt=as_of)
           .exclude(Exists(lapsed)).values('id', 'employee_id', 'leave_type_id', 'delta_days', 'effective_date', 'expires_on'))
    n = 0
    for row in due:
        mine = LeaveLedger.objects.filter(employee_id=row['employee_id'], leave_type_id=row['leave_type_id'])
        used = -num(mine.filter(Q(reason__in=(Reason.USAGE, Reason.ENCASHMENT, Reason.CANCELLATION)),
                                effective_date__gte=row['effective_date'], effective_date__lte=row['expires_on'])
                    .aggregate(s=Sum('delta_days'))['s'])
        balance = num(mine.aggregate(s=Sum('delta_days'))['s'])
        lapse = round2(min(max(0.0, num(row['delta_days']) - max(0.0, used)), max(0.0, balance)))
        LeaveLedger.objects.create(employee_id=row['employee_id'], leave_type_id=row['leave_type_id'],
                                   effective_date=row['expires_on'], delta_days=dec(-lapse), reason=Reason.EXPIRY,
                                   ref_type='carry_forward', ref_id=row['id'],
                                   note=f"carried-forward leave expired after {iso(row['expires_on'])}")
        n += 1
    return n
