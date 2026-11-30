"""
Engagement: announcements, kudos, celebrations, surveys and polls, and the anonymous suggestion box (port of
apps/api/src/modules/engage/routes.ts and service.ts). Everyone in the company reads the feed; posting announcements
is for HR (anyone) and managers (their own team); surveys are run by HR.

Functions take the signed-in AuthUser and, for writes, a body in the TS camelCase shape, validated by the serializers
in serializers.py with the zod rules and messages. Results are dicts in the TS response shape. Everything is scoped to
the user's ACTIVE company; an id of another company is not found.
"""
from __future__ import annotations

import csv
import io
import re
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any

from django.db import transaction
from django.db.models import (Case, Count, Exists, F, IntegerField, Min, OuterRef, Prefetch, Q, Subquery, TextField,
                              Value, When)
from django.db.models.functions import Coalesce, Now

from engines.bs_calendar import BsRangeError, ad_to_bs, bs_month_bounds
from empora.core.bsdate import bs_day_label, bs_month_day
from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import NPT
from empora.core.clock import now as _now
from empora.core.clock import npt_today as _npt_today
from empora.core.collation import collate_key
from empora.core.crypto import field_cipher
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import (Announcement, AnnouncementAck, Branch, Employee, EngageComment, EngagePref,
                              EngageReaction, EngageSetting, EngageValue, Kudos, KudosRecipient, OrgUnit, Suggestion,
                              Survey, SurveyAnswer, SurveyQuestion, SurveyResponse)

from . import serializers as ser
from .filters import SuggestionFilter
from .audience import (Placement, accounts_of, audience_members, audience_q,  # noqa: F401
                       audience_target_exists, current_assignments, is_hr, placement_of)
from . import vibes
from .pulse import snap_to_weekday
from .surveys import (add_ad, check_answers, days_between, is_open, iso, members_of, new_survey_key_version,
                      notify_opened, participants, pulse_weekday_of, question_issues, questions_of, raise_issues,
                      record_participation, respondent_key, survey_results)

REACTIONS = ser.REACTIONS
TARGET_TYPES = ser.TARGET_TYPES
SUGGESTION_CATEGORIES = ser.SUGGESTION_CATEGORIES
SUGGESTION_STATUSES = ser.SUGGESTION_STATUSES

AudienceKind = Announcement.AudienceKind
Target = EngageReaction.TargetType


def npt_today() -> str:
    return _npt_today().isoformat()


def _s(v: Any) -> str | None:
    return None if v is None else str(v)


def _notify(**kw) -> None:
    from empora.notifications.service import notify
    notify(**kw)


def _feature_on(company_id: str, key: str) -> bool:
    from empora.features.service import feature_on
    return feature_on(company_id, key)


def _before(v: datetime | None) -> datetime:
    return v or _now() + timedelta(seconds=60)


def bs_month_of(ad: str) -> dict:
    """BS month that contains an AD date, as AD bounds."""
    b = ad_to_bs(ad)
    m = bs_month_bounds(b.year, b.month)
    return {'year': b.year, 'month': b.month, 'startAd': m['startAd'], 'endAd': m['endAd']}


def _nepal_days(start: str, end: str) -> Q:
    """created_at falls on a Nepal date from `start` to `end` (inclusive), as a range of instants."""
    lo = datetime.combine(date.fromisoformat(start), dtime(), NPT)
    hi = datetime.combine(date.fromisoformat(end) + timedelta(days=1), dtime(), NPT)
    return Q(created_at__gte=lo, created_at__lt=hi)


# ---------------------------------------------------------------- company values

DEFAULT_VALUES = [
    ('Ownership', 'Took responsibility and saw it through', '🎯'),
    ('Teamwork', 'Made the people around them better', '🤝'),
    ('Customer first', 'Went the extra mile for a customer', '💚'),
    ('Innovation', 'Found a better way to do it', '💡'),
    ('Integrity', 'Did the right thing, even when it was hard', '🛡️'),
]


def ensure_default_values(company_id: str) -> None:
    """Companies set up after the migration get the same starter values the first time anyone opens the kudos form."""
    if EngageValue.objects.for_company(company_id).exists():
        return
    EngageValue.objects.bulk_create(
        [EngageValue(company_id=company_id, name=name, description=description, emoji=emoji, sort_order=i + 1)
         for i, (name, description, emoji) in enumerate(DEFAULT_VALUES)], ignore_conflicts=True)


# ---------------------------------------------------------------- celebrations

# The BS month-day helpers live in empora/core/bsdate.py, shared with the HR birthdays report.
_bs_of = bs_month_day
_label_of = bs_day_label


def celebrations(company_id: str, today: str, days: int) -> list[dict]:
    """
    Birthdays (only people who chose to show theirs), work anniversaries and new joiners from today for `days` days.
    Birthdays and anniversaries follow the Bikram Sambat calendar: the same BS month and day each year.
    """
    emps = (Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
            .filter(Q(dob__isnull=False) | Q(join_date__isnull=False))
            .values('id', 'name_en', 'designation', 'dob', 'join_date', show_birthday=F('engage_pref__show_birthday')))
    t = date.fromisoformat(today)
    window: dict[str, tuple[str, int, int]] = {}
    for i in range(days):
        ad = (t + timedelta(days=i)).isoformat()
        b, md = _bs_of(ad)
        if b and md not in window:
            window[md] = (ad, i, b.year)
    out = []
    for e in emps:
        eid = str(e['id'])
        base = {'employeeId': eid, 'name': e['name_en'], 'designation': e['designation']}
        if e['dob'] and e['show_birthday']:
            b, md = _bs_of(e['dob'])
            hit = window.get(md) if b else None
            if hit:
                out.append({'kind': 'birthday', 'targetId': f'birthday:{eid}:{hit[2]}', **base, 'date': hit[0],
                            'bsLabel': _label_of(hit[0]), 'years': None, 'daysAway': hit[1]})
        if e['join_date']:
            b, md = _bs_of(e['join_date'])
            hit = window.get(md) if b else None
            if b and hit and hit[2] > b.year:
                out.append({'kind': 'anniversary', 'targetId': f'anniversary:{eid}:{hit[2]}', **base, 'date': hit[0],
                            'bsLabel': _label_of(hit[0]), 'years': hit[2] - b.year, 'daysAway': hit[1]})
            ago = (t - e['join_date']).days
            if 0 <= ago <= 14:
                jd = e['join_date'].isoformat()
                out.append({'kind': 'joined', 'targetId': f'joined:{eid}', **base, 'date': jd, 'bsLabel': _label_of(jd),
                            'years': None, 'daysAway': -ago})
    return sorted(out, key=lambda c: (c['daysAway'], collate_key(c['name'])))


_CELEBRATION_ID = re.compile(r'^(birthday|anniversary|joined):([0-9a-f-]{36})(?::(\d{4}))?$')


def celebration_target_ok(company_id: str, target_id: str) -> bool:
    """A celebration target id refers to an employee of the company (and, for birthdays, one who shows it). An id
    that is not a uuid is refused with 400 'invalid value format', as the database refused it in TS."""
    m = _CELEBRATION_ID.match(target_id)
    if not m:
        return False
    r = (Employee.objects.for_company(company_id).filter(pk=as_uuid(m[2]))
         .values(show=F('engage_pref__show_birthday')).first())
    if not r:
        return False
    return m[1] != 'birthday' or r['show'] is True


# ---------------------------------------------------------------- reactions and comments (shared)

def reaction_summary(company_id: str, user_id: str, type_: str, ids: list[str]) -> tuple[dict, dict, dict]:
    counts: dict[str, dict] = {}
    mine: dict[str, list] = {}
    comments: dict[str, int] = {}
    if not ids:
        return counts, mine, comments
    for x in (EngageReaction.objects.for_company(company_id).filter(target_type=type_, target_id__in=list(ids))
              .values('target_id', 'emoji')
              .annotate(n=Count('*'), mine=Count('user_id', filter=Q(user_id=user_id)), first=Min('created_at'))
              .order_by('first')):
        counts.setdefault(x['target_id'], {})[x['emoji']] = x['n']
        if x['mine']:
            mine.setdefault(x['target_id'], []).append(x['emoji'])
    for x in (EngageComment.objects.for_company(company_id)
              .filter(target_type=type_, target_id__in=list(ids), deleted_at__isnull=True)
              .values('target_id').annotate(n=Count('id')).order_by()):
        comments[x['target_id']] = x['n']
    return counts, mine, comments


