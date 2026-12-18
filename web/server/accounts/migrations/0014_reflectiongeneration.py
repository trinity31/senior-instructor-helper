import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('accounts', '0013_reflection')]

    operations = [
        migrations.CreateModel(
            name='ReflectionGeneration',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('preparation', models.OneToOneField(to='accounts.preparation', null=True, on_delete=models.CASCADE)),
                ('worksheet', models.OneToOneField(to='accounts.worksheet', null=True, on_delete=models.CASCADE)),
                ('generation', models.UUIDField(default=uuid.uuid4, editable=False)),
            ],
            options={'constraints': [models.CheckConstraint(condition=(
                models.Q(preparation__isnull=False, worksheet__isnull=True) |
                models.Q(preparation__isnull=True, worksheet__isnull=False)), name='reflection_generation_one_parent')]},
        ),
    ]