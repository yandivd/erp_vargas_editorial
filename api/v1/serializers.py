from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import serializers

from clientes.models import Cliente, Lead
from clientes.services import ServicioFidelidad
from empleados.models import Empleado, PagoNomina
from finanzas.models import ActivoFijo, CierreCaja, MovimientoCaja, RetiroUtilidad
from finanzas.services import ServicioFinanzas
from pedidos.models import (
    Book,
    CodigoDescuento,
    Entrega,
    Estado,
    LoteServicio,
    Pedido,
    PedidoEstadoParalelo,
    ServicioExterno,
)
from core.ubicaciones import PROVINCIAS
from pedidos.services import (
    ESTADOS_PARALELOS_PRODUCCION,
    CosteadorPedido,
    costo_mensajeria_para_cliente,
    precio_usd_recomendado,
    provincia_para_municipio,
    ubicacion_para_cliente,
)
from proveedores.models import Proveedor


ESTADOS_NO_TALLER = ('Entregado', 'En Stock', 'Cancelado', 'Por Confirmar')

DENOMINACIONES_BILLETES = (
    20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50, 20, 10, 5, 3, 1,
)

CATEGORIAS_MANUALES_CAJA = {
    'INGRESO': {
        'INGRESO_MANUAL',
        'PROPINA',
        'MENSAJERIA',
        'VENTA_DIRECTA',
        'OTRO_INGRESO',
    },
    'EGRESO': {
        'GASTO_OPERATIVO',
        'COMPRA_MATERIAL',
        'PAGO_PROVEEDOR',
        'COMPRA_ACTIVO',
    },
}


def estado_es_taller(estado):
    return bool(
        estado.activo
        and not estado.es_final
        and estado.nombre not in ESTADOS_NO_TALLER
    )


class CambiarEstadoSerializer(serializers.Serializer):
    estado = serializers.CharField(max_length=50)
    notas = serializers.CharField(required=False, allow_blank=True)
    proveedor_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    monto_cup = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    monto_usd = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    tasa_aplicada = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )

    def validate_estado(self, value):
        value = value.strip()
        if not Estado.objects.filter(nombre=value).exists():
            raise serializers.ValidationError('El estado indicado no existe.')
        return value

    def validate(self, attrs):
        monto_cup = attrs.get('monto_cup') or Decimal('0')
        monto_usd = attrs.get('monto_usd') or Decimal('0')

        if monto_cup > 0 or monto_usd > 0:
            try:
                monto_cup, monto_usd, _, tasa = (
                    ServicioFinanzas.normalizar_pago_mixto(
                        monto_cup=monto_cup,
                        monto_usd=monto_usd,
                        tasa_aplicada=attrs.get('tasa_aplicada'),
                    )
                )
            except ValueError as error:
                raise serializers.ValidationError(str(error)) from error
        else:
            tasa = None

        attrs['monto_cup'] = monto_cup
        attrs['monto_usd'] = monto_usd
        attrs['tasa_aplicada'] = tasa
        return attrs


class CambiarEstadoMasivoSerializer(serializers.Serializer):
    pedido_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    estado_id = serializers.IntegerField(min_value=1)
    notas = serializers.CharField(
        required=False,
        allow_blank=True,
        default='Cambio masivo',
    )
    proveedor_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )

    def validate_pedido_ids(self, value):
        return list(dict.fromkeys(value))


class EstadoParaleloSerializer(serializers.Serializer):
    estado = serializers.CharField(max_length=50)
    notas = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
    )
    proveedor_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )

    def validate_estado(self, value):
        value = value.strip()
        if value not in ESTADOS_PARALELOS_PRODUCCION:
            raise serializers.ValidationError(
                'El estado no se puede usar como estado paralelo.'
            )
        if not Estado.objects.filter(nombre=value, activo=True).exists():
            raise serializers.ValidationError(
                'El estado indicado no existe o está inactivo.'
            )
        return value


class ProcesarLomosSerializer(serializers.Serializer):
    texto = serializers.CharField(allow_blank=True)

class CheckoutItemSerializer(serializers.Serializer):
    libro_id = serializers.IntegerField(min_value=1)
    cantidad = serializers.IntegerField(min_value=1, max_value=50, default=1)
    esquineros = serializers.BooleanField(required=False, default=False)
    cantos_pintados = serializers.BooleanField(required=False, default=False)


class CheckoutPublicoSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=200)
    telefono = serializers.CharField(max_length=50)
    provincia = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    municipio = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    direccion = serializers.CharField(required=False, allow_blank=True, default='')
    calle = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    entre_calles = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    edificio = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    apto_o_casa = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    es_edificio = serializers.BooleanField(required=False, default=False)
    tipo_entrega = serializers.ChoiceField(choices=['DOMICILIO_PROPIO', 'DOMICILIO_OTRO', 'LOCAL'], required=False, default='DOMICILIO_PROPIO')
    entrega_otra_persona = serializers.BooleanField(required=False, default=False)
    nombre_receptor = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    telefono_receptor = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    direccion_receptor = serializers.CharField(required=False, allow_blank=True, default='')
    notas = serializers.CharField(required=False, allow_blank=True, default='')
    mensaje_cliente = serializers.CharField(required=False, allow_blank=True, default='')
    items = CheckoutItemSerializer(many=True, allow_empty=False)

    def validate_nombre(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('El nombre es obligatorio.')
        return value

    def validate_telefono(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('El teléfono es obligatorio.')
        return value


class ConfirmarPagoPedidoSerializer(serializers.Serializer):
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    monto_cup = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    monto_usd = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    tasa_aplicada = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )
    aplicar_bono_fidelidad = serializers.BooleanField(
        required=False,
        default=False,
    )



class RegistrarAnticipoSerializer(serializers.Serializer):
    monto = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    moneda_pago = serializers.ChoiceField(
        choices=MovimientoCaja.MONEDA_CHOICES,
        default='CUP',
        required=False,
    )
    tasa_cambio_aplicada = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )
    monto_cup = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    monto_usd = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    tasa_aplicada = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        monto_cup = attrs.get('monto_cup') or Decimal('0')
        monto_usd = attrs.get('monto_usd') or Decimal('0')
        tasa = attrs.get('tasa_aplicada')
        monto = attrs.get('monto')

        if monto_cup <= 0 and monto_usd <= 0:
            if monto is None:
                raise serializers.ValidationError(
                    'Indica al menos un monto en CUP o USD.'
                )

            moneda = attrs.get('moneda_pago') or 'CUP'
            if moneda == 'USD':
                monto_usd = monto
                if tasa is None:
                    tasa = attrs.get('tasa_cambio_aplicada')
            else:
                monto_cup = monto
                tasa = None

        try:
            monto_cup, monto_usd, _, tasa = (
                ServicioFinanzas.normalizar_pago_mixto(
                    monto_cup=monto_cup,
                    monto_usd=monto_usd,
                    tasa_aplicada=tasa,
                )
            )
        except ValueError as error:
            raise serializers.ValidationError(str(error)) from error

        attrs['monto_cup'] = monto_cup
        attrs['monto_usd'] = monto_usd
        attrs['tasa_aplicada'] = tasa
        attrs['moneda_pago'] = 'USD' if monto_usd > 0 else 'CUP'
        attrs['tasa_cambio_aplicada'] = tasa
        return attrs


