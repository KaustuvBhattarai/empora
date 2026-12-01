"""
E-signature JSON API under /api/v1/esign. DRF views with the project defaults (empora.core.api); every rule lives in
services.py. Part of the 'documents' feature. HR endpoints check the role in the service; signer endpoints answer only
the request's own signers (others get 404).
"""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from empora.core.api import FeatureEnabled, IsSignedIn, SameOriginAuthentication
from empora.files.parsers import json_parser
from empora.files.store import stored_file_response
from empora.integrations.auth_api import _reauthenticate
from empora.web.views import client_ip

from . import compose, services
from .serializers import DeclineIn, RequestIn, SavedSignatureIn, SignIn, VoidIn

FILE = {(200, 'application/pdf'): OpenApiTypes.BINARY}
#: A signature and initials as PNG data URLs, or HR's own fields with pictures (a logo, a stamp).
BODY_MAX = 4_400_000


class ApiView(APIView):
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [IsSignedIn, FeatureEnabled('documents')]
    parser_classes = [json_parser(BODY_MAX)]


# ---------------------------------------------------------------- HR

class SummaryView(ApiView):
    @extend_schema(operation_id='esign_summary', responses=dict)
    def get(self, request):
        return Response(services.summary(request.user))


class RequestsView(ApiView):
    @extend_schema(operation_id='esign_requests', responses=dict)
    def get(self, request):
        return Response({'requests': services.list_requests(request.user, request.query_params.dict())})

    @extend_schema(operation_id='esign_request_create', request=RequestIn, responses={201: dict})
    def post(self, request):
        return Response({'request': services.create_request(request.user, request.data)}, status=status.HTTP_201_CREATED)


class UploadPagesView(ApiView):
    @extend_schema(operation_id='esign_upload_pages', responses=dict)
    def get(self, request, file_id):
        return Response(services.placement_info(request.user, file_id))


class RequestView(ApiView):
    @extend_schema(operation_id='esign_request', responses=dict)
    def get(self, request, id):
        return Response({'request': services.get_request(request.user, id)})

    @extend_schema(operation_id='esign_request_update', request=RequestIn, responses=dict)
    def put(self, request, id):
        return Response({'request': services.update_request(request.user, id, request.data)})


class SendView(ApiView):
    @extend_schema(operation_id='esign_request_send', request=None, responses=dict)
    def post(self, request, id):
        return Response({'request': services.send_request(request.user, id)})


class RemindView(ApiView):
    @extend_schema(operation_id='esign_request_remind', request=None, responses=dict)
    def post(self, request, id):
        return Response(services.remind(request.user, id))


class VoidView(ApiView):
    @extend_schema(operation_id='esign_request_void', request=VoidIn, responses=dict)
    def post(self, request, id):
        return Response({'request': services.void_request(request.user, id, request.data)})


class EventsView(ApiView):
    @extend_schema(operation_id='esign_request_events', responses=dict)
    def get(self, request, id):
        return Response({'events': services.events(request.user, id)})


# ---------------------------------------------------------------- writing a document (HR)

class SamplesView(ApiView):
    @extend_schema(operation_id='esign_samples', responses=dict)
    def get(self, request):
        return Response(compose.samples(request.user))


class SampleView(ApiView):
    @extend_schema(operation_id='esign_sample', responses=dict)
    def get(self, request, sample_id):
        return Response(compose.sample(request.user, sample_id))


class ComposeSetupView(ApiView):
    @extend_schema(operation_id='esign_compose_setup', responses=dict)
    def get(self, request):
        return Response(compose.setup(request.user))


#: A written document with its pictures (the body up to 3 MB of text and pictures, a logo up to 2 MB).
COMPOSE_MAX = 6_000_000


class ComposePreviewView(ApiView):
    """The written document as the PDF it will be signed as (details still blank are highlighted)."""
    parser_classes = [json_parser(COMPOSE_MAX)]

    @extend_schema(operation_id='esign_compose_preview', request=compose.ComposeIn, responses=FILE)
    def post(self, request):
        import json

        from django.http import HttpResponse
        data, missing = compose.preview(request.user, request.data)
        res = HttpResponse(data, content_type='application/pdf')
        # The details still blank, for the page to offer to fill in: [{"key", "label"}] as JSON (ASCII, escaped).
        res['X-Missing-Details'] = json.dumps(missing, ensure_ascii=True)
        res['Access-Control-Expose-Headers'] = 'X-Missing-Details'
        res['Cache-Control'] = 'private, no-store'
        res['X-Content-Type-Options'] = 'nosniff'
        res['Content-Disposition'] = 'inline; filename="preview.pdf"'
        return res


class ComposeView(ApiView):
    """The written document made into the PDF to sign: an upload the send wizard continues with."""
    parser_classes = [json_parser(COMPOSE_MAX)]

    @extend_schema(operation_id='esign_compose', request=compose.ComposeIn, responses={201: dict})
    def post(self, request):
        return Response(compose.compose(request.user, request.data), status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------- signers (and HR)

class MySignatureView(APIView):
    """The person's own saved signature. Any signed-in person (not tied to the documents feature: it is theirs)."""
    authentication_classes = [SameOriginAuthentication]
    permission_classes = [IsSignedIn]
    parser_classes = [json_parser(BODY_MAX)]

    @extend_schema(operation_id='esign_my_signature', responses=dict)
    def get(self, request):
        return Response(services.my_signature(request.user))

    @extend_schema(operation_id='esign_my_signature_save', request=SavedSignatureIn, responses=dict)
    def put(self, request):
        return Response(services.save_my_signature(request.user, request.data))

    @extend_schema(operation_id='esign_my_signature_delete', responses=dict)
    def delete(self, request):
        return Response(services.delete_my_signature(request.user))


class MineView(ApiView):
    @extend_schema(operation_id='esign_mine', responses=dict)
    def get(self, request):
        return Response({'requests': services.my_requests(request.user)})


class OriginalView(ApiView):
    @extend_schema(operation_id='esign_request_original', responses=FILE)
    def get(self, request, id):
        return stored_file_response(services.original_pdf(request.user, id),
                                    download=request.query_params.get('download') == '1')


class SignedView(ApiView):
    @extend_schema(operation_id='esign_request_signed', responses=FILE)
    def get(self, request, id):
        return stored_file_response(services.signed_pdf(request.user, id),
                                    download=request.query_params.get('download') == '1')


class ViewedView(ApiView):
    @extend_schema(operation_id='esign_request_viewed', request=None, responses=dict)
    def post(self, request, id):
        return Response(services.mark_viewed(request.user, id, client_ip(request)))


class SignView(ApiView):
    @extend_schema(operation_id='esign_request_sign', request=SignIn, responses=dict)
    def post(self, request, id):
        body = request.data if isinstance(request.data, dict) else {}
        # The password is checked under the reauth limiter (a wrong one is counted, and past the limit nothing is
        # checked), before anything is recorded.
        _reauthenticate(request, services.check_password, request.user, str(body.get('password') or ''))
        result = services.sign(request.user, id, body, ip=client_ip(request),
                               user_agent=request.headers.get('User-Agent'))
        return Response({'request': result})


class DeclineView(ApiView):
    @extend_schema(operation_id='esign_request_decline', request=DeclineIn, responses=dict)
    def post(self, request, id):
        return Response({'request': services.decline(request.user, id, request.data, ip=client_ip(request))})


class VerifyView(ApiView):
    @extend_schema(operation_id='esign_request_verify', responses=dict)
    def get(self, request, id):
        return Response(services.verify(request.user, id))
