"""
Pulse analytics (EV-21, Rigo's Pulse Survey: Employee Engagement Summary, Employee Engagement Index, Survey Response
and Red Flags), from the answers to pulse surveys: weekly rounds whose rating questions (1 to 5) are tagged by area.

The figures, each on 0 to 100 with Rigo's bands:
- Engagement index: the mean rating of every pulse answer, scaled so 1 is 0 and 5 is 100. Bands: below 65, 65 to 79,
  80 or more. Its change is against the 60 days before the period.
- Favourable score: the share of answers of 4 or 5. Bands: below 70, 70 to 84, 85 or more.
- Satisfaction index: the engagement index of the satisfaction and happiness areas only. Bands: below 70, 70 to 79,
  80 or more.

Anonymity: a pulse is anonymous unless HR made it named (the survey's own setting). Anonymous rounds count only once
closed (a live figure would show one person's answer by difference), and any figure from fewer responses than the
pulse's minimum group is withheld. The per-person index and the red flags use named answers only: with no named pulse
there are none.

Red flags: a person is flagged for a risk when their index in its areas is below 40 over at least two answers in the
period. Turnover: satisfaction, growth, alignment and ambassadorship. Burnout: wellness and happiness. Isolation:
peers, manager, recognition and feedback.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import F, Q

from engines.bs_calendar import BS_MONTH_NAMES_EN, ad_to_bs, bs_month_bounds
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.validation import validate
from empora.db.models import Employee, Survey, SurveyAnswer, SurveyResponse

from . import serializers as ser
from .audience import is_hr
from .surveys import members_of

AREAS = (('happiness', 'Happiness'), ('satisfaction', 'Satisfaction'), ('wellness', 'Wellness'),
         ('manager', 'Relationship with manager'), ('peers', 'Relationship with peers'), ('recognition', 'Recognition'),
         ('growth', 'Personal growth'), ('alignment', 'Alignment'), ('feedback', 'Feedback'),
         ('ambassadorship', 'Ambassadorship'))
AREA_LABEL = dict(AREAS)
RISKS = (('turnover', 'Turnover risk', ('satisfaction', 'growth', 'alignment', 'ambassadorship')),
         ('burnout', 'Burnout risk', ('wellness', 'happiness')),
         ('isolation', 'Isolation risk', ('peers', 'manager', 'recognition', 'feedback')))
SATISFACTION_AREAS = ('satisfaction', 'happiness')
#: Rigo's bands: (start of medium, start of high).
BANDS = {'engagement': (65, 80), 'favourable': (70, 85), 'satisfaction': (70, 80)}
FLAG_BELOW = 40
FLAG_MIN_ANSWERS = 2
WINDOW = 60


def _require_hr(user: AuthUser) -> None:
    from empora.core.errors import ForbiddenError
    if not is_hr(user):
        raise ForbiddenError('requires role hr')


def band(kind: str, value: float | None) -> str | None:
    if value is None:
        return None
    medium, high = BANDS[kind]
    return 'low' if value < medium else 'medium' if value < high else 'high'


def index_of(ratings: list[int]) -> float | None:
    """Mean rating scaled to 0 to 100 (1 is 0, 5 is 100), to one decimal."""
    return round((sum(ratings) / len(ratings) - 1) * 25, 1) if ratings else None


def favourable_of(ratings: list[int]) -> float | None:
    return round(100 * sum(1 for r in ratings if r >= 4) / len(ratings), 1) if ratings else None


def _period(q: dict) -> tuple[date, date]:
    to = q.get('to') or npt_today()
    return q.get('from') or to - timedelta(days=WINDOW - 1), to


def _answers(company_id: str, start: date, end: date, q: dict, *, named_only: bool = False) -> list[dict]:
    """Rated pulse answers in the period, within the filters. Anonymous rounds count once closed."""
    qs = (SurveyAnswer.objects.for_company(company_id)
          .filter(question__survey__kind=Survey.Kind.PULSE, question__kind='rating', value_num__isnull=False,
                  response__submitted_on__gte=start, response__submitted_on__lte=end)
          .filter(Q(question__survey__anonymous=False) | Q(question__survey__status=Survey.Status.CLOSED)))
    if q.get('branchId'):
        qs = qs.filter(response__branch_id=q['branchId'])
    if q.get('orgUnitId'):
        qs = qs.filter(response__org_unit_id=q['orgUnitId'])
    if named_only:
        qs = qs.filter(response__employee_id__isnull=False)
    return list(qs.values('value_num', 'response_id', area=F('question__area'), employee_id=F('response__employee_id'),
                          on=F('response__submitted_on'), anonymous=F('question__survey__anonymous'),
                          min_group=F('question__survey__min_group')))


def _withheld(rows: list[dict]) -> bool:
    """An anonymous figure from fewer responses than the pulse's minimum group is not shown."""
    anon = [r for r in rows if r['anonymous']]
    if not anon:
        return False
    return len({r['response_id'] for r in rows}) < max(r['min_group'] for r in anon)


