"""
Executive and employee home dashboards (port of apps/api/src/modules/dashboard/routes.ts; plan §3, §13.2: at most
6 KPI tiles, one trend, one "needs attention" list). The Overview page renders `executive`; the Home page (home
slice) uses `me`.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import (BooleanField, Count, DecimalField, Exists, ExpressionWrapper, F, Max, OuterRef,
                              Q, Subquery, Sum, TextField, Value)
from django.db.models.functions import Cast, Coalesce, Concat, Now

from engines.bs_calendar import BsRangeError, ad_to_bs, bs_month_bounds

from empora.attendance.repo import latest_days  # noqa: F401  (re-exported)
from empora.attendance.service import list_days
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ForbiddenError
from empora.db.models import (AttendanceDay, Device, Employee, LeaveLedger, LeaveRequest, LeaveType, OtRequest,
                              OtSlip, PayrollRun, Payslip, RegularisationRequest, Shift, WorkflowInstance)
from empora.devices.constants import PSEUDO_VENDORS
from empora.devices.services import count_of, offline_q, unmapped_punch_queryset

# The Overview's company-wide figures are for HR and executives; managers see their team elsewhere (SEC-A-27 note 6).
EXECUTIVE_ROLES = ('hr', 'executive')

S = AttendanceDay.Status
ATTENDED = (S.PRESENT, S.HALF_DAY, S.HALF_DAY_LEAVE, S.WFH, S.INCOMPLETE)      # "present" tile
PRESENT_FOR_RATE = (S.PRESENT, S.HALF_DAY, S.HALF_DAY_LEAVE, S.WFH)             # trend numerator
NOT_SCHEDULED = (S.HOLIDAY, S.WEEKLY_OFF, S.OFF_SHIFT, S.UNSCHEDULED)            # left out of the trend


def _month(today: str) -> tuple[str, str, str | None]:
    """(start, end, 'YYYY-MM' BS label) of the BS month containing today; today itself outside the calendar table."""
    try:
        bs = ad_to_bs(today)
        b = bs_month_bounds(bs.year, bs.month)
        return str(b['startAd']), str(b['endAd']), f'{bs.year}-{bs.month:02d}'
    except (BsRangeError, ValueError):
        return today, today, None


def _pct(part: int, whole: int) -> float | None:
    """round(100.0 * part / whole, 1) as PostgreSQL rounds numerics (half away from zero); None for no working days."""
    if not whole:
        return None
    return float((Decimal(100 * part) / Decimal(whole)).quantize(Decimal('0.1'), ROUND_HALF_UP))


def _last_run(cid: str, *, final_only: bool = False):
    """The company's newest payroll run with its payslip count and totals (totals as text, like numeric::text);
    `final_only`: the newest locked (or later) regular run, never a draft or one person's final settlement."""
    slips = Payslip.objects.filter(run=OuterRef('pk'))
    runs = PayrollRun.objects.for_company(cid).exclude(status=PayrollRun.Status.CANCELLED)
    if final_only:
        from empora.insights.services import PAY_FINAL
        runs = runs.filter(status__in=PAY_FINAL, run_type=PayrollRun.RunType.REGULAR)

    def total(field):
        sub = slips.order_by().values('run').annotate(s=Sum(field)).values('s')
        return Cast(Coalesce(Subquery(sub), 0, output_field=DecimalField()), TextField())
    # Gross as the payslips show it: with the employer's SSF inside gross where the company shows it so (PS-12).
    from empora.payroll import ssf_presentation
    gross = F('gross') + ssf_presentation.er_expr(cid) if ssf_presentation.in_gross(cid) else 'gross'
    return (runs.order_by('-created_at')
            .values('id', 'status', 'run_type', bs_year=F('period__bs_year'), bs_month=F('period__bs_month'),
                    headcount=count_of(slips, 'run'), net=total('net'), gross=total(gross))
            .first())


def _pay_run_for(user: AuthUser, cid: str):
    """The payroll tile (SEC-A-20): HR and payroll admins see the newest run, drafts included; an executive sees the
    newest locked regular run of at least MIN_PAY_GROUP people, unless the company hides pay from executives."""
    from empora.group.services import sees_company_pay
    from empora.insights.services import MIN_PAY_GROUP
    if has_role(user, 'hr', 'payroll_admin'):
        return _last_run(cid)
    if not sees_company_pay(user, cid):
        return None
    run = _last_run(cid, final_only=True)
    return run if run and run['headcount'] >= MIN_PAY_GROUP else None


