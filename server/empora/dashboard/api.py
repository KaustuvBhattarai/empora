"""JSON endpoints of the dashboard module under /api/v1/dashboard (the TS paths of dashboard/routes.ts): the executive
dashboard (HR, managers, executives) and the employee home. Rules live in services.py."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes
from rest_framework.response import Response

from empora.core.api import SameOriginAuthentication

from . import services

# The React app sends the session cookie with fetch() and no CSRF token: the Origin is checked instead (the TS
# sameOriginGuard). Bearer requests pass unchanged.
AUTH = [SameOriginAuthentication]


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def executive(request):
    body = services.executive(request.user)
    # The Overview's trend lines and today's leave (services.daily_figures), for the same day as the rest.
    body['daily'] = services.daily_figures(request.user, body['date'])
    return Response(body)


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def workforce(request):
    """Rigo's Core HR dashboard figures (CH-21) for the company or, with ?scope=group, the group."""
    return Response(services.workforce_for(request.user, request.query_params.dict()))


@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def me(request):
    return Response(services.me(request.user))


@extend_schema(responses=dict, summary="Leave & Time dashboard (RigoHR): today, yesterday or the day before")
@api_view(['GET'])
@authentication_classes(AUTH)
def leave_time(request):
    return Response(services.leave_time(request.user, request.query_params.get('date') or None))


@extend_schema(responses=dict, summary="Whereabout (RigoHR): one person today and the next 7 days")
@api_view(['GET'])
@authentication_classes(AUTH)
def whereabout(request):
    return Response(services.whereabout(request.user, request.query_params.get('employeeId') or ''))
@extend_schema(responses=dict)
@api_view(['GET'])
@authentication_classes(AUTH)
def me_cards(request):
    """The self-service Home cards (CH-25): next holidays, requests waiting for the person, team events."""
    from .home_cards import home_cards
    return Response(home_cards(request.user))
