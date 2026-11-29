"""
POST /api/v1/client-errors: a page of the React app failed to render (UX-001).

The app's error boundaries (frontend/src/components/ErrorBoundary.jsx) show "This page could not be shown" with a
reference code and send the error here, so a crash reaches the server log instead of only the person's screen. Nothing
is stored: each report becomes one log line (logger `hajiri.client`), with the reference the person can quote.

Anyone may report, signed in or not (the sign-in, careers and kiosk pages can fail too). The body is capped, every text
is shortened and stripped of control characters, and an in-process limit keeps one address or account from filling the
log. Reports carry what the browser knows of the failure; the app sends no form contents.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from hajiri.core.api import SameOriginAuthentication
from hajiri.files.parsers import json_parser

log = logging.getLogger('hajiri.client')

MAX_BYTES = 16 * 1024
WINDOW = 600.0                      # seconds
PER_SENDER = 20                     # reports per account or address in the window
OVERALL = 300                       # reports per process in the window
_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')
_LIMITS = {'reference': 32, 'message': 500, 'stack': 4000, 'componentStack': 4000, 'path': 300, 'build': 64,
           'kind': 32}

_lock = threading.Lock()
_sent: dict[str, deque] = {}
_all: deque = deque()


def _clean(value, limit: int) -> str:
    text = value if isinstance(value, str) else ('' if value is None else str(value))
    return _CONTROL.sub(' ', text)[:limit]


def _allowed(sender: str, now: float | None = None) -> bool:
    """Count this report; False once the sender or the process has reached its limit for the window."""
    now = time.monotonic() if now is None else now
    with _lock:
        while _all and now - _all[0] > WINDOW:
            _all.popleft()
        q = _sent.setdefault(sender, deque())
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= PER_SENDER or len(_all) >= OVERALL:
            return False
        q.append(now)
        _all.append(now)
        if len(_sent) > 5000:       # forget idle senders so the table stays small
            for key in [k for k, v in _sent.items() if not v]:
                del _sent[key]
        return True


def reset_limits() -> None:
    """Tests: start every sender from zero."""
    with _lock:
        _sent.clear()
        _all.clear()


class ClientErrorView(APIView):
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [AllowAny]
    parser_classes = [json_parser(MAX_BYTES)]

    @extend_schema(summary='Report a page that failed to render (logged, not stored)', request=dict, responses={204: None})
    def post(self, request):
        from hajiri.core.net import client_address
        user = getattr(request, 'user', None)
        user_id = getattr(user, 'id', None)
        sender = f'user:{user_id}' if user_id else f'ip:{client_address(request)}'
        if not _allowed(sender):
            return Response(status=204)
        body = request.data if isinstance(request.data, dict) else {}
        fields = {k: _clean(body.get(k), n) for k, n in _LIMITS.items()}
        fields.update(user=str(user_id) if user_id else None,
                      company=str(getattr(user, 'company_id', '') or '') or None,
                      agent=_clean(request.headers.get('User-Agent'), 200))
        log.warning('client error %s', json.dumps(fields, ensure_ascii=False, sort_keys=True))
        return Response(status=204)