def executive(user: AuthUser, today: str | None = None) -> dict:
    if not has_role(user, *EXECUTIVE_ROLES):
        raise ForbiddenError(f'requires role {" or ".join(EXECUTIVE_ROLES)}')
    cid = company_id_of(user)
    today = today or npt_today().isoformat()
    try:
        bs = ad_to_bs(today)
        month_start = str(bs_month_bounds(bs.year, bs.month)['startAd'])
    except (BsRangeError, ValueError):
        month_start = today[:8] + '01'
    day = date.fromisoformat(today)
    days = latest_days().for_company(cid)
    on_today = Q(local_date=day)
    k = days.filter(local_date__range=(month_start, day)).aggregate(
        present=Count('id', filter=on_today & Q(status__in=ATTENDED)),
        late=Count('id', filter=on_today & Q(late_min__gt=0)),
        absent=Count('id', filter=on_today & Q(status=S.ABSENT)),
        exceptions=Count('id', filter=Q(locked_at__isnull=True) & ~Q(flags__contains=[{'kind': 'DayOpen'}]) & (
            Q(status__in=(S.INCOMPLETE, S.ABSENT)) | Q(flags__contains=[{'kind': 'OTPreapprovalMissing'}])
            | Q(flags__contains=[{'kind': 'OTCapExceeded'}]))))
    headcount = Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE).count()
    pending = WorkflowInstance.objects.for_company(cid).filter(state=WorkflowInstance.State.PENDING).count()
    trend = (days.filter(local_date__gt=day - timedelta(days=30), local_date__lte=day)
             .values('local_date')
             .annotate(present=Count('id', filter=Q(status__in=PRESENT_FOR_RATE)),
                       scheduled=Count('id', filter=~Q(status__in=NOT_SCHEDULED)))
             .order_by('local_date'))
    devices = (Device.objects.for_company(cid).filter(status=Device.Status.ACTIVE).exclude(vendor__in=PSEUDO_VENDORS)
               .filter(offline_q()).order_by(F('last_seen_at').asc(nulls_first=True))
               .values('serial_no', 'name', 'last_seen_at'))
    unmapped = unmapped_punch_queryset(cid).count()
    ot = OtSlip.objects.for_company(cid).aggregate(
        n=Count('id', filter=Q(status=OtSlip.Status.DETECTED)),
        minutes=Coalesce(Sum('detected_min', filter=Q(local_date__gte=month_start)), 0))
    leave_old = (LeaveRequest.objects.for_company(cid)
                 .filter(status=LeaveRequest.Status.PENDING, created_at__lt=Now() - timedelta(hours=24)).count())
    last_run = _pay_run_for(user, cid)
    attention = [{'kind': 'device_offline', 'label': f"{d['name'] or d['serial_no']} is offline", 'since': d['last_seen_at']}
                 for d in devices]
    if unmapped > 0:
        attention.append({'kind': 'unmapped_punches', 'label': f'{unmapped} punches from unknown PINs', 'count': unmapped})
    if ot['n'] > 0:
        attention.append({'kind': 'ot_unapproved', 'label': f"{ot['n']} overtime slips awaiting review", 'count': ot['n']})
    if leave_old > 0:
        attention.append({'kind': 'leave_overdue', 'label': f'{leave_old} leave requests waiting over 24 h', 'count': leave_old})
    if last_run:
        last_run = {**last_run, 'id': str(last_run['id'])}
    from empora.workflow.service import inbox_count
    return {
        'date': today,
        'tiles': [
            {'key': 'headcount', 'label': 'Active employees', 'value': headcount},
            {'key': 'present', 'label': 'Present today', 'value': k['present']},
            {'key': 'late', 'label': 'Late today', 'value': k['late']},
            {'key': 'absent', 'label': 'Absent today', 'value': k['absent']},
            {'key': 'pendingApprovals', 'label': 'Pending approvals', 'value': pending},
            {'key': 'exceptions', 'label': 'Open exceptions this month', 'value': k['exceptions']},
        ],
        'trend': [{'date': t['local_date'].isoformat(), 'presentPct': _pct(t['present'], t['scheduled'])} for t in trend],
        'needsAttention': attention,
        'otMinutesThisMonth': ot['minutes'],
        'lastPayrollRun': last_run,
        # The requests this person can decide now: exactly the Approvals list the number opens (pendingApprovals
        # counts every pending request in the company, most of them waiting on someone else).
        'approvalsForYou': inbox_count(user),
        'arrivals': arrivals_today(user, today),
        'workforce': workforce(cid, today),
    }


# ---------------------------------------------------------------- the workforce (Rigo's HR dashboard)

# Rigo's "Employee requests" card in its order and words (CH-21): each row counts pending approvals of these kinds.
# Data change and Critical data change are profile changes split by section (bank and ID documents are the critical
# ones); Allowance and Advance have no request type yet (payroll chapter) and stay at 0; Grievance is not an approval
# (open grievances). After Rigo's ten, Empora's own kinds, then Other, so the rows add up to every pending approval.
REQUEST_ROWS = (
    ('leave', 'Leave', ('leave_request',)),
    ('allowance', 'Allowance', ()),
    ('overtime', 'Overtime', ('ot_request',)),
    ('time', 'Time', ('regularisation_request', 'attendance_change_request')),
    ('advance', 'Advance', ('advance',)),
    ('dataChange', 'Data change', ()),
    ('criticalDataChange', 'Critical data change', ()),
    ('travelRequest', 'Travel', ('travel_request',)),
    ('travelSettlement', 'Travel settlement', ('travel_settlement',)),
)
EXTRA_ROWS = (
    ('expense', 'Expense claim', ('expense_claim',)),
    ('letter', 'Letter request', ('letter_request',)),
    # Rigo's pending "Additional SSF Change" and "Children Education Fee" (PP-3, PP-4).
    ('additionalSsf', 'Additional SSF change', ('ssf_additional',)),
    ('educationFee', 'Children education fee', ('education_fee',)),
)
GRIEVANCE_OPEN = ('submitted', 'under_review', 'hearing_scheduled', 'appealed')