class ConfirmarPedidosMasivoSerializer(serializers.Serializer):
    pedido_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )

    def validate_pedido_ids(self, value):
        return list(dict.fromkeys(value))


ESTADOS_CLIENTE_EXCLUIDOS = ('Cancelado',)


class ClienteListV1Serializer(serializers.ModelSerializer):
    pedidos = serializers.SerializerMethodField()
    saldo_pendiente = serializers.SerializerMethodField()
    total_libros = serializers.SerializerMethodField()
    dias_sin_comprar = serializers.SerializerMethodField()
    ultimo_pedido = serializers.SerializerMethodField()
    badge = serializers.SerializerMethodField()
    fidelidad = serializers.SerializerMethodField()

    class Meta:
        model = Cliente
        fields = (
            'id',
            'nombre',
            'telefono',
            'direccion',
            'provincia',
            'municipio',
            'notas',
            'fecha_registro',
            'pedidos',
            'saldo_pendiente',
            'total_libros',
            'dias_sin_comprar',
            'ultimo_pedido',
            'badge',
            'fidelidad',
        )

    def get_pedidos(self, obj):
        anotado = getattr(obj, 'pedidos_totales', None)
        if anotado is not None:
            return anotado
        return obj.pedidos.exclude(
            estado__nombre__in=ESTADOS_CLIENTE_EXCLUIDOS,
        ).count()

    def get_saldo_pendiente(self, obj):
        anotado = getattr(obj, 'saldo_pendiente_total_db', None)
        if anotado is not None:
            return float(anotado)
        return float(obj.saldo_pendiente_total)

    def get_total_libros(self, obj):
        return obj.total_libros

    def get_dias_sin_comprar(self, obj):
        if hasattr(obj, 'ultimo_pedido_db'):
            ultimo = obj.ultimo_pedido_db
            if ultimo is None:
                return 999
            return (
                timezone.localdate() - timezone.localtime(ultimo).date()
            ).days
        return obj.dias_sin_comprar

    def get_ultimo_pedido(self, obj):
        if hasattr(obj, 'ultimo_pedido_db'):
            ultimo = obj.ultimo_pedido_db
        else:
            ultimo = obj.fecha_ultimo_pedido
        if ultimo is None:
            return None
        return timezone.localtime(ultimo).date()

    def get_badge(self, obj):
        return obj.badge

    def get_fidelidad(self, obj):
        return ServicioFidelidad.estado(obj)


class ClienteCreateV1Serializer(serializers.ModelSerializer):
    class Meta:
        model = Cliente
        fields = (
            'id',
            'nombre',
            'telefono',
            'direccion',
            'provincia',
            'municipio',
            'notas',
        )

    def validate_nombre(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('El nombre es obligatorio.')
        return value

    def validate(self, attrs):
        provincia = (attrs.get('provincia') or '').strip()
        municipio = (attrs.get('municipio') or '').strip()

        if provincia and provincia not in PROVINCIAS:
            raise serializers.ValidationError(
                {'provincia': 'Selecciona una provincia válida.'}
            )

        if municipio:
            provincia_municipio = provincia_para_municipio(municipio)
            if not provincia_municipio:
                raise serializers.ValidationError(
                    {'municipio': 'Selecciona un municipio válido.'}
                )
            if provincia and provincia != provincia_municipio:
                raise serializers.ValidationError(
                    {
                        'municipio': (
                            'El municipio no pertenece a la provincia '
                            'seleccionada.'
                        )
                    }
                )
            if not provincia:
                provincia = provincia_municipio

        attrs['provincia'] = provincia
        attrs['municipio'] = municipio
        return attrs


class LeadV1Serializer(serializers.ModelSerializer):
    cliente_nombre = serializers.CharField(source='cliente.nombre', read_only=True, default=None)
    via_contacto_display = serializers.CharField(source='get_via_contacto_display', read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)

    class Meta:
        model = Lead
        fields = (
            'id', 'nombre', 'telefono', 'via_contacto', 'via_contacto_display',
            'estado', 'estado_display', 'interes', 'notas',
            'cliente', 'cliente_nombre', 'fecha_creacion', 'fecha_actualizacion', 'fecha_conversion',
        )
        read_only_fields = ('id', 'cliente', 'cliente_nombre', 'fecha_creacion', 'fecha_actualizacion', 'fecha_conversion', 'via_contacto_display', 'estado_display')

    def validate(self, attrs):
        nombre = (attrs.get('nombre') if 'nombre' in attrs else getattr(self.instance, 'nombre', '') or '').strip()
        telefono = (attrs.get('telefono') if 'telefono' in attrs else getattr(self.instance, 'telefono', '') or '').strip()
        if not nombre and not telefono:
            raise serializers.ValidationError('Indica al menos nombre o teléfono.')
        if 'nombre' in attrs: attrs['nombre'] = nombre
        if 'telefono' in attrs: attrs['telefono'] = telefono
        if 'interes' in attrs: attrs['interes'] = (attrs.get('interes') or '').strip()
        if 'notas' in attrs: attrs['notas'] = (attrs.get('notas') or '').strip()
        return attrs


class AjusteFidelidadSerializer(serializers.Serializer):
    sellos = serializers.IntegerField(
        min_value=0,
        required=False,
        allow_null=True,
    )
    bono_saldo = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
        allow_null=True,
    )
    motivo = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs.get('sellos') is None and attrs.get('bono_saldo') is None:
            raise serializers.ValidationError(
                'Indica la cantidad de sellos o el saldo del bono.'
            )
        return attrs