def _visible_announcements(user: AuthUser, *, every: bool = False):
    """Announcements of the active company this user may see: HR (or `every`) all of them, others their own and the
    ones whose audience includes them."""
    qs = Announcement.objects.for_company(company_id_of(user)).filter(deleted_at__isnull=True)
    if every:
        return qs
    # A draft or an unpublished notice reaches nobody but its author (EV-12).
    return qs.filter(Q(author_id=user.id)
                     | (audience_q(placement_of(user.employee_id), True, many=True) & Q(status=Announcement.Status.PUBLISHED)))


def visible_announcement(user: AuthUser, id_: str) -> Announcement | None:
    return _visible_announcements(user, every=is_hr(user)).filter(pk=id_).first()


def can_see_target(user: AuthUser, type_: str, id_: str) -> bool:
    """May this user see (and so react to or comment on) the target?"""
    company = company_id_of(user)
    if type_ == Target.CELEBRATION:
        return celebration_target_ok(company, id_)
    if not re.fullmatch(r'[0-9a-f-]{36}', id_):
        return False
    pk = as_uuid(id_)
    if type_ == Target.KUDOS:
        return vibes.published(company).filter(pk=pk).exists()
    return visible_announcement(user, pk) is not None


def react(user: AuthUser, body: dict) -> dict:
    b = validate(ser.ReactIn, body)
    company = company_id_of(user)
    if not can_see_target(user, b['targetType'], b['targetId']):
        raise NotFoundError('not found')
    key = {'target_type': b['targetType'], 'target_id': b['targetId'], 'user_id': user.id, 'emoji': b['emoji']}
    with transaction.atomic():
        deleted, _ = EngageReaction.objects.for_company(company).filter(**key).delete()
        if not deleted:
            EngageReaction.objects.bulk_create([EngageReaction(company_id=company, **key)], ignore_conflicts=True)
    counts, mine, comments = reaction_summary(company, user.id, b['targetType'], [b['targetId']])
    return {'reacted': not deleted, 'reactions': counts.get(b['targetId'], {}), 'mine': mine.get(b['targetId'], []),
            'comments': comments.get(b['targetId'], 0)}


def list_comments(user: AuthUser, query: dict) -> list[dict]:
    q = validate(ser.TargetIn, query)
    company = company_id_of(user)
    if not can_see_target(user, q['targetType'], q['targetId']):
        raise NotFoundError('not found')
    out = (EngageComment.objects.for_company(company)
           .filter(target_type=q['targetType'], target_id=q['targetId'], deleted_at__isnull=True)
           .order_by('created_at', 'id')
           .values('id', 'body', 'created_at', 'user_id', name=Coalesce('user__employee__name_en', 'user__name')))[:200]
    hr = is_hr(user)
    return [{'id': str(x['id']), 'body': x['body'], 'createdAt': x['created_at'], 'name': x['name'],
             'canDelete': str(x['user_id']) == user.id or hr} for x in out]


def add_comment(user: AuthUser, body: dict) -> dict:
    b = validate(ser.CommentIn, body)
    company = company_id_of(user)
    if not can_see_target(user, b['targetType'], b['targetId']):
        raise NotFoundError('not found')
    with transaction.atomic():
        c = EngageComment.objects.create(company_id=company, target_type=b['targetType'], target_id=b['targetId'],
                                         user_id=user.id, body=b['body'])
        # Tell the people a kudos or celebration is about that someone wrote to them.
        recipients: list[str] = []
        if b['targetType'] == Target.KUDOS:
            people = KudosRecipient.objects.filter(kudos_id=b['targetId']).values_list('employee_id', flat=True)
            recipients = list(accounts_of(people).values())
            recipients += [str(g) for g in Kudos.objects.filter(pk=b['targetId']).values_list('giver_id', flat=True)]
        elif b['targetType'] == Target.CELEBRATION:
            recipients = list(accounts_of([b['targetId'].split(':')[1]]).values())
        for uid in dict.fromkeys(recipients):
            if uid == user.id:
                continue
            _notify(company_id=company, user_id=uid, template='engage.comment',
                    title='Someone sent you a wish' if b['targetType'] == Target.CELEBRATION else 'New comment on kudos',
                    body=f"{user.name}: {b['body'][:140]}", payload={'targetType': b['targetType'], 'targetId': b['targetId']})
    return {'id': str(c.id), 'targetType': b['targetType'], 'targetId': b['targetId']}


def delete_comment(user: AuthUser, id_: str) -> dict:
    id_ = parse_uuid(id_)
    c = EngageComment.objects.for_company(company_id_of(user)).filter(pk=id_, deleted_at__isnull=True).first()
    if not c:
        raise NotFoundError('comment not found')
    if str(c.user_id) != user.id and not is_hr(user):
        raise ForbiddenError('you can only remove your own comments')
    with transaction.atomic():
        EngageComment.objects.filter(pk=id_).update(deleted_at=Now())
        if str(c.user_id) != user.id:
            audit('delete', 'engage_comment', actor_id=user.id, row_id=id_)
    return {'ok': True, 'targetType': c.target_type, 'targetId': c.target_id}


# ---------------------------------------------------------------- announcements

def announcements_for(user: AuthUser, *, before: datetime | None = None, limit: int = 20, pinned_only: bool = False,
                      include_expired: bool = False, filters: dict | None = None) -> list[dict]:
    company = company_id_of(user)
    qs = _visible_announcements(user, every=include_expired).filter(created_at__lt=before or _before(None))
    if not include_expired:
        # The feed: published notices only, the author's drafts included in nobody's feed.
        qs = qs.filter(Q(expires_on__isnull=True) | Q(expires_on__gte=_npt_today()), status=Announcement.Status.PUBLISHED)
    f = filters or {}
    if f.get('status'):
        qs = qs.filter(status=f['status'])
    if f.get('audience'):
        qs = qs.filter(audience_kind=f['audience'])
    if f.get('from'):
        qs = qs.filter(created_at__date__gte=f['from'])
    if f.get('to'):
        qs = qs.filter(created_at__date__lte=f['to'])
    if f.get('q'):
        qs = qs.filter(Q(title__icontains=f['q']) | Q(body__icontains=f['q']))
    if pinned_only:
        qs = qs.filter(pinned=True)
    audience_name = Case(
        When(audience_kind=AudienceKind.BRANCH,
             then=Subquery(Branch.objects.filter(pk=OuterRef('audience_id')).values('name_en')[:1])),
        When(audience_kind=AudienceKind.DEPARTMENT,
             then=Subquery(OrgUnit.objects.filter(pk=OuterRef('audience_id')).values('name_en')[:1])),
        default=Value(None), output_field=TextField())
    out = list(qs.annotate(author_name=Coalesce('author_employee__name_en', 'author__name'),
                           acked=Exists(AnnouncementAck.objects.filter(announcement=OuterRef('pk'), user_id=user.id)),
                           audience_name=audience_name)
               .order_by('-created_at', '-id')[:limit])
    ids = [str(a.id) for a in out]
    counts, mine, comments = reaction_summary(company, user.id, Target.ANNOUNCEMENT, ids)
    hr = is_hr(user)
    items = []
    for a in out:
        aid = str(a.id)
        kind = a.audience_kind
        label = ('Everyone' if kind == AudienceKind.ALL else f"{a.author_name}'s team" if kind == AudienceKind.REPORTS
                 else _audience_label(company, kind, a.audience_ids) if len(a.audience_ids) > 1 or not a.audience_name
                 else a.audience_name)
        items.append({
            'type': 'announcement', 'id': aid, 'createdAt': a.created_at, 'title': a.title, 'body': a.body,
            'authorName': a.author_name, 'audienceKind': kind, 'audienceId': _s(a.audience_id), 'audienceLabel': label,
            'pinned': a.pinned, 'requiresAck': a.requires_ack, 'acked': a.acked, 'expiresOn': iso(a.expires_on),
            'popup': a.popup, 'popupUntil': iso(a.popup_until),
            'reactions': counts.get(aid, {}), 'mine': mine.get(aid, []), 'comments': comments.get(aid, 0),
            'canEdit': str(a.author_id) == user.id or hr,
            'status': a.status, 'publishedAt': a.published_at, 'channels': list(a.channels), 'fileId': _s(a.file_id),
            'audienceIds': [str(x) for x in a.audience_ids],
            'popupImageWebId': _s(a.popup_image_web_id), 'popupImageMobileId': _s(a.popup_image_mobile_id),
        })
    return items


_AUDIENCE_NOUN = {'branch': ('branch', 'branches'), 'department': ('department', 'departments'),
                  'user_group': ('user group', 'user groups'), 'level': ('level', 'levels'),
                  'employees': ('employee', 'employees')}


