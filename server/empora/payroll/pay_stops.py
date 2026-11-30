"""
Standing stop pay (docs/rigo-parity/07-payroll-processing.md PP-5), as Rigo's Stop Payment.

* A stop has Rigo's fields: category (Leave of absence or Suspension), the career event it came from, reason, start
  date, effect on the service period (deduct the stopped days or not) and a note. With four-eyes on
  (people.policy.makerChecker) it waits for approval (request type pay_stop, HR by default; whoever raised it never
  decides it); otherwise it is in force at once.
* Pay runs treat stopped days like days outside employment: a regular run leaves out someone stopped for all their days
  of the month, and pays the rest for the days not stopped. The stopped days are not paid later (Rigo: Stop Payment,
  not Hold): resuming pays from the resume date on.
* Resume ends the stop the day before the resume date (Rigo's Resume Payment). Cancel needs a reason and is refused
  once a locked pay run left the stopped days unpaid (resume it instead).
* With "deduct days", the stopped days are taken off the service period: the festival allowance's months of service
  and the service length worked out here.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import CareerEvent, Employee, PayrollRun, PayStop

from .serializers import text

OBJECT_TYPE = 'pay_stop'
Status = PayStop.Status
OPEN = (Status.PENDING, Status.ACTIVE)
IN_FORCE = (Status.ACTIVE, Status.RESUMED)
CATEGORY_LABEL = dict(PayStop.Category.choices)
EVENT_KINDS = {CareerEvent.Kind.SUSPENSION: PayStop.Category.SUSPENSION,
               CareerEvent.Kind.LEAVE_OF_ABSENCE: PayStop.Category.LEAVE_OF_ABSENCE}


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def _stops(company_id: str):
    return PayStop.objects.for_company(company_id)


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


# ---------------------------------------------------------------- what pay runs use

def stopped_ranges(company_id: str, employee_ids, start, end) -> dict[str, list[tuple[str, str]]]:
    """{employee id: [(from, to)]} of the stops in force inside [start, end], clipped to it, as ISO dates."""
    lo, hi = _d(start), _d(end)
    qs = (_stops(company_id).filter(status__in=IN_FORCE, from_date__lte=hi).filter(Q(to_date__isnull=True) | Q(to_date__gte=lo))
          .order_by('employee_id', 'from_date').values_list('employee_id', 'from_date', 'to_date'))
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    out: dict[str, list[tuple[str, str]]] = {}
    for eid, f, t in qs:
        a, b = max(f, lo), min(t or hi, hi)
        out.setdefault(str(eid), []).append((a.isoformat(), b.isoformat()))
    return out


def paid_windows(from_: str, to: str, stops) -> list[tuple[str, str]]:
    """[from, to] less the stopped days, as the windows left (none when every day is stopped)."""
    windows = [(_d(from_), _d(to))]
    for s_from, s_to in stops or []:
        a, b = _d(s_from), _d(s_to)
        nxt = []
        for lo, hi in windows:
            if b < lo or a > hi:
                nxt.append((lo, hi))
                continue
            if a > lo:
                nxt.append((lo, a - timedelta(days=1)))
            if b < hi:
                nxt.append((b + timedelta(days=1), hi))
        windows = nxt
    return [(lo.isoformat(), hi.isoformat()) for lo, hi in windows]


def fully_stopped(row: dict, start: str, end: str) -> bool:
    """Every day of the person's employment inside [start, end] is stopped."""
    if not row.get('stops'):
        return False
    lo = row['join_date'] if row.get('join_date') and row['join_date'] > start else start
    hi = row['exit_date'] if row.get('exit_date') and row['exit_date'] < end else end
    return lo <= hi and not paid_windows(lo, hi, row['stops'])


def deducted_days(company_id: str, employee_id: str, start, end) -> int:
    """Days of stops that deduct service inside [start, end]."""
    lo, hi = _d(start), _d(end)
    n = 0
    for f, t in (_stops(company_id).filter(employee_id=employee_id, status__in=IN_FORCE, deduct_service=True, from_date__lte=hi)
                 .filter(Q(to_date__isnull=True) | Q(to_date__gte=lo)).values_list('from_date', 'to_date')):
        a, b = max(f, lo), min(t or hi, hi)
        n += max(0, (b - a).days + 1)
    return n