def _ids(cids) -> list[str]:
    return [cids] if isinstance(cids, str) else list(cids)


def job_status_counts(cids, day: date) -> list[dict]:
    """Active people by job status as the record shows it (CH-5): the worker category of today's placement, else
    Probation while the probation period runs, else Not set. Categories of the same name (in a group) are one slice."""
    from empora.db.models import WorkerCategory
    from empora.employees.service import current_or_latest_placement
    placement = current_or_latest_placement(day)
    rows = (Employee.objects.for_companies(_ids(cids)).filter(status=Employee.Status.ACTIVE)
            .annotate(cat=Subquery(placement.values('worker_category_id')[:1]))
            .values('cat', 'probation_end'))
    names = dict(WorkerCategory.objects.for_companies(_ids(cids)).values_list('id', 'name_en'))
    slices: dict[str, dict] = {}
    for r in rows:
        if r['cat']:
            label = names.get(r['cat'], 'Not set')
            s = slices.setdefault(label.casefold(), {'key': str(r['cat']), 'label': label, 'count': 0, 'categoryId': str(r['cat'])})
        elif r['probation_end'] and r['probation_end'] >= day:
            s = slices.setdefault('\0probation', {'key': 'probation', 'label': 'Probation', 'count': 0})
        else:
            s = slices.setdefault('\uffffunset', {'key': 'unset', 'label': 'Not set', 'count': 0})
        s['count'] += 1
    return sorted(slices.values(), key=lambda s: (s['key'] == 'unset', -s['count'], s['label'].casefold()))


def request_counts(cids) -> list[dict]:
    """Pending approvals by Rigo's words, then Empora's own kinds and Other, then open grievances (not an approval)."""
    from empora.db.models import Grievance, ProfileChangeRequest
    from empora.people.profile import SENSITIVE_SECTIONS
    pending = WorkflowInstance.objects.for_companies(_ids(cids)).filter(state=WorkflowInstance.State.PENDING)
    by_type = dict(pending.values('object_type').annotate(n=Count('id')).values_list('object_type', 'n'))
    sections = Subquery(ProfileChangeRequest.objects.for_companies(_ids(cids)).filter(pk=OuterRef('object_id')).values('section')[:1])
    profile = pending.filter(object_type='profile_change').annotate(section=sections).aggregate(
        critical=Count('id', filter=Q(section__in=SENSITIVE_SECTIONS)))
    critical = profile['critical']
    split = {'dataChange': by_type.get('profile_change', 0) - critical, 'criticalDataChange': critical}
    out, used = [], {'profile_change'}
    for key, label, types in (*REQUEST_ROWS, *EXTRA_ROWS):
        used.update(types)
        if key in split:
            out.append({'key': key, 'label': label, 'count': split[key], 'kinds': ['profile_change']})
        else:
            out.append({'key': key, 'label': label, 'count': sum(by_type.get(t, 0) for t in types), 'kinds': list(types)})
    other = sum(n for t, n in by_type.items() if t not in used)
    out.append({'key': 'other', 'label': 'Other', 'count': other, 'kinds': sorted(t for t in by_type if t not in used)})
    out.append({'key': 'grievance', 'label': 'Grievance', 'kinds': [],
                'count': Grievance.objects.for_companies(_ids(cids)).filter(status__in=GRIEVANCE_OPEN).count()})
    return out


