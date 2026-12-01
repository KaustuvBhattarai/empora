from django.db import migrations


class Migration(migrations.Migration):
    """Joins the round-2 branches (clusters 20–28) into one leaf."""

    dependencies = [
        ('empora', '0201_leave_encashment'),
        ('empora', '0212_weekly_off_history'),
        ('empora', '0220_leave_assign_and_comp_claims'),
        ('empora', '0230_app_user_pending'),
        ('empora', '0241_event_reasons'),
        ('empora', '0252_job_architecture'),
        ('empora', '0261_bank_file_expense_batches'),
        ('empora', '0270_attendance_history_import'),
    ]

    operations = []
