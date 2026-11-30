"""
Signed tokens for kiosks (SEC-A-16, SEC-B-12). Rotating QR badges come in two schemes:

- HQ1 (legacy, the TypeScript format): an HMAC keyed with data key version 1 itself, over upper-cased text;
- HQ2: HMAC-SHA256 with the 'kiosk-badge' HKDF subkey, compared exactly (case matters), verified under every configured
  key version.

Badges are shown in HQ1 until an operator sets KIOSK_BADGE_SCHEME=derived; HQ1 badges are accepted until
KIOSK_LEGACY_BADGES=false (docs/security/KEY_MANAGEMENT.md §2).

Identification tickets (KT2) use their own subkey ('kiosk-ticket'), keep the case of everything they cover, are compared
exactly, sign how the person identified (qr or pin) as a field of its own, and are used once (use_ticket, a row in
kiosk_ticket_use shared by every web process). The earlier tickets, signed with the case-insensitive legacy HMAC, are no
longer accepted; they lived two minutes.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import threading
import time

from django.conf import settings

from empora.core.crypto import field_cipher


def _sign(s: str) -> str:
    """The legacy (HQ1) signature: case-insensitive, keyed with the data key itself. Verification only, and minting
    while KIOSK_BADGE_SCHEME is legacy."""
    return field_cipher().blind_index(s).lower()


def _mac(purpose: str, version: int, s: str) -> str:
    return hmac.new(field_cipher().subkey(purpose, version), s.encode('utf-8'), hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    return len(a) == len(b) and hmac.compare_digest(a.encode(), b.encode())


def _now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------- QR badge (rotating, 30 s windows)
QR_WINDOW_MS = 30_000


def qr_window(now: int | None = None) -> int:
    return (now if now is not None else _now_ms()) // QR_WINDOW_MS


def qr_token(employee_id: str, version: int, window: int | None = None, scheme: str | None = None) -> str:
    """The badge for one window. `version` is the employee's badge version (bumped when the PIN is reset)."""
    w = qr_window() if window is None else window
    if (scheme or settings.KIOSK_BADGE_SCHEME) == 'derived':
        return f'HQ2.{employee_id}.{w}.{_mac("kiosk-badge", field_cipher().active, f"kqr2|{employee_id}|{w}|{version}")}'
    return f'HQ1.{employee_id}.{w}.{_sign(f"kqr|{employee_id}|{w}|{version}")}'


_QR = re.compile(r'^HQ1\.([0-9a-f-]{36})\.(\d{1,12})\.([0-9a-f]{32})$')
_QR2 = re.compile(r'^HQ2\.([0-9a-f-]{36})\.(\d{1,12})\.([0-9a-f]{64})$')


def parse_qr(token: str) -> dict | None:
    """The employee and window a scanned badge claims (the signature is checked once the version is known)."""
    token = token.strip()
    for scheme, pattern in (('HQ2', _QR2), ('HQ1', _QR)):
        m = pattern.match(token)
        if m:
            return {'employeeId': m.group(1), 'window': int(m.group(2)), 'sig': m.group(3), 'scheme': scheme}
    return None


def verify_qr(p: dict, version: int, now: int | None = None) -> bool:
    """Valid for the current window and one either side (clock drift, a slow scan). HQ1 only while legacy badges are
    accepted."""
    if abs(p['window'] - qr_window(now)) > 1:
        return False
    if p.get('scheme', 'HQ1') == 'HQ2':
        text = f"kqr2|{p['employeeId']}|{p['window']}|{version}"
        return any(_same(p['sig'], _mac('kiosk-badge', v, text)) for v in field_cipher().versions)
    if not settings.KIOSK_LEGACY_BADGES:
        return False
    return _same(p['sig'], _sign(f"kqr|{p['employeeId']}|{p['window']}|{version}"))


# ---------------------------------------------------------------- identify -> punch ticket (2 minutes, one kiosk)
TICKET_TTL_MS = 2 * 60_000


METHODS = ('qr', 'pin')


def _ticket_text(kiosk_id: str, employee_id: str, exp: int, method: str, nonce: str) -> str:
    return f'kt2|{kiosk_id}|{employee_id}|{exp}|{method}|{nonce}'