def workforce(cids, today: str, celebrations_days: int = 8) -> dict:
    """
    The company (or the companies of a group) at a glance, as Rigo's HR dashboard shows it (CH-21): the organisation
    (people, branches, departments, units), gender and marital status, job status, joiners and leavers of the last 30
    days and what the next 30 bring, requests waiting by kind, birthdays and work anniversaries, and events HR has set
    in motion. Each figure is counted as the list it opens counts it.
    """
    from empora.db.models import Branch, BusinessUnit, CareerEvent, EmployeeExit, OrgUnit
    from empora.engage.services import celebrations

    ids = _ids(cids)
    day = date.fromisoformat(today)
    ago, ahead = day - timedelta(days=30), day + timedelta(days=30)
    emps = Employee.objects.for_companies(ids)
    active = emps.filter(status=Employee.Status.ACTIVE)
    C = Employee.CivilStatus
    people = active.aggregate(
        total=Count('id'),
        female=Count('id', filter=Q(gender=Employee.Gender.FEMALE)),
        male=Count('id', filter=Q(gender=Employee.Gender.MALE)),
        other=Count('id', filter=Q(gender=Employee.Gender.OTHER)),
        contracts=Count('id', filter=Q(contract_end__range=(day, ahead))),
        **{f'civil_{v}': Count('id', filter=Q(civil_status=v)) for v in C.values})
    # Joined and left as the employees list (and Insights) reads the dates, so each figure opens exactly its people.
    from empora.employees.service import exited_on, joined_on
    moves = emps.annotate(joined=joined_on(), exited=exited_on()).aggregate(
        hires=Count('id', filter=Q(joined__gt=ago, joined__lte=day)),
        separated=Count('id', filter=Q(exited__gt=ago, exited__lte=day)))
    exits = EmployeeExit.objects.for_companies(ids)
    to_separate = (exits.filter(status=EmployeeExit.Status.ACCEPTED)
                   .annotate(lwd=Coalesce('accepted_lwd', 'proposed_lwd'))
                   .filter(lwd__range=(day, ahead)).values('employee_id').distinct().count())
    marital = {v: people[f'civil_{v}'] for v in C.values}
    marital['unknown'] = people['total'] - sum(marital.values())

    def when(items: list[dict]) -> dict:
        return {'today': sum(1 for c in items if c['daysAway'] == 0),
                'tomorrow': sum(1 for c in items if c['daysAway'] == 1),
                'week': sum(1 for c in items if 0 <= c['daysAway'] <= 7),
                'all': len(items),
                'people': [{k: c[k] for k in ('employeeId', 'name', 'designation', 'date', 'bsLabel', 'daysAway', 'years')}
                           for c in items][:60]}

    upcoming = sorted((c for cid in ids for c in celebrations(cid, today, celebrations_days)),
                      key=lambda c: (c['daysAway'], c['name']))
    return {
        'org': {
            'employees': people['total'],
            'branches': Branch.objects.for_companies(ids).count(),
            'departments': OrgUnit.objects.for_companies(ids).filter(kind=OrgUnit.Kind.DEPARTMENT).count(),
            # The units of the company's list (CH-3).
            'units': BusinessUnit.objects.for_companies(ids).filter(active=True).count(),
        },
        'gender': {'female': people['female'], 'male': people['male'], 'other': people['other'],
                   'unknown': people['total'] - people['female'] - people['male'] - people['other']},
        'marital': marital,
        'last30': {'hires': moves['hires'], 'separated': moves['separated'], 'from': (ago + timedelta(days=1)).isoformat(),
                   'to': today},
        'next30': {'contractsExpiring': people['contracts'], 'toSeparate': to_separate},
        'jobStatus': job_status_counts(ids, day),
        'requests': request_counts(ids),
        'birthdays': when([c for c in upcoming if c['kind'] == 'birthday']),
        'anniversaries': when([c for c in upcoming if c['kind'] == 'anniversary']),
        'events': {
            'scheduled': CareerEvent.objects.for_companies(ids).filter(status=CareerEvent.Status.SCHEDULED).count(),
            'separationRequests': exits.filter(status=EmployeeExit.Status.PENDING).count(),
        },
    }


def workforce_for(user: AuthUser, query: dict | None = None, today: str | None = None) -> dict:
    """GET /dashboard/workforce?scope=company|group: the active company (HR and executives), or the companies of the
    group this person may see (group views' rule). The group figures add the companies up."""
    scope = (query or {}).get('scope') or 'company'
    if scope not in ('company', 'group'):
        raise BadRequestError('scope must be company or group')
    today = today or npt_today().isoformat()
    if scope == 'group':
        from empora.group.services import group_scope
        g = group_scope(user)
        return {'scope': 'group', 'date': today, 'groupName': g.group_name, 'companies': len(g.ids),
                **workforce(g.ids, today)}
    if not has_role(user, *EXECUTIVE_ROLES):
        raise ForbiddenError(f'requires role {" or ".join(EXECUTIVE_ROLES)}')
    return {'scope': 'company', 'date': today, **workforce(company_id_of(user), today)}


NOT_EXPECTED = (S.WEEKLY_OFF, S.HOLIDAY, S.ON_LEAVE, S.OFF_SHIFT, S.UNSCHEDULED)


def arrivals_today(user: AuthUser, today: str) -> dict:
    """Today's arrivals per shift, for the Overview ribbon (05 §6.2 #25: a company with morning, day and night shifts
    measured everyone against its first shift). Each person is placed on the shift they work today: the shift of their
    computed day, else their roster or default shift. The people are Team today's (attendance.today), so a manager
    sees their team and the attendance team and executives the company; a role that may not see it gets nothing.

    shifts: [{id, code, name, start, end, graceMin, expected, arrived, late}] by start time, plus a lane with id None
    for arrivals without a shift; marks: [{employeeId, name, at, lateMin, shiftId, status, lastOut, remote}] by time;
    notIn: people expected today who have not clocked in."""
    from empora.field.services import effective_shifts
    rows = team_today(user, today)
    if not rows:
        return {'shifts': [], 'marks': [], 'notIn': 0}
    ids = [str(r['employee_id']) for r in rows]
    computed = {str(e): str(sid) for e, sid in latest_days().filter(employee_id__in=ids, local_date=today)
                .exclude(shift__isnull=True).values_list('employee_id', 'shift_id')}
    planned = effective_shifts(ids, [today])
    lanes: dict[str | None, dict] = {}
    marks, not_in = [], 0
    for r in rows:
        eid = str(r['employee_id'])
        plan = planned.get((eid, today), {})
        sid = computed.get(eid) or plan.get('shiftId')
        status = r.get('status')
        # Off today: the computed day says so, or (not computed yet) the roster or weekly off does.
        off = status in NOT_EXPECTED or (status is None and plan.get('source') in ('weekly_off', 'roster_off'))
        expected = not off or r.get('first_in') is not None
        lane = lanes.setdefault(sid, {'expected': 0, 'arrived': 0, 'late': 0})
        if expected:
            lane['expected'] += 1
        if r.get('first_in'):
            late = r.get('late_min') or 0
            lane['arrived'] += 1
            lane['late'] += 1 if late > 0 else 0
            marks.append({'employeeId': eid, 'name': r['name_en'], 'at': r['first_in'], 'lateMin': late, 'shiftId': sid,
                          'status': status, 'lastOut': r.get('last_out'), 'remote': bool(r.get('remote'))})
        elif expected:
            not_in += 1
    known = {str(x['id']): x for x in Shift.objects.for_company(company_id_of(user))
             .filter(pk__in=[k for k in lanes if k]).values('id', 'code', 'name_en', 'start_time', 'end_time', 'grace_in_min')}
    shifts = []
    for sid, n in lanes.items():
        if not (n['expected'] or n['arrived']):
            continue
        x = known.get(sid) if sid else None
        shifts.append({'id': sid if x else None, 'code': x['code'] if x else None, 'name': x['name_en'] if x else None,
                       'start': x['start_time'].strftime('%H:%M') if x else None,
                       'end': x['end_time'].strftime('%H:%M') if x else None,
                       'graceMin': x['grace_in_min'] if x and x['grace_in_min'] is not None else None, **n})
    # Lanes in start-time order; arrivals with no shift last.
    shifts.sort(key=lambda x: (x['start'] is None, x['start'] or '', x['code'] or ''))
    marks.sort(key=lambda m: m['at'])
    return {'shifts': shifts, 'marks': marks, 'notIn': not_in}


