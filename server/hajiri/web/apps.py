from django.apps import AppConfig


class WebConfig(AppConfig):
    name = 'hajiri.web'
    label = 'web'

    def ready(self):
        from . import checks  # noqa: F401  (registers the proxy and webhook system checks)
