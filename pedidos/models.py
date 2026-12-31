from decimal import Decimal
from io import BytesIO
from pathlib import Path

from PIL import Image as PilImage, ImageOps

from django.core.files.base import ContentFile
from django.db import models
from django.utils.safestring import mark_safe
from django.utils import timezone
from django.db.models import Sum
from clientes.models import Cliente, PROVINCIA_CHOICES
from core.managers import NoAnuladosManager
from proveedores.models import Proveedor


def _procesar_imagen_libro(imagen):
    imagen.seek(0)
    with PilImage.open(imagen) as original:
        optimizada = ImageOps.exif_transpose(original)

        if optimizada.mode in ('RGBA', 'LA') or (
            optimizada.mode == 'P' and 'transparency' in optimizada.info
        ):
            optimizada = optimizada.convert('RGBA')
            fondo = PilImage.new('RGB', optimizada.size, (255, 255, 255))
            fondo.paste(optimizada, mask=optimizada.getchannel(3))
            optimizada = fondo
        else:
            optimizada = optimizada.convert('RGB')

        if optimizada.width > 800:
            alto = max(1, round(optimizada.height * 800 / optimizada.width))
            optimizada = optimizada.resize(
                (800, alto),
                PilImage.Resampling.LANCZOS,
            )

        salida = BytesIO()
        optimizada.save(
            salida,
            format='JPEG',
            quality=75,
            optimize=True,
            progressive=True,
        )

    nombre = f'{Path(imagen.name).stem}.jpg'
    return nombre, ContentFile(salida.getvalue())

# ============================================================
# LIBRO (catálogo)
# ============================================================
class Book(models.Model):
    titulo = models.CharField(max_length=200, verbose_name='Título')
    autor = models.CharField(max_length=200, blank=True, verbose_name='Autor')
    paginas = models.PositiveIntegerField(verbose_name='Páginas')
    # tipo_tapa = models.CharField(max_length=50, blank=True, verbose_name='Tipo de tapa')
    descripcion = models.TextField(blank=True, verbose_name='Descripción')
    notas = models.TextField(blank=True, verbose_name='Notas')
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    precio_usd = models.DecimalField(max_digits=10, decimal_places=1, default=0, verbose_name='Precio base USD')
    precio = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name='Precio base CUP (legacy)')
    disponible = models.BooleanField(default=True, verbose_name='Disponible')
    oculto_catalogo = models.BooleanField(default=False, verbose_name='Oculto del catálogo')
    edicion_especial = models.BooleanField(default=False, verbose_name='Edición especial')
    costo_esquineros_edicion = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='Costo de esquineros de edición especial (CUP)',
    )
    costo_cantos_pintados_edicion = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='Costo de cantos pintados de edición especial (CUP)',
    )
    imagen = models.ImageField(upload_to='libros/', blank=True, null=True, verbose_name='Imagen')
    imagen_base = models.URLField(default='', verbose_name='Imagen base (URL)')
    imagen_con_esquineros = models.URLField(
        blank=True,
        default='',
        verbose_name='Imagen con esquineros (URL)',
    )
    imagen_con_cantos = models.URLField(
        blank=True,
        default='',
        verbose_name='Imagen con cantos tintados (URL)',
    )

    class Meta:
        verbose_name = 'Libro'
        verbose_name_plural = 'Libros'
        ordering = ['titulo']

    def __str__(self):
        if self.autor:
            return f"{self.titulo} - {self.autor}"
        return self.titulo

    def save(self, *args, **kwargs):
        if self.imagen and not self.imagen._committed:
            nombre, contenido = _procesar_imagen_libro(self.imagen)
            self.imagen.save(nombre, contenido, save=False)
        super().save(*args, **kwargs)

    @property
    def hojas_necesarias(self):
        return (self.paginas + 3) // 4  # redondeo hacia arriba

    @property
    def precio_cup_referencia(self):
        from decimal import Decimal, ROUND_HALF_UP
        from core.services import tasa_cambio

        tasa, _ = tasa_cambio()
        valor = Decimal(str(self.precio_usd or 0)) * Decimal(str(tasa))
        return int((valor / Decimal('50')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * 50)

    @property
    def precio_cup(self):
        # Compatibilidad: referencia dinámica a partir de USD
        return self.precio_cup_referencia


# ============================================================
# ESTADO DEL PEDIDO (configurable)
# ============================================================
class Estado(models.Model):
    nombre = models.CharField(max_length=50, unique=True, verbose_name='Nombre')
    color = models.CharField(
        max_length=7,
        default='#6c757d',
        verbose_name='Color',
        help_text='Color en formato hexadecimal, ej. #FF0000'
    )
    orden = models.PositiveIntegerField(default=0, verbose_name='Orden en el flujo')
    es_final = models.BooleanField(default=False, verbose_name='¿Es estado final?')
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Estado'
        verbose_name_plural = 'Estados'
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre

    def colored_name(self):
        return mark_safe(f'<span style="color: {self.color}; font-weight: bold;">{self.nombre}</span>')
    colored_name.short_description = 'Nombre'

class CodigoDescuento(models.Model):
    codigo = models.CharField(max_length=50, unique=True, verbose_name='Código')
    descripcion = models.CharField(max_length=200, blank=True, verbose_name='Descripción')
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='Porcentaje de descuento')
    fecha_inicio = models.DateField(null=True, blank=True, verbose_name='Válido desde')
    fecha_fin = models.DateField(null=True, blank=True, verbose_name='Válido hasta')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    # Condición opcional: solo aplica a libros de cierta categoría/género
    categoria = models.CharField(
        max_length=50, blank=True, verbose_name='Categoría (opcional)',
        help_text='Si se indica, el descuento solo aplica a libros de esta categoría'
    )
    usos_maximos = models.PositiveIntegerField(null=True, blank=True, verbose_name='Usos máximos')
    usos_actuales = models.PositiveIntegerField(default=0, verbose_name='Usos actuales')

    class Meta:
        verbose_name = 'Código de descuento'
        verbose_name_plural = 'Códigos de descuento'
        ordering = ['-fecha_inicio', 'codigo']

    def __str__(self):
        return f"{self.codigo} ({self.porcentaje}%)"

    @property
    def vigente(self):
        from django.utils import timezone
        hoy = timezone.now().date()
        if not self.activo:
            return False
        if self.fecha_inicio and hoy < self.fecha_inicio:
            return False
        if self.fecha_fin and hoy > self.fecha_fin:
            return False
        if self.usos_maximos and self.usos_actuales >= self.usos_maximos:
            return False
        return True

    def aplica_a_libro(self, libro):
        """Devuelve True si el código aplica al libro dado."""
        if not self.categoria:
            return True
        # Asumimos que Book tiene un campo 'categoria' o 'genero'
        return getattr(libro, 'categoria', '') == self.categoria


