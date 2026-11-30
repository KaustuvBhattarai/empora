from django.apps import AppConfig


class FieldConfig(AppConfig):
    name = 'empora.field'
    label = 'field'

    def ready(self):
        # The 'shift_swap' decision handler and inbox summary (swaps.ts registerHandler / registerSummariser), and its
        # colleague as a party who never approves it (SEC-A-10).
        from empora.workflow.service import register_handler, register_parties, register_summariser

        from . import services
        register_handler('shift_swap', services.apply_swap_decision)
        register_summariser('shift_swap', services.swap_summary)
        register_parties('shift_swap', services.swap_parties)