def _pending_requests(employee_id: str) -> list[dict]:
    """The employee's pending leave, correction and overtime requests, newest first (at most 20): one UNION ALL query.
    Every part selects the same columns in the same order (id, created_at, then the annotations kind_t and detail_t;
    regularisation_request has its own `kind` column)."""
    def text(field):
        return Cast(field, TextField())

    def part(qs, kind, *detail):
        return qs.filter(employee_id=employee_id).values('id', 'created_at', kind_t=Value(kind, output_field=TextField()),
                                                         detail_t=Concat(*detail, output_field=TextField()))
    leave = part(LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING), 'leave',
                 text('from_date'), Value(' to '), text('to_date'))
    reg = part(RegularisationRequest.objects.filter(status=RegularisationRequest.Status.PENDING), 'regularisation',
               text('local_date'), Value(' '), text('kind'))
    ot = part(OtRequest.objects.filter(status=OtRequest.Status.PENDING), 'ot',
              text('local_date'), Value(' '), text('requested_min'), Value(' min'))
    return [{'kind': r['kind_t'], 'id': r['id'], 'created_at': r['created_at'], 'detail': r['detail_t']}
            for r in leave.union(reg, ot, all=True).order_by('-created_at')[:20]]


def me(user: AuthUser, today: str | None = None) -> dict:
    """The employee home: today, this BS month's summary, leave balances, unread notifications and pending requests."""
    employee_id = user.employee_id
    if not employee_id:
        raise BadRequestError('Your account is not linked to an employee record.')
    today = today or npt_today().isoformat()
    month_start, month_end, bs_label = _month(today)
    days = list_days(employee_id, today, today)
    month = (latest_days().filter(employee_id=employee_id, local_date__range=(month_start, month_end))
             .values('status').annotate(n=Count('id'), late=Coalesce(Sum('late_min'), 0), ot=Coalesce(Sum('ot_min'), 0))
             .order_by())
    # The employee record belongs to one company: its leave types are the ones with a balance.
    company_of_employee = Employee.objects.filter(pk=employee_id).values('company_id')
    ledger = (LeaveLedger.objects.filter(employee_id=employee_id, leave_type=OuterRef('pk')).order_by()
              .values('leave_type').annotate(s=Sum('delta_days')).values('s'))
    balance = Coalesce(Subquery(ledger), 0, output_field=DecimalField())
    balances = list(LeaveType.objects.filter(company_id__in=Subquery(company_of_employee), active=True)
                    .filter(~Q(accrual_basis=LeaveType.AccrualBasis.NONE) | Q(code='SUBSTITUTE'))
                    .annotate(balance=Cast(Cast(balance, DecimalField(max_digits=8, decimal_places=2)), TextField()))
                    .order_by('sort_order')
                    .values('code', 'name_en', 'name_ne', 'balance'))
    # Notifications are addressed to the person (user_id); count them as the bell does, for the active company.
    from empora.notifications.service import unread_count
    unread = unread_count(user.id, company_id=company_id_of(user))
    wfh_today = RegularisationRequest.objects.filter(
        employee=OuterRef('pk'), kind=RegularisationRequest.Kind.WFH, status=RegularisationRequest.Status.APPROVED,
        local_date=today)
    wfh = (Employee.objects.filter(pk=employee_id)
           .values('work_from_home', approved_today=ExpressionWrapper(Exists(wfh_today), output_field=BooleanField()))
           .first())
    # A remote default day of the person's remote category is a day at home without a request (AT-22).
    from empora.attendance.remote import category_on, is_default_day
    if wfh and not wfh['approved_today'] and is_default_day(category_on(company_id_of(user), str(employee_id), today), today):
        wfh['approved_today'] = True
    summary: dict[str, int] = {}
    late_min = ot_min = 0
    for m in month:
        summary[m['status']] = m['n']
        late_min += m['late']
        ot_min += m['ot']
    return {
        'date': today, 'today': days[0] if days else None,
        'month': {'bs': bs_label, 'from': month_start, 'to': month_end, 'byStatus': summary, 'lateMin': late_min, 'otMin': ot_min},
        'leaveBalances': balances, 'unreadNotifications': unread, 'pendingRequests': _pending_requests(employee_id),
        'workFromHome': {'allowed': bool(wfh and wfh['work_from_home']), 'approvedToday': bool(wfh and wfh['approved_today'])},
    }