def _audience_label(company: str, kind: str, ids) -> str:
    """The names of a notice's targets ("Head Office, Biratnagar"), or how many there are when more than three."""
    from empora.db.models import JobLevel, UserGroup
    ids = [str(x) for x in ids or ()]
    one, many = _AUDIENCE_NOUN.get(kind, ('item', 'items'))
    if not ids:
        return '—'
    if len(ids) > 3:
        return f'{len(ids)} {many}'
    model, col = {'branch': (Branch, 'name_en'), 'department': (OrgUnit, 'name_en'), 'user_group': (UserGroup, 'name'),
                  'level': (JobLevel, 'name_en'), 'employees': (Employee, 'name_en')}.get(kind, (None, None))
    if model is None:
        return f'{len(ids)} {one if len(ids) == 1 else many}'
    names = sorted(model.objects.for_company(company).filter(pk__in=ids).values_list(col, flat=True), key=collate_key)
    return ', '.join(names) or '—'


def list_announcements(user: AuthUser, query: dict | None = None) -> list[dict]:
    q = validate(ser.AnnouncementQuery, query or {})
    # HR may list every announcement (including expired ones and other teams') to manage them.
    every = q.get('all') == '1' and is_hr(user)
    return announcements_for(user, before=_before(q.get('before')), limit=q['limit'], include_expired=every,
                             filters=q if every else None)


def post_announcement(user: AuthUser, body: dict) -> dict:
    b = plain(validate(ser.AnnouncementIn, body))
    company = company_id_of(user)
    hr = is_hr(user)
    if not has_role(user, 'hr', 'manager'):
        raise ForbiddenError('only HR and managers post announcements')
    if not hr and b['audienceKind'] != AudienceKind.REPORTS:
        raise ForbiddenError('managers post announcements to their own team')
    if b['audienceKind'] == AudienceKind.REPORTS and not user.employee_id:
        raise BadRequestError('this account has no team')
    if not hr and (b['status'] == 'draft' or b['channels'] or b.get('fileId')):
        raise ForbiddenError('only HR saves drafts, chooses mediums or attaches files')
    ids = _audience_ids(b['audienceKind'], b.get('audienceId'), b['audienceIds'])
    if not audience_target_exists(company, b['audienceKind'], b.get('audienceId'), ids):
        raise BadRequestError(_PICK.get(b['audienceKind'], 'pick the branch or department this is for'))
    if b.get('expiresOn') and b['expiresOn'] < npt_today():
        raise BadRequestError('the end date has already passed')
    popup = b['popup'] and hr
    publish = b['status'] == Announcement.Status.PUBLISHED
    with transaction.atomic():
        a = Announcement.objects.create(
            company_id=company, author_id=user.id, author_employee_id=user.employee_id, title=b['title'], body=b['body'],
            audience_kind=b['audienceKind'], audience_id=ids[0] if ids else None, audience_ids=ids,
            pinned=b['pinned'] and hr, requires_ack=b['requiresAck'], expires_on=b.get('expiresOn'), popup=popup,
            popup_until=b.get('popupUntil') if popup else None, status=b['status'],
            published_at=Now() if publish else None, channels=sorted(set(b['channels'])))
        aid = str(a.id)
        if b.get('fileId'):
            _attach_notice_file(company, user, aid, b['fileId'])
        if popup:
            _attach_popup_images(company, user, aid, b)
        audit('create', 'announcement', actor_id=user.id, row_id=aid,
              after={'title': b['title'], 'audience': b['audienceKind'], 'status': b['status']})
        # Only publishing tells the audience; a draft is saved quietly.
        notified = _tell_audience(Announcement.objects.for_company(company).get(pk=aid), user) if publish else 0
    return {'id': aid, 'notified': notified, 'status': b['status']}


# A branch or department keeps the earlier wording; the kinds added for EV-12 name themselves.
_PICK = {'user_group': 'pick the user groups this is for', 'level': 'pick the levels this is for',
         'employees': 'pick the employees this is for'}


def _audience_ids(kind: str, one, many) -> list[str]:
    """The targets of a notice: none for everyone and a team; else the ids picked (or the one id, as before)."""
    if kind in (AudienceKind.ALL, AudienceKind.REPORTS):
        return []
    return list(dict.fromkeys(str(x) for x in (many or ([one] if one else []))))


_POPUP_IMAGES = {'popupImageWebId': 'popup_image_web_id', 'popupImageMobileId': 'popup_image_mobile_id'}


def _attach_popup_images(company: str, user: AuthUser, aid: str, b: dict, current: dict | None = None) -> dict:
    """The pop-up's images (EV-19): a new upload is attached to the notice; returns the columns to set."""
    from empora.files.store import attach_file
    sets = {}
    for key, column in _POPUP_IMAGES.items():
        if key not in b:
            continue
        new = str(b[key]) if b[key] else None
        if new and new != str((current or {}).get(column) or ''):
            attach_file(company_id=company, file_id=new, user_id=user.id, purpose='notice_image',
                        attached_to=f'announcement:{aid}')
        sets[column] = new
    if sets and current is None:
        Announcement.objects.for_company(company).filter(pk=aid).update(**sets)
    return sets


def _attach_notice_file(company: str, user: AuthUser, aid: str, file_id: str) -> None:
    from empora.files.store import attach_file
    attach_file(company_id=company, file_id=str(file_id), user_id=user.id, purpose='notice_attachment',
                attached_to=f'announcement:{aid}')
    Announcement.objects.for_company(company).filter(pk=aid).update(file_id=file_id)


def _tell_audience(a: Announcement, actor: AuthUser) -> int:
    """Tell a notice's audience that it is published: an in-app notification each, and the mediums chosen (queued
    for the worker: office e-mail, SMS, push). The personal-e-mail medium queues an e-mail to each person's personal
    address, accounts or not. Called only by an explicit publish (EV-12)."""
    from empora.db.models import NotificationOutbox
    company = str(a.company_id)
    members = audience_members(company, a.audience_kind, _s(a.audience_id), _s(a.author_employee_id), a.audience_ids)
    extra = tuple(c for c in a.channels if c in ('email', 'sms', 'push'))
    personal = ({} if 'personal_email' not in a.channels else
                {str(e): m for e, m in Employee.objects.for_company(company)
                 .filter(pk__in=[m['employee_id'] for m in members]).exclude(personal_email__isnull=True)
                 .exclude(personal_email='').values_list('id', 'personal_email')})
    title = f'Please read: {a.title}' if a.requires_ack else a.title
    body, payload, n = a.body[:200], {'announcementId': str(a.id)}, 0
    for m in members:
        if m['user_id'] == actor.id:
            continue
        if m['user_id']:
            _notify(company_id=company, user_id=m['user_id'], employee_id=m['employee_id'], template='engage.announcement',
                    title=title, body=body, payload=payload, channels=extra)
            n += 1
        if personal.get(m['employee_id']):
            NotificationOutbox.objects.create(
                company_id=company, user_id=m['user_id'], employee_id=m['employee_id'], channel='email',
                template='engage.announcement', title=title, body=body, payload=payload, status='queued',
                to_email=personal[m['employee_id']])
    return n


def _manageable(user: AuthUser, id_: str) -> Announcement:
    a = visible_announcement(user, parse_uuid(id_))
    if not a:
        raise NotFoundError('announcement not found')
    if str(a.author_id) != user.id and not is_hr(user):
        raise ForbiddenError('only the author or HR can manage this notice')
    return a


def publish_announcement(user: AuthUser, id_: str) -> dict:
    """Publish a draft or an unpublished notice: it reaches its audience, who are told now (EV-12)."""
    a = _manageable(user, id_)
    if a.status == Announcement.Status.PUBLISHED:
        raise ConflictError('this notice is already published')
    if a.expires_on and str(a.expires_on) < npt_today():
        raise BadRequestError('the end date has already passed: change it first')
    with transaction.atomic():
        Announcement.objects.for_company(a.company_id).filter(pk=a.pk).update(
            status=Announcement.Status.PUBLISHED, published_at=Now(), updated_at=Now())
        a.refresh_from_db()
        audit('publish', 'announcement', actor_id=user.id, row_id=str(a.pk), after={'title': a.title})
        notified = _tell_audience(a, user)
    return {'ok': True, 'notified': notified}


def unpublish_announcement(user: AuthUser, id_: str) -> dict:
    """Take a notice down: it leaves the feed and the sign-in pop-ups; nobody is told."""
    a = _manageable(user, id_)
    if a.status != Announcement.Status.PUBLISHED:
        raise ConflictError('this notice is not published')
    with transaction.atomic():
        Announcement.objects.for_company(a.company_id).filter(pk=a.pk).update(
            status=Announcement.Status.UNPUBLISHED, updated_at=Now())
        audit('unpublish', 'announcement', actor_id=user.id, row_id=str(a.pk), before={'title': a.title})
    return {'ok': True}


