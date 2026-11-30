from django.apps import AppConfig


class PeopleConfig(AppConfig):
    name = 'empora.people'
    label = 'people'

    def ready(self):
        # Profile change requests are decided in the approval inbox: wire the handler and the inbox summary.
        from .change_requests import register
        from .proxies import register as register_proxies
        register()
        # Requests filed by a named proxy (Access authority, CH-15) are never put to that proxy to decide.
        register_proxies()
        # Branch and department head appointments and their completion (docs/rigo-parity CH-8).
        from .heads import register as register_heads
        register_heads()
        # Mass events (EV-16): one approval for a batch of career events.
        from .mass_events import register as register_mass_events
        register_mass_events()
