"""
Employee CV snapshot (docs/rigo-parity CH-20; Rigo's Employee CV / Snapshot): a printable one-person record with the
sections HR picks, in Rigo's order and words. ID numbers stay masked. Every print is audited against the employee, so
the record's Audit tab shows who printed it and which sections. The page prints to PDF from the browser, as the review
print does.
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.template.loader import render_to_string
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.bsdate import bs_label
from empora.core.clock import npt_today
from empora.core.errors import ForbiddenError
from empora.core.validation import parse_uuid, validate
from empora.db.models import Company, DisciplinaryCase, PerfReview

from .profile import display, read_profile

# Rigo's "Download Options", in its order; the first four are ticked unless HR chooses.
SECTIONS: list[tuple[str, str]] = [
    ('personal', 'Personal info'), ('job', 'Job information'), ('contact', 'Contact information'),
    ('education', 'Education & qualification'), ('experience', 'Experience'), ('promotions', 'Promotions'),
    ('transfers', 'Transfer and movement'), ('pay', 'Pay changes'), ('performance', 'Performance history'),
    ('disciplinary', 'Disciplinary records'), ('skills', 'Knowledge, skills and other abilities'), ('trainings', 'Trainings'),
    ('publications', 'Publications'), ('awards', 'Award and recognition'), ('family', 'Address & family'),
]
DEFAULT_SECTIONS = ('personal', 'job', 'contact', 'education')
_KEYS = [k for k, _ in SECTIONS]
_CAREER = {'promotions': 'position', 'transfers': 'transfer', 'pay': 'pay'}


class SnapshotQuery(serializers.Serializer):
    sections = serializers.CharField(required=False, allow_blank=True, max_length=400)


def chosen_sections(raw: str | None) -> list[str]:
    """The sections asked for (comma separated), in Rigo's order; none known means the default four."""
    asked = {s.strip() for s in (raw or '').split(',') if s.strip()}
    picked = [k for k in _KEYS if k in asked]
    return picked or list(DEFAULT_SECTIONS)


def _d(v) -> str:
    return bs_label(v) if v else '—'


def _age(dob, today: date) -> int | None:
    if not dob:
        return None
    dob = date.fromisoformat(dob) if isinstance(dob, str) else dob
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _title(s: str | None) -> str | None:
    s = (s or '').replace('_', ' ')
    return s[:1].upper() + s[1:] if s else None


def _rows(pairs) -> list[dict]:
    """Label and value pairs, leaving out the empty ones."""
    return [{'label': k, 'value': v} for k, v in pairs if v not in (None, '', [])]


def _period(p: dict | None) -> str | None:
    if not p:
        return None
    parts = [f"{p[k]}{u}" for k, u in (('years', 'y'), ('months', 'm'), ('days', 'd')) if p.get(k)]
    return ' '.join(parts) or '0d'


def _job(user: AuthUser, employee_id: str) -> dict:
    from empora.employees.service import get_employee
    return get_employee(user, employee_id)


def _career(user: AuthUser, employee_id: str, category: str) -> list[dict]:
    from .service import career
    return [{'date': _d(e['effectiveDate']), 'label': e['label'],
             'changes': '; '.join(f"{c['label']}: {c['before'] or '—'} to {c['after'] or '—'}" for c in e.get('changes') or [])
             or e.get('summary') or ''}
            for e in career(user, employee_id, {'category': category}) if e['status'] != 'cancelled']


def _trainings(user: AuthUser, employee_id: str) -> list[dict]:
    from empora.learning.services import list_enrollments
    rows = list_enrollments(user, {'scope': 'all', 'employeeId': employee_id})
    return [{'name': r['title'], 'by': r.get('provider') or '', 'start': _d(r.get('started_on')),
             'days': r.get('days') or '', 'country': r.get('country') or '', 'status': _title(r.get('status'))}
            for r in rows if r.get('status') in ('completed', 'enrolled')]


def _performance(company_id: str, employee_id: str) -> list[dict]:
    rs = (PerfReview.objects.for_company(company_id).filter(employee_id=employee_id, released_at__isnull=False)
          .order_by('-cycle__period_end')
          .values('cycle__name', 'cycle__period_start', 'cycle__period_end', 'final_rating', 'manager_score'))
    out = []
    for r in rs:
        score = r['final_rating'] if r['final_rating'] is not None else r['manager_score']
        out.append({'cycle': r['cycle__name'], 'period': f"{_d(r['cycle__period_start'])} to {_d(r['cycle__period_end'])}",
                    'rating': '—' if score is None else f'{float(score):g}'})
    return out


def _disciplinary(company_id: str, employee_id: str) -> list[dict]:
    """Case number, category, dates, stage and status; what happened stays encrypted and out of the CV."""
    rs = (DisciplinaryCase.objects.for_company(company_id).filter(employee_id=employee_id)
          .exclude(status=DisciplinaryCase.Status.WITHDRAWN).order_by('-incident_date')
          .values('number', 'category', 'incident_date', 'status', 'decided_at', 'stage__name'))
    return [{'number': r['number'], 'category': _title(r['category']), 'date': _d(r['incident_date']),
             'stage': r['stage__name'] or '', 'status': _title(r['status']),
             'decided': _d(r['decided_at'].date()) if r['decided_at'] else ''} for r in rs]