def copy_announcement(user: AuthUser, id_: str) -> dict:
    """A new draft with the same subject, text, audience, mediums and attachment (Rigo's Copy)."""
    a = _manageable(user, id_)
    keep_end = a.expires_on if a.expires_on and str(a.expires_on) >= npt_today() else None
    with transaction.atomic():
        c = Announcement.objects.create(
            company_id=a.company_id, author_id=user.id, author_employee_id=user.employee_id, title=a.title, body=a.body,
            audience_kind=a.audience_kind, audience_id=a.audience_id, audience_ids=a.audience_ids, pinned=a.pinned,
            requires_ack=a.requires_ack, expires_on=keep_end, popup=a.popup, popup_until=None,
            status=Announcement.Status.DRAFT, channels=a.channels, file_id=a.file_id,
            popup_image_web_id=a.popup_image_web_id, popup_image_mobile_id=a.popup_image_mobile_id)
        audit('create', 'announcement', actor_id=user.id, row_id=str(c.pk), after={'title': a.title, 'copyOf': str(a.pk)})
    return {'id': str(c.pk), 'status': 'draft'}


def announcement_file(user: AuthUser, id_: str) -> dict:
    """A notice's attachment, to anyone the notice reaches."""
    from empora.files.store import read_file
    a = visible_announcement(user, parse_uuid(id_))
    if not a or not a.file_id:
        raise NotFoundError('file not found')
    return read_file(str(a.company_id), str(a.file_id))


def popup_image(user: AuthUser, id_: str, size: str) -> dict:
    """A pop-up's image (size 'web' or 'mobile'), to anyone the notice reaches; the other size when only one was
    given."""
    from empora.files.store import read_file
    a = visible_announcement(user, parse_uuid(id_))
    if not a or size not in ('web', 'mobile'):
        raise NotFoundError('image not found')
    first, second = ((a.popup_image_web_id, a.popup_image_mobile_id) if size == 'web'
                     else (a.popup_image_mobile_id, a.popup_image_web_id))
    file_id = first or second
    if not file_id:
        raise NotFoundError('image not found')
    return read_file(str(a.company_id), str(file_id))


def edit_announcement(user: AuthUser, id_: str, body: dict) -> dict:
    id_ = parse_uuid(id_)
    b = validate(ser.AnnouncementPatchIn, body)
    a = visible_announcement(user, id_)
    if not a:
        raise NotFoundError('announcement not found')
    hr = is_hr(user)
    if str(a.author_id) != user.id and not hr:
        raise ForbiddenError('only the author or HR can edit this')
    changes: dict[str, Any] = {'updated_at': Now()}
    for key, column in (('title', 'title'), ('body', 'body'), ('requiresAck', 'requires_ack'), ('expiresOn', 'expires_on')):
        if key in b:
            changes[column] = b[key]
    # The audience, mediums and attachment (HR's, EV-12). Changing them tells nobody: only publishing does.
    if any(k in b for k in ('audienceKind', 'audienceIds', 'channels', 'fileId')) and not hr:
        raise ForbiddenError('only HR changes the audience, mediums or attachment')
    if 'audienceKind' in b or 'audienceIds' in b:
        kind = b.get('audienceKind', a.audience_kind)
        if kind == AudienceKind.REPORTS:
            raise BadRequestError('a notice for a team is posted by its manager')
        ids = _audience_ids(kind, None, b.get('audienceIds', a.audience_ids))
        if not audience_target_exists(str(a.company_id), kind, None, ids):
            raise BadRequestError(_PICK.get(kind, 'pick the branch or department this is for'))
        changes.update(audience_kind=kind, audience_ids=ids, audience_id=ids[0] if ids else None)
    if 'channels' in b:
        changes['channels'] = sorted(set(b['channels']))
    if 'fileId' in b and str(b['fileId'] or '') != str(a.file_id or ''):
        if b['fileId']:
            _attach_notice_file(str(a.company_id), user, str(a.pk), b['fileId'])
        changes['file_id'] = b['fileId']
    # Pinning and pop-ups are HR's: a manager's true is stored as false.
    if 'pinned' in b:
        changes['pinned'] = b['pinned'] and hr
    if 'popup' in b:
        changes['popup'] = b['popup'] and hr
    if 'popupUntil' in b and hr:
        changes['popup_until'] = b['popupUntil']
    if any(k in b for k in _POPUP_IMAGES) and not hr:
        raise ForbiddenError('only HR adds pop-up images')
    with transaction.atomic():
        if any(k in b for k in _POPUP_IMAGES):
            changes.update(_attach_popup_images(str(a.company_id), user, str(a.pk), b,
                                                {'popup_image_web_id': a.popup_image_web_id,
                                                 'popup_image_mobile_id': a.popup_image_mobile_id}))
        Announcement.objects.filter(pk=id_).update(**changes)
        audit('update', 'announcement', actor_id=user.id, row_id=id_, before={'title': a.title}, after=b)
    return {'ok': True}


def delete_announcement(user: AuthUser, id_: str) -> dict:
    id_ = parse_uuid(id_)
    a = visible_announcement(user, id_)
    if not a:
        raise NotFoundError('announcement not found')
    if str(a.author_id) != user.id and not is_hr(user):
        raise ForbiddenError('only the author or HR can remove this')
    with transaction.atomic():
        Announcement.objects.filter(pk=id_).update(deleted_at=Now())
        audit('delete', 'announcement', actor_id=user.id, row_id=id_, before={'title': a.title})
    return {'ok': True}


def ack_announcement(user: AuthUser, id_: str) -> dict:
    id_ = parse_uuid(id_)
    a = visible_announcement(user, id_)
    if not a:
        raise NotFoundError('announcement not found')
    if not a.requires_ack:
        raise BadRequestError('this announcement does not ask for confirmation')
    AnnouncementAck.objects.bulk_create([AnnouncementAck(announcement_id=id_, user_id=user.id)], ignore_conflicts=True)
    return {'ok': True}


def announcement_acks(user: AuthUser, id_: str) -> dict:
    """Who has and has not confirmed reading, for the author and HR."""
    id_ = parse_uuid(id_)
    company = company_id_of(user)
    a = visible_announcement(user, id_)
    if not a:
        raise NotFoundError('announcement not found')
    if str(a.author_id) != user.id and not is_hr(user):
        raise ForbiddenError('only the author or HR can see confirmations')
    members = audience_members(company, a.audience_kind, _s(a.audience_id), _s(a.author_employee_id), a.audience_ids)
    ack_by = {str(u): at for u, at in AnnouncementAck.objects.filter(announcement_id=id_).values_list('user_id', 'acked_at')}
    names = {str(n['id']): n for n in Employee.objects.for_company(company)
             .filter(pk__in=[m['employee_id'] for m in members]).values('id', 'name_en', 'emp_code')}
    author = str(a.author_id)
    people = [{'employeeId': m['employee_id'], 'name': (names.get(m['employee_id']) or {}).get('name_en') or '',
               'empCode': (names.get(m['employee_id']) or {}).get('emp_code') or '', 'ackedAt': ack_by.get(m['user_id'])}
              for m in members if m['user_id'] and m['user_id'] != author]
    people.sort(key=lambda p: (p['ackedAt'] is not None, collate_key(p['name'])))
    return {'audience': len(people), 'acked': sum(1 for p in people if p['ackedAt']), 'people': people,
            'title': a.title}


# ---------------------------------------------------------------- company values and settings

def _kudos_limit(company_id: str) -> int | None:
    return EngageSetting.objects.for_company(company_id).values_list('kudos_monthly_limit', flat=True).first()


def named_suggestions_on(company_id: str) -> bool:
    """Whether employees may send a suggestion with their name (EV-23); off unless HR switched it on."""
    return bool(EngageSetting.objects.for_company(company_id).values_list('named_suggestions', flat=True).first())


def list_values(user: AuthUser) -> dict:
    company = company_id_of(user)
    ensure_default_values(company)
    vals = list(EngageValue.objects.for_company(company).order_by('sort_order', 'name')
                .values('id', 'name', 'description', 'emoji', 'active', sortOrder=F('sort_order')))
    for v in vals:
        v['id'] = str(v['id'])
    s = EngageSetting.objects.for_company(company).values('review_custom_kudos', 'kudos_presets').first() or {}
    return {'values': vals, 'kudosMonthlyLimit': _kudos_limit(company), 'namedSuggestions': named_suggestions_on(company),
            'pulseWeekday': pulse_weekday_of(company), 'reviewCustomKudos': bool(s.get('review_custom_kudos')),
            'kudosPresets': list(s.get('kudos_presets') or [])}