class LibroListV1Serializer(serializers.ModelSerializer):
    precio_cup_referencia = serializers.SerializerMethodField()
    precio_cup = serializers.SerializerMethodField()
    precio_usd = serializers.DecimalField(max_digits=10, decimal_places=1, required=False, min_value=Decimal('0'))

    class Meta:
        model = Book
        fields = (
            'id',
            'titulo',
            'autor',
            'paginas',
            'precio',
            'precio_usd',
            'precio_cup_referencia',
            'precio_cup',
            'disponible',
            'oculto_catalogo',
            'edicion_especial',
            'costo_esquineros_edicion',
            'costo_cantos_pintados_edicion',
            'imagen',
            'imagen_base',
            'imagen_con_esquineros',
            'imagen_con_cantos',
        )
        extra_kwargs = {
            'imagen': {'required': False, 'allow_null': True},
            'precio': {'required': False},
            'precio_usd': {'required': False},
            'disponible': {'required': False},
            'oculto_catalogo': {'required': False},
            'edicion_especial': {'required': False},
            'costo_esquineros_edicion': {'required': False},
            'costo_cantos_pintados_edicion': {'required': False},
            'imagen_base': {'required': False, 'allow_blank': True},
            'imagen_con_esquineros': {'required': False, 'allow_blank': True},
            'imagen_con_cantos': {'required': False, 'allow_blank': True},
        }

    def get_precio_cup_referencia(self, obj):
        return int(getattr(obj, 'precio_cup_referencia', getattr(obj, 'precio_cup', obj.precio or 0)))

    def get_precio_cup(self, obj):
        return self.get_precio_cup_referencia(obj)

    def validate_titulo(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('El título es obligatorio.')
        return value

    def validate_paginas(self, value):
        if value <= 0:
            raise serializers.ValidationError('Las páginas deben ser mayores que cero.')
        return value

    def validate_precio(self, value):
        if value < 0:
            raise serializers.ValidationError('El precio no puede ser negativo.')
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        from decimal import Decimal, ROUND_HALF_UP
        precio_usd = attrs.get('precio_usd')
        precio = attrs.get('precio')
        tasa_actual = ServicioFinanzas.obtener_tasa_usd_cup()

        if self.instance is None:
            attrs['disponible'] = True

        # Si viene precio CUP (legacy/cálculo interno), derivar USD con tasa fija 930
        if precio not in (None, '') and precio_usd in (None, ''):
            attrs['precio_usd'] = precio_usd_recomendado(precio)

        if attrs.get('precio_usd') not in (None, ''):
            attrs['precio_usd'] = Decimal(str(attrs['precio_usd'])).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
            if tasa_actual:
                attrs['precio'] = (Decimal(str(attrs['precio_usd'])) * Decimal(str(tasa_actual))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return attrs

    def validate_imagen_base(self, value):
        return (value or '').strip()

    def validate_imagen_con_esquineros(self, value):
        return (value or '').strip()

    def validate_imagen_con_cantos(self, value):
        return (value or '').strip()


class PedidoCreateSerializer(serializers.Serializer):
    cliente_id = serializers.IntegerField(required=False, allow_null=True)
    cliente_nombre = serializers.CharField(required=False, allow_blank=True)
    cliente_telefono = serializers.CharField(required=False, allow_blank=True)
    cliente_direccion = serializers.CharField(required=False, allow_blank=True)
    cliente_provincia = serializers.CharField(required=False, allow_blank=True)
    cliente_municipio = serializers.CharField(required=False, allow_blank=True)
    tipo_entrega = serializers.ChoiceField(
        choices=['DOMICILIO_PROPIO', 'DOMICILIO_OTRO', 'LOCAL'],
        required=False,
        default='DOMICILIO_PROPIO',
    )
    entrega_otra_persona = serializers.BooleanField(required=False, default=False)
    calle = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    entre_calles = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    edificio = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    apto_o_casa = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    es_edificio = serializers.BooleanField(required=False, default=False)
    nombre_receptor = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    telefono_receptor = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    direccion_receptor = serializers.CharField(required=False, allow_blank=True, default='')
    libro_id = serializers.IntegerField(required=False, allow_null=True)
    libro_titulo = serializers.CharField(required=False, allow_blank=True)
    libro_autor = serializers.CharField(required=False, allow_blank=True)
    libro_paginas = serializers.IntegerField(required=False, allow_null=True)
    cantidad = serializers.IntegerField(default=1, min_value=1)
    lleva_cantos_tintados = serializers.BooleanField(default=False)
    lleva_esquineros = serializers.BooleanField(default=False)
    precio_venta = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=True,
        min_value=Decimal('0'),
    )
    anticipo_requerido = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        default=0,
        min_value=Decimal('0'),
    )
    monto_anticipo = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal('0'),
    )
    moneda_anticipo = serializers.ChoiceField(
        choices=MovimientoCaja.MONEDA_CHOICES,
        default='CUP',
        required=False,
    )
    tasa_cambio = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        required=False,
        allow_null=True,
        min_value=Decimal('0.0001'),
    )
    notas = serializers.CharField(required=False, allow_blank=True)
    codigo_descuento = serializers.CharField(required=False, allow_blank=True)
    descuento_aplicado = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        default=0,
        min_value=Decimal('0'),
    )
    bono_fidelidad_aplicado = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        default=0,
        min_value=Decimal('0'),
    )

    def validate(self, attrs):
        if not attrs.get('cliente_id') and not attrs.get('cliente_nombre'):
            raise serializers.ValidationError('Debes seleccionar un cliente o crear uno nuevo.')
        if not attrs.get('libro_id') and not attrs.get('libro_titulo'):
            raise serializers.ValidationError('Debes seleccionar un libro o crear uno nuevo.')
        if not attrs.get('libro_id') and not attrs.get('libro_paginas'):
            raise serializers.ValidationError('Si creas un libro nuevo, debes indicar las páginas.')
        if attrs.get('bono_fidelidad_aplicado') and not attrs.get('cliente_id'):
            raise serializers.ValidationError(
                'El bono de fidelidad solo aplica a clientes registrados.'
            )

        tipo_entrega = (attrs.get('tipo_entrega') or 'DOMICILIO_PROPIO').strip().upper()
        if attrs.get('entrega_otra_persona'):
            tipo_entrega = 'DOMICILIO_OTRO'
        if tipo_entrega not in ('DOMICILIO_PROPIO', 'DOMICILIO_OTRO', 'LOCAL'):
            tipo_entrega = 'DOMICILIO_PROPIO'
        attrs['tipo_entrega'] = tipo_entrega
        attrs['entrega_otra_persona'] = tipo_entrega == 'DOMICILIO_OTRO'

        for campo in ('cliente_provincia', 'cliente_municipio', 'cliente_direccion', 'calle', 'entre_calles', 'edificio', 'apto_o_casa', 'nombre_receptor', 'telefono_receptor', 'direccion_receptor'):
            attrs[campo] = (attrs.get(campo) or '').strip()

        if not attrs.get('cliente_id'):
            provincia = attrs.get('cliente_provincia') or ''
            municipio = attrs.get('cliente_municipio') or ''

            if provincia and provincia not in PROVINCIAS:
                raise serializers.ValidationError({
                    'cliente_provincia': 'Selecciona una provincia válida.',
                })

            if municipio:
                provincia_municipio = provincia_para_municipio(municipio)
                if not provincia_municipio:
                    raise serializers.ValidationError({
                        'cliente_municipio': 'Selecciona un municipio válido.',
                    })
                if provincia and provincia != provincia_municipio:
                    raise serializers.ValidationError({
                        'cliente_municipio': (
                            'El municipio no pertenece a la provincia '
                            'seleccionada.'
                        ),
                    })
                if not provincia:
                    provincia = provincia_municipio

            attrs['cliente_provincia'] = provincia
            attrs['cliente_municipio'] = municipio

        if tipo_entrega != 'LOCAL':
            if not attrs.get('cliente_provincia') or not attrs.get('cliente_municipio'):
                raise serializers.ValidationError('Selecciona provincia y municipio para la entrega.')
            if not attrs.get('calle') or not attrs.get('entre_calles') or not attrs.get('apto_o_casa'):
                raise serializers.ValidationError('Completa la dirección de entrega (calle, entre calles y número).')
            if attrs.get('es_edificio') and not attrs.get('edificio'):
                raise serializers.ValidationError({'edificio': 'Indica el nombre/número del edificio.'})
            if tipo_entrega == 'DOMICILIO_OTRO' and (not attrs.get('nombre_receptor') or not attrs.get('telefono_receptor')):
                raise serializers.ValidationError('Completa los datos de quien recibe.')

        monto_anticipo = attrs.get('monto_anticipo')
        if monto_anticipo is None:
            monto_anticipo = attrs.get('anticipo_requerido') or Decimal('0')
        moneda_anticipo = attrs.get('moneda_anticipo') or 'CUP'
        tasa_cambio = attrs.get('tasa_cambio')

        if monto_anticipo < 0:
            raise serializers.ValidationError({
                'monto_anticipo': 'El anticipo no puede ser negativo.',
            })

        if monto_anticipo > 0:
            try:
                monto_anticipo, anticipo_cup, moneda_anticipo, tasa_cambio = (
                    ServicioFinanzas.normalizar_pago(
                        monto_anticipo,
                        moneda_pago=moneda_anticipo,
                        tasa_cambio_aplicada=tasa_cambio,
                    )
                )
            except ValueError as error:
                raise serializers.ValidationError({
                    'monto_anticipo': str(error),
                }) from error

        else:
            anticipo_cup = Decimal('0')
            tasa_cambio = None

        attrs['monto_anticipo'] = monto_anticipo
        attrs['moneda_anticipo'] = moneda_anticipo
        attrs['tasa_cambio'] = tasa_cambio
        attrs['anticipo_requerido'] = anticipo_cup
        return attrs


