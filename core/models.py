from django.db import models


class Parametro(models.Model):
    clave = models.CharField(max_length=100, primary_key=True)
    valor = models.DecimalField(max_digits=12, decimal_places=4)
    descripcion = models.CharField(max_length=300, blank=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Parámetro'
        verbose_name_plural = 'Parámetros'

    def __str__(self):
        return f"{self.clave}: {self.valor}"

    @classmethod
    def get(cls, clave, default=None):
        try:
            return cls.objects.get(clave=clave).valor
        except cls.DoesNotExist:
            return default


class Banner(models.Model):
    titulo = models.CharField(max_length=200, blank=True, verbose_name='Título')
    imagen_url = models.URLField(blank=True, default='', verbose_name='Imagen (URL)')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    orden = models.PositiveIntegerField(default=0, verbose_name='Orden')

    class Meta:
        verbose_name = 'Banner'
        verbose_name_plural = 'Banners'
        ordering = ['orden', 'id']

    def __str__(self):
        return self.titulo or f'Banner {self.id}'


class ConsejoCatalogo(models.Model):
    texto = models.CharField(max_length=280, verbose_name='Texto')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    orden = models.PositiveIntegerField(default=0, verbose_name='Orden')

    class Meta:
        verbose_name = 'Consejo del catálogo'
        verbose_name_plural = 'Consejos del catálogo'
        ordering = ['orden', 'id']

    def __str__(self):
        return self.texto[:60]


class TarifaMensajeria(models.Model):
    provincia = models.CharField(max_length=100)
    municipio = models.CharField(max_length=100)
    costo = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        verbose_name = 'Tarifa de mensajería'
        verbose_name_plural = 'Tarifas de mensajería'
        unique_together = ('provincia', 'municipio')
        ordering = ['provincia', 'municipio']

    def __str__(self):
        return f"{self.municipio}, {self.provincia}: {self.costo}"

class EventoCatalogo(models.Model):
    TIPO_CHOICES = [
        ('view_libro', 'Vista de libro'),
        ('add_to_cart', 'Agregar a cesta'),
        ('add_favorito', 'Agregar a favoritos'),
        ('checkout', 'Checkout'),
    ]

    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)
    libro = models.ForeignKey(
        'pedidos.Book',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos_catalogo',
    )
    sesion_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Evento de catálogo'
        verbose_name_plural = 'Eventos de catálogo'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['tipo', 'created_at'], name='core_evt_tipo_fecha_idx'),
            models.Index(fields=['libro', 'tipo', 'created_at'], name='core_evt_libro_tipo_idx'),
        ]

    def __str__(self):
        libro = self.libro_id or '-'
        return f"{self.tipo} libro={libro} {self.created_at:%Y-%m-%d %H:%M}"