def _require_hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def create_value(user: AuthUser, body: dict) -> dict:
    _require_hr(user)
    b = validate(ser.ValueIn, body)
    company = company_id_of(user)
    with transaction.atomic():
        v = EngageValue.objects.create(company_id=company, name=b['name'], description=b.get('description'),
                                       emoji=b['emoji'], active=b['active'], sort_order=b['sortOrder'])
        audit('create', 'engage_value', actor_id=user.id, row_id=str(v.id), after=b)
    return {'id': str(v.id)}


def update_value(user: AuthUser, id_: str, body: dict) -> dict:
    _require_hr(user)
    id_ = parse_uuid(id_)
    b = validate(ser.ValuePatchIn, body)
    qs = EngageValue.objects.for_company(company_id_of(user)).filter(pk=id_)
    changes = {column: b[key] for key, column in (('name', 'name'), ('description', 'description'), ('emoji', 'emoji'),
                                                  ('active', 'active'), ('sortOrder', 'sort_order')) if key in b}
    with transaction.atomic():
        if not (qs.update(**changes) if changes else qs.exists()):
            raise NotFoundError('value not found')
        audit('update', 'engage_value', actor_id=user.id, row_id=id_, after=b)
    return {'ok': True}


def save_settings(user: AuthUser, body: dict) -> dict:
    """Saves the settings sent; one left out keeps its value."""
    _require_hr(user)
    b = validate(ser.SettingsIn, body)
    company = company_id_of(user)
    cols = {col: b[key] for key, col in (('kudosMonthlyLimit', 'kudos_monthly_limit'), ('namedSuggestions', 'named_suggestions'),
                                         ('pulseWeekday', 'pulse_weekday'), ('reviewCustomKudos', 'review_custom_kudos'),
                                         ('kudosPresets', 'kudos_presets')) if key in b}
    if 'kudos_presets' in cols:
        cols['kudos_presets'] = list(dict.fromkeys(p.strip() for p in cols['kudos_presets'] if p.strip()))
    if not cols:
        raise BadRequestError('nothing to save')
    with transaction.atomic():
        EngageSetting.objects.bulk_create(
            [EngageSetting(company_id=company, **cols)],
            update_conflicts=True, unique_fields=['company'], update_fields=[*cols, 'updated_at'])
        audit('update', 'engage_setting', actor_id=user.id, row_id=company, after=b)
    return {'ok': True}


# ---------------------------------------------------------------- kudos

def colleagues(user: AuthUser) -> list[dict]:
    """Colleagues to pick from when giving kudos: name, code and designation only."""
    out = list(Employee.objects.for_company(company_id_of(user)).filter(status=Employee.Status.ACTIVE)
               .order_by('name_en').values('id', 'designation', name=F('name_en'), empCode=F('emp_code')))
    for c in out:
        c['id'] = str(c['id'])
    return out


def _kudos_filters(user: AuthUser, qs, f: dict):
    """Appreciation Feeds (EV-22): published kudos and my own pending ones; HR's filters; 'pending' for HR only."""
    mine = KudosRecipient.objects.for_company(company_id_of(user))
    if f.get('status') == 'pending':
        if not is_hr(user):
            raise ForbiddenError('requires role hr')
        qs = qs.filter(status=Kudos.Status.PENDING)
    else:
        qs = qs.filter(Q(status=Kudos.Status.PUBLISHED) | Q(giver_id=user.id))
    if f.get('from'):
        qs = qs.filter(_nepal_days(f['from'], f.get('to') or '9999-12-30'))
    elif f.get('to'):
        qs = qs.filter(_nepal_days('1900-01-01', f['to']))
    if f.get('valueId'):
        qs = qs.filter(value_id=f['valueId'])
    if f.get('senderId'):
        qs = qs.filter(giver_employee_id=f['senderId'])
    if f.get('receiverId'):
        qs = qs.filter(Exists(mine.filter(kudos=OuterRef('pk'), employee_id=f['receiverId'])))
    here = vibes._sitting(f)
    if here is not None:
        qs = qs.filter(Exists(mine.filter(kudos=OuterRef('pk'), employee_id__in=here)))
    return qs


def kudos_items(user: AuthUser, *, before: datetime, limit: int, employee_id: str | None = None,
                filters: dict | None = None) -> list[dict]:
    company = company_id_of(user)
    qs = _kudos_filters(user, Kudos.objects.for_company(company).filter(deleted_at__isnull=True, created_at__lt=before),
                        filters or {})
    if employee_id:
        qs = qs.filter(Q(giver_employee_id=employee_id)
                       | Exists(KudosRecipient.objects.filter(kudos=OuterRef('pk'), employee_id=employee_id)))
    out = list(qs.select_related('giver_employee', 'value')
               .prefetch_related(Prefetch('kudos_recipients', to_attr='people',
                                          queryset=KudosRecipient.objects.select_related('employee').order_by('employee__name_en')))
               .order_by('-created_at', '-id')[:limit])
    ids = [str(k.id) for k in out]
    counts, mine, comments = reaction_summary(company, user.id, Target.KUDOS, ids)
    hr = is_hr(user)
    return [{
        **({'pending': True} if k.status == Kudos.Status.PENDING else {}),
        'type': 'kudos', 'id': str(k.id), 'createdAt': k.created_at, 'message': k.message,
        'giver': {'employeeId': str(k.giver_employee_id), 'name': k.giver_employee.name_en,
                  'designation': k.giver_employee.designation},
        'recipients': [{'employeeId': str(r.employee_id), 'name': r.employee.name_en, 'designation': r.employee.designation}
                       for r in k.people],
        'value': {'id': str(k.value_id), 'name': k.value.name, 'emoji': k.value.emoji} if k.value_id else None,
        'reactions': counts.get(str(k.id), {}), 'mine': mine.get(str(k.id), []), 'comments': comments.get(str(k.id), 0),
        'canDelete': str(k.giver_id) == user.id or hr,
    } for k in out]


def list_kudos(user: AuthUser, query: dict | None = None) -> list[dict]:
    q = plain(validate(ser.KudosQuery, query or {}))
    return kudos_items(user, before=_before(q.get('before')), limit=q['limit'], employee_id=q.get('employeeId'), filters=q)


def give_kudos(user: AuthUser, body: dict) -> dict:
    b = plain(validate(ser.KudosIn, body))
    company = company_id_of(user)
    giver = user.employee_id
    if not giver:
        raise ForbiddenError('only employees can give kudos')
    recipients = list(dict.fromkeys(b['recipientIds']))
    if giver in recipients:
        raise BadRequestError('You cannot give kudos to yourself.')
    found = Employee.objects.for_company(company).filter(pk__in=recipients, status=Employee.Status.ACTIVE).count()
    if found != len(recipients):
        raise BadRequestError('Pick colleagues from your company.')
    if b.get('valueId') and not EngageValue.objects.for_company(company).filter(pk=b['valueId'], active=True).exists():
        raise BadRequestError('Pick one of the company values.')
    with transaction.atomic():
        # Serialise per giver (a row lock on their employee record) so two quick clicks cannot both pass the limit.
        Employee.objects.select_for_update(no_key=True).filter(pk=giver).first()
        limit = _kudos_limit(company)
        if limit:
            m = bs_month_of(npt_today())
            used = (Kudos.objects.filter(giver_employee_id=giver, deleted_at__isnull=True)
                    .filter(_nepal_days(m['startAd'], m['endAd'])).count())
            if used >= limit:
                raise ConflictError(f'You have given all {limit} kudos for this month. You can give more next month.')
        # With "review custom kudos" on, a message of the giver's own waits for HR, and no one hears of it yet (EV-22).
        pending = vibes.needs_review(company, b['message'])
        k = Kudos.objects.create(company_id=company, giver_id=user.id, giver_employee_id=giver, value_id=b.get('valueId'),
                                 message=b['message'], status=Kudos.Status.PENDING if pending else Kudos.Status.PUBLISHED)
        kid = str(k.id)
        KudosRecipient.objects.bulk_create([KudosRecipient(kudos_id=kid, employee_id=e) for e in recipients])
        if pending:
            return {'id': kid, 'pending': True}
        for e, uid in accounts_of(recipients).items():
            _notify(company_id=company, user_id=uid, employee_id=e, template='engage.kudos',
                    title=f'{user.name} gave you kudos', body=b['message'][:200], payload={'kudosId': kid}, channels=('push',))
    return {'id': kid}


def delete_kudos(user: AuthUser, id_: str) -> dict:
    id_ = parse_uuid(id_)
    k = Kudos.objects.for_company(company_id_of(user)).filter(pk=id_, deleted_at__isnull=True).only('giver_id').first()
    if not k:
        raise NotFoundError('kudos not found')
    if str(k.giver_id) != user.id and not is_hr(user):
        raise ForbiddenError('only the giver or HR can remove kudos')
    with transaction.atomic():
        Kudos.objects.filter(pk=id_).update(deleted_at=Now())
        audit('delete', 'kudos', actor_id=user.id, row_id=id_)
    return {'ok': True}