# ---------------------------------------------------------------- Overview page helpers

def team_today(user: AuthUser, today: str) -> list[dict]:
    """The Team Today rows the Overview page draws (attendance.today); empty for a role that may not see them."""
    from empora.attendance import api
    try:
        return api.today(user, {'date': today})['rows']
    except ForbiddenError:
        return []


def first_shift(company_id: str) -> dict | None:
    """The company's first shift by code (shifts list order), for the arrivals ribbon's start line and grace."""
    return Shift.objects.for_company(company_id).order_by('code').values('start_time', 'grace_in_min').first()


def _minute_of_day(at) -> int:
    from empora.core.clock import NPT
    t = at.astimezone(NPT)
    return t.hour * 60 + t.minute


def arrivals_ribbon(team: list[dict], shift_start: str = '10:00', grace: int = 15) -> dict:
    """ArrivalsRibbon.tsx geometry: one mark per first clock-in on a time axis, stacked within a few minutes."""
    sh, sm = (int(x) for x in shift_start.split(':')[:2])
    start = sh * 60 + sm
    arrivals = [r for r in team if r.get('first_in')]
    times = [_minute_of_day(r['first_in']) for r in arrivals]
    lo = math.floor((min([start - 60, *times]) - 10) / 30) * 30
    hi = math.ceil((max([start + 60, *times]) + 10) / 30) * 30
    span = hi - lo

    def pos(m: int) -> float:
        return round((min(max(m, lo), hi) - lo) / span * 100, 3)

    # Marks within `bucket` minutes stack: span / 60 rounded half up (the span is a whole number of minutes).
    bucket = max(2, (span + 30) // 60)
    stacks: dict[int, int] = {}
    marks = []
    from empora.web.format import fmt_time
    for r, m in zip(arrivals, times):
        b = m // bucket
        level = stacks.get(b, 0)
        stacks[b] = level + 1
        late = (r.get('late_min') or 0) > 0
        marks.append({'left': pos(b * bucket), 'bottom': 4 + level * 11, 'level': level, 'late': late,
                      'title': f"{r['name_en']}, {fmt_time(r['first_in'])}{' (late)' if late else ''}"})
    hours = [{'left': pos(t), 'label': f'{t // 60:02d}:{t % 60:02d}'} for t in range(lo, hi + 1, 30)]
    max_level = max([3, *[mk['level'] + 1 for mk in marks]])
    return {'marks': marks, 'hours': hours, 'height': max_level * 11 + 8, 'shift_left': pos(start),
            'grace_width': round(grace / span * 100, 3), 'shift_start': shift_start}


def overview(user: AuthUser) -> dict:
    """Everything the Overview page (DashboardPage.tsx) shows."""
    from empora.core.clock import now
    from empora.web.format import fmt_date_long, greeting
    today = npt_today().isoformat()
    d = executive(user, today)
    tile = {t['key']: t['value'] for t in d['tiles']}
    team = team_today(user, today)
    shift = first_shift(user.company_id)
    start = shift['start_time'].strftime('%H:%M') if shift else '10:00'
    grace = shift['grace_in_min'] if shift and shift['grace_in_min'] is not None else 15
    clocked = [r for r in team if r.get('first_in')]
    recent = sorted(clocked, key=lambda r: r['first_in'], reverse=True)[:6]
    from empora.web.templatetags.hj import live_status
    recent = [{**r, 'live_status': live_status(r['status'], on_date=today, today=today, last_out=r.get('last_out'),
                                               first_in=r.get('first_in')) or 'NotComputed'} for r in recent]
    not_in = len([r for r in team if not r.get('first_in') and r.get('status') not in ('WeeklyOff', 'Holiday', 'OnLeave')])
    first_name = (user.name or '').split()[0] if (user.name or '').split() else ''
    stats = [
        {'label': 'In today', 'value': tile['present'], 'hint': f"of {tile['headcount']} active employees"},
        {'label': 'Late', 'value': tile['late'], 'hint': 'after shift grace', **({'tone': 'warn'} if tile['late'] > 0 else {})},
        {'label': 'Absent', 'value': tile['absent'], 'hint': f'{not_in} not clocked in yet'},
        {'label': 'Pending approvals', 'value': tile['pendingApprovals'], 'hint': 'leave, corrections, overtime'},
        {'label': 'Open exceptions', 'value': tile['exceptions'], 'hint': 'this payroll month'},
    ]
    attention_links = {
        'device_offline': ('/settings/devices', 'fingerprint', 'Check device'),
        'unmapped_punches': ('/settings/devices', 'fingerprint', 'Map PINs'),
        'ot_unapproved': ('/attendance/overtime', 'clock-hour-4', 'Review'),
        'leave_overdue': ('/approvals', 'inbox', 'Open approvals'),
    }
    attention = []
    for n in d['needsAttention']:
        to, ico, action = attention_links.get(n['kind'], ('/overview', 'alert-triangle', 'Open'))
        attention.append({**n, 'to': to, 'icon': ico, 'action': action})
    return {
        'title': f"{greeting(now())}{', ' + first_name if first_name else ''}",
        'subtitle': fmt_date_long(today),
        'today': today,
        'data': d,
        'stats': stats,
        'ribbon': arrivals_ribbon(team, start, grace),
        'trend': [{'date': p['date'], 'value': p['presentPct']} for p in d['trend'] if p['date'] != today],
        'attention': attention,
        'recent': recent,
        'clocked_count': len(clocked),
    }


# ---------------------------------------------------------------- the Overview's bento grid

def daily_figures(user: AuthUser, today: str | None = None, days: int = 14) -> list[dict]:
    """
    Each of the last `days` days up to and including today, oldest first: how many people were in (as the "In today"
    tile counts), late, absent and on leave for the whole day, and how many were scheduled to work at all. The Overview
    draws its trend lines from these and today's leave in its ring of the day. A day nobody was scheduled (a weekly
    off, a holiday, a day before anyone was recorded) has `scheduled` 0, and the lines leave it out rather than
    drawing it as a day of zeros. Counted from each person's latest computed day, as the tiles count today; a
    half-day leave counts as in, so the four parts never overlap.
    """
    if not has_role(user, *EXECUTIVE_ROLES):
        raise ForbiddenError(f'requires role {" or ".join(EXECUTIVE_ROLES)}')
    day = date.fromisoformat(today or npt_today().isoformat())
    first = day - timedelta(days=days - 1)
    found = {r['local_date']: r for r in latest_days().for_company(company_id_of(user))
             .filter(local_date__range=(first, day))
             .values('local_date')
             .annotate(present=Count('id', filter=Q(status__in=ATTENDED)),
                       late=Count('id', filter=Q(late_min__gt=0)),
                       absent=Count('id', filter=Q(status=S.ABSENT)),
                       on_leave=Count('id', filter=Q(status=S.ON_LEAVE)),
                       scheduled=Count('id', filter=~Q(status__in=NOT_SCHEDULED)))
             .order_by('local_date')}
    out = []
    for i in range(days):
        d = first + timedelta(days=i)
        r = found.get(d) or {}
        out.append({'date': d.isoformat(), 'present': r.get('present', 0), 'late': r.get('late', 0),
                    'absent': r.get('absent', 0), 'onLeave': r.get('on_leave', 0), 'scheduled': r.get('scheduled', 0)})
    return out


# ---------------------------------------------------------------- RigoHR's Leave & Time dashboard (AT-16)

LEAVE_TIME_ROLES = ('hr', 'attendance_admin', 'executive')
# RigoHR's day switcher: today, yesterday and the day before.
LEAVE_TIME_DAYS = 3
# RigoHR's tiles, in its order; each person's day falls in exactly one, so the tiles and "not calculated" add up to the
# head count and the donut's slices are the tiles. `view` is the Today page's filter a tile opens.
LEAVE_TIME_TILES = (
    ('atWork', 'At Work', 'in'),
    ('onLeave', 'On Leave', 'leave'),
    ('absent', 'Absent', 'absent'),
    ('onTravel', 'On Travel', 'travel'),
    ('onHoliday', 'On Holiday', None),
)
# RigoHR's Pending Requests card: Leave, Time and Overtime (the rows of REQUEST_ROWS with these keys).
LEAVE_TIME_PENDING = ('leave', 'time', 'overtime')
AT_WORK = (S.PRESENT, S.HALF_DAY, S.WFH, S.INCOMPLETE)
DAY_OFF = (S.HOLIDAY, S.WEEKLY_OFF, S.OFF_SHIFT)


def _require_leave_time(user: AuthUser) -> str:
    if not has_role(user, *LEAVE_TIME_ROLES):
        raise ForbiddenError(f'requires role {" or ".join(LEAVE_TIME_ROLES)}')
    return company_id_of(user)


def _bs_label(iso: str) -> str | None:
    try:
        bs = ad_to_bs(iso)
    except (BsRangeError, ValueError):
        return None
    return f'{bs.year}-{bs.month:02d}-{bs.day:02d}'


def leave_time_state(status: str | None, flags, first_in) -> str | None:
    """Which tile a stored day counts in: travel first (a trip with a punch is still a trip, AT-1), then leave (a
    half-day leave included), absent, at work (any punch, a holiday worked included) and days off; None for a day
    nothing scheduled, counted as not calculated."""
    if status == S.TRAVEL or any((f or {}).get('kind') == 'Travel' for f in flags or []):
        return 'onTravel'
    if status in (S.ON_LEAVE, S.HALF_DAY_LEAVE):
        return 'onLeave'
    if status == S.ABSENT:
        return 'absent'
    if first_in or status in AT_WORK:
        return 'atWork'
    if status in DAY_OFF:
        return 'onHoliday'
    return None


def leave_time(user: AuthUser, on: str | None = None) -> dict:
    """
    RigoHR's Leave & Time dashboard for today, yesterday or the day before: the head count on record that day, the
    tiles At Work, On Leave, Absent, On Travel and On Holiday with "not calculated" for the rest, the requests waiting
    by type (Leave, Time, Overtime), the attendance issues open this BS month and the last contact from a terminal.
    """
    from empora.attendance_tools.services import attendance_issues, summarise
    cid = _require_leave_time(user)
    today = npt_today()
    try:
        day = date.fromisoformat(on) if on else today
    except ValueError:
        raise BadRequestError('date must be YYYY-MM-DD') from None
    if not 0 <= (today - day).days < LEAVE_TIME_DAYS:
        raise BadRequestError('date must be today, yesterday or the day before')
    people = (Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
              .filter(Q(join_date__isnull=True) | Q(join_date__lte=day)))
    headcount = people.count()
    counts = dict.fromkeys((k for k, _l, _v in LEAVE_TIME_TILES), 0)
    for r in (latest_days().for_company(cid).filter(local_date=day, employee_id__in=people.values('id'))
              .values('status', 'flags', 'first_in')):
        key = leave_time_state(r['status'], r['flags'], r['first_in'])
        if key:
            counts[key] += 1
    pending = dict(WorkflowInstance.objects.for_company(cid).filter(state=WorkflowInstance.State.PENDING)
                   .values('object_type').annotate(n=Count('id')).values_list('object_type', 'n'))
    rows = {k: (label, types) for k, label, types in REQUEST_ROWS}
    last = (Device.objects.for_company(cid).filter(status=Device.Status.ACTIVE).exclude(vendor__in=PSEUDO_VENDORS)
            .aggregate(at=Max('last_seen_at'))['at'])
    start = _month(day.isoformat())[0]
    issues = summarise(attendance_issues(cid, start, day.isoformat(), None))
    return {
        'date': day.isoformat(),
        'bs': _bs_label(day.isoformat()),
        'days': [(today - timedelta(days=i)).isoformat() for i in range(LEAVE_TIME_DAYS)],
        'headcount': headcount,
        'tiles': [{'key': k, 'label': label, 'value': counts[k], 'view': view} for k, label, view in LEAVE_TIME_TILES],
        'notCalculated': max(0, headcount - sum(counts.values())),
        'pending': [{'key': k, 'label': rows[k][0], 'kinds': list(rows[k][1]),
                     'count': sum(pending.get(t, 0) for t in rows[k][1])} for k in LEAVE_TIME_PENDING],
        'issues': issues,
        'lastTerminalContact': last.isoformat() if last else None,
    }


# RigoHR's Whereabout: one person today and the next 7 days.
WHEREABOUT_DAYS = 8
WHEREABOUT_LABEL = {'leave': 'On leave', 'travel': 'On travel', 'holiday': 'Holiday', 'weekly_off': 'Weekly off',
                    'wfh': 'From home', 'field': 'Field visit', 'work': 'Working day'}


def whereabout(user: AuthUser, employee_id: str) -> dict:
    """Where one person is today and on each of the next 7 days: on leave or travel, a holiday or weekly off, from
    home or on a field visit, else a working day; today also carries the day's attendance once it is worked out."""
    from empora.attendance.weekly_off import weekly_offs
    from empora.attendance_tools.services import whos_out
    from empora.core.errors import NotFoundError
    from empora.core.validation import parse_uuid
    from empora.shifts.holiday_rules import holiday_map
    cid = _require_leave_time(user)
    person = (Employee.objects.for_company(cid).filter(pk=parse_uuid(employee_id))
              .values('id', 'emp_code', 'name_en', 'designation', 'gender').first())
    if not person:
        raise NotFoundError('employee not found')
    eid = str(person['id'])
    today = npt_today()
    days = [(today + timedelta(days=i)).isoformat() for i in range(WHEREABOUT_DAYS)]
    away = {d['date']: d['people'] for d in whos_out(cid, [eid], days[0], days[-1])}
    hols = holiday_map(cid, [{'id': eid, 'gender': person['gender']}], days[0], days[-1])
    offs = weekly_offs([eid], days)
    stored = (latest_days().for_company(cid).filter(employee_id=eid, local_date=today)
              .values('status', 'first_in', 'last_out', 'late_min').first())
    out = []
    for iso in days:
        trip = next(iter(away.get(iso) or []), None)
        holiday = [h['name_en'] for h in hols.get((eid, iso), []) if h['applies']]
        if trip and trip['kind'] in ('leave', 'travel'):
            kind, detail = trip['kind'], trip.get('detail')
        elif holiday:
            kind, detail = 'holiday', ', '.join(holiday)
        elif offs.get((eid, iso)):
            kind, detail = 'weekly_off', None
        elif trip:
            kind, detail = trip['kind'], trip.get('detail')
        else:
            kind, detail = 'work', None
        row = {'date': iso, 'bs': _bs_label(iso), 'kind': kind, 'label': WHEREABOUT_LABEL[kind], 'detail': detail}
        if iso == today.isoformat() and stored:
            row['attendance'] = {'status': stored['status'], 'lateMin': stored['late_min'],
                                 'firstIn': stored['first_in'].isoformat() if stored['first_in'] else None,
                                 'lastOut': stored['last_out'].isoformat() if stored['last_out'] else None}
        out.append(row)
    return {'employee': {'id': eid, 'code': person['emp_code'], 'name': person['name_en'],
                         'designation': person['designation']}, 'days': out}