def _figures(rows: list[dict]) -> dict:
    responses = len({r['response_id'] for r in rows})
    if _withheld(rows):
        return {'responses': responses, 'hidden': True, 'engagement': None, 'favourable': None, 'satisfaction': None}
    ratings = [r['value_num'] for r in rows]
    sat = [r['value_num'] for r in rows if r['area'] in SATISFACTION_AREAS]
    return {'responses': responses, 'hidden': False, 'engagement': index_of(ratings),
            'favourable': favourable_of(ratings), 'satisfaction': index_of(sat)}


def _named_pulses(company_id: str) -> bool:
    return Survey.objects.for_company(company_id).filter(kind=Survey.Kind.PULSE, anonymous=False).exists()


def _months(end: date, n: int = 12) -> list[tuple[str, date, date]]:
    """The last n BS months up to the one holding `end`, oldest first: (label, first AD day, last AD day)."""
    b = ad_to_bs(end)
    y, m = b.year, b.month
    out = []
    for _ in range(n):
        r = bs_month_bounds(y, m)
        out.append((f'{BS_MONTH_NAMES_EN[m - 1]} {y}', date.fromisoformat(r['startAd']), date.fromisoformat(r['endAd'])))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def summary(user: AuthUser, query: dict | None = None) -> dict:
    """The Engagement Summary: the three figures with their bands, the engagement index's change against the 60 days
    before, the people flagged for each risk (named pulses only) and the engagement index month by month (12 BS
    months)."""
    _require_hr(user)
    q = validate(ser.PulseQuery, query or {})
    company = company_id_of(user)
    start, end = _period(q)
    rows = _answers(company, start, end, q)
    f = _figures(rows)
    days = (end - start).days + 1
    before = _figures(_answers(company, start - timedelta(days=days), start - timedelta(days=1), q))
    change = (round(f['engagement'] - before['engagement'], 1)
              if f['engagement'] is not None and before['engagement'] is not None else None)
    named = _named_pulses(company)
    trend = []
    year_rows = _answers(company, _months(end)[0][1], end, q)
    for label, a, b in _months(end):
        mf = _figures([r for r in year_rows if a <= r['on'] <= b])
        trend.append({'label': label, 'from': a.isoformat(), 'to': b.isoformat(), 'responses': mf['responses'],
                      'engagement': mf['engagement'], 'hidden': mf['hidden']})
    risks = None
    if named:
        flags = _flags(company, start, end, q)
        risks = {key: sum(1 for x in flags if any(r['risk'] == key for r in x['risks'])) for key, _l, _a in RISKS}
    return {
        'from': start.isoformat(), 'to': end.isoformat(), 'named': named, 'responses': f['responses'], 'hidden': f['hidden'],
        'engagement': {'value': f['engagement'], 'band': band('engagement', f['engagement']), 'change': change},
        'favourable': {'value': f['favourable'], 'band': band('favourable', f['favourable'])},
        'satisfaction': {'value': f['satisfaction'], 'band': band('satisfaction', f['satisfaction'])},
        'risks': risks, 'trend': trend,
    }


def areas(user: AuthUser, query: dict | None = None) -> dict:
    """Survey Response by area: responses, the average rating (1 to 5) and the index of each area answered."""
    _require_hr(user)
    q = validate(ser.PulseQuery, query or {})
    start, end = _period(q)
    by_area: dict[str, list[dict]] = defaultdict(list)
    for r in _answers(company_id_of(user), start, end, q):
        by_area[r['area'] or 'other'].append(r)
    out = []
    for key, label in (*AREAS, ('other', 'Other')):
        rows = by_area.get(key)
        if not rows:
            continue
        hidden = _withheld(rows)
        ratings = [r['value_num'] for r in rows]
        out.append({'area': key, 'label': label, 'responses': len({r['response_id'] for r in rows}), 'hidden': hidden,
                    'average': None if hidden else round(sum(ratings) / len(ratings), 2),
                    'index': None if hidden else index_of(ratings)})
    return {'from': start.isoformat(), 'to': end.isoformat(), 'areas': out}


def _rounds(company_id: str, start: date, end: date) -> list[Survey]:
    """Named pulse rounds that opened in the period (and have opened by today)."""
    return list(Survey.objects.for_company(company_id)
                .filter(kind=Survey.Kind.PULSE, anonymous=False, opens_on__gte=start, opens_on__lte=min(end, npt_today()),
                        status__in=(Survey.Status.PUBLISHED, Survey.Status.CLOSED)))