def leaderboard(user: AuthUser, query: dict | None = None) -> dict:
    """Most appreciated people, most generous givers and value counts for a BS month (default: this month)."""
    q = validate(ser.LeaderboardQuery, query or {})
    company = company_id_of(user)
    cur = bs_month_of(npt_today())
    year = q.get('bsYear', cur['year'])
    month = q.get('bsMonth', cur['month'])
    try:
        bounds = bs_month_bounds(year, month)
    except (BsRangeError, ValueError, KeyError):
        raise BadRequestError('that month is outside the supported calendar')
    in_month = vibes.published(company).filter(_nepal_days(bounds['startAd'], bounds['endAd']))

    def people(qs, prefix):
        return [{'employeeId': str(x['eid']), 'name': x['name'], 'designation': x['designation'], 'count': x['count']}
                for x in qs.values(eid=F(f'{prefix}_id'), name=F(f'{prefix}__name_en'),
                                   designation=F(f'{prefix}__designation'))
                .annotate(count=Count('*')).order_by('-count', 'name')[:10]]
    received = people(KudosRecipient.objects.filter(kudos__in=in_month), 'employee')
    given = people(in_month, 'giver_employee')
    month_q = Q(kudoses__in=in_month)
    values = list(EngageValue.objects.for_company(company).annotate(count=Count('kudoses', filter=month_q))
                  .order_by('-count', 'sort_order').values('id', 'name', 'emoji', 'count'))
    for v in values:
        v['id'] = str(v['id'])
    return {'bsYear': year, 'bsMonth': month, 'total': in_month.count(), 'received': received, 'given': given,
            'values': values}


# ---------------------------------------------------------------- feed, celebrations, preferences, home card

def iso_instant(d: datetime) -> str:
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def feed(user: AuthUser, query: dict | None = None) -> dict:
    q = validate(ser.FeedQuery, query or {})
    company = company_id_of(user)
    before = _before(q.get('before'))
    limit = q['limit']
    kudos = kudos_items(user, before=before, limit=limit) if _feature_on(company, 'kudos') else []
    anns = announcements_for(user, before=before, limit=limit)
    items = sorted(kudos + anns, key=lambda i: i['createdAt'], reverse=True)[:limit]
    return {'items': items, 'nextBefore': iso_instant(items[-1]['createdAt']) if len(items) == limit else None}


def celebrations_for(user: AuthUser, query: dict | None = None) -> list[dict]:
    q = validate(ser.CelebrationsQuery, query or {})
    company = company_id_of(user)
    out = celebrations(company, npt_today(), q['days'])
    counts, mine, comments = reaction_summary(company, user.id, Target.CELEBRATION, [c['targetId'] for c in out])
    return [{**c, 'reactions': counts.get(c['targetId'], {}), 'mine': mine.get(c['targetId'], []),
             'comments': comments.get(c['targetId'], 0), 'isMe': c['employeeId'] == user.employee_id} for c in out]


def get_prefs(user: AuthUser) -> dict:
    if not user.employee_id:
        return {'showBirthday': False, 'hasBirthday': False}
    p = (Employee.objects.for_company(user.company_id).filter(pk=user.employee_id)
         .values('dob', show=Coalesce('engage_pref__show_birthday', False)).first())
    return {'showBirthday': bool(p and p['show']), 'hasBirthday': bool(p and p['dob'])}


def save_prefs(user: AuthUser, body: dict) -> dict:
    b = validate(ser.PrefsIn, body)
    if not user.employee_id:
        raise ForbiddenError('only employees have celebration settings')
    EngagePref.objects.bulk_create([EngagePref(employee_id=user.employee_id, show_birthday=b['showBirthday'])],
                                   update_conflicts=True, unique_fields=['employee'],
                                   update_fields=['show_birthday', 'updated_at'])
    return {'ok': True}


def home(user: AuthUser) -> dict:
    """The Company card on Home: the latest pinned announcement, today's celebrations and the first survey waiting for
    an answer."""
    company = company_id_of(user)
    pinned = announcements_for(user, limit=1, pinned_only=True)
    todays = celebrations(company, npt_today(), 1)
    surveys = open_surveys_for(user) if _feature_on(company, 'surveys') else []
    waiting = [s for s in surveys if not s['answered']]
    return {
        'announcement': pinned[0] if pinned else None,
        'celebrations': [{'kind': c['kind'], 'name': c['name'], 'employeeId': c['employeeId'], 'years': c['years'],
                          'targetId': c['targetId']} for c in todays if c['daysAway'] == 0],
        'survey': ({'id': waiting[0]['id'], 'title': waiting[0]['title'], 'kind': waiting[0]['kind'],
                    'closesOn': waiting[0]['closesOn']} if waiting else None),
        'surveysWaiting': len(waiting),
    }


# ---------------------------------------------------------------- surveys and polls

def public_survey(s: Survey) -> dict:
    out = {
        'id': str(s.id), 'kind': s.kind, 'title': s.title, 'description': s.description, 'anonymous': s.anonymous,
        'minGroup': s.min_group, 'audienceKind': s.audience_kind, 'audienceId': _s(s.audience_id),
        'status': s.status, 'opensOn': iso(s.opens_on), 'closesOn': iso(s.closes_on), 'recurrence': s.recurrence,
        'seriesId': _s(s.series_id), 'createdAt': s.created_at, 'publishedAt': s.published_at, 'closedAt': s.closed_at,
    }
    if hasattr(s, 'responses'):
        out['responses'] = s.responses
    if hasattr(s, 'question_count'):
        out['questionCount'] = s.question_count
    return out


def survey_in_company(id_: str, company_id: str) -> Survey:
    s = Survey.objects.for_company(company_id).filter(pk=id_).first()
    if not s:
        raise NotFoundError('survey not found')
    return s


def in_audience(user: AuthUser, s: Survey) -> bool:
    """The user is an active employee of the survey's company whom its audience reaches."""
    if not user.employee_id:
        return False
    works_there = Employee.objects.filter(pk=user.employee_id, status=Employee.Status.ACTIVE, company=OuterRef('company'))
    return (Survey.objects.filter(pk=s.pk).filter(audience_q(placement_of(user.employee_id), False))
            .filter(Exists(works_there)).exists())


def has_answered(s: Survey, user_id: str) -> bool:
    """Whether the user is among the survey's participants (callers pass a survey checked against the active company)."""
    key = respondent_key(field_cipher(), str(s.id), user_id, s.respondent_key_version)
    return key in participants(str(s.company_id), [s.id]).get(str(s.id), set())


def open_surveys_for(user: AuthUser) -> list[dict]:
    """Surveys and polls open to me now, with whether I have answered."""
    if not user.employee_id:
        return []
    today = _npt_today()
    out = list(Survey.objects.for_company(company_id_of(user))
               .filter(status=Survey.Status.PUBLISHED, opens_on__lte=today, closes_on__gte=today)
               .filter(audience_q(placement_of(user.employee_id), False))
               .annotate(question_count=Count('survey_questions'))
               .order_by('closes_on', 'created_at'))
    cipher = field_cipher()
    taken = participants(company_id_of(user), [s.id for s in out])
    answered = {str(s.id) for s in out
                if respondent_key(cipher, str(s.id), user.id, s.respondent_key_version) in taken.get(str(s.id), set())}
    return [{'id': str(s.id), 'kind': s.kind, 'title': s.title, 'description': s.description,
             'anonymous': s.anonymous, 'opensOn': iso(s.opens_on), 'closesOn': iso(s.closes_on),
             'questionCount': s.question_count, 'answered': str(s.id) in answered} for s in out]


def _count_of(model) -> Coalesce:
    """Rows of `model` (survey responses or questions) belonging to the outer survey."""
    n = model.objects.filter(survey=OuterRef('pk')).order_by().values('survey').annotate(n=Count('*')).values('n')
    return Coalesce(Subquery(n, output_field=IntegerField()), 0)


def manage_surveys(user: AuthUser) -> list[dict]:
    _require_hr(user)
    # Two counted subqueries rather than two joined Counts: joining both tables multiplies responses by questions.
    out = (Survey.objects.for_company(company_id_of(user))
           .annotate(responses=_count_of(SurveyResponse), question_count=_count_of(SurveyQuestion))
           .order_by('-created_at')[:200])
    return [public_survey(s) for s in out]


