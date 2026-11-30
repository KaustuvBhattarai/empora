"""
Vibes analytics and moderation (EV-22, Rigo's Employee Appreciations: Trending, Top Rank, Legends, the person view and
Export; Appreciation Feeds: filters and Pending Review).

- Periods: the last 7 days, this week (from Sunday), this BS month, this BS year (from Baisakh) and last BS year.
- Branch and department filters use where people sit today: received counts follow the recipient, given counts the
  giver.
- Only published kudos count. With "review custom kudos" on, a kudos whose message is not one of the company's preset
  messages waits as pending: its giver sees it, HR publishes it (the recipients hear of it then) or removes it.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Now

from engines.bs_calendar import ad_to_bs, bs_month_bounds, bs_to_ad, BsDate
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, validate
from empora.db.models import Employee, EngageValue, Kudos, KudosRecipient

from . import serializers as ser
from .audience import accounts_of, current_assignments, is_hr

PERIODS = ('7d', 'week', 'month', 'year', 'lastyear')
PERIOD_LABEL = {'7d': 'Last 7 days', 'week': 'This week', 'month': 'This month', 'year': 'This year',
                'lastyear': 'Last year'}
TOP = 10


def _bs_year_bounds(year: int) -> tuple[date, date]:
    end = bs_month_bounds(year, 12)['endAd']
    return date.fromisoformat(bs_to_ad(BsDate(year, 1, 1))), date.fromisoformat(end)


def period_bounds(period: str, today: date | None = None) -> tuple[date, date]:
    today = today or npt_today()
    if period == '7d':
        return today - timedelta(days=6), today
    if period == 'week':
        return today - timedelta(days=today.isoweekday() % 7), today        # the Nepal week starts on Sunday
    b = ad_to_bs(today)
    if period == 'month':
        m = bs_month_bounds(b.year, b.month)
        return date.fromisoformat(m['startAd']), today
    if period == 'year':
        return _bs_year_bounds(b.year)[0], today
    return _bs_year_bounds(b.year - 1)


def _in_days(start: date, end: date) -> Q:
    from .services import _nepal_days
    return _nepal_days(start.isoformat(), end.isoformat())


def _sitting(q: dict):
    """Employees who sit today in the branch and department asked for, or None for everyone."""
    if not q.get('branchId') and not q.get('orgUnitId'):
        return None
    a = current_assignments().filter(in_force=True)
    if q.get('branchId'):
        a = a.filter(branch_id=q['branchId'])
    if q.get('orgUnitId'):
        a = a.filter(org_unit_id=q['orgUnitId'])
    return a.values('employee_id')


def published(company_id: str):
    return Kudos.objects.for_company(company_id).filter(deleted_at__isnull=True, status=Kudos.Status.PUBLISHED)


def _top(qs, prefix: str) -> list[dict]:
    return [{'employeeId': str(x['eid']), 'name': x['name'], 'empCode': x['code'], 'designation': x['designation'],
             'count': x['count']}
            for x in qs.values(eid=F(f'{prefix}_id'), name=F(f'{prefix}__name_en'), code=F(f'{prefix}__emp_code'),
                               designation=F(f'{prefix}__designation'))
            .annotate(count=Count('*')).order_by('-count', 'name')[:TOP]]


def _tables(company_id: str, kudos, here) -> dict:
    """Top received (by recipient) and top given (by giver) among `kudos`, within the people sitting `here`."""
    rec = KudosRecipient.objects.for_company(company_id).filter(kudos__in=kudos)
    giv = kudos
    if here is not None:
        rec = rec.filter(employee_id__in=here)
        giv = giv.filter(giver_employee_id__in=here)
    return {'received': _top(rec, 'employee'), 'given': _top(giv, 'giver_employee'), 'rec': rec}


def leaderboard(user: AuthUser, query: dict | None = None) -> dict:
    """Top Rank for a period: a tile per company value with its count, the top 10 received and given per value and
    overall; Trending (the last 7 days) and Legends (all time) in the same filters."""
    q = validate(ser.VibesQuery, query or {})
    company = company_id_of(user)
    period = q.get('period') or 'month'
    start, end = period_bounds(period)
    here = _sitting(q)
    base = published(company)
    in_period = base.filter(_in_days(start, end))
    overall = _tables(company, in_period, here)
    values = []
    for v in EngageValue.objects.for_company(company).order_by('sort_order', 'name').values('id', 'name', 'emoji'):
        t = _tables(company, in_period.filter(value_id=v['id']), here)
        count = t['rec'].values('kudos_id').distinct().count() if here is not None else \
            in_period.filter(value_id=v['id']).count()
        values.append({'id': str(v['id']), 'name': v['name'], 'emoji': v['emoji'], 'count': count,
                       'received': t['received'], 'given': t['given']})
    total = overall['rec'].values('kudos_id').distinct().count() if here is not None else in_period.count()
    week_start, today = period_bounds('7d')
    return {'period': period, 'label': PERIOD_LABEL[period], 'from': start.isoformat(), 'to': end.isoformat(),
            'total': total, 'received': overall['received'], 'given': overall['given'], 'values': values,
            'trending': _tables(company, base.filter(_in_days(week_start, today)), here)['received'],
            'legends': _tables(company, base, here)['received']}


def person(user: AuthUser, employee_id: str, query: dict | None = None) -> dict:
    """One person's vibes for a period: received and given per value, and the kudos they received. HR, or the person."""
    eid = parse_uuid(employee_id)
    company = company_id_of(user)
    if not is_hr(user) and str(eid) != (user.employee_id or ''):
        raise ForbiddenError('only HR or the person can see this')
    e = Employee.objects.for_company(company).filter(pk=eid).values('id', 'name_en', 'emp_code', 'designation').first()
    if not e:
        raise NotFoundError('employee not found')
    q = validate(ser.VibesQuery, query or {})
    period = q.get('period') or 'month'
    start, end = period_bounds(period)
    in_period = published(company).filter(_in_days(start, end))
    received = in_period.filter(kudos_recipients__employee_id=eid)
    given = in_period.filter(giver_employee_id=eid)
    rec_by = dict(received.values_list('value_id').annotate(n=Count('*')))
    giv_by = dict(given.values_list('value_id').annotate(n=Count('*')))
    by_value = [{'id': str(v['id']), 'name': v['name'], 'emoji': v['emoji'], 'received': rec_by.get(v['id'], 0),
                 'given': giv_by.get(v['id'], 0)}
                for v in EngageValue.objects.for_company(company).order_by('sort_order', 'name').values('id', 'name', 'emoji')]
    rows = received.order_by('-created_at').values('id', 'created_at', 'message', giver_name=F('giver_employee__name_en'),
                                                   value_name=F('value__name'))[:200]
    items = [{'id': str(k['id']), 'createdAt': k['created_at'], 'message': k['message'], 'from': k['giver_name'],
              'value': k['value_name']} for k in rows]
    return {'employee': {'id': str(e['id']), 'name': e['name_en'], 'empCode': e['emp_code'], 'designation': e['designation']},
            'period': period, 'from': start.isoformat(), 'to': end.isoformat(), 'received': received.count(),
            'given': given.count(), 'byValue': by_value, 'kudos': items}


