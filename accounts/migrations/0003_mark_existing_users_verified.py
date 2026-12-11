from django.db import migrations


def mark_verified(apps, schema_editor):
    # Accounts created before email verification existed would otherwise be
    # locked out of the app until they verify. Treat them as verified.
    # Use apps.get_model (the model as it was at this migration), never an import.
    User = apps.get_model("accounts", "User")
    User.objects.update(email_verified=True)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_security_models"),
    ]

    operations = [
        migrations.RunPython(mark_verified, migrations.RunPython.noop),
    ]
