"""
Self-onboarding endpoints (people/onboarding.py). The employee's own (/people/me/onboarding...) stay open while their
onboarding is pending (core/api.ONBOARDING_PREFIX); HR's settings are under /people/onboarding/policy.
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from . import onboarding as svc
from .api import ApiView


class MyOnboardingView(ApiView):
    @extend_schema(operation_id='people_my_onboarding', responses=dict)
    def get(self, request):
        return Response(svc.state(request.user))


class MyOnboardingStepView(ApiView):
    @extend_schema(operation_id='people_my_onboarding_step', request=dict, responses=dict)
    def put(self, request, section):
        return Response(svc.save_step(request.user, section, request.data))


class MyOnboardingPhotoView(ApiView):
    @extend_schema(operation_id='people_my_onboarding_photo', request=dict, responses=dict)
    def post(self, request):
        return Response(svc.save_photo(request.user, request.data))


class MyOnboardingSubmitView(ApiView):
    @extend_schema(operation_id='people_my_onboarding_submit', request=None, responses=dict)
    def post(self, request):
        return Response(svc.submit(request.user))


class OnboardingPolicyView(ApiView):
    @extend_schema(operation_id='people_onboarding_policy_get', responses=dict)
    def get(self, request):
        return Response(svc.get_policy(request.user))

    @extend_schema(operation_id='people_onboarding_policy_put', request=dict, responses=dict)
    def put(self, request):
        return Response(svc.put_policy(request.user, request.data))


class OnboardingListView(ApiView):
    @extend_schema(operation_id='people_onboarding_list', responses=dict)
    def get(self, request):
        return Response(svc.hr_list(request.user, request.query_params.dict()))


class OnboardingRemindView(ApiView):
    @extend_schema(operation_id='people_onboarding_remind', request=dict, responses=dict)
    def post(self, request):
        return Response(svc.remind(request.user, request.data))


class OnboardingAskView(ApiView):
    @extend_schema(operation_id='people_onboarding_ask', request=dict, responses=dict)
    def post(self, request):
        return Response(svc.ask(request.user, request.data))


class OnboardingWaiveView(ApiView):
    @extend_schema(operation_id='people_onboarding_waive', request=dict, responses=dict)
    def post(self, request, employee_id):
        return Response(svc.waive(request.user, employee_id, request.data))
