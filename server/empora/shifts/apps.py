from django.apps import AppConfig


class ShiftsConfig(AppConfig):
    name = 'empora.shifts'
    label = 'shifts'

    def ready(self):
        from django.core.signals import request_started

        from empora.core import bs_corrections, bs_months
        # BS calendar corrections are approved in the approval inbox (docs/calendar-holidays.md section 5), and every
        # process follows the corrected month lengths within bs_months.SYNC_SECONDS.
        bs_corrections.register()
        request_started.connect(bs_months.sync_quietly, dispatch_uid='empora.bs_months.sync')
