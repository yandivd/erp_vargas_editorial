from django.db import migrations


def crear_estado_cosido(apps, schema_editor):
    Estado = apps.get_model('pedidos', 'Estado')
    Estado.objects.get_or_create(
        nombre='Cosido',
        defaults={
            'color': '#8b5cf6',
            'orden': 4,
            'es_final': False,
            'activo': True,
        },
    )


def eliminar_estado_cosido(apps, schema_editor):
    Estado = apps.get_model('pedidos', 'Estado')
    Estado.objects.filter(nombre='Cosido').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0027_alter_pedido_options_alter_servicioexterno_options_and_more'),
    ]

    operations = [
        migrations.RunPython(crear_estado_cosido, eliminar_estado_cosido),
    ]