def get_survey(user: AuthUser, id_: str) -> dict:
    """One survey with its questions: HR any time, others only while it is open to them."""
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    if not is_hr(user) and not (is_open(s, npt_today()) and in_audience(user, s)):
        raise NotFoundError('survey not found')
    return {'survey': public_survey(s), 'answered': has_answered(s, user.id),
            'questions': [{'id': q['id'], 'kind': q['kind'], 'prompt': q['prompt'], 'options': q['options'],
                           'required': q['required'], 'area': q['area']} for q in questions_of(id_)]}


def parse_survey_body(body: Any) -> dict:
    """surveyBody with its superRefine: choice questions need two different options, closing on or after opening,
    a poll has exactly one choice question."""
    b = plain(validate(ser.SurveyIn, body))
    b['questions'] = [dict(q) for q in b['questions']]
    issues: list = []
    for i, q in enumerate(b['questions']):
        issues += question_issues(q, ['questions', i])
    if b['closesOn'] < b['opensOn']:
        issues.append((['closesOn'], 'the closing day must be on or after the opening day'))
    if b['kind'] == Survey.Kind.POLL and (len(b['questions']) != 1 or b['questions'][0]['kind'] not in ('single', 'multi')):
        issues.append((['questions'], 'a poll has exactly one choice question'))
    if b['kind'] == Survey.Kind.PULSE:
        # A pulse (EV-21) repeats weekly, each round closing before the next opens, and scores rating questions by area.
        b['recurrence'] = Survey.Recurrence.WEEKLY
        if b['closesOn'] > add_ad(b['opensOn'], 6):
            issues.append((['closesOn'], 'a pulse round lasts at most 7 days, so it closes before the next one opens'))
        if not any(q['kind'] == 'rating' and q.get('area') for q in b['questions']):
            issues.append((['questions'], 'a pulse needs at least one rating question with an area'))
        for i, q in enumerate(b['questions']):
            if q.get('area') and q['kind'] != 'rating':
                issues.append((['questions', i, 'area'], 'only a rating question has an area'))
    else:
        for q in b['questions']:
            q['area'] = None
    raise_issues(issues)
    return b


def _on_pulse_day(company_id: str, b: dict) -> dict:
    """A pulse opens on the company's pulse day: the first one on or after the day HR picked, same length."""
    if b['kind'] != Survey.Kind.PULSE:
        return b
    opens = snap_to_weekday(b['opensOn'], pulse_weekday_of(company_id))
    shift = days_between(b['opensOn'], opens)
    return {**b, 'opensOn': opens, 'closesOn': add_ad(b['closesOn'], shift)}


def _write_questions(survey_id: str, questions: list[dict]) -> None:
    SurveyQuestion.objects.bulk_create([
        SurveyQuestion(survey_id=survey_id, position=i + 1, kind=q['kind'], prompt=q['prompt'], required=q['required'],
                       options=list(q['options']) if q['kind'] in ('single', 'multi') else [], area=q.get('area'))
        for i, q in enumerate(questions)])


def _survey_fields(b: dict) -> dict:
    return {'kind': b['kind'], 'title': b['title'], 'description': b.get('description'), 'anonymous': b['anonymous'],
            'min_group': b['minGroup'], 'audience_kind': b['audienceKind'],
            'audience_id': None if b['audienceKind'] == Survey.AudienceKind.ALL else b.get('audienceId'),
            'opens_on': b['opensOn'], 'closes_on': b['closesOn'], 'recurrence': b['recurrence']}


def create_survey(user: AuthUser, body: dict) -> dict:
    _require_hr(user)
    company = company_id_of(user)
    b = _on_pulse_day(company, parse_survey_body(body))
    if not audience_target_exists(company, b['audienceKind'], b.get('audienceId')):
        raise BadRequestError('pick the branch or department this is for')
    with transaction.atomic():
        s = Survey.objects.create(company_id=company, created_by_id=user.id, respondent_key_version=new_survey_key_version(),
                                  **_survey_fields(b))
        sid = str(s.id)
        _write_questions(sid, b['questions'])
        audit('create', 'survey', actor_id=user.id, row_id=sid,
              after={'title': b['title'], 'kind': b['kind'], 'anonymous': b['anonymous']})
    return {'id': sid}


def update_survey(user: AuthUser, id_: str, body: dict) -> dict:
    """Drafts can be changed freely; once published only the closing day may move (questions and anonymity are fixed)."""
    _require_hr(user)
    id_ = parse_uuid(id_)
    company = company_id_of(user)
    s = survey_in_company(id_, company)
    if s.status == Survey.Status.CLOSED:
        raise ConflictError('this survey is closed')
    if s.status == Survey.Status.PUBLISHED:
        b = validate(ser.SurveyExtendIn, body)
        if b['closesOn'] < iso(s.opens_on) or b['closesOn'] < npt_today():
            raise BadRequestError('the new closing day must be today or later')
        with transaction.atomic():
            Survey.objects.filter(pk=id_).update(closes_on=b['closesOn'], reminded_at=None)
            audit('update', 'survey', actor_id=user.id, row_id=id_, after=b)
        return {'ok': True}
    b = _on_pulse_day(company, parse_survey_body(body))
    if not audience_target_exists(company, b['audienceKind'], b.get('audienceId')):
        raise BadRequestError('pick the branch or department this is for')
    with transaction.atomic():
        Survey.objects.filter(pk=id_).update(**_survey_fields(b))
        SurveyQuestion.objects.filter(survey_id=id_).delete()
        _write_questions(id_, b['questions'])
        audit('update', 'survey', actor_id=user.id, row_id=id_, after={'title': b['title']})
    return {'ok': True}


def delete_survey(user: AuthUser, id_: str) -> dict:
    _require_hr(user)
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    if s.status != Survey.Status.DRAFT:
        raise ConflictError('only drafts can be deleted; close a published survey instead')
    with transaction.atomic():
        SurveyQuestion.objects.filter(survey_id=id_).delete()
        Survey.objects.filter(pk=id_).delete()
        audit('delete', 'survey', actor_id=user.id, row_id=id_, before={'title': s.title})
    return {'ok': True}


def publish_survey(user: AuthUser, id_: str) -> dict:
    _require_hr(user)
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    if s.status != Survey.Status.DRAFT:
        raise ConflictError(f'this survey is already {s.status}')
    if iso(s.closes_on) < npt_today():
        raise BadRequestError('the closing day has passed; change the dates first')
    with transaction.atomic():
        if not Survey.objects.filter(pk=id_, status=Survey.Status.DRAFT).update(status=Survey.Status.PUBLISHED,
                                                                                 published_at=Now()):
            raise ConflictError('this survey was just published')
        s.refresh_from_db()
        notified = notify_opened(s) if iso(s.opens_on) <= npt_today() else 0
        audit('publish', 'survey', actor_id=user.id, row_id=id_)
    return {'notified': notified}


def close_survey(user: AuthUser, id_: str) -> dict:
    _require_hr(user)
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    if s.status != Survey.Status.PUBLISHED:
        raise ConflictError('only an open survey can be closed')
    with transaction.atomic():
        # Closing by hand ends the series too: a recurring pulse stops here.
        Survey.objects.filter(pk=id_).update(status=Survey.Status.CLOSED, closed_at=Now(),
                                             recurrence=Survey.Recurrence.NONE)
        audit('close', 'survey', actor_id=user.id, row_id=id_)
    return {'ok': True}


def _audience_size(s: Survey) -> int:
    return len(members_of(s))


def respond(user: AuthUser, id_: str, body: dict) -> dict:
    id_ = parse_uuid(id_)
    b = plain(validate(ser.RespondIn, body))
    company = company_id_of(user)
    s = survey_in_company(id_, company)
    if not is_open(s, npt_today()) or not in_audience(user, s):
        raise NotFoundError('this survey is not open to you')
    answer_rows = check_answers(questions_of(id_), [dict(a) for a in b['answers']])
    p = placement_of(user.employee_id)
    with transaction.atomic():
        # Who answered goes to survey_participation, what was answered to survey_response, with nothing joining the two
        # (SEC-B-15/A-24): no key on the response, and for an anonymous survey no employee and no day of answering
        # (the survey's opening date stands in for it).
        record_participation(company, id_, respondent_key(field_cipher(), id_, user.id, s.respondent_key_version))
        r = SurveyResponse.objects.create(
            survey_id=id_, respondent_key=None, employee_id=None if s.anonymous else user.employee_id,
            org_unit_id=p.org_unit_id, branch_id=p.branch_id, submitted_on=s.opens_on if s.anonymous else npt_today())
        SurveyAnswer.objects.bulk_create([
            SurveyAnswer(response=r, question_id=a['questionId'], value_num=a['value'], choices=a['choices'],
                         text_value=a['text']) for a in answer_rows])
    # Polls show how everyone voted straight after voting (subject to the anonymity threshold).
    if s.kind == Survey.Kind.POLL:
        return {'ok': True, 'results': survey_results(s, _audience_size(s))}
    return {'ok': True}


