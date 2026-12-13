from django.db import models


class Proveedor(models.Model):
    TIPO_CHOICES = [
        ('IMPRENTA_PORTADA', 'Imprenta de portada'),
        ('ENCUADERNADOR', 'Encuadernador'),
        ('CANTOS_PINTADOS', 'Cantos pintados'),
        ('PAPELERIA', 'Papelería'),
        ('OTRO', 'Otro'),
    ]
    nombre = models.CharField(max_length=200)
    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)
    telefono = models.CharField(max_length=50, blank=True)
    direccion = models.TextField(blank=True)
    notas = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    cobra_en_usd = models.BooleanField(
        default=False,
        verbose_name='Cobra en USD',
        help_text='Si está activo, el costo del servicio se calcula en CUP '
                  'multiplicando costo_base_usd por la tasa de cambio.',
    )
    costo_base_usd = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='Costo base (USD)',
        help_text='Precio en USD que cobra el proveedor por servicio.',
    )

    class Meta:
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"