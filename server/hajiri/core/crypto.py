"""Field encryption, password hashing and tokens. Port of apps/api/src/crypto.ts; the formats are byte-compatible."""
from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import os
import re
import secrets
from functools import cache
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings


class FieldCipher:
    """
    Field-level encryption for PAN, bank accounts and biometric templates (plan §12.2, §9.1 decision 5).
    AES-256-GCM with a 32-byte key from DATA_ENCRYPTION_KEY (base64). Layout:
        version(1) | iv(12) | tag(16) | ciphertext
    One versioned key for now; the format is already envelope-shaped so it can be re-wrapped without a schema change.
    """

    def __init__(self, key: bytes, key_version: int = 1):
        if len(key) != 32:
            raise ValueError('DATA_ENCRYPTION_KEY must be 32 bytes (base64 of 32 random bytes)')
        self._key = key
        self._aead = AESGCM(key)
        self.key_version = key_version

    @classmethod
    def from_base64(cls, b64: str) -> FieldCipher:
        return cls(base64.b64decode(b64))

    def encrypt(self, plaintext: str, aad: str) -> bytes:
        iv = os.urandom(12)
        sealed = self._aead.encrypt(iv, plaintext.encode('utf-8'), aad.encode('utf-8'))
        # cryptography returns ciphertext | tag; the stored layout puts the tag first.
        return bytes([self.key_version]) + iv + sealed[-16:] + sealed[:-16]

    def decrypt(self, blob: bytes, aad: str) -> str:
        blob = bytes(blob)
        if len(blob) < 29:
            raise ValueError('ciphertext too short')
        iv, tag, ct = blob[1:13], blob[13:29], blob[29:]
        return self._aead.decrypt(iv, ct + tag, aad.encode('utf-8')).decode('utf-8')

    def blind_index(self, value: str) -> str:
        """Deterministic blind index for equality lookups on encrypted fields (e.g. PAN)."""
        return hmac.new(self._key, ('bidx:' + value.strip().upper()).encode('utf-8'), hashlib.sha256).hexdigest()[:32]


@cache
def field_cipher() -> FieldCipher:
    if not settings.DATA_ENCRYPTION_KEY:
        raise RuntimeError('DATA_ENCRYPTION_KEY is not set')
    return FieldCipher.from_base64(settings.DATA_ENCRYPTION_KEY)


# ---------------------------------------------------------------- passwords
# scrypt with a server-side pepper; parameters are stored with the hash so they can be raised later.
SCRYPT_N, SCRYPT_R, SCRYPT_P, KEYLEN = 1 << 15, 8, 1, 64
_MAXMEM = 128 * 1024 * 1024


def _pepper(pepper: str | None) -> str:
    return settings.PASSWORD_PEPPER if pepper is None else pepper


def hash_password(password: str, pepper: str | None = None) -> str:
    salt = os.urandom(16)
    key = hashlib.scrypt((password + _pepper(pepper)).encode('utf-8'), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                         maxmem=_MAXMEM, dklen=KEYLEN)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}'


# A well-formed hash, with the usual cost, that no password matches. Checking against it when there is no account (or no
# kiosk PIN) takes as long as a real check, so the time of an answer does not tell whether one exists.
DUMMY_PASSWORD_HASH = ('scrypt$32768$8$1$AAAAAAAAAAAAAAAAAAAAAA==$'
                       'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')


def verify_password(password: str, stored: str, pepper: str | None = None) -> bool:
    parts = stored.split('$')
    if len(parts) != 6 or parts[0] != 'scrypt' or not all(parts[1:]):
        return False
    _, n, r, p, salt_b64, hash_b64 = parts
    expected = base64.b64decode(hash_b64)
    actual = hashlib.scrypt((password + _pepper(pepper)).encode('utf-8'), salt=base64.b64decode(salt_b64), n=int(n),
                            r=int(r), p=int(p), maxmem=_MAXMEM, dklen=len(expected))
    return hmac.compare_digest(actual, expected)