class EstadoV1Serializer(serializers.ModelSerializer):
    es_taller = serializers.SerializerMethodField()
    permite_paralelo = serializers.SerializerMethodField()

    class Meta:
        model = Estado
        fields = (
            'id',
            'nombre',
            'color',
            'orden',
            'es_final',
            'activo',
            'es_taller',
            'permite_paralelo',
        )

    def get_es_taller(self, obj):
        return estado_es_taller(obj)

    def get_permite_paralelo(self, obj):
        return obj.nombre in ESTADOS_PARALELOS_PRODUCCION


class EstadoParaleloV1Serializer(serializers.ModelSerializer):
    estado_id = serializers.IntegerField(read_only=True)
    nombre = serializers.CharField(source='estado.nombre', read_only=True)
    color = serializers.CharField(source='estado.color', read_only=True)

    class Meta:
        model = PedidoEstadoParalelo
        fields = (
            'id',
            'estado_id',
            'nombre',
            'color',
            'activo',
            'fecha_inicio',
            'fecha_fin',
            'usuario_inicio',
            'usuario_fin',
            'notas',
        )


class AnticipoV1Serializer(serializers.ModelSerializer):
    metodo_display = serializers.CharField(
        source='get_metodo_display', read_only=True
    )
    categoria_display = serializers.CharField(
        source='get_categoria_display', read_only=True
    )

    class Meta:
        model = MovimientoCaja
        fields = (
            'id',
            'tipo',
            'monto',
            'moneda',
            'metodo',
            'metodo_display',
            'categoria',
            'categoria_display',
            'concepto',
            'fecha',
        )


class ServicioExternoV1Serializer(serializers.ModelSerializer):
    proveedor_nombre = serializers.SerializerMethodField()
    tipo_display = serializers.CharField(
        source='get_tipo_display', read_only=True
    )
    estado_display = serializers.CharField(
        source='get_estado_display', read_only=True
    )
    lote_numero = serializers.SerializerMethodField()

    class Meta:
        model = ServicioExterno
        fields = (
            'id',
            'proveedor_id',
            'proveedor_nombre',
            'tipo',
            'tipo_display',
            'monto',
            'estado',
            'estado_display',
            'fecha_solicitud',
            'fecha_recepcion',
            'fecha_pago',
            'notas',
            'lote_id',
            'lote_numero',
        )

    def get_proveedor_nombre(self, obj):
        return obj.proveedor.nombre if obj.proveedor_id else ''

    def get_lote_numero(self, obj):
        return obj.lote.numero if obj.lote_id else None