def publish(user: AuthUser, id_: str) -> dict:
    """HR publishes a pending kudos: it joins the feed and the counts, and the recipients hear of it now."""
    from empora.notifications.service import notify
    if not is_hr(user):
        raise ForbiddenError('requires role hr')
    id_ = parse_uuid(id_)
    company = company_id_of(user)
    k = (Kudos.objects.for_company(company).filter(pk=id_, deleted_at__isnull=True)
         .select_related('giver').first())
    if not k:
        raise NotFoundError('kudos not found')
    if k.status != Kudos.Status.PENDING:
        raise ConflictError('this kudos is already published')
    with transaction.atomic():
        if not Kudos.objects.for_company(company).filter(pk=id_, status=Kudos.Status.PENDING).update(
                status=Kudos.Status.PUBLISHED, published_by_id=user.id, published_at=Now()):
            raise ConflictError('this kudos is already published')
        recipients = [str(e) for e in KudosRecipient.objects.for_company(company).filter(kudos_id=id_)
                      .values_list('employee_id', flat=True)]
        for e, uid in accounts_of(recipients).items():
            notify(company_id=company, user_id=uid, employee_id=e, template='engage.kudos',
                   title=f'{k.giver.name} gave you kudos', body=k.message[:200], payload={'kudosId': str(id_)},
                   channels=('push',))
        audit('publish', 'kudos', actor_id=user.id, row_id=id_)
    return {'ok': True}


def needs_review(company_id: str, message: str) -> bool:
    """With "review custom kudos" on, a message that is not one of the presets waits for HR."""
    from empora.db.models import EngageSetting
    s = EngageSetting.objects.for_company(company_id).values('review_custom_kudos', 'kudos_presets').first()
    if not s or not s['review_custom_kudos']:
        return False
    presets = {p.strip().casefold() for p in (s['kudos_presets'] or [])}
    return message.strip().casefold() not in presets
