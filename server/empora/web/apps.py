from django.apps import AppConfig


class WebConfig(AppConfig):
    name = 'empora.web'
    label = 'web'

    def ready(self):
        from empora.core import checks as core_checks  # noqa: F401  (keys, secrets and database roles)

        from . import checks  # noqa: F401  (registers the proxy and webhook system checks)
