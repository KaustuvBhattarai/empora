from django.db import migrations


class Migration(migrations.Migration):
    """Joins the employee reference records (RP-18) to the main line after the hiring external reference."""

    dependencies = [
        ('empora', '0411_hiring_external_ref'),
        ('empora', '0300_employee_reference'),
    ]

    operations = []