def snapshot_html(user: AuthUser, employee_id: str, query: dict | None = None) -> str:
    """GET /employees/:id/snapshot?sections=personal,job,...: the CV page (HTML), HR only."""
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')
    company_id = company_id_of(user)
    employee_id = parse_uuid(str(employee_id))
    q = validate(SnapshotQuery, query or {})
    chosen = chosen_sections(q.get('sections'))
    today = npt_today()
    e = _job(user, employee_id)                            # checks the employee is in the company
    p = read_profile(employee_id)                          # ID numbers masked
    company = Company.objects.filter(pk=company_id).values_list('name_en', flat=True).first()
    langs = p['skills']['languages']
    ids = p['ids']
    ctx: dict = {
        'company': company, 'e': e, 'today': bs_label(today), 'chosen': chosen,
        'labels': dict(SECTIONS),
        'head': _rows([('Job title', e.get('functional_title') or e.get('designation')), ('Department', e.get('department_name')),
                       ('EIN', e.get('emp_code'))]),
        'languages': ', '.join(x['language'] + (' (mother tongue)' if x.get('motherTongue') else '') for x in langs),
        'ids': _rows([('Citizenship', ids.get('citizenshipNo')), ('National ID', ids.get('nationalId')),
                      ('PAN', ids.get('pan')), ('Passport', ids.get('passportNo')), ('Driving licence', ids.get('licenceNo'))]),
    }
    if 'personal' in chosen:
        per = p['personal']
        ctx['personal'] = _rows([
            ('Gender', _title(per.get('gender'))), ('Date of birth', _d(per.get('dob')) if per.get('dob') else None),
            ('Age', _age(per.get('dob'), today)), ('Marital status', _title(per.get('civilStatus'))),
            ('Nationality', per.get('nationality')), ('Blood group', per.get('bloodGroup'))])
    if 'job' in chosen:
        ctx['job'] = _rows([
            ('Job title', e.get('designation')), ('Functional title', e.get('functional_title')), ('Level', e.get('job_level')),
            ('Department', e.get('department_name')), ('Sub-department', e.get('sub_department_name')),
            ('Branch', e.get('branch_name')), ('Job status', e.get('job_status')), ('Reports to', e.get('manager_name')),
            ('Joined', _d(e.get('join_date')) if e.get('join_date') else None),
            ('Service period', _period(e.get('service_period')))])
    if 'contact' in chosen:
        c = p['contact']
        ctx['contact'] = _rows([
            ('Office email', e.get('email')), ('Office phone', c.get('workPhone')), ('Extension', e.get('work_extension')),
            ('Office mobile', e.get('work_mobile')), ('Personal email', c.get('personalEmail')),
            ('Personal phone', c.get('personalPhone')),
            ('Permanent address', display('permanentAddress', c.get('permanentAddress'))),
            ('Current address', 'Same as permanent' if c.get('sameAddress') else display('temporaryAddress', c.get('temporaryAddress')))])
    if 'education' in chosen:
        ctx['education'] = [{
            'degree': x.get('degree') or _title(x.get('level')), 'level': _title(x.get('level')), 'faculty': x.get('faculty') or '',
            'institution': x['institution'], 'board': x.get('board') or '', 'country': x.get('country') or '',
            'passed': x.get('endYear') or '', 'grade': (f"{x['result']}%" if x.get('gradeType') == 'percent' else x.get('result'))
            or '', 'subjects': x.get('majorSubjects') or ''} for x in p['education']['items']]
    if 'experience' in chosen:
        ctx['experience'] = [{'organisation': x['organisation'], 'designation': x.get('designation') or '',
                              'place': ', '.join(v for v in (x.get('place'), x.get('country')) if v),
                              'from': _d(x.get('fromDate')), 'to': _d(x.get('toDate'))} for x in p['experience']['items']]
    for key, category in _CAREER.items():
        if key in chosen:
            ctx[key] = _career(user, employee_id, category)
    if 'performance' in chosen:
        ctx['performance'] = _performance(company_id, employee_id)
    if 'disciplinary' in chosen:
        ctx['disciplinary'] = _disciplinary(company_id, employee_id)
    if 'skills' in chosen:
        ctx['skills'] = [{'name': s['name'], 'level': _title(s.get('level')) or ''} for s in p['skills']['skills']]
        ctx['skill_languages'] = [{'language': x['language'], 'speaking': _title(x.get('speaking')) or '',
                                   'writing': _title(x.get('writing')) or ''} for x in langs]
        ctx['activities'] = [{'name': x['name'], 'level': _title(x.get('level')) or '', 'note': x.get('note') or ''}
                             for x in p['activities']['items']]
    if 'trainings' in chosen:
        ctx['trainings'] = _trainings(user, employee_id)
        ctx['seminars'] = [{'organiser': x['organiser'], 'place': ', '.join(v for v in (x.get('place'), x.get('country')) if v),
                            'from': _d(x.get('fromDate'))} for x in p['seminars']['items']]
    if 'publications' in chosen:
        ctx['publications'] = [{'name': x['name'], 'type': _title(x.get('type')) or '', 'publisher': x.get('publisher') or '',
                                'year': x.get('year') or ''} for x in p['publications']['items']]
    if 'awards' in chosen:
        ctx['awards'] = [{'name': x['name'], 'by': x.get('givenBy') or '', 'year': x.get('year') or ''}
                         for x in p['awards']['items']]
    if 'family' in chosen:
        ctx['family'] = [{'name': m['name'], 'relation': _title(m.get('relation')), 'occupation': m.get('occupation') or '',
                          'age': _age(m.get('dob'), today) or ''} for m in p['family']['members']]
        ctx['addresses'] = _rows([('Permanent address', display('permanentAddress', p['contact'].get('permanentAddress'))),
                                  ('Current address', display('temporaryAddress', p['contact'].get('temporaryAddress')))])
    with transaction.atomic():
        audit('print', 'employee', actor_id=user.id, row_id=employee_id,
              after={'snapshot': True, 'sections': chosen})
    return render_to_string('people/snapshot.html', ctx)


__all__ = ['SECTIONS', 'DEFAULT_SECTIONS', 'chosen_sections', 'snapshot_html']