# ============================================================
# PEDIDO
# ============================================================
class Pedido(models.Model):
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name='pedidos',
        verbose_name='Cliente', null=True, blank=True # <-- Agregamos null y blank
    )
    libro = models.ForeignKey(
        Book, on_delete=models.PROTECT, related_name='pedidos',
        verbose_name='Libro'
    )
    cantidad = models.PositiveIntegerField(default=1, verbose_name='Cantidad')

    lleva_cantos_tintados = models.BooleanField(default=False, verbose_name='Lleva cantos tintados')
    lleva_esquineros = models.BooleanField(default=False, verbose_name='Lleva esquineros')

    # Precios
    precio_usd = models.DecimalField(max_digits=10, decimal_places=1, default=0, verbose_name='Precio USD al crear')
    tasa_cambio_pedido = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True, verbose_name='Tasa de cambio al crear')
    precio_venta = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Precio venta CUP congelado')
    anticipo_requerido = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name='Anticipo requerido')
    anticipo_recibido = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name='Anticipo recibido')
    saldo_pendiente = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name='Saldo pendiente')

    # Estado y fechas
    estado = models.ForeignKey(
        Estado, on_delete=models.PROTECT, related_name='pedidos',
        verbose_name='Estado'
    )
    fecha_pedido = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de pedido')
    fecha_entrega_prometida = models.DateField(null=True, blank=True, verbose_name='Fecha de entrega prometida')
    fecha_entrega_real = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de entrega real')

    horas_invertidas = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True,
        verbose_name='Horas invertidas'
    )

    # Entrega
    TIPO_ENTREGA_CHOICES = [
        ('DOMICILIO_PROPIO', 'Lo recojo yo mismo'),
        ('DOMICILIO_OTRO', 'Lo recoge otra persona'),
        ('LOCAL', 'Recoger en el local'),
    ]
    tipo_entrega = models.CharField(max_length=20, choices=TIPO_ENTREGA_CHOICES, default='DOMICILIO_PROPIO', verbose_name='Tipo de entrega')
    direccion_entrega = models.TextField(blank=True, verbose_name='Dirección de entrega')
    telefono_entrega = models.CharField(max_length=50, blank=True, verbose_name='Teléfono de entrega')
    calle = models.CharField(max_length=200, blank=True, verbose_name='Calle')
    entre_calles = models.CharField(max_length=200, blank=True, verbose_name='Entre calles')
    edificio = models.CharField(max_length=100, blank=True, verbose_name='Edificio')
    apto_o_casa = models.CharField(max_length=50, blank=True, verbose_name='Apto o casa')
    es_edificio = models.BooleanField(default=False, verbose_name='Es edificio')
    nombre_receptor = models.CharField(max_length=200, blank=True, verbose_name='Nombre del receptor')
    telefono_receptor = models.CharField(max_length=50, blank=True, verbose_name='Teléfono del receptor')
    direccion_entrega_completa = models.TextField(blank=True, verbose_name='Dirección de entrega completa')

    notas = models.TextField(blank=True, verbose_name='Notas')

    referencia_externa = models.PositiveIntegerField(
        null=True, blank=True, unique=True,
        verbose_name='Referencia Original',
        help_text='Número de pedido del sistema anterior (Excel)'
    )
    codigo_descuento = models.ForeignKey(
        CodigoDescuento, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Código de descuento'
    )
    descuento_aplicado = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        verbose_name='Descuento aplicado'
    )
    bono_fidelidad_aplicado = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        verbose_name='Bono de fidelidad aplicado'
    )
    sellos_fidelidad_otorgados = models.BooleanField(
        default=False,
        verbose_name='Sellos de fidelidad otorgados'
    )
    # En pedidos/models.py
    es_historico = models.BooleanField(default=False, help_text="Pedidos anteriores al uso del ERP")
    anulado = models.BooleanField(default=False, db_index=True, verbose_name='Anulado')

    objects = NoAnuladosManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name = 'Pedido'
        verbose_name_plural = 'Pedidos'
        ordering = ['-fecha_pedido']
        base_manager_name = 'all_objects'

    def __str__(self):
        nombre_cliente = self.cliente.nombre if self.cliente else "Stock / Venta Directa"
        return f"#{self.id} - {self.libro.titulo} ({nombre_cliente})"

    def save(self, *args, **kwargs):
        self.saldo_pendiente = self.precio_venta - self.anticipo_recibido
        super().save(*args, **kwargs)

    def calcular_fecha_entrega(self):
        """Calcula la fecha de entrega: 28 días desde el pago del anticipo."""
        from datetime import timedelta
        
        # Usamos la fecha actual como base (que será cuando se cobra el anticipo)
        # También podrías usar timezone.now() si prefieres con hora, pero el campo es DateField
        hoy = timezone.now().date()
        self.fecha_entrega_prometida = hoy + timedelta(days=28)
        self.save(update_fields=['fecha_entrega_prometida'])

    # ---------- Atajos para que los servicios existentes sigan funcionando ----------
    @property
    def titulo_libro(self):
        return self.libro.titulo

    @property
    def autor(self):
        return self.libro.autor

    @property
    def paginas(self):
        return self.libro.paginas

    @property
    def hojas_necesarias(self):
        return self.libro.hojas_necesarias

    @property
    def dias_para_entrega(self):
        if not self.fecha_entrega_prometida:
            return None
        return (self.fecha_entrega_prometida - timezone.now().date()).days

    @property
    def esta_atrasado(self):
        if not self.fecha_entrega_prometida or self.estado.es_final:
            return False
        return timezone.now().date() > self.fecha_entrega_prometida

    @property
    def ganancia_bruta(self):
        costos = sum(s.monto for s in self.servicios_externos.all())
        return self.precio_venta - costos

    @property
    def ganancia_por_hora(self):
        if not self.horas_invertidas or self.horas_invertidas == 0:
            return None
        return self.ganancia_bruta / self.horas_invertidas

    @property
    def direccion_completa(self):
        if self.direccion_entrega_completa:
            return self.direccion_entrega_completa
        return self.direccion_entrega or (self.cliente.direccion if self.cliente else '') or '—'


