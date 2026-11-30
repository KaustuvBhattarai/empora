from django.apps import AppConfig


class AttendanceToolsConfig(AppConfig):
    name = 'empora.attendance_tools'
    label = 'attendance_tools'

    def ready(self):
        # Hand-entered attendance past the daily limits is decided in the Approvals inbox (SEC-C-03).
        from .second_approval import register
        register()