_COMMON = {'password1234', 'hajiri123456', '123456789012', 'qwertyuiop12'}
# Django ships the 20,000 most common passwords of large breaches (django/contrib/auth/common-passwords.txt.gz).
_BUILT_IN_BLOCKLIST = Path(__import__('django.contrib.auth', fromlist=['auth']).__file__).parent / 'common-passwords.txt.gz'
# Keyboard and number runs, read forwards or backwards and repeated: '123456789012', 'qwertyuiopas', 'zyxwvutsrqpo'.
_RUNS = ('abcdefghijklmnopqrstuvwxyz', '0123456789', 'qwertyuiopasdfghjklzxcvbnm', '1qaz2wsx3edc4rfv5tgb6yhn7ujm8ik9ol0p',
         '1q2w3e4r5t6y7u8i9o0p', 'qazwsxedcrfvtgbyhnujmikolp')
_EDGES = re.compile(r'^[\W\d_]+|[\W\d_]+$')


def _read_list(path: str | Path) -> set[str]:
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8', errors='replace') as f:
        return {w for w in (line.strip().lower() for line in f) if w and not w.startswith('#')}


@cache
def _blocklist() -> frozenset[str]:
    """Common passwords: Django's list, ours, and PASSWORD_BLOCKLIST_FILE (one per line, plain or .gz) if set."""
    words = set(_COMMON) | _read_list(_BUILT_IN_BLOCKLIST)
    extra = getattr(settings, 'PASSWORD_BLOCKLIST_FILE', '')
    if extra:
        words |= _read_list(extra)
    return frozenset(words)


def _is_run(s: str) -> bool:
    return len(s) >= 4 and any(s in seq * (len(s) // len(seq) + 2) or s[::-1] in seq * (len(s) // len(seq) + 2)
                               for seq in _RUNS)


def _is_periodic(s: str) -> bool:
    """One short chunk repeated: 'abcabcabcabc', 'passpasspass', '121212121212'."""
    return any(s == (s[:k] * (len(s) // k + 1))[:len(s)] for k in range(1, len(s) // 2 + 1))


def _context_words(context) -> set[str]:
    """The parts of a name or e-mail address (before the @) of three letters or more."""
    words = set()
    for item in context or ():
        for part in re.split(r'[^\w]+|_', (item or '').lower().split('@')[0]):
            if len(part) >= 3:
                words.add(part)
    return words


def _uses_context(low: str, base: str, context) -> bool:
    """The password is a name part with digits or symbols around it ('Sita@2025!!!'), or holds a longer one (five
    letters or more, so 'anil' does not refuse 'vanilla')."""
    return any(base == w or (len(w) >= 5 and w in low) for w in _context_words(context))


def password_policy_error(pw: str, *, context=()) -> str | None:
    """
    NIST SP 800-63B-4: length over composition, at least 12 characters (plan §12.4), and no password that is known or
    easy to guess (SEC-A-27 note 1): a common password from breach lists, or one with a common word and only digits or
    symbols around it ('Password2024!'), a keyboard or number run, one short chunk repeated, or the person's own name or
    e-mail address (`context`).
    """
    if len(pw) < 12:
        return 'Password must be at least 12 characters'
    if len(pw) > 128:
        return 'Password must be at most 128 characters'
    low = pw.lower()
    if len(set(low)) < 4 or _is_periodic(low):
        return 'Password is too repetitive'
    base = _EDGES.sub('', low)
    blocklist = _blocklist()
    if low in blocklist or low.strip() in blocklist or (base and base in blocklist):
        return 'Password is too common'
    if _is_run(low) or (base and _is_run(base)) or _is_run(re.sub(r'[\W_]+', '', low)):
        return 'Password is too easy to guess (a run such as 1234 or qwerty)'
    if _uses_context(low, base, context):
        return 'Password must not contain your name or e-mail address'
    return None


def random_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(s: str) -> str:
    """Keyed hash used for session and token lookups (the key is a fixed label, as in the TS API)."""
    return hmac.new(b'hajiri-session', s.encode('utf-8'), hashlib.sha256).hexdigest()