# ============================================================
# HISTORIAL DE ESTADOS
# ============================================================
class HistorialEstado(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='historial')
    estado_anterior = models.ForeignKey(
        Estado, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='historial_como_anterior'
    )
    estado_nuevo = models.ForeignKey(
        Estado, on_delete=models.CASCADE,
        related_name='historial_como_nuevo'
    )
    fecha = models.DateTimeField(auto_now_add=True)
    usuario = models.CharField(max_length=100, blank=True)
    notas = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Historial de estado'
        verbose_name_plural = 'Historial de estados'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.pedido} - {self.estado_nuevo.nombre}"


class PedidoEstadoParalelo(models.Model):
    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name='estados_paralelos'
    )
    estado = models.ForeignKey(
        Estado, on_delete=models.PROTECT, related_name='pedidos_paralelos'
    )
    activo = models.BooleanField(default=True, verbose_name='Activo')
    fecha_inicio = models.DateTimeField(auto_now_add=True, verbose_name='Inicio')
    fecha_fin = models.DateTimeField(
        null=True, blank=True, verbose_name='Fin'
    )
    usuario_inicio = models.CharField(
        max_length=100, blank=True, verbose_name='Usuario que activó'
    )
    usuario_fin = models.CharField(
        max_length=100, blank=True, verbose_name='Usuario que cerró'
    )
    notas = models.TextField(blank=True, verbose_name='Notas')

    class Meta:
        verbose_name = 'Estado paralelo de pedido'
        verbose_name_plural = 'Estados paralelos de pedidos'
        ordering = ['-fecha_inicio']
        constraints = [
            models.UniqueConstraint(
                fields=['pedido', 'estado'],
                condition=models.Q(activo=True),
                name='unique_estado_paralelo_activo',
            ),
        ]

    def __str__(self):
        estado = getattr(self.estado, 'nombre', self.estado_id)
        return f"{self.pedido_id} - {estado} ({'activo' if self.activo else 'cerrado'})"


