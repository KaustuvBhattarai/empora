from django.apps import AppConfig


class PeopleConfig(AppConfig):
    name = 'empora.people'
    label = 'people'

    def ready(self):
        # Profile change requests are decided in the approval inbox: wire the handler and the inbox summary.
        from .change_requests import register
        register()
        # Mass events (EV-16): one approval for a batch of career events.
        from .mass_events import register as register_mass_events
        register_mass_events()
