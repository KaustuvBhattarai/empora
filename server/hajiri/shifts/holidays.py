"""
The official holiday list in a company's holidays (B10): import a year's list, show how a company's holidays differ
from the corrected list, and apply the corrections HR picks.

The list itself is `holiday_catalog.py` (every date with its source). Importing never changes a holiday that already
exists: a company that imported an earlier, wrong list sees the differences (five national holidays that were imported
as optional, for example) and applies the ones it wants. Every change recomputes the affected attendance days that are
not locked; locked days are never rewritten (attendance/service.py).
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Q

from hajiri.attendance.service import enqueue_recompute
from hajiri.core.audit import audit
from hajiri.core.auth import MODULE_ROLES, AuthUser, has_role
from hajiri.core.errors import BadRequestError, ForbiddenError
from hajiri.core.validation import validate
from hajiri.db.models import BsCalendar, Company, Employee, Holiday

from .holiday_catalog import CatalogEntry, awaiting_notice, catalog_for, catalog_years, dated
from .serializers import ApplyDefaultsIn, ImportDefaultIn


def _require_attendance(user: AuthUser) -> None:
    if not has_role(user, *MODULE_ROLES['attendance']):
        raise ForbiddenError(f"requires role {' or '.join(MODULE_ROLES['attendance'])}")


def _no_list(bs_year: int) -> BadRequestError:
    years = ', '.join(str(y) for y in catalog_years())
    return BadRequestError(f'default list available for BS {years} only; add others via POST /shifts/holidays')


def employees_on(company_id: str, days) -> list[str]:
    """Everyone employed on at least one of the days, whatever their status today: a holiday change must also reach
    people who left after that day (their final settlement still reads it)."""
    days = sorted({d if isinstance(d, date) else date.fromisoformat(str(d)[:10]) for d in days})
    if not days:
        return []
    lo, hi = days[0], days[-1]
    qs = (Employee.objects.for_company(company_id)
          .filter(Q(join_date__isnull=True) | Q(join_date__lte=hi))
          .filter(Q(exit_date__isnull=True) | Q(exit_date__gte=lo)))
    return [str(i) for i in qs.values_list('id', flat=True)]


def _entry_values(e: CatalogEntry) -> dict:
    """The holiday columns an entry gives. A day limited to some districts or to employees with disabilities is
    imported as optional until the holiday can carry that scope, so it is never a holiday for everyone."""
    scoped = bool(e.districts) or e.disability_only
    return {'gender_scope': e.gender, 'optional': e.optional or scoped}


def _company_rows(company_id: str, entries: list[CatalogEntry]) -> dict[tuple[str, str], dict]:
    days = [date.fromisoformat(e.ad) for e in entries]
    rows = (Holiday.objects.for_company(company_id).filter(branch__isnull=True, local_date__in=days)
            .values('id', 'local_date', 'name_en', 'gender_scope', 'optional'))
    return {(r['local_date'].isoformat(), r['name_en']): r for r in rows}


def _corrections(company_id: str, entries: list[CatalogEntry]) -> list[dict]:
    """Company-wide holidays that match an entry (same date and name) but differ from it."""
    have = _company_rows(company_id, entries)
    out = []
    for e in entries:
        row = have.get((e.ad, e.name_en))
        if not row:
            continue
        want = _entry_values(e)
        changes = [{'field': f, 'from': row[f], 'to': v} for f, v in want.items() if row[f] != v]
        if changes:
            out.append({'key': e.key, 'holidayId': str(row['id']), 'localDate': e.ad, 'nameEn': e.name_en,
                        'changes': changes, 'sourceRef': e.source_ref(), 'officialScope': e.official_scope,
                        'note': e.note})
    return out


def defaults(user: AuthUser, query: dict) -> dict:
    """GET /shifts/holidays/defaults?bsYear=: what the official list for the year would add, what waits for a MoHA
    notice, and how the company's existing holidays differ from the corrected list."""
    _require_attendance(user)
    b = validate(ImportDefaultIn, {'bsYear': _int(query.get('bsYear'))})
    entries = catalog_for(b['bsYear'])
    base = {'bsYear': b['bsYear'], 'years': catalog_years(), 'available': entries is not None}
    if entries is None:
        return {**base, 'total': 0, 'missing': 0, 'awaitingNotice': [], 'corrections': []}
    listed = dated(entries)
    have = _company_rows(user.company_id, listed)
    return {**base, 'total': len(listed), 'missing': sum(1 for e in listed if (e.ad, e.name_en) not in have),
            'awaitingNotice': [{'key': e.key, 'nameEn': e.name_en, 'officialScope': e.official_scope,
                                'sourceRef': e.source_ref(), 'note': e.note} for e in awaiting_notice(entries)],
            'corrections': _corrections(user.company_id, listed)}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def import_defaults(user: AuthUser, body: dict) -> dict:
    """POST /shifts/holidays/import-default {bsYear}: add the year's official holidays the company does not have yet.
    Holidays that already exist are left as they are (see `defaults` for the differences)."""
    _require_attendance(user)
    b = validate(ImportDefaultIn, body)
    entries = catalog_for(b['bsYear'])
    if entries is None:
        raise _no_list(b['bsYear'])
    listed = dated(entries)
    cid = user.company_id
    with transaction.atomic():
        Company.objects.select_for_update(no_key=True).filter(pk=cid).first()
        have = _company_rows(cid, listed)
        days = [date.fromisoformat(e.ad) for e in listed]
        bs = dict(BsCalendar.objects.filter(ad_date__in=days).values_list('ad_date', 'bs_date'))
        new = [Holiday(company_id=cid, branch=None, local_date=date.fromisoformat(e.ad), bs_date=bs.get(date.fromisoformat(e.ad)),
                       name_en=e.name_en, **_entry_values(e))
               for e in listed if (e.ad, e.name_en) not in have]
        Holiday.objects.bulk_create(new)
        inserted = sorted({h.local_date.isoformat() for h in new})
        if inserted:
            ids = employees_on(cid, inserted)
            enqueue_recompute([(e, d) for e in ids for d in inserted], 'holiday_import')
        audit('import', 'holiday', actor_id=user.id, after={'bsYear': b['bsYear'], 'inserted': len(new)})
    # The answer keeps its shape ({inserted, total}); the days awaiting a notice are in GET /holidays/defaults.
    return {'inserted': len(new), 'total': len(listed)}


