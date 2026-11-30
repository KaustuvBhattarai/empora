from django.apps import AppConfig


class ContractorsConfig(AppConfig):
    name = 'empora.contractors'
    label = 'contractors'

    def ready(self):
        # The approval of a contractor payment: decision handler, inbox summary and who made it.
        from . import services
        services.register()