class PedidoListV1Serializer(serializers.ModelSerializer):
    cliente_id = serializers.IntegerField(read_only=True)
    cliente_nombre = serializers.SerializerMethodField()
    cliente_direccion = serializers.SerializerMethodField()
    cliente_provincia = serializers.SerializerMethodField()
    cliente_municipio = serializers.SerializerMethodField()
    cliente_costo_mensajeria = serializers.SerializerMethodField()
    cliente_bono_saldo = serializers.SerializerMethodField()
    libro_id = serializers.IntegerField(read_only=True)
    libro_titulo = serializers.SerializerMethodField()
    libro_autor = serializers.SerializerMethodField()
    libro_edicion_especial = serializers.SerializerMethodField()
    estado_id = serializers.IntegerField(read_only=True)
    estado_nombre = serializers.SerializerMethodField()
    estado_color = serializers.SerializerMethodField()
    estado_es_final = serializers.SerializerMethodField()
    estados_paralelos = serializers.SerializerMethodField()
    precio_usd = serializers.DecimalField(max_digits=10, decimal_places=1, read_only=True)
    tasa_cambio_pedido = serializers.DecimalField(max_digits=12, decimal_places=4, read_only=True)

    class Meta:
        model = Pedido
        fields = (
            'id',
            'referencia_externa',
            'cliente_id',
            'cliente_nombre',
            'cliente_direccion',
            'cliente_provincia',
            'cliente_municipio',
            'cliente_costo_mensajeria',
            'cliente_bono_saldo',
            'libro_id',
            'libro_titulo',
            'libro_autor',
            'libro_edicion_especial',
            'cantidad',
            'lleva_cantos_tintados',
            'lleva_esquineros',
            'estado_id',
            'estado_nombre',
            'estado_color',
            'estado_es_final',
            'estados_paralelos',
            'precio_usd',
            'tasa_cambio_pedido',
            'precio_venta',
            'anticipo_requerido',
            'anticipo_recibido',
            'saldo_pendiente',
            'fecha_pedido',
            'fecha_entrega_prometida',
            'fecha_entrega_real',
            'es_historico',
        )

    def get_cliente_nombre(self, obj):
        return obj.cliente.nombre if obj.cliente_id else 'Stock / Venta Directa'

    def get_cliente_direccion(self, obj):
        return obj.cliente.direccion if obj.cliente_id else ''

    def _ubicacion_cliente(self, obj):
        if not hasattr(obj, '_ubicacion_cliente_cache'):
            if obj.cliente_id:
                obj._ubicacion_cliente_cache = ubicacion_para_cliente(
                    obj.cliente,
                )
            else:
                obj._ubicacion_cliente_cache = ('', '')
        return obj._ubicacion_cliente_cache

    def get_cliente_provincia(self, obj):
        return self._ubicacion_cliente(obj)[0]

    def get_cliente_municipio(self, obj):
        return self._ubicacion_cliente(obj)[1]

    def get_cliente_costo_mensajeria(self, obj):
        if not obj.cliente_id:
            return 0
        return float(costo_mensajeria_para_cliente(obj.cliente))

    def get_cliente_bono_saldo(self, obj):
        if not obj.cliente_id:
            return 0
        try:
            return float(obj.cliente.tarjeta_fidelidad.bono_saldo or 0)
        except Exception:
            return 0

    def get_libro_titulo(self, obj):
        return obj.libro.titulo if obj.libro_id else ''

    def get_libro_autor(self, obj):
        return obj.libro.autor if obj.libro_id else ''

    def get_libro_edicion_especial(self, obj):
        return bool(obj.libro_id and obj.libro.edicion_especial)

    def get_estado_nombre(self, obj):
        return obj.estado.nombre if obj.estado_id else ''

    def get_estado_color(self, obj):
        return obj.estado.color if obj.estado_id else '#6c757d'

    def get_estado_es_final(self, obj):
        return bool(obj.estado.es_final) if obj.estado_id else False

    def get_estados_paralelos(self, obj):
        registros = getattr(obj, 'estados_paralelos_activos', None)
        if registros is None:
            registros = obj.estados_paralelos.filter(
                activo=True
            ).select_related('estado')
        return EstadoParaleloV1Serializer(registros, many=True).data


class PedidoDetailV1Serializer(PedidoListV1Serializer):
    cliente_telefono = serializers.SerializerMethodField()
    libro_paginas = serializers.SerializerMethodField()
    dias_para_entrega = serializers.SerializerMethodField()
    esta_atrasado = serializers.SerializerMethodField()
    costo_produccion = serializers.SerializerMethodField()
    ganancia_bruta = serializers.SerializerMethodField()
    anticipos = serializers.SerializerMethodField()
    servicios_externos = ServicioExternoV1Serializer(many=True, read_only=True)

    class Meta(PedidoListV1Serializer.Meta):
        fields = PedidoListV1Serializer.Meta.fields + (
            'direccion_entrega',
            'telefono_entrega',
            'tipo_entrega',
            'calle',
            'entre_calles',
            'edificio',
            'apto_o_casa',
            'es_edificio',
            'nombre_receptor',
            'telefono_receptor',
            'direccion_entrega_completa',
            'notas',
            'descuento_aplicado',
            'bono_fidelidad_aplicado',
            'horas_invertidas',
            'cliente_telefono',
            'libro_paginas',
            'dias_para_entrega',
            'esta_atrasado',
            'costo_produccion',
            'ganancia_bruta',
            'anticipos',
            'servicios_externos',
        )

    def get_cliente_telefono(self, obj):
        return obj.cliente.telefono if obj.cliente_id else ''

    def get_libro_paginas(self, obj):
        return obj.libro.paginas if obj.libro_id else 0

    def get_dias_para_entrega(self, obj):
        return obj.dias_para_entrega

    def get_esta_atrasado(self, obj):
        return obj.esta_atrasado

    def _costo_produccion(self, obj):
        if not hasattr(obj, '_costo_produccion_cache'):
            obj._costo_produccion_cache = CosteadorPedido(obj).calcular()['costo_total']
        return obj._costo_produccion_cache

    def get_costo_produccion(self, obj):
        return Decimal(str(self._costo_produccion(obj)))

    def get_ganancia_bruta(self, obj):
        costo = Decimal(str(self._costo_produccion(obj)))
        return obj.precio_venta - costo

    def get_anticipos(self, obj):
        movimientos = MovimientoCaja.objects.filter(
            pedido=obj,
        ).filter(
            Q(tipo='INGRESO')
            | Q(tipo='EGRESO', categoria='VUELTO_CLIENTE')
        ).order_by('fecha', 'id')
        return AnticipoV1Serializer(movimientos, many=True).data

from pedidos.models import Pedido

class TiendaPedidoSerializer(serializers.ModelSerializer):
    libro_titulo = serializers.CharField(source='libro.titulo', read_only=True)
    libro_autor = serializers.CharField(source='libro.autor', read_only=True)
    estado_nombre = serializers.CharField(source='estado.nombre', read_only=True)

    class Meta:
        model = Pedido
        fields = [
            'id', 
            'libro_titulo', 
            'libro_autor', 
            'precio_venta', 
            'cantidad', 
            'estado_nombre', 
            'referencia_externa'
        ]


