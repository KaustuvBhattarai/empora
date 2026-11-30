"""
Remote and hybrid work (AT-22), as RigoHR's Remote work settings, Remote employees and Remote requests have it.

A remote category is an arrangement: Remote (every working day is remote) or Hybrid (the default days of the week are
remote). People are put in a category from a date (remote_assignment, dated, never overlapping). On a remote default
day nobody files a request: a clock-in from home is accepted on the category's channels (punch/services.py), and when
the category does not need attendance the day counts as worked without one (the engine's work-from-home input,
attendance/repo.py and service.py). Any other day still takes a work-from-home request through the workflow; the
category's weekly (Sunday to Saturday) and monthly (BS month) limits count the pending and approved requests, and a
request past a limit is flagged for the approver, not refused.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Count, F, Q
from rest_framework import serializers

from engines.bs_calendar import ad_to_bs, bs_month_bounds, weekday_of
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_module
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Employee, RegularisationRequest as Reg, RemoteAssignment, RemoteCategory

ARRANGEMENTS = ('remote', 'hybrid')
CHANNELS = ('mobile', 'web')
DAY_NAMES = ('Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday')
COUNTED = (Reg.Status.PENDING, Reg.Status.APPROVED)


class CategoryIn(serializers.Serializer):
    name = serializers.CharField(min_length=1, max_length=80)
    arrangement = serializers.ChoiceField(ARRANGEMENTS)
    defaultDays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), max_length=7, default=list)
    weeklyLimit = serializers.IntegerField(min_value=0, max_value=7, required=False, allow_null=True)
    monthlyLimit = serializers.IntegerField(min_value=0, max_value=32, required=False, allow_null=True)
    attendanceRequired = serializers.BooleanField(default=True)
    channels = serializers.ListField(child=serializers.ChoiceField(CHANNELS), min_length=1, max_length=2, default=lambda: list(CHANNELS))
    recordLocation = serializers.BooleanField(default=True)
    active = serializers.BooleanField(default=True)


class AssignIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)
    categoryId = serializers.UUIDField()
    to = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = serializers.DateField()
        return fields


class RequestsQueryIn(serializers.Serializer):
    status = serializers.ChoiceField(Reg.Status.values, required=False)
    overLimit = serializers.BooleanField(required=False, allow_null=True, default=None)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = serializers.DateField(required=False)
        fields['to'] = serializers.DateField(required=False)
        return fields


COLUMNS = {'name': 'name', 'arrangement': 'arrangement', 'defaultDays': 'default_days', 'weeklyLimit': 'weekly_limit',
           'monthlyLimit': 'monthly_limit', 'attendanceRequired': 'attendance_required', 'channels': 'channels',
           'recordLocation': 'record_location', 'active': 'active'}
CATEGORY_VALUES = ('id', 'name', 'arrangement', 'default_days', 'weekly_limit', 'monthly_limit', 'attendance_required',
                   'channels', 'record_location', 'active')


def _require_admin(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires the attendance area')
    return company_id_of(user)


def _columns(b: dict) -> dict:
    out = {col: b[k] for k, col in COLUMNS.items() if k in b}
    if 'name' in out:
        out['name'] = out['name'].strip()
    if 'default_days' in out:
        out['default_days'] = sorted(set(out['default_days']))
    if 'channels' in out:
        out['channels'] = [c for c in CHANNELS if c in out['channels']]
    if out.get('arrangement') == 'remote':
        out['default_days'] = []
    return out


# ---------------------------------------------------------------- categories (Remote work settings)

def categories(user: AuthUser) -> dict:
    cid = _require_admin(user)
    today = npt_today()
    rows = list(RemoteCategory.objects.for_company(cid)
                .annotate(people=Count('assignments', filter=Q(assignments__valid__contains=today)))
                .order_by('-active', 'name').values(*CATEGORY_VALUES, 'people'))
    for r in rows:
        r['id'] = str(r['id'])
    return {'categories': rows}


def create_category(user: AuthUser, body: dict) -> dict:
    cid = _require_admin(user)
    b = plain(validate(CategoryIn, body))
    try:
        with transaction.atomic():
            c = RemoteCategory.objects.create(company_id=cid, created_by_id=user.id, **_columns(b))
            audit('create', 'remote_category', actor_id=user.id, row_id=str(c.pk), after=b)
    except IntegrityError as e:
        raise ConflictError('a remote category with this name already exists') from e
    return {'id': str(c.pk)}


def update_category(user: AuthUser, category_id: str, body: dict) -> dict:
    cid = _require_admin(user)
    pk = parse_uuid(category_id)
    b = plain(validate(CategoryIn, body, partial=True))
    try:
        with transaction.atomic():
            found = RemoteCategory.objects.for_company(cid).filter(pk=pk)
            cols = _columns(b)
            if not (found.update(**cols) if cols else found.exists()):
                raise NotFoundError('remote category not found')
            audit('update', 'remote_category', actor_id=user.id, row_id=str(pk), after=b)
    except IntegrityError as e:
        raise ConflictError('a remote category with this name already exists') from e
    _requeue_category(cid, pk)
    return {'ok': True}


def delete_category(user: AuthUser, category_id: str) -> dict:
    """Only a category nobody was ever in and no request names; otherwise turn it off (active false)."""
    cid = _require_admin(user)
    pk = parse_uuid(category_id)
    found = RemoteCategory.objects.for_company(cid).filter(pk=pk)
    if not found.exists():
        raise NotFoundError('remote category not found')
    if RemoteAssignment.objects.for_company(cid).filter(category_id=pk).exists() or Reg.objects.for_company(cid).filter(remote_category_id=pk).exists():
        raise ConflictError('people have been in this category; turn it off instead')
    with transaction.atomic():
        found.delete()
        audit('delete', 'remote_category', actor_id=user.id, row_id=str(pk))
    return {'ok': True}


# ---------------------------------------------------------------- assignments (Remote employees)

def _range_out(v) -> tuple[str | None, str | None]:
    lo = v.lower.isoformat() if v.lower else None
    hi = (v.upper - timedelta(days=1)).isoformat() if v.upper else None
    return lo, hi


def assignments(user: AuthUser, query: dict) -> dict:
    """Every assignment, current first; ?history=false keeps only those in force today or later."""
    cid = _require_admin(user)
    qs = RemoteAssignment.objects.for_company(cid)
    if str(query.get('history', 'true')).lower() == 'false':
        qs = qs.filter(Q(valid__upper_inf=True) | Q(valid__endswith__gt=npt_today()))
    if query.get('categoryId'):
        qs = qs.filter(category_id=parse_uuid(query['categoryId']))
    rows = list(qs.order_by('employee__emp_code', '-valid')
                .values('id', 'employee_id', 'category_id', 'valid', 'note', emp_code=F('employee__emp_code'),
                        name_en=F('employee__name_en'), category_name=F('category__name'),
                        arrangement=F('category__arrangement')))
    today = npt_today()
    for r in rows:
        v = r.pop('valid')
        r['from'], r['to'] = _range_out(v)
        r['current'] = (v.lower is None or v.lower <= today) and (v.upper is None or v.upper > today)
        for k in ('id', 'employee_id', 'category_id'):
            r[k] = str(r[k])
    return {'assignments': rows}


def assign(user: AuthUser, body: dict) -> dict:
    """Put people in a category from a date (to a date, or open). An assignment in force on `from` ends the day before;
    one that starts later is refused (end it first)."""
    cid = _require_admin(user)
    b = validate(AssignIn, body)
    frm, to = b['from'], b.get('to')
    if to is not None and to < frm:
        raise BadRequestError('the end date is before the start date')
    if not RemoteCategory.objects.for_company(cid).filter(pk=b['categoryId'], active=True).exists():
        raise NotFoundError('remote category not found')
    ids = [str(e) for e in dict.fromkeys(b['employeeIds'])]
    if Employee.objects.for_company(cid).filter(pk__in=ids).count() != len(ids):
        raise NotFoundError('employee not found')
    new = DateRange(frm, to + timedelta(days=1) if to else None, '[)')
    with transaction.atomic():
        for eid in ids:
            mine = RemoteAssignment.objects.for_company(cid).filter(employee_id=eid)
            if mine.filter(valid__overlap=new, valid__startswith__gte=frm).exists():
                raise ConflictError('this person is in a remote category from a later date; end or remove that first')
            for r in mine.filter(valid__overlap=new).values('id', 'valid'):
                RemoteAssignment.objects.for_company(cid).filter(pk=r['id']).update(valid=DateRange(r['valid'].lower, frm, '[)'))
            RemoteAssignment.objects.create(employee_id=eid, category_id=b['categoryId'], valid=new,
                                            note=(b.get('note') or '').strip() or None, created_by_id=user.id)
        audit('create', 'remote_assignment', actor_id=user.id, row_id=str(b['categoryId']),
              after={'employeeIds': ids, 'from': frm.isoformat(), 'to': to.isoformat() if to else None})
    _requeue(ids, frm, to)
    return {'ok': True, 'count': len(ids)}


def remove_assignment(user: AuthUser, assignment_id: str) -> dict:
    """End an assignment yesterday (one that started earlier) or remove it (one that starts today or later)."""
    cid = _require_admin(user)
    pk = parse_uuid(assignment_id)
    r = RemoteAssignment.objects.for_company(cid).filter(pk=pk).values('employee_id', 'valid').first()
    if not r:
        raise NotFoundError('assignment not found')
    today = npt_today()
    with transaction.atomic():
        if r['valid'].lower is not None and r['valid'].lower < today:
            if r['valid'].upper is not None and r['valid'].upper <= today:
                raise ConflictError('this assignment has already ended')
            RemoteAssignment.objects.for_company(cid).filter(pk=pk).update(valid=DateRange(r['valid'].lower, today, '[)'))
            audit('update', 'remote_assignment', actor_id=user.id, row_id=str(pk), after={'to': (today - timedelta(days=1)).isoformat()})
        else:
            RemoteAssignment.objects.for_company(cid).filter(pk=pk).delete()
            audit('delete', 'remote_assignment', actor_id=user.id, row_id=str(pk))
    _requeue([str(r['employee_id'])], today, None)
    return {'ok': True}


def _requeue(employee_ids, frm: date, to: date | None) -> None:
    """Days already worked under the change are measured again (the work-from-home input of a remote default day)."""
    from empora.attendance.service import date_range, enqueue_recompute
    today = npt_today()
    hi = min(to, today) if to else today
    if frm > hi:
        return
    lo = max(frm, today - timedelta(days=62))
    enqueue_recompute([(e, d) for e in employee_ids for d in date_range(lo, hi)], 'remote category')


def _requeue_category(company_id: str, category_id) -> None:
    today = npt_today()
    lo = today - timedelta(days=62)
    for r in (RemoteAssignment.objects.for_company(company_id).filter(category_id=category_id)
              .filter(Q(valid__upper_inf=True) | Q(valid__endswith__gt=lo)).values('employee_id', 'valid')):
        _requeue([str(r['employee_id'])], max(r['valid'].lower or lo, lo), (r['valid'].upper - timedelta(days=1)) if r['valid'].upper else None)


# ---------------------------------------------------------------- the rules of a day

def category_on(company_id: str, employee_id: str, day) -> dict | None:
    """The person's active category on a day, or None."""
    d = date.fromisoformat(str(day))
    r = (RemoteAssignment.objects.for_company(company_id)
         .filter(employee_id=employee_id, valid__contains=d, category__active=True)
         .values(*(f'category__{c}' for c in CATEGORY_VALUES)).first())
    return {k.removeprefix('category__'): v for k, v in r.items()} if r else None