class HistorialMedidaLomo(models.Model):
    pedido = models.ForeignKey(
        Pedido, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='medidas_lomo'
    )
    referencia_externa = models.PositiveIntegerField(
        db_index=True, verbose_name='Referencia original'
    )
    titulo = models.CharField(max_length=200, blank=True, verbose_name='Título')
    medida_original = models.DecimalField(
        max_digits=6, decimal_places=2, verbose_name='Medida original (cm)'
    )
    nueva_medida = models.DecimalField(
        max_digits=6, decimal_places=2, verbose_name='Medida final (cm)'
    )
    asterisco = models.BooleanField(default=False, verbose_name='Asterisco')
    veces = models.PositiveIntegerField(default=1, verbose_name='Veces registrada')
    fecha = models.DateTimeField(auto_now_add=True, verbose_name='Primera vez')
    ultima_fecha = models.DateTimeField(auto_now=True, verbose_name='Última vez')
    usuario = models.CharField(max_length=100, blank=True, verbose_name='Usuario')

    class Meta:
        verbose_name = 'Historial de medida de lomo'
        verbose_name_plural = 'Historial de medidas de lomo'
        ordering = ['referencia_externa', '-ultima_fecha']
        unique_together = (
            ('referencia_externa', 'medida_original', 'nueva_medida', 'asterisco'),
        )

    def __str__(self):
        return f"{self.referencia_externa} - {self.nueva_medida} cm"


# ============================================================
# SERVICIOS EXTERNOS
# ============================================================
class ServicioExterno(models.Model):
    TIPO_CHOICES = [
        ('PORTADA', 'Portada'),
        ('ENCUADERNADO', 'Encuadernado'),
        ('CANTOS_PINTADOS', 'Cantos pintados'),
        ('OTRO', 'Otro'),
    ]
    ESTADO_CHOICES = [
        ('SOLICITADO', 'Solicitado'),
        ('RECIBIDO', 'Recibido'),
        ('PAGADO', 'Pagado'),
    ]
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='servicios_externos')
    proveedor = models.ForeignKey(
        Proveedor, on_delete=models.PROTECT, null=True, blank=True,
        verbose_name='Proveedor',
        help_text='Puede quedar vacío mientras el lote espera asignación de proveedor.',
    )
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='SOLICITADO')
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    fecha_recepcion = models.DateTimeField(null=True, blank=True)
    fecha_pago = models.DateTimeField(null=True, blank=True)
    notas = models.TextField(blank=True)
    lote = models.ForeignKey(
        'LoteServicio', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='servicios'
    )
    anulado = models.BooleanField(default=False, db_index=True, verbose_name='Anulado')

    objects = NoAnuladosManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name = 'Servicio externo'
        verbose_name_plural = 'Servicios externos'
        ordering = ['-fecha_solicitud']
        base_manager_name = 'all_objects'

    def __str__(self):
        return f"{self.get_tipo_display()} - Pedido #{self.pedido_id} - ${self.monto}"

    def save(self, *args, **kwargs):
        anterior = None
        if self.pk:
            anterior = (
                type(self).objects.filter(pk=self.pk)
                .values_list('estado', flat=True)
                .first()
            )

        super().save(*args, **kwargs)

        if (
            self.estado in ('RECIBIDO', 'PAGADO')
            and anterior != self.estado
            and self.tipo != 'CANTOS_PINTADOS'
        ):
            from .services import ServicioPedido

            ServicioPedido.cerrar_estados_paralelos_por_servicio(self)

