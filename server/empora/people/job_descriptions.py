"""
Job descriptions, KSAs and additional responsibilities (CH-19), as Rigo's Profile › Job Description has them (JD, KSA,
Old JDs, Additional Responsibility):

- Each designation keeps its JDs by version. HR writes a draft and publishes it; the latest published one is the
  current JD and every earlier published one stays, as an old JD. Publishing also writes the text to the designation's
  description, which other screens read.
- KSA statements are the competency library's knowledge, skill and ability entries for the person's designation
  (empora.performance), shown with their group.
- An additional responsibility is a duty given to one employee for a time, linked to a JD or not. HR keeps it as a
  draft until it is sent; the employee sees only sent ones, current or past. Nothing is sent by itself.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import F, Max, Q
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role, is_manager_of
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, parse_uuid, plain, validate
from empora.db.models import AdditionalResponsibility, Designation, Employee, JobDescription, PerfCompetency

Status = AdditionalResponsibility.Status
KSA_KINDS = ('knowledge', 'skill', 'ability')


class JdIn(serializers.Serializer):
    body = serializers.CharField(max_length=20000, trim_whitespace=True)
    publish = serializers.BooleanField(default=False)
    publishedOn = IsoDateField(as_string=False, required=False)


class JdPatchIn(serializers.Serializer):
    body = serializers.CharField(max_length=20000, trim_whitespace=True)


class PublishIn(serializers.Serializer):
    publishedOn = IsoDateField(as_string=False, required=False)


class ResponsibilityIn(serializers.Serializer):
    title = serializers.CharField(max_length=200, trim_whitespace=True)
    body = serializers.CharField(max_length=20000, required=False, allow_blank=True, allow_null=True)
    startDate = IsoDateField(as_string=False)
    endDate = IsoDateField(as_string=False, required=False, allow_null=True)
    jobDescriptionId = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        if attrs.get('endDate') and attrs.get('startDate') and attrs['endDate'] < attrs['startDate']:
            raise serializers.ValidationError({'endDate': 'must be on or after the start date'})
        return attrs


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _designation(company_id: str, id_: str) -> dict:
    d = (Designation.objects.for_company(company_id).filter(pk=parse_uuid(str(id_)))
         .values('id', 'code', 'name_en', 'grade').first())
    if not d:
        raise NotFoundError('designation not found')
    return {**d, 'id': str(d['id'])}


def _jd_row(r: dict) -> dict:
    return {'id': str(r['id']), 'version': r['version'], 'body': r['body'],
            'publishedOn': r['published_on'].isoformat() if r['published_on'] else None,
            'createdBy': r.get('created_by__name'), 'createdAt': r['created_at'].isoformat()}


_JD_FIELDS = ('id', 'version', 'body', 'published_on', 'created_by__name', 'created_at')


def _jds(company_id: str, designation_id: str) -> dict:
    """{current, old, drafts} of one designation: published by publish date (then version), newest first."""
    rows = list(JobDescription.objects.for_company(company_id).filter(designation_id=designation_id)
                .order_by(F('published_on').desc(nulls_first=True), '-version').values(*_JD_FIELDS))
    published = [_jd_row(r) for r in rows if r['published_on']]
    return {'current': published[0] if published else None, 'old': published[1:],
            'drafts': [_jd_row(r) for r in rows if not r['published_on']]}


def list_jds(user: AuthUser, designation_id: str) -> dict:
    _hr(user)
    cid = company_id_of(user)
    d = _designation(cid, designation_id)
    return {'designation': d, **_jds(cid, d['id'])}


def _publish(company_id: str, user: AuthUser, jd_id: str, designation_id: str, on, body: str) -> None:
    on = on or npt_today()
    if on > npt_today():
        raise BadRequestError('a job description cannot be published on a future date')
    JobDescription.objects.for_company(company_id).filter(pk=jd_id).update(published_on=on, updated_at=Now())
    # The designation's description is the current JD for the screens that read it.
    Designation.objects.for_company(company_id).filter(pk=designation_id).update(description=body)
    audit('publish', 'job_description', actor_id=user.id, row_id=str(jd_id), after={'designationId': designation_id,
                                                                                     'publishedOn': on.isoformat()})


@transaction.atomic
def create_jd(user: AuthUser, designation_id: str, body: dict) -> dict:
    """A new version: a draft, or published at once with `publish`."""
    _hr(user)
    cid = company_id_of(user)
    d = _designation(cid, designation_id)
    b = plain(validate(JdIn, body))
    Designation.objects.for_company(cid).select_for_update().filter(pk=d['id']).values_list('id', flat=True).first()
    top = JobDescription.objects.for_company(cid).filter(designation_id=d['id']).aggregate(v=Max('version'))['v'] or 0
    try:
        with transaction.atomic():
            jd = JobDescription.objects.create(company_id=cid, designation_id=d['id'], version=top + 1, body=b['body'],
                                               created_by_id=user.id)
    except IntegrityError as e:
        raise ConflictError('someone else added a version at the same time; try again') from e
    audit('create', 'job_description', actor_id=user.id, row_id=str(jd.id), after={'designationId': d['id'], 'version': top + 1})
    if b.get('publish'):
        _publish(cid, user, str(jd.id), d['id'], b.get('publishedOn'), b['body'])
    return {'id': str(jd.id), 'version': top + 1}


def _draft(company_id: str, designation_id: str, jd_id: str):
    qs = JobDescription.objects.for_company(company_id).filter(pk=parse_uuid(str(jd_id)), designation_id=designation_id)
    r = qs.values('id', 'published_on', 'body').first()
    if not r:
        raise NotFoundError('job description not found')
    return qs, r


@transaction.atomic
def update_jd(user: AuthUser, designation_id: str, jd_id: str, body: dict) -> dict:
    """Only a draft changes; a published JD is history (publish a new version instead)."""
    _hr(user)
    cid = company_id_of(user)
    d = _designation(cid, designation_id)
    b = plain(validate(JdPatchIn, body))
    qs, r = _draft(cid, d['id'], jd_id)
    if r['published_on']:
        raise ConflictError('a published job description is kept as it is; write a new version')
    qs.update(body=b['body'], updated_at=Now())
    audit('update', 'job_description', actor_id=user.id, row_id=str(r['id']))
    return {'ok': True}


@transaction.atomic
def publish_jd(user: AuthUser, designation_id: str, jd_id: str, body: dict) -> dict:
    _hr(user)
    cid = company_id_of(user)
    d = _designation(cid, designation_id)
    b = plain(validate(PublishIn, body or {}))
    _, r = _draft(cid, d['id'], jd_id)
    if r['published_on']:
        raise ConflictError('this job description is already published')
    _publish(cid, user, str(r['id']), d['id'], b.get('publishedOn'), r['body'])
    return {'ok': True}


@transaction.atomic
def delete_jd(user: AuthUser, designation_id: str, jd_id: str) -> dict:
    _hr(user)
    cid = company_id_of(user)
    d = _designation(cid, designation_id)
    qs, r = _draft(cid, d['id'], jd_id)
    if r['published_on']:
        raise ConflictError('a published job description is kept as history')
    qs.delete()
    audit('delete', 'job_description', actor_id=user.id, row_id=str(r['id']))
    return {'ok': True}


# ---------------------------------------------------------------- the record's job view

def _employee(company_id: str, id_: str) -> dict:
    e = (Employee.objects.for_company(company_id).filter(pk=parse_uuid(str(id_)))
         .values('id', 'designation', 'designation_ref_id', 'designation_ref__grade').first())
    if not e:
        raise NotFoundError('employee not found')
    return e


def _viewer(user: AuthUser, employee_id: str) -> str:
    """'hr', 'self' or 'manager'; anyone else is refused."""
    if has_role(user, 'hr'):
        return 'hr'
    if user.employee_id == str(employee_id):
        return 'self'
    if user.employee_id and is_manager_of(user.employee_id, str(employee_id)):
        return 'manager'
    raise ForbiddenError("only HR, the employee and their manager see the job description")


def _resp_row(r: dict, today) -> dict:
    current = r['start_date'] <= today and (r['end_date'] is None or r['end_date'] >= today)
    return {'id': str(r['id']), 'title': r['title'], 'body': r['body'], 'startDate': r['start_date'].isoformat(),
            'endDate': r['end_date'].isoformat() if r['end_date'] else None, 'status': r['status'],
            'sentAt': r['sent_at'].isoformat() if r['sent_at'] else None,
            'jobDescriptionId': str(r['job_description_id']) if r['job_description_id'] else None,
            'jdVersion': r['job_description__version'], 'current': current, 'upcoming': r['start_date'] > today}


def _responsibilities(company_id: str, employee_id, *, sent_only: bool) -> list[dict]:
    qs = AdditionalResponsibility.objects.for_company(company_id).filter(employee_id=employee_id)
    if sent_only:
        qs = qs.filter(status=Status.SENT)
    today = npt_today()
    return [_resp_row(r, today) for r in qs.order_by('-start_date', '-created_at').values(
        'id', 'title', 'body', 'start_date', 'end_date', 'status', 'sent_at', 'job_description_id', 'job_description__version')]


def job_view(user: AuthUser, employee_id: str) -> dict:
    """GET /people/:id/job: the current JD of the person's designation, its old JDs, the KSAs for the designation and
    the additional responsibilities (the employee and their manager see sent ones only)."""
    cid = company_id_of(user)
    e = _employee(cid, employee_id)
    who = _viewer(user, str(e['id']))
    jds = _jds(cid, str(e['designation_ref_id'])) if e['designation_ref_id'] else {'current': None, 'old': [], 'drafts': []}
    ksas = []
    if e['designation']:
        grade = e['designation_ref__grade']
        qs = (PerfCompetency.objects.for_company(cid).filter(active=True, kind__in=KSA_KINDS)
              .filter(Q(designations=[]) | Q(designations__contains=[e['designation']])))
        if grade:
            qs = qs.filter(Q(grades=[]) | Q(grades__contains=[grade]))
        else:
            qs = qs.filter(grades=[])
        ksas = [{'id': str(r['id']), 'kind': r['kind'], 'group': r['group_name'], 'statement': r['name'],
                 'description': r['description']}
                for r in qs.order_by('kind', 'group_name', 'name').values('id', 'kind', 'group_name', 'name', 'description')]
    return {'designation': e['designation'], 'designationId': str(e['designation_ref_id']) if e['designation_ref_id'] else None,
            'current': jds['current'], 'old': jds['old'], 'ksas': ksas,
            'responsibilities': _responsibilities(cid, e['id'], sent_only=who != 'hr'), 'canEdit': who == 'hr'}


# ---------------------------------------------------------------- additional responsibilities (HR)

def _jd_ok(company_id: str, jd_id) -> None:
    if jd_id and not JobDescription.objects.for_company(company_id).filter(pk=jd_id).exists():
        raise NotFoundError('job description not found')


@transaction.atomic
def add_responsibility(user: AuthUser, employee_id: str, body: dict) -> dict:
    _hr(user)
    cid = company_id_of(user)
    e = _employee(cid, employee_id)
    b = plain(validate(ResponsibilityIn, body))
    _jd_ok(cid, b.get('jobDescriptionId'))
    r = AdditionalResponsibility.objects.create(
        company_id=cid, employee_id=e['id'], title=b['title'], body=(b.get('body') or '').strip() or None,
        start_date=b['startDate'], end_date=b.get('endDate'), job_description_id=b.get('jobDescriptionId'), created_by_id=user.id)
    audit('create', 'additional_responsibility', actor_id=user.id, row_id=str(r.id),
          after={'employeeId': str(e['id']), 'title': b['title'], 'startDate': b['startDate'].isoformat()})
    return {'id': str(r.id)}


def _resp(company_id: str, employee_id: str, rid: str):
    qs = AdditionalResponsibility.objects.for_company(company_id).filter(pk=parse_uuid(str(rid)), employee_id=parse_uuid(str(employee_id)))
    r = qs.values('id', 'status').first()
    if not r:
        raise NotFoundError('responsibility not found')
    return qs, r


@transaction.atomic
def update_responsibility(user: AuthUser, employee_id: str, rid: str, body: dict) -> dict:
    """HR corrects a responsibility, or ends it with an end date; a sent one stays sent."""
    _hr(user)
    cid = company_id_of(user)
    qs, r = _resp(cid, employee_id, rid)
    b = plain(validate(ResponsibilityIn, body))
    _jd_ok(cid, b.get('jobDescriptionId'))
    qs.update(title=b['title'], body=(b.get('body') or '').strip() or None, start_date=b['startDate'], end_date=b.get('endDate'),
              job_description_id=b.get('jobDescriptionId'))
    audit('update', 'additional_responsibility', actor_id=user.id, row_id=str(r['id']), after={'title': b['title']})
    return {'ok': True}


@transaction.atomic
def send_responsibility(user: AuthUser, employee_id: str, rid: str) -> dict:
    """HR sends the draft: from now on the employee sees it on their profile."""
    _hr(user)
    cid = company_id_of(user)
    qs, r = _resp(cid, employee_id, rid)
    if r['status'] == Status.SENT:
        raise ConflictError('this responsibility was already sent')
    qs.update(status=Status.SENT, sent_at=Now())
    audit('send', 'additional_responsibility', actor_id=user.id, row_id=str(r['id']))
    return {'ok': True}


@transaction.atomic
def delete_responsibility(user: AuthUser, employee_id: str, rid: str) -> dict:
    """Only a draft is deleted; a sent one is ended with an end date instead."""
    _hr(user)
    cid = company_id_of(user)
    qs, r = _resp(cid, employee_id, rid)
    if r['status'] == Status.SENT:
        raise ConflictError('a sent responsibility is ended with an end date, not deleted')
    qs.delete()
    audit('delete', 'additional_responsibility', actor_id=user.id, row_id=str(r['id']))
    return {'ok': True}
