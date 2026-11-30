from django.urls import path

from . import api

urlpatterns = [
    # JSON API (the TS routes under /api/v1/dashboard; api.py).
    path('api/v1/dashboard/executive', api.executive, name='api_executive'),
    path('api/v1/dashboard/me', api.me, name='api_me'),
    # RigoHR's Leave & Time dashboard and its Whereabout (AT-16).
    path('api/v1/dashboard/leave-time', api.leave_time, name='api_leave_time'),
    path('api/v1/dashboard/whereabout', api.whereabout, name='api_whereabout'),
    path('api/v1/dashboard/me/cards', api.me_cards, name='api_me_cards'),
    path('api/v1/dashboard/workforce', api.workforce, name='api_workforce'),
]
