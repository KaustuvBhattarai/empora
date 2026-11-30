from django.apps import AppConfig


class GroupAdminConfig(AppConfig):
    """Administration of a group of companies: companies of the group, group roles, access of people across
    companies. Rules live in empora.core.companies."""
    name = 'empora.group_admin'
    label = 'group_admin'
