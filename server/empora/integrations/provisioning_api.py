"""
Accounts made from employee records (AD-7): who has no account yet, "Create accounts" (Pending, nobody invited) and
"Invite" (only when HR presses it). The services (empora.core.provisioning) check the role and the company; these
views only need a signed-in caller with a real password.
"""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from empora.core import provisioning, recovery
from empora.core.api import HasRole

from .auth_api import AUTH


@extend_schema(responses=OpenApiTypes.OBJECT, summary='Employees without an account (HR)')
@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([HasRole('hr')])
def user_candidates(request):
    return Response(provisioning.candidates(request.user, request.query_params.dict()))


@extend_schema(request=provisioning.CreateAccountsIn, responses={201: OpenApiTypes.OBJECT},
               summary='Create pending accounts for employees (HR); nobody is invited')
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([HasRole('hr')])
@parser_classes([JSONParser])
def user_bulk_create(request):
    return Response(provisioning.create_accounts(request.user, request.data), status=201)


@extend_schema(request=provisioning.InviteIn, responses=OpenApiTypes.OBJECT, summary='Invite people to their accounts (HR)')
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([HasRole('hr')])
@parser_classes([JSONParser])
def user_invite(request):
    """'email' sends each person a set-password link; 'phone' answers their sign-in PINs once (never stored in clear,
    and the answer is not cached)."""
    out = provisioning.invite(request.user, request.data, base=recovery.link_base(request, by_email=True))
    res = Response(out)
    res['Cache-Control'] = 'private, no-store'
    return res
