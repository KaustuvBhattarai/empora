from django.apps import AppConfig


class LifecycleConfig(AppConfig):
    name = 'empora.lifecycle'
    label = 'lifecycle'

    def ready(self):
        # Probation reviews and resignations are decided in the approval inbox.
        from .api import register
        register()
        # Access changes are decided by the system's owner in the approval inbox (EV-28).
        from .access import register as register_access
        register_access()
