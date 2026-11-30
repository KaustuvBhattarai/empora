from django.apps import AppConfig


class LeaveConfig(AppConfig):
    name = 'empora.leave'
    label = 'leave'

    def ready(self):
        # Registers the leave_request decision handler with the workflow engine.
        from . import services  # noqa: F401
        # A leave balance HR entered waits for another HR user with four-eyes on (CH-23).
        from .adjustments import register
        register()