def is_default_day(cat: dict | None, day) -> bool:
    """A remote day without a request: every day of a Remote category, the default days of a Hybrid one."""
    if not cat:
        return False
    return cat['arrangement'] == 'remote' or weekday_of(str(day)) in (cat['default_days'] or [])


def counts_without_punch(company_id: str, employee_id: str, day) -> bool:
    """The engine's work-from-home input from the category: a remote default day of a category that needs no clock-in
    counts as worked."""
    cat = category_on(company_id, employee_id, day)
    return is_default_day(cat, day) and not cat['attendance_required']


def default_days_without_punch(company_id: str, employee_ids, lo: str, hi: str) -> set[str]:
    """'employee_id|date' of every remote default day in [lo, hi] whose category needs no clock-in (load_range_inputs)."""
    span = DateRange(date.fromisoformat(lo), date.fromisoformat(hi), '[]')
    rows = list(RemoteAssignment.objects.for_company(company_id)
                .filter(employee_id__in=list(employee_ids), valid__overlap=span, category__active=True,
                        category__attendance_required=False)
                .values('employee_id', 'valid', 'category__arrangement', 'category__default_days'))
    out: set[str] = set()
    if not rows:
        return out
    d, end = date.fromisoformat(lo), date.fromisoformat(hi)
    while d <= end:
        for r in rows:
            v = r['valid']
            if (v.lower is None or v.lower <= d) and (v.upper is None or d < v.upper):
                cat = {'arrangement': r['category__arrangement'], 'default_days': r['category__default_days']}
                if is_default_day(cat, d):
                    out.add(f"{r['employee_id']}|{d.isoformat()}")
        d += timedelta(days=1)
    return out


