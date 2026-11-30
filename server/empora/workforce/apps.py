from django.apps import AppConfig


class WorkforceConfig(AppConfig):
    name = 'empora.workforce'
    label = 'workforce'

    def ready(self):
        # The decision handler, inbox summary and makers of allowance requests (PS-23).
        from . import allowance_requests
        allowance_requests.register()
