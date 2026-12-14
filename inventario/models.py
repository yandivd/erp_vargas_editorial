from django.conf import settings
from django.db import models
from django.db.models import Sum
from core.managers import NoAnuladosManager
from proveedores.models import Proveedor


class Material(models.Model):
    UNIDAD_CHOICES = [
        ('hoja', 'Hoja'),
        ('ml', 'Mililitro'),
        ('pomo', 'Pomo'),
        ('litro', 'Litro'),
        ('unidad', 'Unidad'),
        ('rollo', 'Rollo'),
        ('paquete', 'Paquete'),
    ]
    nombre = models.CharField(max_length=100)
    unidad_medida = models.CharField(max_length=20, choices=UNIDAD_CHOICES)
    stock_actual = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stock_minimo = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    costo_promedio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    activo = models.BooleanField(default=True)

    # NUEVOS CAMPOS PARA EL FRACCIONAMIENTO
    unidad_consumo = models.CharField(max_length=50, blank=True, help_text="Ej: Pomo de 65ml, Resma de 100 hojas")
    cantidad_por_unidad = models.DecimalField(max_digits=10, decimal_places=2, default=1, help_text="¿Cuántas unidades de consumo hay en la unidad de almacén?")
    stock_consumo = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Stock de pomos chiquitos listos para usar")
    consumo_por_rango = models.BooleanField(
        default=False,
        verbose_name='Consumo por rango',
        help_text=(
            'Si está activo, cada salida abre un envase que se consume '
            'hasta la siguiente salida del mismo material.'
        ),
    )

    class Meta:
        verbose_name = 'Material'
        verbose_name_plural = 'Materiales'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.stock_actual} {self.unidad_medida})"

    @property
    def stock_bajo(self):
        return self.stock_actual <= self.stock_minimo

    @property
    def valor_inventario(self):
        return self.stock_actual * self.costo_promedio

    @property
    def pedidos_por_unidad(self):
        salidas = self.movimientos.filter(
            tipo='SALIDA',
            es_consumo_rango=False,
        )
        total_unidades = (
            salidas.aggregate(total=Sum('cantidad'))['total'] or 0
        )
        if total_unidades <= 0:
            return 0

        total_pedidos = (
            salidas.filter(pedido__isnull=False)
            .values('pedido_id')
            .distinct()
            .count()
        )
        return total_pedidos / float(total_unidades)


class LoteConsumo(models.Model):
    ESTADOS = [
        ('CERRADO', 'Cerrado en almacén'),
        ('EN_USO', 'En uso (Abierto)'),
        ('AGOTADO', 'Agotado'),
    ]
    
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='lotes_consumo')
    codigo = models.CharField(max_length=50, unique=True)
    cantidad_inicial = models.DecimalField(max_digits=10, decimal_places=2)
    cantidad_actual = models.DecimalField(max_digits=10, decimal_places=2)
    costo_total = models.DecimalField(max_digits=10, decimal_places=2)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='CERRADO')
    fecha_apertura = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = 'Lote de Consumo'
        verbose_name_plural = 'Lotes de Consumo'
        ordering = ['estado', 'fecha_apertura']

    def __str__(self):
        return f"{self.codigo} - {self.material.nombre} ({self.get_estado_display()})"


class MovimientoInventario(models.Model):
    TIPO_CHOICES = [
        ('ENTRADA', 'Entrada'),
        ('SALIDA', 'Salida'),
        ('AJUSTE', 'Ajuste'),
    ]
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name='movimientos')
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    costo_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fecha = models.DateTimeField(auto_now_add=True)
    pedido = models.ForeignKey('pedidos.Pedido', on_delete=models.SET_NULL,
                                null=True, blank=True, related_name='movimientos_inventario')
    pedido_hasta = models.ForeignKey(
        'pedidos.Pedido',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario_hasta',
        verbose_name='Pedido hasta',
        help_text='Cierre del rango de consumo masivo. Vacío si el rango sigue abierto.',
    )
    es_consumo_rango = models.BooleanField(
        default=False,
        verbose_name='Es consumo por rango',
        help_text='La salida representa un envase consumido entre dos pedidos.',
    )
    proveedor = models.ForeignKey(Proveedor, on_delete=models.SET_NULL,
                                   null=True, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario',
    )
    motivo = models.CharField(max_length=200, blank=True)
    anulado = models.BooleanField(default=False, db_index=True, verbose_name='Anulado')

    objects = NoAnuladosManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name = 'Movimiento de inventario'
        verbose_name_plural = 'Movimientos de inventario'
        ordering = ['-fecha']
        base_manager_name = 'all_objects'

    def __str__(self):
        return f"{self.get_tipo_display()} {self.cantidad} {self.material.nombre}"

    def save(self, *args, **kwargs):
        self.costo_total = self.cantidad * self.costo_unitario
        if self.pk is None:
            material = self.material
            if self.tipo == 'ENTRADA':
                material.stock_actual += self.cantidad
            elif self.tipo == 'SALIDA':
                material.stock_actual -= self.cantidad
            elif self.tipo == 'AJUSTE':
                material.stock_actual = self.cantidad

            if self.tipo == 'ENTRADA' and material.stock_actual > 0:
                valor_anterior = (material.stock_actual - self.cantidad) * material.costo_promedio
                valor_nuevo = self.cantidad * self.costo_unitario
                material.costo_promedio = (valor_anterior + valor_nuevo) / material.stock_actual
            material.save()
        super().save(*args, **kwargs)