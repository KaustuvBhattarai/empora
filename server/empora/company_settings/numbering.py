"""
Employee-code numbering (AD-26; Rigo's organisation code for employee IDs). The company profile holds a prefix, the
next number and the number of digits (company.profile: empCodePrefix, empCodeNext, empCodePad). Adding an employee
offers the next free code; HR may type another. When someone is added with a code of that form, the next number moves
past it. A company that set none of the three gets no suggestion and nothing changes.
"""
from __future__ import annotations

import re

from empora.core import settings_store
from empora.db.models import Employee

KEY = 'company.profile'


def _format(prefix: str, n: int, pad: int) -> str:
    return f'{prefix}{str(n).zfill(pad)}'


def _numbering(company_id: str) -> tuple[dict, str, int | None, int]:
    profile = settings_store.get_setting(company_id, KEY, {}) or {}
    return profile, profile.get('empCodePrefix') or '', profile.get('empCodeNext'), int(profile.get('empCodePad') or 0)


def next_code(company_id: str) -> dict:
    """The code to offer for a new employee: {'code': 'HKU-0042' | None}. Skips a number already taken."""
    _, prefix, nxt, pad = _numbering(company_id)
    if not prefix and nxt is None:
        return {'code': None}
    n = int(nxt or 1)
    taken = set(Employee.objects.for_company(company_id).filter(emp_code__startswith=prefix).values_list('emp_code', flat=True))
    for _ in range(100_000):
        code = _format(prefix, n, pad)
        if code not in taken:
            return {'code': code}
        n += 1
    return {'code': None}


def note_code_used(company_id: str, emp_code: str) -> None:
    """After an employee is added: move the next number past a code of the form prefix + digits."""
    profile, prefix, nxt, pad = _numbering(company_id)
    if not prefix and nxt is None:
        return
    m = re.fullmatch(re.escape(prefix) + r'(\d+)', emp_code or '')
    if not m:
        return
    used = int(m.group(1))
    if used >= int(nxt or 1):
        settings_store.put_setting(company_id, KEY, {**profile, 'empCodeNext': used + 1})
