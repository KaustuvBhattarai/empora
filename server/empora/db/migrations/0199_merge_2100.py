"""
One leaf for the migrations of the work merged together on 30 November 2026: each line of work keeps its own chain,
and this migration depends on the end of every chain. It changes nothing in the database.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0057_employee_proxy'),
        ('empora', '0124_remote_area_posting'),
        ('empora', '0144_system_access'),
        ('empora', '0160_app_user_tour_seen'),
        ('empora', '0154_kudos_review'),
        ('empora', '0108_project_allocation'),
        ('empora', '0070_insurance_policy'),
        ('empora', '0089_identity_documents'),
        ('empora', '0140_disciplinary_ladder'),
    ]

    operations = []