class CrearEntregaSerializer(serializers.Serializer):
    pedido_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    direccion = serializers.CharField(required=False, allow_blank=True, default='')
    provincia = serializers.CharField(required=False, allow_blank=True, default='')
    municipio = serializers.CharField(required=False, allow_blank=True, default='')
    costo_mensajeria = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
        allow_null=True,
    )
    fecha_entrega = serializers.DateField(required=False, allow_null=True)
    notas = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_pedido_ids(self, value):
        return list(dict.fromkeys(value))

    def validate(self, attrs):
        provincia = (attrs.get('provincia') or '').strip()
        municipio = (attrs.get('municipio') or '').strip()

        if provincia and provincia not in PROVINCIAS:
            raise serializers.ValidationError(
                {'provincia': 'Selecciona una provincia válida.'}
            )

        if municipio:
            provincia_municipio = provincia_para_municipio(municipio)
            if not provincia_municipio:
                raise serializers.ValidationError(
                    {'municipio': 'Selecciona un municipio válido.'}
                )
            if provincia and provincia != provincia_municipio:
                raise serializers.ValidationError(
                    {
                        'municipio': (
                            'El municipio no pertenece a la provincia '
                            'seleccionada.'
                        )
                    }
                )
            if not provincia:
                provincia = provincia_municipio

        attrs['provincia'] = provincia
        attrs['municipio'] = municipio
        return attrs


class ConfirmarEntregaSerializer(serializers.Serializer):
    monto_cup = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    monto_usd = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    tasa_aplicada = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    notas = serializers.CharField(required=False, allow_blank=True, default='')


class EntregaPedidoV1Serializer(serializers.ModelSerializer):
    libro_titulo = serializers.CharField(source='libro.titulo', read_only=True)
    libro_autor = serializers.CharField(source='libro.autor', read_only=True)
    estado_nombre = serializers.CharField(source='estado.nombre', read_only=True)
    servicios_externos = ServicioExternoV1Serializer(many=True, read_only=True)

    class Meta:
        model = Pedido
        fields = (
            'id',
            'referencia_externa',
            'libro_titulo',
            'libro_autor',
            'cantidad',
            'precio_usd',
            'tasa_cambio_pedido',
            'precio_venta',
            'anticipo_recibido',
            'saldo_pendiente',
            'estado_nombre',
            'tipo_entrega',
            'calle',
            'entre_calles',
            'edificio',
            'apto_o_casa',
            'es_edificio',
            'nombre_receptor',
            'telefono_receptor',
            'telefono_entrega',
            'direccion_entrega_completa',
            'direccion_entrega',
            'servicios_externos',
        )


class EntregaListV1Serializer(serializers.ModelSerializer):
    cliente_nombre = serializers.CharField(source='cliente.nombre', read_only=True)
    cantidad_pedidos = serializers.IntegerField(read_only=True)
    total_pedidos = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    total_anticipos = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    saldo_pedidos = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    total_a_cobrar = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    total_pendiente = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    estado = serializers.SerializerMethodField()

    class Meta:
        model = Entrega
        fields = (
            'id',
            'cliente_id',
            'cliente_nombre',
            'direccion',
            'provincia',
            'municipio',
            'fecha_creacion',
            'fecha_entrega',
            'fecha_entrega_real',
            'entregado',
            'estado',
            'cantidad_pedidos',
            'total_pedidos',
            'total_anticipos',
            'saldo_pedidos',
            'costo_mensajeria',
            'total_a_cobrar',
            'total_pendiente',
        )

    def get_estado(self, obj):
        return 'Entregada' if obj.entregado else 'Pendiente'


class EntregaDetailV1Serializer(EntregaListV1Serializer):
    cliente_telefono = serializers.CharField(
        source='cliente.telefono', read_only=True
    )
    cliente_direccion = serializers.CharField(
        source='cliente.direccion', read_only=True
    )
    pedidos = EntregaPedidoV1Serializer(many=True, read_only=True)
    notas = serializers.CharField(read_only=True)
    total_descuento = serializers.SerializerMethodField()
    qr_imagen = serializers.SerializerMethodField()

    class Meta(EntregaListV1Serializer.Meta):
        fields = EntregaListV1Serializer.Meta.fields + (
            'cliente_telefono',
            'cliente_direccion',
            'notas',
            'pedidos',
            'total_descuento',
            'qr_imagen',
        )

    def get_total_descuento(self, obj):
        return float(
            sum(p.descuento_aplicado or Decimal('0') for p in obj.pedidos.all())
        )

    def get_qr_imagen(self, obj):
        from erp.utils.qr import generar_qr_base64

        tarjeta = ServicioFidelidad.obtener_tarjeta(obj.cliente, crear=False)
        return generar_qr_base64(tarjeta.token if tarjeta else None)


class ClienteDetailV1Serializer(ClienteListV1Serializer):
    estadisticas = serializers.SerializerMethodField()
    historial_pedidos = serializers.SerializerMethodField()

    class Meta(ClienteListV1Serializer.Meta):
        fields = ClienteListV1Serializer.Meta.fields + (
            'estadisticas',
            'historial_pedidos',
        )

    def get_estadisticas(self, obj):
        pedidos = obj.pedidos.all()
        return {
            'total_pedidos': pedidos.count(),
            'total_facturado': float(
                pedidos.aggregate(total=Sum('precio_venta'))['total'] or 0
            ),
            'total_pagado': float(
                pedidos.aggregate(total=Sum('anticipo_recibido'))['total'] or 0
            ),
            'total_deuda': float(
                pedidos.aggregate(total=Sum('saldo_pendiente'))['total'] or 0
            ),
        }

    def get_historial_pedidos(self, obj):
        pedidos = (
            obj.pedidos.select_related('cliente', 'libro', 'estado')
            .order_by('-fecha_pedido')
        )
        return PedidoListV1Serializer(pedidos, many=True).data