def issue_ticket(kiosk_id: str, employee_id: str, now: int | None = None, via_qr: bool = False,
                 method: str | None = None) -> str:
    """KT2.<kiosk>.<employee>.<expiry ms>.<qr|pin>.<nonce>.<HMAC-SHA256 with the kiosk-ticket subkey>."""
    method = method or ('qr' if via_qr else 'pin')
    if method not in METHODS:
        raise ValueError(f'unknown identification method {method!r}')
    exp = (now if now is not None else _now_ms()) + TICKET_TTL_MS
    nonce = base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip('=')
    mac = _mac('kiosk-ticket', field_cipher().active, _ticket_text(kiosk_id, employee_id, exp, method, nonce))
    return f'KT2.{kiosk_id}.{employee_id}.{exp}.{method}.{nonce}.{mac}'


_TICKET = re.compile(r'^KT2\.([0-9a-f-]{36})\.([0-9a-f-]{36})\.(\d{13})\.(qr|pin)\.([A-Za-z0-9_-]{22})\.([0-9a-f]{64})$')


def verify_ticket(ticket: str, kiosk_id: str, now: int | None = None) -> dict | None:
    """The ticket's employee, nonce and method, or None when it is not this kiosk's, has expired or was altered (any
    change of case included). Whether it was already used is use_ticket's question."""
    m = _TICKET.match(ticket)
    if not m or m.group(1) != kiosk_id:
        return None
    exp = int(m.group(3))
    if exp < (now if now is not None else _now_ms()):
        return None
    text = _ticket_text(m.group(1), m.group(2), exp, m.group(4), m.group(5))
    if not any(_same(m.group(6), _mac('kiosk-ticket', v, text)) for v in field_cipher().versions):
        return None
    return {'employeeId': m.group(2), 'nonce': m.group(5), 'method': m.group(4), 'viaQr': m.group(4) == 'qr',
            'expiresMs': exp}


def use_ticket(t: dict, kiosk_id: str) -> bool:
    """Record the ticket as used: True the first time, False after (in any web process). Call it in the transaction
    that records the punch, so a punch that fails leaves the ticket usable for the retry."""
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute('INSERT INTO kiosk_ticket_use (nonce, kiosk_id, employee_id, expires_at) '
                    "VALUES (%s, %s, %s, to_timestamp(%s / 1000.0)) ON CONFLICT (nonce) DO NOTHING",
                    [t['nonce'], kiosk_id, t['employeeId'], t['expiresMs']])
        return cur.rowcount == 1


def purge_used_tickets() -> int:
    """Forget used tickets an hour after they expired (they can no longer be presented)."""
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("DELETE FROM kiosk_ticket_use WHERE expires_at < now() - interval '1 hour'")
        return cur.rowcount


# ---------------------------------------------------------------- pairing codes and PINs
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # no 0/O, 1/I


def pairing_code() -> str:
    b = os.urandom(8)
    s = ''.join(CODE_ALPHABET[x % len(CODE_ALPHABET)] for x in b)
    return f'{s[:4]}-{s[4:]}'


def normalise_pairing_code(c: str) -> str:
    return re.sub(r'[^A-Z0-9]', '', c.upper())


def weak_pin(pin: str) -> bool:
    """PINs anyone would guess first are refused."""
    if re.fullmatch(r'(\d)\1+', pin):
        return True
    digits = [int(c) for c in pin]
    up = all(i == 0 or d == (digits[i - 1] + 1) % 10 for i, d in enumerate(digits))
    down = all(i == 0 or d == (digits[i - 1] + 9) % 10 for i, d in enumerate(digits))
    return up or down or pin in ('1212', '2580', '0852', '1122', '112233', '121212', '123123')


# ---------------------------------------------------------------- in-memory rate limiting (per process)
_hits: dict[str, list[int]] = {}
_lock = threading.Lock()


def allow(key: str, limit: int, window_ms: int, now: int | None = None) -> bool:
    """True if `key` has made fewer than `limit` calls in the last `window_ms` (and records this one)."""
    now = now if now is not None else _now_ms()
    with _lock:
        lst = [t for t in _hits.get(key, []) if t > now - window_ms]
        if len(lst) >= limit:
            _hits[key] = lst
            return False
        lst.append(now)
        _hits[key] = lst
        if len(_hits) > 10_000:
            for k in [k for k, v in _hits.items() if not any(t > now - window_ms for t in v)]:
                del _hits[k]
        return True


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()