def back_pay(company_id: str, emp: dict, run: dict, period: dict) -> dict | None:
    """
    Stopped pay paid back on resume, when the company pays it (payroll policy stoppedPay = paid_on_resume; the default,
    as Rigo's Stop Payment, is that stopped days are not paid back). For each resumed stop not yet paid back by another
    regular run, every earlier period with a locked regular run pays the stopped days at the salary in force then
    (its base amounts, day-weighted over the period's days), as ARREARS inputs. Returns the inputs, the basic pay inside
    them (statutory shares are due on it), the explanation and the stops paid; None when there is nothing to pay back.
    """
    from . import runs as runs_mod  # runs imports this module

    rows = list(_stops(company_id).filter(employee_id=emp['id'], status=PayStop.Status.RESUMED, from_date__lt=_d(period['start_ad']))
                .filter(Q(paid_back_run__isnull=True) | Q(paid_back_run_id=run['id'])
                        | Q(paid_back_run__status=PayrollRun.Status.CANCELLED))
                .values('id', 'from_date', 'to_date'))
    if not rows:
        return None
    periods = list(PayrollRun.objects.for_company(company_id)
                   .filter(run_type=PayrollRun.RunType.REGULAR, locked_at__isnull=False, period__end_ad__lt=_d(period['start_ad']))
                   .values('period__bs_year', 'period__bs_month', 'period__start_ad', 'period__end_ad', 'period__days').distinct())
    earning = {}
    inputs, explain, paid = [], [], []
    basic = Decimal(0)
    for st in rows:
        last = min(st['to_date'] or _d(period['start_ad']), _d(period['start_ad']) - timedelta(days=1))
        found = False
        for p in sorted(periods, key=lambda x: x['period__start_ad']):
            lo, hi = max(st['from_date'], p['period__start_ad']), min(last, p['period__end_ad'])
            if lo > hi:
                continue
            pick, segs = runs_mod.assignment_segments(emp['id'], lo.isoformat(), hi.isoformat(), emp.get('join_date'),
                                                      emp.get('exit_date'))
            if not pick:
                continue
            amount, part = Decimal(0), Decimal(0)
            for sg in segs:
                ver = sg.get('structure_version_id') or pick['structure_version_id']
                if ver not in earning:
                    earning[ver] = {c['code'] for c in runs_mod.components_for(company_id, ver) if c['type'] == 'earning'}
                share = Decimal(sg['days']) / Decimal(p['period__days'])
                for code, v in (sg.get('base_amounts') or {}).items():
                    if code in earning[ver] and v is not None:
                        amount += Decimal(str(v)) * share
                        if code == 'BASIC':
                            part += Decimal(str(v)) * share
            amount = amount.quantize(Decimal('0.01'))
            if amount <= 0:
                continue
            found = True
            days = (hi - lo).days + 1
            label = f"{bs_month_name(p['period__bs_year'], p['period__bs_month'])} {p['period__bs_year']}"
            inputs.append({'code': 'ARREARS', 'amount': f'{amount:.2f}', 'note': f'stopped pay paid back for {label} ({days} days)'})
            explain.append(f'{label}: {days} stopped days paid back, {amount:.2f}')
            basic += part
        if found:
            paid.append(str(st['id']))
    if not inputs:
        return None
    return {'inputs': inputs, 'basic': basic.quantize(Decimal('0.01')), 'explain': explain, 'stopIds': paid}


def mark_paid_back(company_id: str, run_id: str, stop_ids: list[str]) -> None:
    """The stops this regular run pays back (a recalculation first forgets the run's earlier choice)."""
    _stops(company_id).filter(paid_back_run_id=run_id).update(paid_back_run=None)
    if stop_ids:
        _stops(company_id).filter(pk__in=stop_ids).update(paid_back_run_id=run_id)


def stopped_in(company_id: str, start: str, end: str) -> list[str]:
    """Pre-flight's info: who has pay stopped inside the period, and from and to when."""
    ranges = stopped_ranges(company_id, None, start, end)
    codes = dict(Employee.objects.for_company(company_id).filter(pk__in=list(ranges)).values_list('id', 'emp_code'))
    return sorted(f"{codes.get(_uuid(eid), eid)}: {', '.join(f'{a} to {b}' for a, b in r)}" for eid, r in ranges.items())