def _windows(day: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """The Sunday-to-Saturday week and the BS month of a day."""
    week_lo = day - timedelta(days=weekday_of(day.isoformat()))
    bs = ad_to_bs(day.isoformat())
    m = bs_month_bounds(bs.year, bs.month)
    return (week_lo, week_lo + timedelta(days=6)), (date.fromisoformat(m['startAd']), date.fromisoformat(m['endAd']))


def used(company_id: str, employee_id: str, day: date, exclude_id=None) -> dict:
    """Work-from-home requests (pending and approved) in the day's week and BS month."""
    (wlo, whi), (mlo, mhi) = _windows(day)
    qs = Reg.objects.for_company(company_id).filter(employee_id=employee_id, kind=Reg.Kind.WFH, status__in=COUNTED)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return {'week': qs.filter(local_date__range=(wlo, whi)).count(), 'month': qs.filter(local_date__range=(mlo, mhi)).count(),
            'weekFrom': wlo.isoformat(), 'weekTo': whi.isoformat(), 'monthFrom': mlo.isoformat(), 'monthTo': mhi.isoformat()}


def check_request(company_id: str, employee_id: str, day) -> tuple[str | None, bool]:
    """Before a work-from-home request is filed: (the category's id, over a limit). A remote default day needs none."""
    d = date.fromisoformat(str(day))
    cat = category_on(company_id, employee_id, d)
    if not cat:
        return None, False
    if is_default_day(cat, d):
        raise BadRequestError(f"{bs_label(d.isoformat())} is already a remote day in {cat['name']}; no request is needed",
                              {'code': 'remote_default_day'})
    u = used(company_id, employee_id, d)
    over = ((cat['weekly_limit'] is not None and u['week'] + 1 > cat['weekly_limit'])
            or (cat['monthly_limit'] is not None and u['month'] + 1 > cat['monthly_limit']))
    return str(cat['id']), over


def remote_clock_in(company_id: str, employee_id: str, day, source: str) -> dict | None:
    """For a clock-in: the category when the day is a remote default day, with its channel checked; else None."""
    cat = category_on(company_id, employee_id, day)
    if not is_default_day(cat, day):
        return None
    if source not in (cat['channels'] or CHANNELS):
        allowed = ' or '.join('the app' if c == 'mobile' else 'the web' for c in cat['channels'])
        raise BadRequestError(f'Remote clock-in for {cat["name"]} is from {allowed} only.', {'code': 'remote_channel'})
    return cat


def me(user: AuthUser, query: dict) -> dict:
    """The work-from-home form: the person's category on the day, whether the day is already remote, and the requests
    used against the limits."""
    if not user.employee_id:
        return {'category': None}
    cid = company_id_of(user)
    eid = query.get('employeeId') or str(user.employee_id)
    if eid != str(user.employee_id):
        from empora.core.auth import assert_manages
        assert_manages(user, eid, 'attendance')
    d = date.fromisoformat(query['date']) if query.get('date') else npt_today()
    cat = category_on(cid, eid, d)
    if not cat:
        return {'category': None}
    u = used(cid, eid, d)
    return {'category': {'id': str(cat['id']), 'name': cat['name'], 'arrangement': cat['arrangement'],
                         'defaultDays': cat['default_days'], 'weeklyLimit': cat['weekly_limit'],
                         'monthlyLimit': cat['monthly_limit'], 'attendanceRequired': cat['attendance_required'],
                         'channels': cat['channels']},
            'defaultDay': is_default_day(cat, d), 'used': u}


# ---------------------------------------------------------------- Remote requests

def requests(user: AuthUser, query: dict) -> dict:
    """RigoHR's Remote requests: every work-from-home request, with its category and the over-the-limit flag."""
    cid = _require_admin(user)
    q = validate(RequestsQueryIn, {k: v for k, v in query.items() if v not in (None, '')})
    qs = Reg.objects.for_company(cid).filter(kind=Reg.Kind.WFH)
    if q.get('from'):
        qs = qs.filter(local_date__gte=q['from'])
    if q.get('to'):
        qs = qs.filter(local_date__lte=q['to'])
    if q.get('status'):
        qs = qs.filter(status=q['status'])
    if q.get('overLimit') is not None:
        qs = qs.filter(over_limit=q['overLimit'])
    rows = list(qs.order_by('-local_date', '-created_at')
                .values('id', 'employee_id', 'local_date', 'reason', 'status', 'over_limit', 'created_at',
                        emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                        category_name=F('remote_category__name'))[:500])
    for r in rows:
        r['id'], r['employee_id'] = str(r['id']), str(r['employee_id'])
    return {'requests': rows}
