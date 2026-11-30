from django.db import migrations


PARAMETROS = [
    (
        'porcentaje_reserva_seguridad',
        50,
        'Porcentaje adicional de reserva sobre las obligaciones para calcular la utilidad retirable',
    ),
    (
        'participacion_dueno_1',
        50,
        'Porcentaje de participación del primer dueño en la distribución de utilidades',
    ),
    (
        'participacion_dueno_2',
        50,
        'Porcentaje de participación del segundo dueño en la distribución de utilidades',
    ),
    (
        'gasto_operativo_fijo_mensual',
        0,
        'Gasto operativo fijo mensual considerado como obligación para la utilidad retirable',
    ),
]


def crear_parametros(apps, schema_editor):
    Parametro = apps.get_model('core', 'Parametro')
    for clave, valor, descripcion in PARAMETROS:
        Parametro.objects.get_or_create(
            clave=clave,
            defaults={'valor': valor, 'descripcion': descripcion},
        )


class Migration(migrations.Migration):
    dependencies = [('core', '0006_banner_imagen_url')]

    operations = [
        migrations.RunPython(crear_parametros, migrations.RunPython.noop),
    ]