def _uuid(s: str):
    import uuid
    return uuid.UUID(s)


def service_days(company_id: str, employee_id: str, on: date | None = None) -> dict:
    """Service length on a date: days since joining less the stopped days that deduct service."""
    on = on or npt_today()
    join = Employee.objects.for_company(company_id).filter(pk=employee_id).values_list('join_date', flat=True).first()
    if not join or join > on:
        return {'days': 0, 'deducted': 0}
    deducted = deducted_days(company_id, employee_id, join, on)
    return {'days': (on - join).days + 1 - deducted, 'deducted': deducted}


def active_count(company_id: str) -> int:
    """The Overview alert: stops in force today."""
    today = npt_today()
    return (_stops(company_id).filter(status__in=IN_FORCE, from_date__lte=today)
            .filter(Q(to_date__isnull=True) | Q(to_date__gte=today)).count())


# ---------------------------------------------------------------- the register

class StopIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    category = serializers.ChoiceField(list(CATEGORY_LABEL))
    reason = text(min=1, max=500, trim=True)
    deductService = serializers.BooleanField(required=False, default=False)
    note = text(max=2000, trim=True, required=False, null=True)
    careerEventId = serializers.UUIDField(required=False, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


class ResumeIn(serializers.Serializer):
    note = text(max=2000, trim=True, required=False, null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = IsoDateField()
        return fields


class CancelIn(serializers.Serializer):
    reason = text(min=1, max=1000, trim=True)


def _months(f: date, t: date | None) -> int:
    end = t or npt_today()
    if end < f:
        return 0
    return max(1, round(((end - f).days + 1) / 30.44))


def _row(s: dict) -> dict:
    resumed_from = s['to_date'] + timedelta(days=1) if s['status'] == Status.RESUMED and s['to_date'] else None
    return {'id': str(s['id']), 'employeeId': str(s['employee_id']), 'empCode': s['employee__emp_code'], 'name': s['employee__name_en'],
            'category': s['category'], 'categoryLabel': CATEGORY_LABEL[s['category']], 'reason': s['reason'],
            'event': s['career_event__kind'] and CareerEvent.Kind(s['career_event__kind']).label,
            'from': s['from_date'].isoformat(), 'to': s['to_date'].isoformat() if s['to_date'] else None,
            'resumedFrom': resumed_from.isoformat() if resumed_from else None, 'months': _months(s['from_date'], s['to_date']),
            'deductService': s['deduct_service'], 'note': s['note'], 'status': s['status'], 'cancelReason': s['cancel_reason'],
            'createdBy': s['created_by__name'], 'createdAt': s['created_at'].isoformat()}


FIELDS = ('id', 'employee_id', 'employee__emp_code', 'employee__name_en', 'category', 'reason', 'career_event__kind', 'from_date',
          'to_date', 'deduct_service', 'note', 'status', 'cancel_reason', 'created_by__name', 'created_at')
TABS = {'stopped': OPEN, 'history': (Status.RESUMED,), 'cancelled': (Status.CANCELLED, Status.REJECTED)}


def list_stops(user: AuthUser, query: dict) -> dict:
    """GET /payroll/pay-stops?tab=stopped|history|cancelled&employeeId=: Rigo's Current, History and Cancelled."""
    _require(user)
    cid = company_id_of(user)
    tab = query.get('tab') or 'stopped'
    if tab not in TABS:
        raise BadRequestError('tab must be stopped, history or cancelled')
    qs = _stops(cid).filter(status__in=TABS[tab])
    if query.get('employeeId'):
        qs = qs.filter(employee_id=parse_uuid(query['employeeId']))
    rows = [_row(s) for s in qs.order_by('-from_date', 'employee__emp_code').values(*FIELDS)]
    counts = {k: _stops(cid).filter(status__in=v).count() for k, v in TABS.items()}
    return {'stops': rows, 'counts': counts, 'activeNow': active_count(cid)}


def _get(cid: str, stop_id: str) -> PayStop:
    s = _stops(cid).select_for_update(of=('self',)).filter(pk=parse_uuid(stop_id)).first()
    if not s:
        raise NotFoundError('stop not found')
    return s


def _locked_through(cid: str) -> date | None:
    """The last day of the latest locked regular run."""
    end = (PayrollRun.objects.for_company(cid).filter(run_type='regular', locked_at__isnull=False)
           .order_by('-period__end_ad').values_list('period__end_ad', flat=True).first())
    return _d(end) if end else None


@transaction.atomic
def create_stop(user: AuthUser, body: dict) -> dict:
    """POST /payroll/pay-stops: Rigo's Stop Pay."""
    from empora.people.service import people_policy
    _require(user)
    b = plain(validate(StopIn, body))
    cid = company_id_of(user)
    emp = (Employee.objects.for_company(cid).filter(pk=b['employeeId'])
           .values('id', 'emp_code', 'name_en', 'join_date', 'exit_date').first())
    if not emp:
        raise NotFoundError('employee not found')
    eid = str(emp['id'])
    assert_not_self(user, eid, 'another HR or payroll user must stop your own pay')
    start = _d(b['from'])
    if emp['join_date'] and start < emp['join_date']:
        raise BadRequestError(f"{emp['name_en']} joined on {emp['join_date']}; pay can be stopped from then on")
    if emp['exit_date'] and start > emp['exit_date']:
        raise BadRequestError(f"{emp['name_en']} left on {emp['exit_date']}")
    if _stops(cid).filter(employee_id=eid, status__in=OPEN).exists():
        raise ConflictError(f"{emp['name_en']}'s pay is already stopped or waiting to be: resume or cancel that stop first")
    if _stops(cid).filter(employee_id=eid, status=Status.RESUMED, to_date__gte=start).exists():
        raise ConflictError('this start date is inside an earlier stop')
    event = None
    if b.get('careerEventId'):
        event = (CareerEvent.objects.for_company(cid).filter(pk=b['careerEventId'], employee_id=eid)
                 .values('id', 'kind').first())
        if not event or event['kind'] not in EVENT_KINDS:
            raise BadRequestError('the career event must be a suspension or leave of absence of this employee')
    maker_checker = people_policy(cid)['makerChecker']
    s = PayStop.objects.create(company_id=cid, employee_id=eid, career_event_id=event and event['id'], category=b['category'],
                               reason=b['reason'], from_date=start, deduct_service=bool(b.get('deductService')), note=b.get('note'),
                               status=Status.PENDING if maker_checker else Status.ACTIVE, created_by_id=user.id)
    if maker_checker:
        from empora.workflow.service import start_workflow
        label = CATEGORY_LABEL[b['category']]
        inst = start_workflow(company_id=cid, object_type=OBJECT_TYPE, object_id=str(s.pk), employee_id=eid,
                              title='Stop payment to approve', body=f"{emp['name_en']}: {label} from {start.isoformat()}")
        _stops(cid).filter(pk=s.pk).update(workflow_instance_id=inst['id'])
    audit('create', 'pay_stop', actor_id=user.id, row_id=str(s.pk),
          after={'employeeId': eid, 'category': b['category'], 'from': start.isoformat(), 'deductService': bool(b.get('deductService')),
                 'pending': maker_checker})
    through = _locked_through(cid)
    return {'id': str(s.pk), 'status': Status.PENDING if maker_checker else Status.ACTIVE, 'pending': maker_checker,
            'insideLockedPay': bool(through and start <= through)}


@transaction.atomic
def resume_stop(user: AuthUser, stop_id: str, body: dict) -> dict:
    """POST /payroll/pay-stops/<id>/resume {from}: pay resumes from the date (Rigo's Resume Payment)."""
    _require(user)
    b = plain(validate(ResumeIn, body))
    cid = company_id_of(user)
    s = _get(cid, stop_id)
    assert_not_self(user, s.employee_id, 'another HR or payroll user must resume your own pay')
    if s.status != Status.ACTIVE:
        raise ConflictError('only a stop in force can be resumed' if s.status != Status.PENDING else 'this stop is still waiting for approval')
    resume = _d(b['from'])
    if resume <= s.from_date:
        raise BadRequestError(f'pay resumes after the stop starts ({s.from_date.isoformat()}); to undo the stop, cancel it')
    to = resume - timedelta(days=1)
    note = s.note if not b.get('note') else '\n'.join(x for x in (s.note, b['note']) if x)
    _stops(cid).filter(pk=s.pk).update(status=Status.RESUMED, to_date=to, resumed_by_id=user.id, resumed_at=Now(), note=note)
    audit('resume', 'pay_stop', actor_id=user.id, row_id=str(s.pk), before={'status': s.status}, after={'resumeFrom': resume.isoformat()})
    through = _locked_through(cid)
    return {'ok': True, 'resumedFrom': resume.isoformat(), 'months': _months(s.from_date, to),
            'insideLockedPay': bool(through and resume <= through)}


@transaction.atomic
def cancel_stop(user: AuthUser, stop_id: str, body: dict) -> dict:
    """POST /payroll/pay-stops/<id>/cancel {reason}: as if the stop had never been made. Refused once a locked pay run
    left its days unpaid."""
    from empora.workflow.service import cancel_workflow
    _require(user)
    b = plain(validate(CancelIn, body))
    cid = company_id_of(user)
    s = _get(cid, stop_id)
    assert_not_self(user, s.employee_id, 'another HR or payroll user must cancel a stop of your own pay')
    if s.status not in OPEN:
        raise ConflictError(f'this stop is {s.get_status_display().lower()}; it cannot be cancelled')
    if s.status == Status.ACTIVE:
        through = _locked_through(cid)
        if through and s.from_date <= through:
            raise ConflictError(f'a locked pay run (up to {through.isoformat()}) already left these days unpaid: resume the stop instead')
    if s.status == Status.PENDING:
        cancel_workflow(OBJECT_TYPE, str(s.pk))
    _stops(cid).filter(pk=s.pk).update(status=Status.CANCELLED, cancel_reason=b['reason'], cancelled_by_id=user.id, cancelled_at=Now())
    audit('cancel', 'pay_stop', actor_id=user.id, row_id=str(s.pk), before={'status': s.status}, after={'reason': b['reason']})
    return {'ok': True}


# ---------------------------------------------------------------- approval

def decided(object_id: str, state: str, ctx) -> None:
    """Workflow decision (inside the decision's transaction): approved puts the stop in force."""
    s = PayStop.objects.select_for_update().filter(pk=object_id).first()
    if s is None or s.status != Status.PENDING:
        raise ConflictError('this stop was already decided')
    actor = str(ctx.actor_id)
    if state == 'approved' and actor == str(s.created_by_id):
        raise ForbiddenError('a different person must approve this stop: you made it')
    new = Status.ACTIVE if state == 'approved' else Status.REJECTED
    _stops(str(s.company_id)).filter(pk=s.pk).update(status=new, **({} if new == Status.ACTIVE else {'cancel_reason': ctx.reason or 'rejected'}))
    audit('approve' if new == Status.ACTIVE else 'reject', 'pay_stop', actor_id=actor, row_id=str(s.pk), after={'reason': ctx.reason})


def summarise(inst: dict) -> dict:
    s = (_stops(str(inst['company_id'])).filter(pk=inst['object_id'])
         .values('category', 'reason', 'from_date', 'deduct_service', 'note', 'employee__name_en', 'employee__emp_code').first())
    if not s:
        return {}
    return {'employee': s['employee__name_en'], 'empCode': s['employee__emp_code'], 'category': CATEGORY_LABEL[s['category']],
            'reason': s['reason'], 'from': s['from_date'].isoformat(), 'deductService': s['deduct_service'], 'note': s['note']}


def _card(item: dict) -> dict:
    s = item.get('summary') or {}
    extra = [f"{s.get('category')} from {s.get('from')}", f"Reason: {s.get('reason')}"]
    if s.get('deductService'):
        extra.append('Stopped days are taken off the service period')
    return {'main': 'Stop payment', 'extra': extra}


def makers(inst: dict) -> set:
    r = _stops(str(inst['company_id'])).filter(pk=inst['object_id']).values_list('created_by_id', flat=True).first()
    return {str(r)} if r else set()


def register() -> None:
    """Wire the decision handler, the inbox card, HR-only reading and who made it (PayrollConfig.ready)."""
    from empora.workflow.services import (register_card, register_handler, register_makers, register_restricted,
                                          register_summariser)
    register_handler(OBJECT_TYPE, decided)
    register_summariser(OBJECT_TYPE, summarise)
    register_restricted(OBJECT_TYPE, lambda inst: True)
    register_makers(OBJECT_TYPE, makers)
    register_card(OBJECT_TYPE, _card)
