from django.apps import AppConfig


class RelationsConfig(AppConfig):
    name = 'empora.relations'
    label = 'relations'

    def ready(self):
        # Acting and deputation wait for an approval flow when the company has one (CH-9).
        from .assignment_flow import register
        register()
