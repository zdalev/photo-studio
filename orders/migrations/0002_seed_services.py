from django.db import migrations

SERVICES = ["Фотосесия", "Обработка на снимки", "Календар", "Карикатура", "Друго"]


def seed(apps, schema_editor):
    Service = apps.get_model("orders", "Service")
    for position, name in enumerate(SERVICES, start=1):
        Service.objects.get_or_create(name=name, defaults={"position": position})


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