# ============================================================
# LOTE DE SERVICIO (agrupa servicios externos del mismo proveedor/tipo)
# ============================================================
class LoteServicio(models.Model):
    ESTADO_CHOICES = [
        ('PENDIENTE_ASIGNACION', 'Pendiente de asignación'),
        ('ABIERTO', 'Abierto'),
        ('CERRADO', 'Cerrado'),
        ('PAGADO', 'Pagado'),
        ('CANCELADO', 'Cancelado'),
    ]

    numero = models.CharField(max_length=20, unique=True, blank=True)
    proveedor = models.ForeignKey(
        Proveedor, on_delete=models.PROTECT, null=True, blank=True,
        related_name='lotes_servicio'
    )
    tipo = models.CharField(max_length=20, choices=ServicioExterno.TIPO_CHOICES)
    fecha_apertura = models.DateTimeField(auto_now_add=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    fecha_pago = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='ABIERTO')
    notas = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Lote de servicio'
        verbose_name_plural = 'Lotes de servicio'
        ordering = ['-fecha_apertura']

    def __str__(self):
        return f"Lote {self.numero} - {self.get_tipo_display()} ({self.servicios.count()} servicios)"

    def save(self, *args, **kwargs):
        if not self.numero:
            from django.utils import timezone
            prefijo = timezone.now().strftime('%Y%m%d')
            ultimo = LoteServicio.objects.filter(numero__startswith=f"LOTE-{prefijo}").order_by('-id').first()
            secuencia = 1
            if ultimo:
                try:
                    secuencia = int(ultimo.numero.split('-')[-1]) + 1
                except (ValueError, IndexError):
                    secuencia = 1
            self.numero = f"LOTE-{prefijo}-{secuencia:03d}"
        super().save(*args, **kwargs)

    @property
    def cantidad_servicios(self):
        return self.servicios.count()

    @property
    def costo_total(self):
        return self.servicios.aggregate(t=Sum('monto'))['t'] or 0

    @property
    def pedidos_ids(self):
        return list(self.servicios.values_list('pedido_id', flat=True))
    

class Entrega(models.Model):
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name='entregas',
        verbose_name='Cliente'
    )
    pedidos = models.ManyToManyField(
        Pedido, related_name='entregas', verbose_name='Pedidos'
    )
    direccion = models.TextField(blank=True, verbose_name='Dirección de entrega')
    provincia = models.CharField(
        max_length=50,
        blank=True,
        choices=PROVINCIA_CHOICES,
        verbose_name='Provincia',
    )
    municipio = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Municipio',
    )
    costo_mensajeria = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        verbose_name='Costo de mensajería'
    )
    fecha_entrega = models.DateField(null=True, blank=True, verbose_name='Fecha de entrega')
    notas = models.TextField(blank=True, verbose_name='Notas')
    entregado = models.BooleanField(default=False, verbose_name='¿Ya se entregó?')
    fecha_entrega_real = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de entrega real')
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Entrega'
        verbose_name_plural = 'Entregas'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return f"Entrega {self.id} - {self.cliente.nombre} ({self.pedidos.count()} pedidos)"

    @property
    def total_pedidos(self):
        return sum(p.precio_venta for p in self.pedidos.all())

    @property
    def total_anticipos(self):
        return sum(p.anticipo_recibido for p in self.pedidos.all())

    @property
    def saldo_pedidos(self):
        return sum(p.saldo_pendiente for p in self.pedidos.all())

    @property
    def total_a_cobrar(self):
        return self.saldo_pedidos + self.costo_mensajeria

    @property
    def total_pendiente(self):
        return Decimal('0.00') if self.entregado else self.total_a_cobrar

    @property
    def cantidad_pedidos(self):
        return self.pedidos.count()