def apply_defaults(user: AuthUser, body: dict) -> dict:
    """POST /shifts/holidays/defaults/apply {bsYear, keys}: bring the chosen existing holidays in line with the
    corrected official list (for example a national holiday imported as optional). Each change is audited with its
    before and after values; the days are recomputed where attendance is not locked."""
    _require_attendance(user)
    b = validate(ApplyDefaultsIn, body)
    entries = catalog_for(b['bsYear'])
    if entries is None:
        raise _no_list(b['bsYear'])
    cid = user.company_id
    wanted = set(b['keys'])
    with transaction.atomic():
        Company.objects.select_for_update(no_key=True).filter(pk=cid).first()
        found = {c['key']: c for c in _corrections(cid, dated(entries))}
        unknown = sorted(wanted - set(found))
        if unknown:
            raise BadRequestError(f"nothing to correct for: {', '.join(unknown)}")
        days = []
        for key in sorted(wanted):
            c = found[key]
            after = {ch['field']: ch['to'] for ch in c['changes']}
            Holiday.objects.filter(pk=c['holidayId']).update(**after)
            audit('update', 'holiday', actor_id=user.id, row_id=c['holidayId'],
                  before={ch['field']: ch['from'] for ch in c['changes']} | {'local_date': c['localDate'], 'name_en': c['nameEn']},
                  after=after | {'reason': 'official list correction', 'sourceRef': c['sourceRef']})
            days.append(c['localDate'])
        ids = employees_on(cid, days)
        enqueue_recompute([(e, d) for e in ids for d in days], 'holiday_changed')
    return {'applied': len(wanted), 'recomputeQueued': len(ids) * len(set(days))}