class ProveedorV1Serializer(serializers.ModelSerializer):
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    deuda_total = serializers.SerializerMethodField()
    costo_base_usd = serializers.FloatField(
        required=False,
        min_value=0,
    )

    class Meta:
        model = Proveedor
        fields = (
            'id',
            'nombre',
            'tipo',
            'tipo_label',
            'telefono',
            'direccion',
            'notas',
            'activo',
            'cobra_en_usd',
            'costo_base_usd',
            'deuda_total',
        )

    def validate_nombre(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('El nombre es obligatorio.')
        return value

    def validate(self, attrs):
        cobra = attrs.get(
            'cobra_en_usd',
            getattr(self.instance, 'cobra_en_usd', False),
        )
        if cobra:
            costo = attrs.get(
                'costo_base_usd',
                getattr(self.instance, 'costo_base_usd', 0),
            )
            if not costo or Decimal(str(costo)) <= 0:
                raise serializers.ValidationError(
                    'Indica un costo base en USD mayor que cero.'
                )
        return attrs

    def get_deuda_total(self, obj):
        if hasattr(obj, 'deuda_total_db'):
            return float(obj.deuda_total_db or 0)
        total = obj.servicioexterno_set.filter(
            estado__in=['SOLICITADO', 'RECIBIDO']
        ).aggregate(total=Sum('monto'))['total']
        return float(total or 0)


class ServicioExternoResumenV1Serializer(serializers.ModelSerializer):
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    estado_label = serializers.CharField(source='get_estado_display', read_only=True)
    pedido_id = serializers.IntegerField(read_only=True)
    referencia_externa = serializers.SerializerMethodField()
    libro_titulo = serializers.SerializerMethodField()
    cantidad = serializers.SerializerMethodField()
    cliente_nombre = serializers.SerializerMethodField()
    monto = serializers.FloatField()

    class Meta:
        model = ServicioExterno
        fields = (
            'id',
            'pedido_id',
            'referencia_externa',
            'libro_titulo',
            'cantidad',
            'cliente_nombre',
            'tipo',
            'tipo_label',
            'monto',
            'estado',
            'estado_label',
        )

    def get_referencia_externa(self, obj):
        return obj.pedido.referencia_externa if obj.pedido_id else None

    def get_libro_titulo(self, obj):
        return obj.pedido.libro.titulo if obj.pedido_id else ''

    def get_cantidad(self, obj):
        return obj.pedido.cantidad if obj.pedido_id else 0

    def get_cliente_nombre(self, obj):
        cliente = obj.pedido.cliente if obj.pedido_id else None
        return cliente.nombre if cliente else 'Stock / Venta Directa'


class LoteServicioV1Serializer(serializers.ModelSerializer):
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    estado_label = serializers.CharField(source='get_estado_display', read_only=True)
    proveedor_nombre = serializers.SerializerMethodField()
    servicios = ServicioExternoResumenV1Serializer(many=True, read_only=True)
    cantidad_servicios = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    total_pendiente = serializers.SerializerMethodField()

    class Meta:
        model = LoteServicio
        fields = (
            'id',
            'numero',
            'proveedor_id',
            'proveedor_nombre',
            'tipo',
            'tipo_label',
            'estado',
            'estado_label',
            'fecha_apertura',
            'fecha_cierre',
            'fecha_pago',
            'notas',
            'cantidad_servicios',
            'total',
            'total_pendiente',
            'servicios',
        )

    def get_proveedor_nombre(self, obj):
        return obj.proveedor.nombre if obj.proveedor_id else ''

    def get_cantidad_servicios(self, obj):
        return len(obj.servicios.all())

    def get_total(self, obj):
        return float(sum((servicio.monto for servicio in obj.servicios.all()), Decimal('0')))

    def get_total_pendiente(self, obj):
        total = sum(
            (
                servicio.monto
                for servicio in obj.servicios.all()
                if servicio.estado in ('SOLICITADO', 'RECIBIDO')
            ),
            Decimal('0'),
        )
        return float(total)


class MovimientoCajaV1Serializer(serializers.ModelSerializer):
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    categoria_label = serializers.CharField(source='get_categoria_display', read_only=True)
    metodo_label = serializers.CharField(source='get_metodo_display', read_only=True)
    moneda_label = serializers.CharField(source='get_moneda_display', read_only=True)
    monto = serializers.FloatField()
    pedido_id = serializers.IntegerField(read_only=True)
    proveedor_id = serializers.IntegerField(read_only=True)
    proveedor_nombre = serializers.SerializerMethodField()

    class Meta:
        model = MovimientoCaja
        fields = (
            'id',
            'tipo',
            'tipo_label',
            'categoria',
            'categoria_label',
            'monto',
            'moneda',
            'moneda_label',
            'metodo',
            'metodo_label',
            'concepto',
            'fecha',
            'pedido_id',
            'proveedor_id',
            'proveedor_nombre',
        )

    def get_proveedor_nombre(self, obj):
        return obj.proveedor.nombre if obj.proveedor_id else ''


class ActivoFijoV1Serializer(serializers.ModelSerializer):
    valor_compra = serializers.FloatField()
    valor_residual = serializers.FloatField()
    total_depreciable = serializers.FloatField(read_only=True)
    depreciacion_mensual = serializers.SerializerMethodField()
    depreciacion_acumulada = serializers.SerializerMethodField()
    valor_en_libros = serializers.SerializerMethodField()
    meses_transcurridos = serializers.SerializerMethodField()
    estado_label = serializers.SerializerMethodField()

    class Meta:
        model = ActivoFijo
        fields = (
            'id',
            'nombre',
            'fecha_compra',
            'valor_compra',
            'vida_util_meses',
            'valor_residual',
            'total_depreciable',
            'depreciacion_mensual',
            'depreciacion_acumulada',
            'valor_en_libros',
            'meses_transcurridos',
            'activo',
            'estado_label',
        )

    def get_depreciacion_mensual(self, obj):
        return float(obj.depreciacion_mensual)

    def get_depreciacion_acumulada(self, obj):
        return float(obj.depreciacion_acumulada_calculada)

    def get_valor_en_libros(self, obj):
        return float(obj.valor_en_libros)

    def get_meses_transcurridos(self, obj):
        return obj.meses_transcurridos

    def get_estado_label(self, obj):
        return 'Activo' if obj.activo else 'Inactivo'


class RegistrarMovimientoCajaSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=MovimientoCaja.TIPO_CHOICES)
    categoria = serializers.ChoiceField(
        choices=MovimientoCaja.CATEGORIA_CHOICES,
        required=False,
    )
    monto = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    moneda = serializers.ChoiceField(
        choices=MovimientoCaja.MONEDA_CHOICES,
        default='CUP',
        required=False,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    concepto = serializers.CharField(max_length=200)

    def validate_concepto(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('El concepto es obligatorio.')
        return value

    def validate(self, attrs):
        tipo = attrs['tipo']
        categoria = attrs.get('categoria')
        permitidas = CATEGORIAS_MANUALES_CAJA[tipo]

        if not categoria:
            categoria = (
                'INGRESO_MANUAL' if tipo == 'INGRESO' else 'GASTO_OPERATIVO'
            )

        if categoria not in permitidas:
            raise serializers.ValidationError({
                'categoria': (
                    'La categoría seleccionada no está permitida para un '
                    f'{tipo.lower()} manual.'
                ),
            })

        attrs['categoria'] = categoria
        return attrs


class RegistrarArqueoSerializer(serializers.Serializer):
    efectivo = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    efectivo_cup = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    transferencias = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0'),
        default=Decimal('0'),
        required=False,
    )
    efectivo_usd = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    cantidades = serializers.DictField(
        child=serializers.IntegerField(min_value=0),
        required=False,
        default=dict,
    )
    notas = serializers.CharField(required=False, allow_blank=True)

    def validate_notas(self, value):
        return value.strip()

    def validate(self, attrs):
        if 'efectivo' in attrs:
            attrs['efectivo_cup'] = attrs.pop('efectivo')
        if 'efectivo_cup' not in attrs:
            raise serializers.ValidationError({
                'efectivo': 'El efectivo contado es obligatorio.',
            })

        cantidades = {
            str(denominacion): cantidad
            for denominacion, cantidad in (
                attrs.get('cantidades') or {}
            ).items()
        }
        if cantidades:
            validas = {str(d) for d in DENOMINACIONES_BILLETES}
            invalidas = sorted(set(cantidades) - validas)
            if invalidas:
                raise serializers.ValidationError({
                    'cantidades': (
                        'Denominaciones no válidas: '
                        f'{", ".join(invalidas)}.'
                    ),
                })
            total_desglose = sum(
                cantidad * int(denominacion)
                for denominacion, cantidad in cantidades.items()
            )
            if Decimal(total_desglose) != attrs['efectivo_cup']:
                raise serializers.ValidationError({
                    'cantidades': (
                        'La suma del desglose de billetes no coincide con el '
                        'efectivo contado.'
                    ),
                })

        attrs['cantidades'] = cantidades
        return attrs


class RegistrarCompraDivisaSerializer(serializers.Serializer):
    monto_usd = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True,
    )
    tasa_cambio = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=True,
    )


