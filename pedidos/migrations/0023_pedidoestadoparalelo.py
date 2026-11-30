from django.db import migrations, models
import django.db.models.deletion


def sembrar_estado_cantos(apps, schema_editor):
    Estado = apps.get_model('pedidos', 'Estado')
    Estado.objects.get_or_create(
        nombre='Pendiente a Cantos Pintados',
        defaults={
            'color': '#fd7e14',
            'orden': 5,
            'es_final': False,
            'activo': True,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0022_historialmedidalomo'),
    ]

    operations = [
        migrations.CreateModel(
            name='PedidoEstadoParalelo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('activo', models.BooleanField(default=True, verbose_name='Activo')),
                ('fecha_inicio', models.DateTimeField(auto_now_add=True, verbose_name='Inicio')),
                ('fecha_fin', models.DateTimeField(blank=True, null=True, verbose_name='Fin')),
                ('usuario_inicio', models.CharField(blank=True, max_length=100, verbose_name='Usuario que activó')),
                ('usuario_fin', models.CharField(blank=True, max_length=100, verbose_name='Usuario que cerró')),
                ('notas', models.TextField(blank=True, verbose_name='Notas')),
                ('estado', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pedidos_paralelos', to='pedidos.estado')),
                ('pedido', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='estados_paralelos', to='pedidos.pedido')),
            ],
            options={
                'verbose_name': 'Estado paralelo de pedido',
                'verbose_name_plural': 'Estados paralelos de pedidos',
                'ordering': ['-fecha_inicio'],
                'constraints': [models.UniqueConstraint(condition=models.Q(('activo', True)), fields=('pedido', 'estado'), name='unique_estado_paralelo_activo')],
            },
        ),
        migrations.RunPython(sembrar_estado_cantos, migrations.RunPython.noop),
    ]