def _people(company_id: str, ids) -> dict[str, dict]:
    return {str(e['id']): {'id': str(e['id']), 'name': e['name_en'], 'empCode': e['emp_code']}
            for e in Employee.objects.for_company(company_id).filter(pk__in=list(ids)).values('id', 'name_en', 'emp_code')}


def index(user: AuthUser, query: dict | None = None) -> dict:
    """The Employee Engagement Index: for each person, the pulse rounds put to them, answered and skipped, their
    response rate and index. Named pulses only."""
    _require_hr(user)
    q = validate(ser.PulseQuery, query or {})
    company = company_id_of(user)
    start, end = _period(q)
    if not _named_pulses(company):
        return {'from': start.isoformat(), 'to': end.isoformat(), 'named': False, 'people': []}
    rounds = _rounds(company, start, end)
    prompts: dict[str, int] = defaultdict(int)
    closed_prompts: dict[str, int] = defaultdict(int)
    for s in rounds:
        for m in members_of(s):
            if q.get('branchId') and m['branch_id'] != str(q['branchId']):
                continue
            if q.get('orgUnitId') and m['org_unit_id'] != str(q['orgUnitId']):
                continue
            prompts[m['employee_id']] += 1
            if s.status == Survey.Status.CLOSED:
                closed_prompts[m['employee_id']] += 1
    answered = defaultdict(int)
    answered_closed = defaultdict(int)
    for r in (SurveyResponse.objects.for_company(company).filter(survey__in=rounds, employee_id__isnull=False)
              .values('employee_id', closed=F('survey__status'))):
        eid = str(r['employee_id'])
        answered[eid] += 1
        if r['closed'] == Survey.Status.CLOSED:
            answered_closed[eid] += 1
    ratings: dict[str, list[int]] = defaultdict(list)
    for r in _answers(company, start, end, q, named_only=True):
        ratings[str(r['employee_id'])].append(r['value_num'])
    ids = set(prompts) | set(ratings)
    who = _people(company, ids)
    out = []
    for eid in ids:
        if eid not in who:
            continue
        n, got = prompts.get(eid, 0), answered.get(eid, 0)
        value = index_of(ratings.get(eid, []))
        out.append({'employee': who[eid], 'prompts': n, 'responses': got,
                    'skips': max(0, closed_prompts.get(eid, 0) - answered_closed.get(eid, 0)),
                    'responseRate': round(100 * got / n, 1) if n else None, 'index': value,
                    'band': band('engagement', value)})
    out.sort(key=lambda r: (r['index'] is None, r['index'] if r['index'] is not None else 0, r['employee']['name']))
    return {'from': start.isoformat(), 'to': end.isoformat(), 'named': True, 'people': out}


def _flags(company_id: str, start: date, end: date, q: dict) -> list[dict]:
    per: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in _answers(company_id, start, end, q, named_only=True):
        per[str(r['employee_id'])][r['area']].append(r['value_num'])
    who = _people(company_id, per)
    out = []
    for eid, by_area in per.items():
        risks = []
        for key, label, risk_areas in RISKS:
            ratings = [v for a in risk_areas for v in by_area.get(a, [])]
            value = index_of(ratings)
            if len(ratings) >= FLAG_MIN_ANSWERS and value is not None and value < FLAG_BELOW:
                risks.append({'risk': key, 'label': label, 'index': value, 'answers': len(ratings)})
        if risks and eid in who:
            out.append({'employee': who[eid], 'risks': risks})
    out.sort(key=lambda x: (min(r['index'] for r in x['risks']), x['employee']['name']))
    return out


def red_flags(user: AuthUser, query: dict | None = None) -> dict:
    """Red Flags: people at risk of turnover, burnout or isolation from their named pulse answers."""
    _require_hr(user)
    q = validate(ser.PulseQuery, query or {})
    company = company_id_of(user)
    start, end = _period(q)
    if not _named_pulses(company):
        return {'from': start.isoformat(), 'to': end.isoformat(), 'named': False, 'flags': [], 'threshold': FLAG_BELOW}
    return {'from': start.isoformat(), 'to': end.isoformat(), 'named': True, 'flags': _flags(company, start, end, q),
            'threshold': FLAG_BELOW}


def snap_to_weekday(ad: str, weekday: int) -> str:
    """The first day on or after `ad` that falls on the ISO weekday (1 Monday to 7 Sunday)."""
    d = date.fromisoformat(ad)
    return (d + timedelta(days=(weekday - d.isoweekday()) % 7)).isoformat()
