from django.db import migrations, models


def crear_consejo_inicial(apps, schema_editor):
    ConsejoCatalogo = apps.get_model('core', 'ConsejoCatalogo')
    if not ConsejoCatalogo.objects.exists():
        ConsejoCatalogo.objects.create(
            texto='Agrega libros a favoritos para recibir recomendaciones personalizadas',
            activo=True,
            orden=0,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_evento_catalogo'),
    ]

    operations = [
        migrations.CreateModel(
            name='ConsejoCatalogo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('texto', models.CharField(max_length=280, verbose_name='Texto')),
                ('activo', models.BooleanField(default=True, verbose_name='Activo')),
                ('orden', models.PositiveIntegerField(default=0, verbose_name='Orden')),
            ],
            options={
                'verbose_name': 'Consejo del catálogo',
                'verbose_name_plural': 'Consejos del catálogo',
                'ordering': ['orden', 'id'],
            },
        ),
        migrations.RunPython(crear_consejo_inicial, migrations.RunPython.noop),
    ]
