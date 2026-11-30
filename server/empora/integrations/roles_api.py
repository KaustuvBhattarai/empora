"""Custom roles (docs/rigo-parity/10-admin.md AD-10): /api/v1/roles. The service (empora.core.custom_roles) checks
who may read (HR and admin) and change (admin) them."""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from empora.core import custom_roles
from empora.core.api import IsSignedIn, SameOriginAuthentication
from empora.core.validation import parse_uuid

AUTH = [SameOriginAuthentication]


@extend_schema(methods=['GET'], responses=OpenApiTypes.OBJECT, summary='Custom roles and the rights catalogue (HR)')
@extend_schema(methods=['POST'], request=custom_roles.RoleIn, responses={201: OpenApiTypes.OBJECT},
               summary='Create a custom role (admin)')
@api_view(['GET', 'POST'])
@authentication_classes(AUTH)
@permission_classes([IsSignedIn])
def roles(request):
    if request.method == 'POST':
        return Response({'role': custom_roles.create_role(request.user, request.data)}, status=201)
    return Response(custom_roles.list_roles(request.user))


@extend_schema(request=custom_roles.RoleChangeIn, responses=OpenApiTypes.OBJECT,
               summary='Rename, describe, disable or enable a custom role (admin)')
@api_view(['PATCH'])
@authentication_classes(AUTH)
@permission_classes([IsSignedIn])
def role(request, role_id):
    return Response({'role': custom_roles.update_role(request.user, parse_uuid(role_id), request.data)})


@extend_schema(request=custom_roles.RightsIn, responses=OpenApiTypes.OBJECT, summary="Replace a custom role's rights (admin)")
@api_view(['PUT'])
@authentication_classes(AUTH)
@permission_classes([IsSignedIn])
def role_rights(request, role_id):
    return Response({'role': custom_roles.set_rights(request.user, parse_uuid(role_id), request.data)})


@extend_schema(request=custom_roles.HoldersIn, responses=OpenApiTypes.OBJECT, summary='Give a custom role to accounts (admin)')
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsSignedIn])
def role_assign(request, role_id):
    return Response({'role': custom_roles.assign(request.user, parse_uuid(role_id), request.data)})


@extend_schema(request=custom_roles.HoldersIn, responses=OpenApiTypes.OBJECT, summary='Take a custom role away (admin)')
@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsSignedIn])
def role_unassign(request, role_id):
    return Response({'role': custom_roles.unassign(request.user, parse_uuid(role_id), request.data)})
