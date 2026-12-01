from django.urls import path

from . import api

P = 'api/v1/esign'

urlpatterns = [
    path(f'{P}/summary', api.SummaryView.as_view(), name='api_esign_summary'),
    path(f'{P}/mine', api.MineView.as_view(), name='api_esign_mine'),
    path(f'{P}/my-signature', api.MySignatureView.as_view(), name='api_esign_my_signature'),
    path(f'{P}/uploads/<str:file_id>/pages', api.UploadPagesView.as_view(), name='api_esign_upload_pages'),
    path(f'{P}/samples', api.SamplesView.as_view(), name='api_esign_samples'),
    path(f'{P}/samples/<str:sample_id>', api.SampleView.as_view(), name='api_esign_sample'),
    path(f'{P}/compose/setup', api.ComposeSetupView.as_view(), name='api_esign_compose_setup'),
    path(f'{P}/compose/preview', api.ComposePreviewView.as_view(), name='api_esign_compose_preview'),
    path(f'{P}/compose', api.ComposeView.as_view(), name='api_esign_compose'),
    path(f'{P}/requests', api.RequestsView.as_view(), name='api_esign_requests'),
    path(f'{P}/requests/<str:id>', api.RequestView.as_view(), name='api_esign_request'),
    path(f'{P}/requests/<str:id>/send', api.SendView.as_view(), name='api_esign_send'),
    path(f'{P}/requests/<str:id>/remind', api.RemindView.as_view(), name='api_esign_remind'),
    path(f'{P}/requests/<str:id>/void', api.VoidView.as_view(), name='api_esign_void'),
    path(f'{P}/requests/<str:id>/events', api.EventsView.as_view(), name='api_esign_events'),
    path(f'{P}/requests/<str:id>/original', api.OriginalView.as_view(), name='api_esign_original'),
    path(f'{P}/requests/<str:id>/signed', api.SignedView.as_view(), name='api_esign_signed'),
    path(f'{P}/requests/<str:id>/viewed', api.ViewedView.as_view(), name='api_esign_viewed'),
    path(f'{P}/requests/<str:id>/sign', api.SignView.as_view(), name='api_esign_sign'),
    path(f'{P}/requests/<str:id>/decline', api.DeclineView.as_view(), name='api_esign_decline'),
    path(f'{P}/requests/<str:id>/verify', api.VerifyView.as_view(), name='api_esign_verify'),
]
