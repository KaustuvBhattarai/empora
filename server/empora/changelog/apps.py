from django.apps import AppConfig


class ChangelogConfig(AppConfig):
    """The company-wide change log (docs/rigo-parity/10-admin.md AD-8), read from the audit log."""
    name = 'empora.changelog'
    label = 'changelog'
