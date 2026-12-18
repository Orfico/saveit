"""Load the shared cause taxonomy.

Production applies this through `manage.py migrate` on boot: Render's free
tier offers no shell, so a management command would never get run there.
Idempotent, and reversible as a no-op — the categories are worth keeping even
if this migration is rolled back, since nights point at them.
"""
from django.db import migrations

from sleepit.services import taxonomy


def load(apps, schema_editor):
    taxonomy.seed(apps=apps)


def unload(apps, schema_editor):
    """Deliberately does nothing: see the module docstring."""


class Migration(migrations.Migration):
    dependencies = [('sleepit', '0001_initial')]
    operations = [migrations.RunPython(load, unload)]
