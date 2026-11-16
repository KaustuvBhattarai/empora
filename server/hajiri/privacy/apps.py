from django.apps import AppConfig


class PrivacyConfig(AppConfig):
    """Data protection (WP6 part 1): the retention schedule and its sign-offs (retention.py)."""
    name = 'hajiri.privacy'
    label = 'privacy'
