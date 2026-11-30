from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

urlpatterns = [
    path('api/v1/notifications/templates/<str:key>', api.TemplateView.as_view(), name='api-notification-template'),
]

router = SimpleRouter(trailing_slash=False)
router.register('api/v1/notifications', api.NotificationViewSet, basename='api-notification')
urlpatterns += router.urls
