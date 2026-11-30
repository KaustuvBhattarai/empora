from django.apps import AppConfig


class PeopleConfig(AppConfig):
    name = 'empora.people'
    label = 'people'

    def ready(self):
        # Profile change requests are decided in the approval inbox: wire the handler and the inbox summary.
        from .change_requests import register
        register()
        # Branch and department head appointments and their completion (docs/rigo-parity CH-8).
        from .heads import register as register_heads
        register_heads()