def results(user: AuthUser, id_: str) -> dict:
    """Results: HR always; for polls, anyone who has voted."""
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    if not is_hr(user) and (s.kind != Survey.Kind.POLL or not has_answered(s, user.id)):
        raise NotFoundError('results are not available to you')
    return {'survey': public_survey(s), 'results': survey_results(s, _audience_size(s))}


def _num_str(v) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def results_csv(user: AuthUser, id_: str) -> str:
    """Aggregated results as CSV (never one row per anonymous person)."""
    from empora.web.csv import cell_text
    _require_hr(user)
    id_ = parse_uuid(id_)
    s = survey_in_company(id_, company_id_of(user))
    out = survey_results(s, _audience_size(s))
    lines: list[list[str]] = [['Survey', s.title], ['Responses', str(out['responses'])], ['Audience', str(out['audience'])],
                              ['Anonymous', 'Yes' if s.anonymous else 'No'], []]
    if out['hidden']:
        lines.append([f'Results are hidden until at least {s.min_group} people answer.'])
    lines.append(['Question', 'Type', 'Answer', 'Count', 'Average', 'eNPS', 'Name'])
    for q in out['questions']:
        for d in q.get('distribution') or []:
            lines.append([q['prompt'], q['kind'], d['label'], str(d['count']), '', '', ''])
        if 'average' in q:
            lines.append([q['prompt'], q['kind'], 'Average', '', _num_str(q['average']),
                          str(q['enps']['score']) if q.get('enps') else '', ''])
        for g in q.get('breakdown') or []:
            lines.append([q['prompt'], q['kind'], f"Group: {g['group']}", str(g['responses']), _num_str(g['average']), '', ''])
        for t in q.get('texts') or []:
            lines.append([q['prompt'], q['kind'], t['text'], '', '', '', t.get('name', '')])
    buf = io.StringIO()
    buf.write('﻿')
    w = csv.writer(buf, lineterminator='\r\n')
    for line in lines:
        w.writerow([cell_text(c) for c in line])
    return buf.getvalue()


# ---------------------------------------------------------------- anonymous suggestion box

# In-memory guard against flooding the anonymous suggestion box (identity is never stored with a suggestion).
_suggestion_hits: dict[str, list[float]] = {}


def suggestion_allowed(user_id: str, at: float | None = None) -> bool:
    at = time.time() if at is None else at
    recent = [t for t in _suggestion_hits.get(user_id, []) if at - t < 86_400]
    if len(recent) >= 5:
        _suggestion_hits[user_id] = recent
        return False
    recent.append(at)
    _suggestion_hits[user_id] = recent
    return True


def suggest(user: AuthUser, body: dict) -> dict:
    b = validate(ser.SuggestIn, body)
    company = company_id_of(user)
    if not suggestion_allowed(user.id):
        raise ConflictError('You have sent several suggestions today. Please try again tomorrow.')
    sender = None
    if b['named']:
        # Named feedback (EV-23): only when the company allows it and the employee chose it.
        if not named_suggestions_on(company):
            raise BadRequestError('suggestions are anonymous in this company')
        if not user.employee_id:
            raise BadRequestError('only an employee can send a suggestion with their name')
        sender = user.employee_id
    # Deliberately no author (unless the employee chose to give it) and no time of day: the company and the day it arrived.
    Suggestion.objects.create(company_id=company, category=b['category'], body=b['body'], received_on=npt_today(),
                              sender_employee_id=sender)
    return {'ok': True}


_SUGGESTION_FIELDS = ('id', 'category', 'body', 'reply')
_SUGGESTION_ALIASES = {'receivedOn': F('received_on'), 'repliedAt': F('replied_at')}


def _suggestion_rows(qs, *extra: str, **aliases) -> list[dict]:
    out = list(qs.values(*_SUGGESTION_FIELDS, *extra, **_SUGGESTION_ALIASES, **aliases))
    for s in out:
        s['id'] = str(s['id'])
    return out


_SENDER = {'senderId': F('sender_employee_id'), 'senderName': F('sender_employee__name_en'),
           'senderCode': F('sender_employee__emp_code')}


def _with_sender(rows: list[dict]) -> list[dict]:
    """HR's rows: the sender of named feedback, None for anonymous (EV-23)."""
    for r in rows:
        sid, name, code = r.pop('senderId'), r.pop('senderName'), r.pop('senderCode')
        r['sender'] = {'id': str(sid), 'name': name, 'empCode': code} if sid else None
    return rows


def public_suggestions(user: AuthUser) -> list[dict]:
    """Answered suggestions HR chose to share with everyone."""
    return _suggestion_rows(Suggestion.objects.for_company(company_id_of(user))
                            .filter(is_public=True, status=Suggestion.Status.ANSWERED).order_by('-replied_at')[:50])


def suggestions_page(user: AuthUser, query: dict | None = None) -> dict:
    """HR's suggestion box, newest first, a page at a time (?status=&limit=&offset=), with the true number that match
    (audit 04 §13 E23: the "To handle" list used to be the 300 newest of every status, filtered on the screen)."""
    _require_hr(user)
    q = validate(ser.SuggestionsQuery, query or {})
    limit, offset = q.get('limit') or 300, q.get('offset') or 0
    company = company_id_of(user)
    qs = SuggestionFilter({'status': q.get('status')}, queryset=Suggestion.objects.for_company(company)).qs
    # Rigo's Voices filters (EV-23). A branch matches named feedback only: anonymous suggestions keep no branch.
    if q.get('from'):
        qs = qs.filter(received_on__gte=q['from'])
    if q.get('to'):
        qs = qs.filter(received_on__lte=q['to'])
    if q.get('responded'):
        qs = qs.filter(replied_at__isnull=q['responded'] == 'no')
    if q.get('branchId'):
        here = current_assignments().filter(in_force=True, branch_id=q['branchId']).values('employee_id')
        qs = qs.filter(sender_employee_id__in=here)
    rows = _with_sender(_suggestion_rows(qs.order_by('-received_on', 'status', 'id')[offset:offset + limit], 'status',
                                         isPublic=F('is_public'), **_SENDER))
    total = qs.count() if (offset or len(rows) == limit) else offset + len(rows)
    return {'suggestions': rows, 'total': total, 'more': offset + len(rows) < total}


def list_suggestions(user: AuthUser, query: dict | None = None) -> list[dict]:
    return suggestions_page(user, query)['suggestions']


def get_suggestion(user: AuthUser, id_: str) -> dict:
    """One suggestion of the company, in the list shape (for HR's reply form)."""
    _require_hr(user)
    id_ = parse_uuid(id_)
    found = _with_sender(_suggestion_rows(Suggestion.objects.for_company(company_id_of(user)).filter(pk=id_), 'status',
                                          isPublic=F('is_public'), **_SENDER))
    if not found:
        raise NotFoundError('suggestion not found')
    return found[0]


def update_suggestion(user: AuthUser, id_: str, body: dict) -> dict:
    _require_hr(user)
    id_ = parse_uuid(id_)
    b = validate(ser.SuggestionPatchIn, body)
    status = Suggestion.Status.ANSWERED if b.get('reply') else b.get('status')
    changes: dict[str, Any] = {}
    if status:
        changes['status'] = status
    if b.get('reply'):
        changes.update(reply=b['reply'], replied_by_id=user.id, replied_at=Now())
    if 'isPublic' in b:
        changes['is_public'] = b['isPublic']
    qs = Suggestion.objects.for_company(company_id_of(user)).filter(pk=id_)
    with transaction.atomic():
        if not (qs.update(**changes) if changes else qs.exists()):
            raise NotFoundError('suggestion not found')
        after = {'status': status, 'replied': bool(b.get('reply'))}
        if 'isPublic' in b:
            after['isPublic'] = b['isPublic']
        audit('update', 'suggestion', actor_id=user.id, row_id=id_, after=after)
    return {'ok': True}


# ---------------------------------------------------------------- audience pickers for the forms

def audience_options(user: AuthUser) -> dict:
    """Branches and departments of the company, for the HR audience pickers."""
    company = company_id_of(user)
    branches = [{'id': str(i), 'name': n} for i, n in
                Branch.objects.for_company(company).order_by('name_en').values_list('id', 'name_en')]
    units = [{'id': str(i), 'name': n} for i, n in
             OrgUnit.objects.for_company(company).order_by('name_en').values_list('id', 'name_en')]
    return {'branches': branches, 'orgUnits': units}