class RegistrarVentaDivisaSerializer(serializers.Serializer):
    monto_usd = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True,
    )
    tasa_cambio = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=True,
    )


class CierreCajaV1Serializer(serializers.ModelSerializer):
    saldo_esperado_cup = serializers.FloatField(source='saldo_sistema')
    saldo_real_cup = serializers.FloatField(source='efectivo_real')
    diferencia_cup = serializers.FloatField(source='diferencia')
    saldo_esperado_usd = serializers.FloatField(source='saldo_sistema_usd')
    saldo_real_usd = serializers.FloatField(source='efectivo_real_usd')
    diferencia_usd = serializers.FloatField()
    transferencia = serializers.FloatField()
    cantidades = serializers.SerializerMethodField()

    def get_cantidades(self, obj):
        return {
            str(denominacion): cantidad
            for denominacion in DENOMINACIONES_BILLETES
            if (cantidad := getattr(obj, f'b_{denominacion}', 0)) > 0
        }

    class Meta:
        model = CierreCaja
        fields = (
            'id',
            'fecha',
            'usuario',
            'saldo_esperado_cup',
            'saldo_real_cup',
            'diferencia_cup',
            'saldo_esperado_usd',
            'saldo_real_usd',
            'diferencia_usd',
            'transferencia',
            'cantidades',
            'notas',
        )


class PagoNominaV1Serializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(source='empleado.nombre', read_only=True)
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    moneda_label = serializers.CharField(source='get_moneda_display', read_only=True)
    monto_pagado = serializers.FloatField(read_only=True)
    tasa_aplicada = serializers.FloatField(read_only=True, allow_null=True)

    class Meta:
        model = PagoNomina
        fields = (
            'id',
            'empleado_id',
            'empleado_nombre',
            'tipo',
            'tipo_label',
            'fecha',
            'mes_correspondiente',
            'monto_pagado',
            'moneda',
            'moneda_label',
            'tasa_aplicada',
            'notas',
            'fecha_registro',
        )


class EmpleadoV1Serializer(serializers.ModelSerializer):
    cargo_label = serializers.CharField(source='get_cargo_display', read_only=True)
    salario_base = serializers.FloatField(min_value=0)
    pagos = PagoNominaV1Serializer(many=True, read_only=True)

    class Meta:
        model = Empleado
        fields = (
            'id',
            'nombre',
            'cargo',
            'cargo_label',
            'telefono',
            'salario_base',
            'activo',
            'pagos',
        )

    def validate_nombre(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('El nombre es obligatorio.')
        return value


class PagarEmpleadoSerializer(serializers.Serializer):
    monto = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    moneda = serializers.ChoiceField(
        choices=PagoNomina.MONEDA_CHOICES,
        default='CUP',
        required=False,
    )
    tasa = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )
    concepto = serializers.CharField(default='SALARIO', required=False)
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    mes_correspondiente = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
    )
    notas = serializers.CharField(required=False, allow_blank=True)

    def validate_concepto(self, value):
        normalizado = str(value or 'SALARIO').strip().upper().replace(' ', '_')
        if normalizado in ('SALARIO', 'SALARIO_FIJO'):
            return 'SALARIO'
        if normalizado in (
            'UTILIDADES',
            'RETIRO_UTILIDADES',
            'RETIRO_DE_UTILIDADES',
        ):
            return 'UTILIDADES'
        raise serializers.ValidationError(
            'El concepto debe ser Salario o Retiro de Utilidades.'
        )

    def validate(self, attrs):
        try:
            monto, _, moneda, tasa = ServicioFinanzas.normalizar_pago(
                attrs.get('monto'),
                moneda_pago=attrs.get('moneda', 'CUP'),
                tasa_cambio_aplicada=attrs.get('tasa'),
            )
        except ValueError as error:
            raise serializers.ValidationError(str(error)) from error

        attrs['monto'] = monto
        attrs['moneda'] = moneda
        attrs['tasa'] = tasa
        attrs.setdefault('concepto', 'SALARIO')
        return attrs


class RetiroUtilidadV1Serializer(serializers.ModelSerializer):
    propietario_nombre = serializers.CharField(source='propietario.nombre', read_only=True)

    class Meta:
        model = RetiroUtilidad
        fields = (
            'id',
            'fecha',
            'propietario',
            'propietario_nombre',
            'importe',
            'moneda',
            'tasa_cambio',
            'monto_cup_equivalente',
            'metodo',
            'observaciones',
        )


class RegistrarRetiroUtilidadSerializer(serializers.Serializer):
    propietario_id = serializers.IntegerField(min_value=1)
    importe = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    moneda = serializers.ChoiceField(
        choices=MovimientoCaja.MONEDA_CHOICES,
        default='CUP',
        required=False,
    )
    tasa = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        min_value=Decimal('0.0001'),
        required=False,
        allow_null=True,
    )
    metodo = serializers.ChoiceField(
        choices=MovimientoCaja.METODO_CHOICES,
        default='EFECTIVO',
        required=False,
    )
    observaciones = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        try:
            monto, _, moneda, tasa = ServicioFinanzas.normalizar_pago(
                attrs.get('importe'),
                moneda_pago=attrs.get('moneda', 'CUP'),
                tasa_cambio_aplicada=attrs.get('tasa'),
            )
        except ValueError as error:
            raise serializers.ValidationError(str(error)) from error

        attrs['importe'] = monto
        attrs['moneda'] = moneda
        attrs['tasa'] = tasa
        return attrs
