import calendar
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, F, Max, Min, OuterRef, Q, Subquery, Sum
from django.db.models.functions import (
    Coalesce,
    ExtractHour,
    ExtractWeekDay,
    Greatest,
    TruncMonth,
    TruncWeek,
)
from django.utils import timezone

from clientes.models import Cliente, EventoFidelidad, Lead, TarjetaFidelidad
from clientes.services import ServicioFidelidad
from empleados.models import Empleado, PagoNomina
from finanzas.models import ActivoFijo, CierreCaja, Depreciacion, LoteDivisa, MovimientoCaja, RetiroUtilidad
from inventario.models import Material, MovimientoInventario
from pedidos.models import (
    Entrega,
    Estado,
    HistorialEstado,
    Pedido,
    PedidoEstadoParalelo,
    ServicioExterno,
)
from pedidos.services import CosteadorPedido


FECHA_CORTE_FINANCIERO = date(2026, 8, 2)
REFERENCIA_CORTE_FINANCIERO = 487
DIAS_ESTANCAMIENTO = 5
DIAS_CAPACIDAD_TALLER = 30
LIMITE_TOP_IA = 30
CONCEPTOS_PRODUCCION_GASTO = (
    'guillotinado',
    'encuadernacion',
    'encuadernación',
    'portada',
    'canto',
    'impresion',
    'impresión',
    'material',
    'papel',
    'tinta',
    'pegamento',
    'scotch',
    'esquinero',
    'cartulina',
)

CATEGORIAS_TRANSFERENCIA = ['COMPRA_DIVISA', 'VENTA_DIVISA', 'TRANSFERENCIA']
CATEGORIA_VUELTO_CLIENTE = 'VUELTO_CLIENTE'
CATEGORIAS_NO_INGRESO = [
    'COMPRA_DIVISA',
    'VENTA_DIVISA',
    'TRANSFERENCIA',
    'SALDO_INICIAL',
    'APERTURA',
]
CATEGORIAS_NO_EGRESO_OPERATIVO = [
    'COMPRA_DIVISA',
    'VENTA_DIVISA',
    'TRANSFERENCIA',
    'RETIRO_UTILIDADES',
    'COMPRA_ACTIVO',
    CATEGORIA_VUELTO_CLIENTE,
]

CATEGORIAS_NO_GASTO_OPERATIVO = [
    *CATEGORIAS_NO_EGRESO_OPERATIVO,
    'COMPRA_MATERIAL',
]

CATEGORIA_ANTICIPO_CLIENTE = 'ANTICIPO_CLIENTE'

Q_APERTURA = (
    Q(categoria__in=['SALDO_INICIAL', 'APERTURA'])
    | Q(categoria='OTRO', concepto__icontains='saldo inicial')
    | Q(categoria='OTRO', concepto__icontains='capital de trabajo')
)
Q_TRANSFERENCIA = Q(categoria__in=CATEGORIAS_TRANSFERENCIA)
Q_NO_INGRESO_OPERATIVO = Q(categoria__in=CATEGORIAS_NO_INGRESO) | Q_APERTURA
Q_NO_EGRESO_OPERATIVO = Q(categoria__in=CATEGORIAS_NO_EGRESO_OPERATIVO)
Q_NO_GASTO_OPERATIVO = Q(categoria__in=CATEGORIAS_NO_GASTO_OPERATIVO)
# Los anticipos de pedidos no son ingreso hasta que el pedido se entrega.
Q_INGRESO_DIFERIDO = Q(
    categoria=CATEGORIA_ANTICIPO_CLIENTE,
    pedido__isnull=False,
)

ESTADOS_PEDIDO_INACTIVO = ['Borrador', 'Cancelado', 'En Stock', 'Por Confirmar']

ESTADOS_ANTES_CARATULA = [
    'Pendiente a impresión',
    'Impreso',
    'Pegado',
    'Pendiente a Cantos Pintados',
    'Pendiente a Portada',
    'Pendiente a Carátula',
]
ESTADOS_ANTES_ENCUADERNADO = ESTADOS_ANTES_CARATULA + ['Pendiente a Encuadernado']
ESTADOS_ANTES_CANTOS = [
    'Pendiente a impresión',
    'Impreso',
    'Pegado',
    'Pendiente a Cantos Pintados',
]

ESTADOS_TIEMPO_ORDEN = [
    'Pendiente a impresión',
    'Impreso',
    'Pegado',
    'Pendiente a Cantos Pintados',
    'Pendiente a Portada',
    'Pendiente a Carátula',
    'Pendiente a Encuadernado',
]

ESTADOS_ANTICIPOS_PROYECTADOS = ['Borrador', 'Pendiente a Anticipo']
ESTADOS_LIQUIDACIONES_PROYECTADAS = ESTADOS_TIEMPO_ORDEN + [
    'Listo para Entregar',
    'En Stock',
]
TIPOS_SERVICIO_PROVEEDOR_PROYECTADOS = [
    'PORTADA',
    'ENCUADERNADO',
    'CANTOS_PINTADOS',
]


def parse_fecha(valor):
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10])
    except (TypeError, ValueError):
        return None


def rango_fechas(desde_str=None, hasta_str=None):
    return parse_fecha(desde_str), parse_fecha(hasta_str)


def rango_anual_actual():
    hoy = timezone.localdate()
    return hoy.replace(month=1, day=1), hoy


def rango_mensual_actual():
    hoy = timezone.localdate()
    return hoy.replace(day=1), hoy


def rango_semanal_actual():
    hoy = timezone.localdate()
    return hoy - timedelta(days=hoy.weekday()), hoy


def normalizar_periodo(desde_str='', hasta_str='', modo=''):
    desde = parse_fecha(desde_str)
    hasta = parse_fecha(hasta_str)
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde
    if desde and not hasta:
        hasta = desde
    elif hasta and not desde:
        desde = hasta

    modo = str(modo or '').lower()
    if modo == 'global':
        return None, None, 'global'
    if modo == 'mensual':
        inicio, fin = rango_mensual_actual()
        return inicio, fin, 'mensual'
    if modo == 'semanal':
        inicio, fin = rango_semanal_actual()
        return inicio, fin, 'semanal'
    if modo == 'anual' or (not desde and not hasta and modo != 'personalizado'):
        inicio, fin = rango_anual_actual()
        return inicio, fin, 'anual'
    return desde, hasta, 'personalizado'


def tasa_cambio():
    """CUP por 1 USD. Parametro editable, con fallback al ultimo lote."""
    from core.models import Parametro

    valor = Parametro.get('Tasa_cambio')
    try:
        valor = Decimal(str(valor)) if valor is not None else None
    except Exception:
        valor = None

    if valor is None or valor <= 0:
        valor = (
            LoteDivisa.objects.order_by('-fecha_compra')
            .values_list('precio_compra', flat=True)
            .first()
        )

    if valor is None or valor <= 0:
        return Decimal('1'), True

    return Decimal(str(valor)), valor <= 1


def _parametros_para_costeador():
    from core.models import Parametro

    return dict(Parametro.objects.values_list('clave', 'valor'))


def convertir_cup_a_usd(monto, tasa=None):
    tasa = tasa or tasa_cambio()[0]
    if not tasa or tasa <= 0:
        return Decimal('0')
    return Decimal(str(monto)) / tasa


def convertir_usd_a_cup(monto, tasa=None):
    tasa = tasa or tasa_cambio()[0]
    return Decimal(str(monto)) * tasa


def movimientos_caja(desde=None, hasta=None, moneda=None):
    qs = MovimientoCaja.objects.all()
    if desde:
        qs = qs.filter(fecha__date__gte=desde)
    if hasta:
        qs = qs.filter(fecha__date__lte=hasta)
    if moneda:
        qs = qs.filter(moneda=moneda)
    return qs


def movimientos_financieros(desde=None, hasta=None, moneda=None, incluir_historial=False):
    if desde:
        inicio = desde if incluir_historial else max(FECHA_CORTE_FINANCIERO, desde)
    else:
        inicio = None if incluir_historial else FECHA_CORTE_FINANCIERO
    return movimientos_caja(inicio, hasta, moneda)


def _id_o_none(valor):
    if valor in (None, ''):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _texto_sin_acentos(valor):
    texto = str(valor or '').strip().lower()
    return ''.join(
        caracter
        for caracter in unicodedata.normalize('NFKD', texto)
        if not unicodedata.combining(caracter)
    )


def _coincide_concepto(fila, termino):
    termino = _texto_sin_acentos(termino)
    if not termino:
        return True

    texto = _texto_sin_acentos(' | '.join(
        str(fila.get(campo) or '')
        for campo in (
            'concepto',
            'categoria_label',
            'proveedor_nombre',
            'material_nombre',
        )
    ))
    palabras_texto = re.findall(r'[a-z0-9]+', texto)

    return all(
        palabra in texto
        or (
            len(palabra) >= 5
            and any(value.startswith(palabra[:5]) for value in palabras_texto)
        )
        for palabra in termino.split()
    )


def consumos_inventario(desde=None, hasta=None, material_id=None, incluir_historial=False):
    """Salidas de inventario del período: gasto por consumo, no flujo de caja."""
    qs = MovimientoInventario.objects.filter(tipo='SALIDA')
    if desde:
        inicio = desde if incluir_historial else max(FECHA_CORTE_FINANCIERO, desde)
    elif not incluir_historial:
        inicio = FECHA_CORTE_FINANCIERO
    else:
        inicio = None
    if inicio:
        qs = qs.filter(fecha__date__gte=inicio)
    if hasta:
        qs = qs.filter(fecha__date__lte=hasta)
    material_id = _id_o_none(material_id)
    if material_id:
        qs = qs.filter(material_id=material_id)
    return qs


def _referencia_pedido_rango(pedido):
    if pedido is None:
        return '—'
    return f'#{pedido.referencia_externa or pedido.id}'


def _peso_consumo_rango(pedido):
    paginas = Decimal(str(getattr(pedido, 'paginas', 0) or 0))
    cantidad = Decimal(str(getattr(pedido, 'cantidad', 0) or 0))
    peso = paginas * cantidad
    return peso if peso > 0 else Decimal('1')


def _pedidos_rango_consumo(pedido_desde_id, pedido_hasta_id):
    if pedido_desde_id is None or pedido_hasta_id is None:
        return []
    if pedido_hasta_id < pedido_desde_id:
        return []
    return list(
        Pedido.objects.filter(
            id__gte=pedido_desde_id,
            id__lte=pedido_hasta_id,
        )
        .exclude(estado__nombre__in=['Cancelado', 'Borrador'])
        .select_related('libro', 'cliente', 'estado')
        .order_by('id')
    )


def asignaciones_consumo_rango(ids_pedidos=None):
    """Asigna el costo de envases de consumo masivo a los pedidos del rango.

    El peso de cada pedido es páginas × cantidad. Solo se incluyen rangos
    cerrados; el rango abierto se reconoce como consumo del período sin
    imputarlo a un pedido individual.
    """
    ids_pedidos = {int(pk) for pk in (ids_pedidos or []) if pk is not None}
    if not ids_pedidos:
        return []

    movimientos = (
        MovimientoInventario.objects.filter(
            tipo='SALIDA',
            es_consumo_rango=True,
            pedido_id__isnull=False,
            pedido_hasta_id__isnull=False,
        )
        .select_related('material', 'pedido', 'pedido_hasta')
        .order_by('fecha', 'id')
    )

    cache_pedidos = {}
    asignaciones = []
    for movimiento in movimientos:
        clave = (movimiento.pedido_id, movimiento.pedido_hasta_id)
        pedidos_rango = cache_pedidos.get(clave)
        if pedidos_rango is None:
            pedidos_rango = _pedidos_rango_consumo(*clave)
            cache_pedidos[clave] = pedidos_rango
        if not pedidos_rango:
            continue

        pesos = {
            pedido.id: _peso_consumo_rango(pedido)
            for pedido in pedidos_rango
        }
        peso_total = sum(pesos.values(), Decimal('0'))
        if peso_total <= 0:
            continue

        costo = Decimal(str(movimiento.costo_total or 0))
        if costo <= 0:
            continue

        for pedido in pedidos_rango:
            if pedido.id not in ids_pedidos:
                continue
            asignaciones.append({
                'movimiento': movimiento,
                'pedido': pedido,
                'costo': costo * pesos[pedido.id] / peso_total,
            })

    return asignaciones


def _inicio_efectivo(desde=None, incluir_historial=False):
    if desde:
        return desde if incluir_historial else max(FECHA_CORTE_FINANCIERO, desde)
    return None if incluir_historial else FECHA_CORTE_FINANCIERO


def gasto_operativo_fijo_periodo(desde=None, hasta=None):
    """Gasto operativo fijo prorrateado por días del período (visión devengado)."""
    from core.models import Parametro

    mensual = Decimal(str(Parametro.get('gasto_operativo_fijo_mensual', 0) or 0))
    if mensual <= 0:
        return Decimal('0')
    inicio = desde or FECHA_CORTE_FINANCIERO
    fin = hasta or timezone.localdate()
    if fin < inicio:
        return Decimal('0')
    dias = Decimal((fin - inicio).days + 1)
    return (mensual * dias / Decimal('30')).quantize(Decimal('0.01'))


def anticipos_reconocidos(desde=None, hasta=None, incluir_historial=False):
    """Anticipos que pasan a ingreso porque el pedido ya fue entregado."""
    qs = MovimientoCaja.objects.filter(
        tipo='INGRESO',
        categoria=CATEGORIA_ANTICIPO_CLIENTE,
        pedido__isnull=False,
    ).exclude(pedido__estado__nombre__in=['Cancelado', 'Borrador'])
    if desde:
        inicio = desde if incluir_historial else max(FECHA_CORTE_FINANCIERO, desde)
    elif not incluir_historial:
        inicio = FECHA_CORTE_FINANCIERO
    else:
        inicio = None
    if inicio:
        qs = qs.filter(pedido__fecha_entrega_real__date__gte=inicio)
    if hasta:
        qs = qs.filter(pedido__fecha_entrega_real__date__lte=hasta)
    return qs


def _fila_kpi_movimiento(
    movimiento,
    fecha=None,
    categoria_label=None,
    concepto=None,
    material_id=None,
    material_nombre='',
):
    proveedor = movimiento.proveedor if movimiento.proveedor_id else None
    return {
        'id': movimiento.pk,
        'tipo': movimiento.tipo,
        'tipo_label': movimiento.get_tipo_display(),
        'categoria': movimiento.categoria,
        'categoria_label': categoria_label or movimiento.get_categoria_display(),
        'monto': float(movimiento.monto),
        'moneda': movimiento.moneda,
        'moneda_label': movimiento.get_moneda_display(),
        'metodo': movimiento.metodo,
        'metodo_label': movimiento.get_metodo_display(),
        'concepto': concepto if concepto is not None else movimiento.concepto,
        'fecha': fecha or movimiento.fecha,
        'pedido_id': movimiento.pedido_id,
        'proveedor_id': movimiento.proveedor_id,
        'proveedor_nombre': proveedor.nombre if proveedor else '',
        'material_id': material_id,
        'material_nombre': material_nombre,
    }


def movimientos_para_kpi(
    tipo,
    desde=None,
    hasta=None,
    moneda=None,
    material_id=None,
    filtro_concepto=None,
):
    """Filas que componen exactamente el KPI de ingresos o gastos."""
    desde = parse_fecha(desde)
    hasta = parse_fecha(hasta)
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde
    material_id = _id_o_none(material_id)

    if tipo not in ('ingresos', 'gastos'):
        raise ValueError("Tipo de KPI no válido")

    movs = movimientos_financieros(desde, hasta)
    filas = []

    if tipo == 'ingresos':
        ingresos = (
            movs.filter(tipo='INGRESO')
            .exclude(Q_NO_INGRESO_OPERATIVO | Q_INGRESO_DIFERIDO)
            .select_related('pedido', 'proveedor', 'cliente')
        )
        vueltos = (
            movs.filter(tipo='EGRESO', categoria=CATEGORIA_VUELTO_CLIENTE)
            .select_related('pedido', 'proveedor', 'cliente')
        )
        anticipos = (
            anticipos_reconocidos(desde, hasta)
            .select_related('pedido', 'proveedor', 'cliente', 'pedido__cliente')
        )

        if moneda in ('CUP', 'USD'):
            ingresos = ingresos.filter(moneda=moneda)
            vueltos = vueltos.filter(moneda=moneda)
            anticipos = anticipos.filter(moneda=moneda)

        for movimiento in ingresos:
            filas.append(_fila_kpi_movimiento(movimiento))
        for movimiento in anticipos:
            filas.append(
                _fila_kpi_movimiento(
                    movimiento,
                    fecha=movimiento.pedido.fecha_entrega_real or movimiento.fecha,
                    categoria_label='Anticipos reconocidos al entregar',
                    concepto=(
                        f'Anticipo reconocido al entregar Pedido #{movimiento.pedido_id}'
                    ),
                )
            )
        for movimiento in vueltos:
            filas.append(_fila_kpi_movimiento(movimiento))
    else:
        if not material_id:
            egresos = (
                movs.filter(tipo='EGRESO')
                .exclude(Q_NO_GASTO_OPERATIVO)
                .select_related('pedido', 'proveedor', 'cliente')
            )
            if moneda in ('CUP', 'USD'):
                egresos = egresos.filter(moneda=moneda)
            for movimiento in egresos:
                filas.append(_fila_kpi_movimiento(movimiento))

        if moneda != 'USD':
            consumos = (
                consumos_inventario(desde, hasta, material_id)
                .select_related('material', 'pedido')
                .order_by('-fecha', '-id')
            )
            for consumo in consumos:
                total = Decimal(str(consumo.costo_total or 0))
                if total <= 0:
                    continue
                material = consumo.material
                concepto = (
                    f"Consumo de material: {material.nombre} "
                    f"({consumo.cantidad} {material.unidad_medida} "
                    f"× ${consumo.costo_unitario})"
                )
                if consumo.motivo:
                    concepto = f"{concepto} · {consumo.motivo}"
                filas.append({
                    'id': -(1000000 + consumo.pk),
                    'tipo': 'EGRESO',
                    'tipo_label': 'Egreso',
                    'categoria': 'CONSUMO_MATERIAL',
                    'categoria_label': 'Consumo de material',
                    'monto': float(total),
                    'moneda': 'CUP',
                    'moneda_label': 'CUP',
                    'metodo': 'INVENTARIO',
                    'metodo_label': 'Inventario',
                    'concepto': concepto,
                    'fecha': consumo.fecha,
                    'pedido_id': consumo.pedido_id,
                    'proveedor_id': None,
                    'proveedor_nombre': '',
                    'material_id': material.pk,
                    'material_nombre': material.nombre,
                })

    if filtro_concepto:
        filas = [
            fila for fila in filas if _coincide_concepto(fila, filtro_concepto)
        ]

    filas.sort(key=lambda fila: fila['fecha'], reverse=True)
    return filas


def total_para_kpi(
    tipo,
    desde=None,
    hasta=None,
    moneda=None,
    material_id=None,
    filtro_concepto=None,
):
    """Total del KPI, en equivalente CUP salvo que se pida una moneda."""
    tasa, _ = tasa_cambio()
    totales = {'CUP': Decimal('0'), 'USD': Decimal('0')}

    for fila in movimientos_para_kpi(
        tipo, desde, hasta, moneda, material_id, filtro_concepto
    ):
        monto = Decimal(str(fila['monto']))
        if tipo == 'ingresos' and fila['tipo'] == 'EGRESO':
            monto = -monto
        totales[fila['moneda']] += monto

    if moneda in ('CUP', 'USD'):
        return totales[moneda]
    return totales['CUP'] + convertir_usd_a_cup(totales['USD'], tasa)


def pedidos_financieros(desde=None, hasta=None, incluir_historial=False):
    qs = Pedido.objects.filter(cliente__isnull=False).exclude(
        estado__nombre__in=['Cancelado', 'Borrador', 'Por Confirmar']
    )
    if desde:
        inicio = desde if incluir_historial else max(FECHA_CORTE_FINANCIERO, desde)
    elif not incluir_historial:
        inicio = FECHA_CORTE_FINANCIERO
    else:
        inicio = None
    if inicio:
        qs = qs.filter(fecha_pedido__date__gte=inicio)
    if hasta:
        qs = qs.filter(fecha_pedido__date__lte=hasta)
    return qs


def pedidos_activos():
    return Pedido.objects.filter(
        cliente__isnull=False,
        estado__es_final=False,
    ).exclude(estado__nombre__in=ESTADOS_PEDIDO_INACTIVO)


def pedidos_estancados_queryset(ahora=None):
    """Pedidos activos sin movimiento de estado en DIAS_ESTANCAMIENTO días."""
    ahora = ahora or timezone.now()
    limite_estancamiento = ahora - timedelta(days=DIAS_ESTANCAMIENTO)
    ultimo_estado = (
        HistorialEstado.objects.filter(pedido=OuterRef('pk'))
        .order_by('-fecha')
        .values('fecha')[:1]
    )
    ultimo_paralelo = (
        PedidoEstadoParalelo.objects.filter(
            pedido=OuterRef('pk'),
            activo=True,
        )
        .order_by('-fecha_inicio')
        .values('fecha_inicio')[:1]
    )
    return (
        pedidos_activos()
        .filter(es_historico=False)
        .annotate(
            fecha_historial=Coalesce(
                Subquery(ultimo_estado),
                F('fecha_pedido'),
            ),
            fecha_paralelo=Coalesce(
                Subquery(ultimo_paralelo),
                F('fecha_pedido'),
            ),
        )
        .annotate(
            fecha_ultimo_estado=Greatest(
                'fecha_historial',
                'fecha_paralelo',
            )
        )
        .filter(fecha_ultimo_estado__lt=limite_estancamiento)
        .select_related('libro', 'estado', 'cliente')
    )


def pasivos_operativos():
    activos = pedidos_activos()
    anticipos = activos.aggregate(t=Sum('anticipo_recibido'))['t'] or Decimal('0')
    servicios = (
        ServicioExterno.objects.filter(
            pedido__in=activos,
            estado__in=['SOLICITADO', 'RECIBIDO'],
        ).aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )
    return {
        'anticipos': float(anticipos),
        'servicios_impagos': float(servicios),
        'total': float(anticipos + servicios),
        'pedidos_activos': activos.count(),
    }


def deuda_proveedores_detalle():
    activos = pedidos_activos()
    impagos_qs = (
        ServicioExterno.objects.filter(
            pedido__in=activos,
            estado__in=['SOLICITADO', 'RECIBIDO'],
        )
        .select_related('pedido', 'pedido__cliente', 'proveedor')
        .order_by('fecha_solicitud', 'id')
    )
    servicios_impagos = impagos_qs.aggregate(t=Sum('monto'))['t'] or Decimal('0')
    servicios_detalle = [
        {
            'id': servicio.id,
            'pedido_id': servicio.pedido_id,
            'referencia': (
                servicio.pedido.referencia_externa
                or f'#{servicio.pedido_id}'
            ),
            'cliente': (
                servicio.pedido.cliente.nombre
                if servicio.pedido.cliente
                else ''
            ),
            'tipo': servicio.get_tipo_display(),
            'proveedor': (
                servicio.proveedor.nombre
                if servicio.proveedor
                else 'Sin asignar'
            ),
            'monto': servicio.monto,
        }
        for servicio in impagos_qs
    ]

    def pedidos_con_servicio(tipo):
        return impagos_qs.filter(tipo=tipo).values('pedido_id')

    cantidad_caratula = (
        Pedido.objects.filter(estado__nombre__in=ESTADOS_ANTES_CARATULA)
        .exclude(pk__in=pedidos_con_servicio('PORTADA'))
        .count()
    )
    cantidad_encuadernado = (
        Pedido.objects.filter(estado__nombre__in=ESTADOS_ANTES_ENCUADERNADO)
        .exclude(pk__in=pedidos_con_servicio('ENCUADERNADO'))
        .count()
    )
    cantidad_cantos = (
        Pedido.objects.filter(
            estado__nombre__in=ESTADOS_ANTES_CANTOS,
            lleva_cantos_tintados=True,
        )
        .exclude(pk__in=pedidos_con_servicio('CANTOS_PINTADOS'))
        .count()
    )
    from core.models import Parametro
    proyectado_caratula = Decimal(cantidad_caratula) * Decimal(str(Parametro.get('precio_portada', Decimal('1120.40')) or 0))
    proyectado_encuadernado = Decimal(cantidad_encuadernado) * Decimal('480')
    proyectado_cantos = Decimal(cantidad_cantos) * Decimal('2500')
    proyectado = proyectado_caratula + proyectado_encuadernado + proyectado_cantos
    return {
        'servicios_impagos': servicios_impagos,
        'servicios_detalle': servicios_detalle,
        'cantidad_caratula': cantidad_caratula,
        'cantidad_encuadernado': cantidad_encuadernado,
        'cantidad_cantos': cantidad_cantos,
        'proyectado_caratula': proyectado_caratula,
        'proyectado_encuadernado': proyectado_encuadernado,
        'proyectado_cantos': proyectado_cantos,
        'proyectado': proyectado,
        'total': servicios_impagos + proyectado,
    }


def _sumar(qs, tipo, excluir=None):
    consulta = qs.filter(tipo=tipo)
    if excluir is not None:
        consulta = consulta.exclude(excluir)
    return consulta.aggregate(t=Sum('monto'))['t'] or Decimal('0')


def _saldo_caja(moneda):
    from finanzas.services import ServicioFinanzas

    return ServicioFinanzas.saldo_caja(moneda)


def ultimo_arqueo():
    return CierreCaja.objects.order_by('-fecha', '-id').first()


def depreciacion_activos_mensual():
    """Gasto contable virtual del mes, sin crear MovimientoCaja."""
    total = Decimal('0')
    for activo in ActivoFijo.objects.filter(activo=True):
        pendiente = (
            activo.total_depreciable
            - activo.depreciacion_acumulada_calculada
        )
        if pendiente <= 0:
            continue
        total += min(activo.depreciacion_mensual, pendiente)
    return total.quantize(Decimal('0.01'))


def depreciacion_activos_periodo(desde=None, hasta=None):
    consulta = Depreciacion.objects.all()
    if desde:
        consulta = consulta.filter(mes__gte=desde.replace(day=1))
    if hasta:
        consulta = consulta.filter(mes__lte=hasta.replace(day=1))
    total = consulta.aggregate(t=Sum('monto'))['t'] or Decimal('0')
    if total:
        return Decimal(str(total)).quantize(Decimal('0.01'))

    mensual = depreciacion_activos_mensual()
    if not desde or not mensual:
        return mensual
    fin = (hasta or timezone.localdate()).replace(day=1)
    inicio = desde.replace(day=1)
    meses = (fin.year - inicio.year) * 12 + fin.month - inicio.month + 1
    return (mensual * max(meses, 1)).quantize(Decimal('0.01'))


def _sumar_vuelto(qs):
    return (
        qs.filter(tipo='EGRESO', categoria=CATEGORIA_VUELTO_CLIENTE)
        .aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )


def resumen_monedas(
    desde=None,
    hasta=None,
    consumo_cup=Decimal('0'),
    anticipos_diferidos_cup=Decimal('0'),
    anticipos_diferidos_usd=Decimal('0'),
    incluir_historial=False,
):
    tasa, advertencia = tasa_cambio()
    movs = movimientos_financieros(desde, hasta, incluir_historial=incluir_historial)
    consumo_cup = Decimal(str(consumo_cup or 0))
    anticipos_diferidos = {
        'CUP': Decimal(str(anticipos_diferidos_cup or 0)),
        'USD': Decimal(str(anticipos_diferidos_usd or 0)),
    }

    datos = {}
    for moneda in ('CUP', 'USD'):
        movs_moneda = movs.filter(moneda=moneda)
        ingresos_brutos = _sumar(
            movs_moneda,
            'INGRESO',
            Q_NO_INGRESO_OPERATIVO | Q_INGRESO_DIFERIDO,
        )
        ingresos_brutos += anticipos_diferidos[moneda]
        vuelto_clientes = _sumar_vuelto(movs_moneda)
        ingresos = ingresos_brutos - vuelto_clientes
        gastos = _sumar(movs_moneda, 'EGRESO', Q_NO_GASTO_OPERATIVO)
        if moneda == 'CUP':
            gastos += consumo_cup
        flujo_ingresos = _sumar(movs_moneda, 'INGRESO', Q_TRANSFERENCIA | Q_APERTURA)
        flujo_egresos = _sumar(movs_moneda, 'EGRESO', Q_TRANSFERENCIA)
        datos[moneda] = {
            'ingresos_brutos': float(ingresos_brutos),
            'vuelto_clientes': float(vuelto_clientes),
            'ingresos': float(ingresos),
            'gastos': float(gastos),
            'saldo_neto_operativo': float(ingresos - gastos),
            'flujo_ingresos': float(flujo_ingresos),
            'flujo_egresos': float(flujo_egresos),
            'flujo_neto': float(flujo_ingresos - flujo_egresos),
            'saldo_caja': float(_saldo_caja(moneda)),
        }

    ingresos_brutos_equiv_cup = Decimal(
        str(datos['CUP']['ingresos_brutos'])
    ) + convertir_usd_a_cup(datos['USD']['ingresos_brutos'], tasa)
    vuelto_equiv_cup = Decimal(
        str(datos['CUP']['vuelto_clientes'])
    ) + convertir_usd_a_cup(datos['USD']['vuelto_clientes'], tasa)
    ingresos_equiv_cup = ingresos_brutos_equiv_cup - vuelto_equiv_cup
    gastos_equiv_cup = Decimal(str(datos['CUP']['gastos'])) + convertir_usd_a_cup(
        datos['USD']['gastos'], tasa
    )
    saldo_neto_equiv_cup = ingresos_equiv_cup - gastos_equiv_cup

    flujo_ingresos_cup = Decimal(
        str(datos['CUP']['flujo_ingresos'])
    ) + convertir_usd_a_cup(datos['USD']['flujo_ingresos'], tasa)
    flujo_egresos_cup = Decimal(
        str(datos['CUP']['flujo_egresos'])
    ) + convertir_usd_a_cup(datos['USD']['flujo_egresos'], tasa)

    datos['equivalente'] = {
        'tasa': float(tasa),
        'advertencia_tasa': advertencia,
        'ingresos_brutos_cup': float(ingresos_brutos_equiv_cup),
        'vuelto_clientes_cup': float(vuelto_equiv_cup),
        'ingresos_cup': float(ingresos_equiv_cup),
        'gastos_cup': float(gastos_equiv_cup),
        'saldo_neto_cup': float(saldo_neto_equiv_cup),
        'saldo_neto_usd': float(convertir_cup_a_usd(saldo_neto_equiv_cup, tasa)),
        'flujo_ingresos_cup': float(flujo_ingresos_cup),
        'flujo_egresos_cup': float(flujo_egresos_cup),
        'flujo_caja_cup': float(flujo_ingresos_cup - flujo_egresos_cup),
        'saldo_caja_cup': float(
            Decimal(str(datos['CUP']['saldo_caja']))
            + convertir_usd_a_cup(datos['USD']['saldo_caja'], tasa)
        ),
        'saldo_caja_usd': float(
            Decimal(str(datos['USD']['saldo_caja']))
            + convertir_cup_a_usd(datos['CUP']['saldo_caja'], tasa)
        ),
    }
    return datos


MESES_CORTOS = (
    'ene', 'feb', 'mar', 'abr', 'may', 'jun',
    'jul', 'ago', 'sep', 'oct', 'nov', 'dic',
)
DIAS_CORTOS = ('lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom')


def _desplazar_mes(fecha, desplazamiento):
    total = fecha.year * 12 + (fecha.month - 1) + desplazamiento
    anio, mes = divmod(total, 12)
    mes += 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def _desplazar_mes_exacto(fecha, desplazamiento):
    total = fecha.year * 12 + (fecha.month - 1) + desplazamiento
    anio, mes = divmod(total, 12)
    mes += 1
    if fecha.day > calendar.monthrange(anio, mes)[1]:
        return None
    return date(anio, mes, fecha.day)


def _desplazar_anio(fecha, desplazamiento):
    try:
        return fecha.replace(year=fecha.year + desplazamiento)
    except ValueError:
        return fecha.replace(year=fecha.year + desplazamiento, day=28)


def _fin_de_mes(fecha):
    return date(
        fecha.year,
        fecha.month,
        calendar.monthrange(fecha.year, fecha.month)[1],
    )


def _buckets_periodo(inicio, fin, granularidad, modo):
    buckets = []
    if granularidad == 'dia':
        actual = inicio
        while actual <= fin:
            if modo == 'semanal':
                etiqueta = f'{DIAS_CORTOS[actual.weekday()]} {actual.day}'
            elif modo == 'mensual':
                etiqueta = str(actual.day)
            else:
                etiqueta = actual.strftime('%d/%m')
            buckets.append((actual, actual, etiqueta))
            actual += timedelta(days=1)
        return buckets

    if granularidad == 'semana':
        actual = inicio
        while actual <= fin:
            cierre = min(actual + timedelta(days=6), fin)
            buckets.append((
                actual,
                cierre,
                f'{actual.strftime("%d/%m")}–{cierre.strftime("%d/%m")}',
            ))
            actual = cierre + timedelta(days=1)
        return buckets

    cursor = inicio.replace(day=1)
    incluir_anio = inicio.year != fin.year
    while cursor <= fin:
        cierre_mes = _fin_de_mes(cursor)
        etiqueta = MESES_CORTOS[cursor.month - 1]
        if incluir_anio:
            etiqueta = f'{etiqueta} {cursor.year}'
        buckets.append((
            max(cursor, inicio),
            min(cierre_mes, fin),
            etiqueta,
        ))
        cursor = _desplazar_mes(cursor, 1).replace(day=1)
    return buckets


def pedidos_creados_periodo_data(
    desde=None, hasta=None, modo='anual', incluir_historial=False
):
    hoy = timezone.localdate()
    modo = str(modo or 'anual').lower()

    if incluir_historial or modo == 'global':
        fin = hoy
        inicio = _desplazar_mes(hoy.replace(day=1), -11)
        granularidad = 'mes'
        etiqueta_actual = 'Últimos 12 meses'
        etiqueta_anterior = ''
        permite_comparar = False
        modo_efectivo = 'global'
    else:
        inicio = desde or hoy.replace(month=1, day=1)
        fin = hasta or hoy
        if inicio > fin:
            inicio, fin = fin, inicio
        modo_efectivo = (
            modo if modo in ('anual', 'mensual', 'semanal', 'personalizado')
            else 'personalizado'
        )
        duracion = (fin - inicio).days + 1
        if modo_efectivo == 'anual':
            granularidad = 'mes'
        elif modo_efectivo == 'mensual':
            granularidad = 'dia'
        elif modo_efectivo == 'semanal':
            granularidad = 'dia'
        elif duracion <= 31:
            granularidad = 'dia'
        elif duracion <= 180:
            granularidad = 'semana'
        else:
            granularidad = 'mes'

        etiquetas = {
            'anual': ('Año actual', 'Año anterior'),
            'mensual': ('Mes actual', 'Mes anterior'),
            'semanal': ('Semana actual', 'Semana anterior'),
            'personalizado': ('Período seleccionado', 'Período anterior'),
        }
        etiqueta_actual, etiqueta_anterior = etiquetas[modo_efectivo]
        permite_comparar = True

    duracion = (fin - inicio).days + 1
    buckets = _buckets_periodo(inicio, fin, granularidad, modo_efectivo)
    puntos = []
    for bucket_inicio, bucket_fin, etiqueta in buckets:
        if not permite_comparar:
            anterior_inicio = anterior_fin = None
        elif modo_efectivo == 'anual':
            anterior_inicio = _desplazar_anio(bucket_inicio, -1)
            anterior_fin = _desplazar_anio(bucket_fin, -1)
        elif modo_efectivo == 'mensual':
            anterior_inicio = _desplazar_mes_exacto(bucket_inicio, -1)
            anterior_fin = _desplazar_mes_exacto(bucket_fin, -1)
        elif modo_efectivo == 'semanal':
            anterior_inicio = bucket_inicio - timedelta(days=7)
            anterior_fin = bucket_fin - timedelta(days=7)
        else:
            anterior_inicio = bucket_inicio - timedelta(days=duracion)
            anterior_fin = bucket_fin - timedelta(days=duracion)
        puntos.append({
            'etiqueta': etiqueta,
            'desde': bucket_inicio.isoformat(),
            'hasta': bucket_fin.isoformat(),
            'actual': 0,
            'anterior': 0,
            '_anterior_desde': anterior_inicio,
            '_anterior_hasta': anterior_fin,
        })

    fechas_consulta = [inicio, fin]
    if permite_comparar:
        fechas_consulta.extend([
            punto['_anterior_desde'] for punto in puntos
            if punto['_anterior_desde']
        ])
        fechas_consulta.extend([
            punto['_anterior_hasta'] for punto in puntos
            if punto['_anterior_hasta']
        ])

    fechas_pedidos = Pedido.objects.filter(
        fecha_pedido__date__gte=min(fechas_consulta),
        fecha_pedido__date__lte=max(fechas_consulta),
    ).values_list('fecha_pedido', flat=True)

    for fecha_pedido in fechas_pedidos:
        dia = timezone.localtime(fecha_pedido).date()
        for punto in puntos:
            if punto['desde'] <= dia.isoformat() <= punto['hasta']:
                punto['actual'] += 1
                break
        if permite_comparar:
            for punto in puntos:
                anterior_inicio = punto['_anterior_desde']
                anterior_fin = punto['_anterior_hasta']
                if (
                    anterior_inicio
                    and anterior_fin
                    and anterior_inicio <= dia <= anterior_fin
                ):
                    punto['anterior'] += 1
                    break

    for punto in puntos:
        punto.pop('_anterior_desde', None)
        punto.pop('_anterior_hasta', None)

    return {
        'modo': modo_efectivo,
        'granularidad': granularidad,
        'etiqueta_actual': etiqueta_actual,
        'etiqueta_anterior': etiqueta_anterior,
        'permite_comparar': permite_comparar,
        'puntos': puntos,
    }


def dashboard_resumen(desde=None, hasta=None, incluir_historial=False, modo='anual'):
    hoy = timezone.localdate()
    tasa, advertencia = tasa_cambio()
    parametros = _parametros_para_costeador()
    consumos = consumos_inventario(desde, hasta, incluir_historial=incluir_historial)
    costo_consumo_cup = (
        consumos.aggregate(t=Sum('costo_total'))['t'] or Decimal('0')
    )
    anticipos_dif = anticipos_reconocidos(desde, hasta, incluir_historial=incluir_historial)
    anticipos_dif_cup = (
        anticipos_dif.filter(moneda='CUP').aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )
    anticipos_dif_usd = (
        anticipos_dif.filter(moneda='USD').aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )
    monedas = resumen_monedas(
        desde,
        hasta,
        costo_consumo_cup,
        anticipos_dif_cup,
        anticipos_dif_usd,
        incluir_historial,
    )
    pasivos = pasivos_operativos()

    pedidos = pedidos_financieros(
        desde, hasta, incluir_historial=incluir_historial
    ).select_related('libro')
    total_pedidos = pedidos.count()
    clientes_unicos = pedidos.values('cliente').distinct().count()
    ventas = pedidos.aggregate(t=Sum('precio_venta'))['t'] or Decimal('0')

    pedidos_entregados = list(
        pedidos.filter(estado__nombre='Entregado').select_related('libro', 'estado')
    )
    ingresos_entregados = sum(
        (
            Decimal(str(pedido.precio_venta or 0))
            - Decimal(str(pedido.descuento_aplicado or 0))
            - Decimal(str(pedido.bono_fidelidad_aplicado or 0))
        )
        for pedido in pedidos_entregados
    )
    anticipos_entregados = sum(
        (Decimal(str(pedido.anticipo_recibido or 0)) for pedido in pedidos_entregados),
        Decimal('0'),
    )
    saldo_entregados = sum(
        (
            Decimal(str(pedido.precio_venta or 0))
            - Decimal(str(pedido.anticipo_recibido or 0))
        )
        for pedido in pedidos_entregados
    )
    total_recaudado_ventas = anticipos_entregados + saldo_entregados

    ids_entregados = {pedido.id for pedido in pedidos_entregados}
    costo_produccion_entregados = Decimal('0')
    ganancia_entregados = Decimal('0')
    contribucion_periodo = Decimal('0')
    precio_libro_rangos = {
        'Económico': {'total': Decimal('0'), 'cantidad': 0, 'precio_libro': Decimal('0')},
        'Estándar': {'total': Decimal('0'), 'cantidad': 0, 'precio_libro': Decimal('0')},
        'Premium': {'total': Decimal('0'), 'cantidad': 0, 'precio_libro': Decimal('0')},
    }
    for pedido in pedidos:
        costo = Decimal(
            str(
                CosteadorPedido(
                    pedido, tasa_cambio=tasa, parametros=parametros
                ).calcular()['costo_total']
            )
        )
        precio_venta = Decimal(str(pedido.precio_venta or 0))
        descuento = Decimal(str(pedido.descuento_aplicado or 0))
        bono = Decimal(str(pedido.bono_fidelidad_aplicado or 0))
        ingreso_neto = precio_venta - descuento - bono
        contribucion_periodo += ingreso_neto - costo
        if pedido.id in ids_entregados:
            costo_produccion_entregados += costo
            ganancia_entregados += ingreso_neto - costo

        precio_libro = (
            Decimal(str(pedido.libro.precio_cup_referencia or 0))
            if pedido.libro_id
            else Decimal('0')
        )
        if precio_libro < 5000:
            categoria = 'Económico'
        elif precio_libro <= 8000:
            categoria = 'Estándar'
        else:
            categoria = 'Premium'
        rango = precio_libro_rangos[categoria]
        rango['total'] += ingreso_neto
        rango['cantidad'] += 1
        rango['precio_libro'] += precio_libro

    ganancia_promedio_pedido = (
        ganancia_entregados / len(pedidos_entregados)
        if pedidos_entregados
        else Decimal('0')
    )
    margen_contribucion = (
        contribucion_periodo / ventas if ventas > 0 else Decimal('0')
    )
    ticket_por_categoria = [
        {
            'categoria': categoria,
            'pedidos': datos['cantidad'],
            'ticket_promedio': float(datos['total'] / datos['cantidad']) if datos['cantidad'] else 0.0,
            'precio_libro_promedio': float(datos['precio_libro'] / datos['cantidad']) if datos['cantidad'] else 0.0,
        }
        for categoria, datos in precio_libro_rangos.items()
    ]

    saldo_operativo_cup = Decimal(str(monedas['equivalente']['saldo_neto_cup']))
    gastos_equiv_cup = Decimal(str(monedas['equivalente']['gastos_cup']))
    depreciacion_activos_cup = depreciacion_activos_periodo(desde, hasta)
    saldo_contable_cup = saldo_operativo_cup - depreciacion_activos_cup
    ganancia_promedio_cup = ganancia_promedio_pedido
    ingresos_equiv = Decimal(str(monedas['equivalente']['ingresos_cup']))
    margen_operativo = (
        saldo_operativo_cup / ingresos_equiv * 100
        if ingresos_equiv > 0
        else Decimal('0')
    )
    margen = (
        saldo_contable_cup / ingresos_equiv * 100
        if ingresos_equiv > 0
        else Decimal('0')
    )
    margen_por_pedido_entregado = (
        ganancia_entregados / ingresos_entregados * 100
        if ingresos_entregados > 0
        else Decimal('0')
    )

    # --- Visión operativa (devengado) ---
    inicio_operativo = _inicio_efectivo(desde, incluir_historial)
    pedidos_operativos = Pedido.objects.filter(
        cliente__isnull=False,
        estado__nombre='Entregado',
        fecha_entrega_real__isnull=False,
    ).select_related('cliente', 'libro', 'estado')
    if inicio_operativo:
        pedidos_operativos = pedidos_operativos.filter(
            fecha_entrega_real__date__gte=inicio_operativo
        )
    if hasta:
        pedidos_operativos = pedidos_operativos.filter(
            fecha_entrega_real__date__lte=hasta
        )
    pedidos_operativos = list(pedidos_operativos.order_by('fecha_entrega_real'))

    entregas_operativas = Entrega.objects.filter(
        entregado=True,
        fecha_entrega_real__isnull=False,
        costo_mensajeria__gt=0,
    )
    if inicio_operativo:
        entregas_operativas = entregas_operativas.filter(
            fecha_entrega_real__date__gte=inicio_operativo
        )
    if hasta:
        entregas_operativas = entregas_operativas.filter(
            fecha_entrega_real__date__lte=hasta
        )

    mensajeria_por_pedido = {}
    mensajeria_total = Decimal('0')
    for entrega in entregas_operativas.prefetch_related('pedidos'):
        costo = Decimal(str(entrega.costo_mensajeria or 0))
        mensajeria_total += costo
        pedidos_entrega = list(entrega.pedidos.all())
        if not pedidos_entrega:
            continue
        cuota = costo / Decimal(len(pedidos_entrega))
        for pedido_entrega in pedidos_entrega:
            mensajeria_por_pedido[pedido_entrega.id] = (
                mensajeria_por_pedido.get(pedido_entrega.id, Decimal('0')) + cuota
            )

    detalle_ingresos_operativos = []
    detalle_gastos_operativos = []
    ingresos_operativos = Decimal('0')
    ventas_operativas = Decimal('0')
    costo_produccion_operativo = Decimal('0')
    gastos_operativos_generales = Decimal('0')
    pagos_proveedores_operativo = Decimal('0')
    for pedido in pedidos_operativos:
        precio_venta = Decimal(str(pedido.precio_venta or 0))
        mensajeria = mensajeria_por_pedido.get(pedido.id, Decimal('0'))
        total_ingreso = precio_venta + mensajeria
        ventas_operativas += precio_venta
        ingresos_operativos += total_ingreso
        fecha_entrega = (
            timezone.localtime(pedido.fecha_entrega_real).date().isoformat()
            if pedido.fecha_entrega_real
            else ''
        )
        detalle_ingresos_operativos.append({
            'tipo': 'pedido',
            'fecha': fecha_entrega,
            'referencia': pedido.referencia_externa or f'#{pedido.id}',
            'cliente': pedido.cliente.nombre if pedido.cliente else '',
            'libro': pedido.libro.titulo if pedido.libro else '',
            'precio_venta': float(precio_venta),
            'costo_mensajeria': float(mensajeria),
            'propina': 0.0,
            'total': float(total_ingreso),
        })

    mensajeria_detallada = sum(
        (
            Decimal(str(row['costo_mensajeria']))
            for row in detalle_ingresos_operativos
        ),
        Decimal('0'),
    )
    if mensajeria_total > mensajeria_detallada:
        resto_mensajeria = mensajeria_total - mensajeria_detallada
        ingresos_operativos += resto_mensajeria
        detalle_ingresos_operativos.append({
            'tipo': 'mensajeria',
            'fecha': '',
            'referencia': '—',
            'cliente': 'Mensajería',
            'libro': 'Entregas sin pedido asociado',
            'precio_venta': 0.0,
            'costo_mensajeria': float(resto_mensajeria),
            'propina': 0.0,
            'total': float(resto_mensajeria),
        })

    ids_pedidos_operativos = [pedido.id for pedido in pedidos_operativos]
    salidas_operativas = (
        MovimientoInventario.objects.filter(
            tipo='SALIDA',
            es_consumo_rango=False,
            pedido_id__in=ids_pedidos_operativos,
        )
        .select_related('material', 'pedido', 'pedido__cliente')
        .order_by('fecha')
    )
    for movimiento in salidas_operativas:
        costo = Decimal(str(movimiento.costo_total or 0))
        costo_produccion_operativo += costo
        pedido_movimiento = movimiento.pedido
        fecha_salida = (
            timezone.localtime(movimiento.fecha).date().isoformat()
            if movimiento.fecha
            else ''
        )
        detalle_gastos_operativos.append({
            'tipo': 'produccion',
            'fecha': fecha_salida,
            'referencia': (
                pedido_movimiento.referencia_externa or f'#{pedido_movimiento.id}'
                if pedido_movimiento
                else '—'
            ),
            'cliente': (
                pedido_movimiento.cliente.nombre
                if pedido_movimiento and pedido_movimiento.cliente
                else ''
            ),
            'concepto': f'Salida de inventario: {movimiento.material.nombre}',
            'total': float(costo),
        })

    for asignacion in asignaciones_consumo_rango(ids_pedidos_operativos):
        movimiento = asignacion['movimiento']
        pedido_asignado = asignacion['pedido']
        costo = asignacion['costo']
        if costo <= 0:
            continue
        costo_produccion_operativo += costo
        referencia_rango = (
            f"{_referencia_pedido_rango(movimiento.pedido)}–"
            f"{_referencia_pedido_rango(movimiento.pedido_hasta)}"
        )
        fecha_asignada = (
            timezone.localtime(pedido_asignado.fecha_entrega_real)
            .date()
            .isoformat()
            if pedido_asignado.fecha_entrega_real
            else ''
        )
        detalle_gastos_operativos.append({
            'tipo': 'produccion',
            'fecha': fecha_asignada,
            'referencia': f'Pedidos {referencia_rango}',
            'cliente': (
                pedido_asignado.cliente.nombre
                if pedido_asignado.cliente
                else ''
            ),
            'concepto': (
                f'Consumo por rango: {movimiento.material.nombre} '
                f'(pedidos {referencia_rango})'
            ),
            'total': float(costo),
        })

    salidas_rango_abierto = (
        MovimientoInventario.objects.filter(
            tipo='SALIDA',
            es_consumo_rango=True,
            pedido_id__isnull=False,
            pedido_hasta__isnull=True,
        )
        .select_related('material', 'pedido')
        .order_by('fecha')
    )
    if inicio_operativo:
        salidas_rango_abierto = salidas_rango_abierto.filter(
            fecha__date__gte=inicio_operativo
        )
    if hasta:
        salidas_rango_abierto = salidas_rango_abierto.filter(
            fecha__date__lte=hasta
        )
    for movimiento in salidas_rango_abierto:
        costo = Decimal(str(movimiento.costo_total or 0))
        if costo <= 0:
            continue
        costo_produccion_operativo += costo
        fecha_salida = (
            timezone.localtime(movimiento.fecha).date().isoformat()
            if movimiento.fecha
            else ''
        )
        detalle_gastos_operativos.append({
            'tipo': 'produccion',
            'fecha': fecha_salida,
            'referencia': (
                f'Rango abierto desde '
                f'{_referencia_pedido_rango(movimiento.pedido)}'
            ),
            'cliente': (
                movimiento.pedido.cliente.nombre
                if movimiento.pedido and movimiento.pedido.cliente
                else ''
            ),
            'concepto': (
                f'Consumo por rango abierto: {movimiento.material.nombre} '
                f'(desde {_referencia_pedido_rango(movimiento.pedido)})'
            ),
            'total': float(costo),
        })

    movs_periodo = movimientos_financieros(
        desde, hasta, incluir_historial=incluir_historial
    )
    propinas_operativas = Decimal('0')
    for movimiento in (
        movs_periodo.filter(tipo='INGRESO', categoria='PROPINA')
        .select_related('cliente', 'pedido', 'pedido__cliente')
        .order_by('fecha')
    ):
        monto = _monto_en_cup(movimiento, tasa)
        propinas_operativas += monto
        ingresos_operativos += monto
        pedido_propina = movimiento.pedido
        fecha_propina = timezone.localtime(movimiento.fecha).date().isoformat()
        detalle_ingresos_operativos.append({
            'tipo': 'propina',
            'fecha': fecha_propina,
            'referencia': (
                pedido_propina.referencia_externa or f'#{pedido_propina.id}'
                if pedido_propina
                else '—'
            ),
            'cliente': (
                movimiento.cliente.nombre
                if movimiento.cliente
                else pedido_propina.cliente.nombre
                if pedido_propina and pedido_propina.cliente
                else ''
            ),
            'libro': 'Propina',
            'precio_venta': 0.0,
            'costo_mensajeria': 0.0,
            'propina': float(monto),
            'total': float(monto),
        })

    for movimiento in (
        movs_periodo.filter(tipo='EGRESO', categoria='GASTO_OPERATIVO')
        .select_related('proveedor', 'pedido')
        .order_by('fecha')
    ):
        monto = _monto_en_cup(movimiento, tasa)
        gastos_operativos_generales += monto
        detalle_gastos_operativos.append({
            'tipo': 'gasto_operativo',
            'fecha': timezone.localtime(movimiento.fecha).date().isoformat(),
            'referencia': (
                movimiento.pedido.referencia_externa or f'#{movimiento.pedido.id}'
                if movimiento.pedido
                else '—'
            ),
            'cliente': (
                movimiento.pedido.cliente.nombre
                if movimiento.pedido and movimiento.pedido.cliente
                else ''
            ),
            'concepto': movimiento.concepto or 'Gasto operativo',
            'total': float(monto),
        })

    for movimiento in (
        movs_periodo.filter(tipo='EGRESO', categoria='PAGO_PROVEEDOR')
        .select_related('proveedor', 'pedido')
        .order_by('fecha')
    ):
        monto = _monto_en_cup(movimiento, tasa)
        pagos_proveedores_operativo += monto
        detalle_gastos_operativos.append({
            'tipo': 'proveedor',
            'fecha': timezone.localtime(movimiento.fecha).date().isoformat(),
            'referencia': (
                movimiento.proveedor.nombre
                if movimiento.proveedor
                else '—'
            ),
            'cliente': '',
            'concepto': movimiento.concepto or 'Pago a proveedor',
            'total': float(monto),
        })

    depreciacion_operativa = depreciacion_activos_cup
    if depreciacion_operativa > 0:
        detalle_gastos_operativos.append({
            'tipo': 'depreciacion',
            'fecha': '',
            'referencia': '—',
            'cliente': '',
            'concepto': 'Depreciación de activos fijos',
            'total': float(depreciacion_operativa),
        })

    gastos_operativos = (
        costo_produccion_operativo
        + gastos_operativos_generales
        + pagos_proveedores_operativo
        + depreciacion_operativa
    )
    utilidades_operativas = ingresos_operativos - gastos_operativos

    try:
        sueldo_dueno = Decimal(
            str(parametros.get('sueldo_dueno', Decimal('0')) or 0)
        )
    except Exception:
        sueldo_dueno = Decimal('0')
    gastos_break_even = gastos_equiv_cup + sueldo_dueno
    punto_equilibrio = (
        gastos_break_even / margen_contribucion
        if margen_contribucion > 0
        else Decimal('0')
    )

    caja_periodo = {}
    for moneda in ('CUP', 'USD'):
        movs_periodo = movimientos_financieros(
            desde, hasta, moneda, incluir_historial=incluir_historial
        )
        caja_periodo[moneda] = {
            'ingresos': _sumar(movs_periodo, 'INGRESO', Q_NO_INGRESO_OPERATIVO),
            'egresos': _sumar(movs_periodo, 'EGRESO', Q_TRANSFERENCIA),
        }
    ingresos_caja_mes = caja_periodo['CUP']['ingresos'] + convertir_usd_a_cup(
        caja_periodo['USD']['ingresos'], tasa
    )
    egresos_caja_mes = caja_periodo['CUP']['egresos'] + convertir_usd_a_cup(
        caja_periodo['USD']['egresos'], tasa
    )
    flujo_caja_neto_mes = ingresos_caja_mes - egresos_caja_mes

    saldo_caja_cup = Decimal(str(monedas['CUP']['saldo_caja']))
    saldo_caja_usd = Decimal(str(monedas['USD']['saldo_caja']))
    saldo_caja_usd_equiv_cup = convertir_usd_a_cup(saldo_caja_usd, tasa)
    total_disponible_cup = saldo_caja_cup + saldo_caja_usd_equiv_cup
    reserva_divisa_porcentaje = (
        saldo_caja_usd_equiv_cup / total_disponible_cup * 100
        if total_disponible_cup > 0
        else Decimal('0')
    )

    arqueo = ultimo_arqueo()
    transferencia_arqueo = (
        Decimal(str(arqueo.transferencia or 0)) if arqueo else Decimal('0')
    )
    efectivo_arqueo = (
        max(Decimal('0'), Decimal(str(arqueo.efectivo_real or 0)) - transferencia_arqueo)
        if arqueo
        else Decimal('0')
    )
    total_arqueo = (
        Decimal(str(arqueo.efectivo_real or 0)) if arqueo else Decimal('0')
    )
    fecha_ultimo_arqueo = (
        timezone.localtime(arqueo.fecha).isoformat() if arqueo else None
    )

    movs = movimientos_financieros(desde, hasta)

    desglose = (
        movs.filter(tipo='INGRESO', moneda='CUP')
        .exclude(Q_NO_INGRESO_OPERATIVO | Q_INGRESO_DIFERIDO)
        .values('categoria')
        .annotate(total=Sum('monto'))
        .order_by('-total')
    )
    desglose_data = [
        {
            'categoria': dict(MovimientoCaja.CATEGORIA_CHOICES).get(d['categoria'], d['categoria']),
            'total': float(d['total'] or 0),
        }
        for d in desglose
    ]
    if anticipos_dif_cup > 0:
        desglose_data.append({
            'categoria': 'Anticipos reconocidos al entregar',
            'total': float(anticipos_dif_cup),
        })
        desglose_data.sort(key=lambda item: item['total'], reverse=True)

    gastos_desglose = (
        movs.filter(tipo='EGRESO', moneda='CUP')
        .exclude(Q_NO_GASTO_OPERATIVO)
        .values('categoria')
        .annotate(total=Sum('monto'))
        .order_by('-total')
    )
    categorias_gastos_data = [
        {
            'categoria': dict(MovimientoCaja.CATEGORIA_CHOICES).get(
                d['categoria'], d['categoria']
            ),
            'total': float(d['total'] or 0),
        }
        for d in gastos_desglose
    ]
    if costo_consumo_cup > 0:
        categorias_gastos_data.append({
            'categoria': 'Consumo de material',
            'total': float(costo_consumo_cup),
        })
        categorias_gastos_data.sort(
            key=lambda item: item['total'], reverse=True
        )

    consumos_agrupados = (
        consumos.values('material__nombre', 'material__unidad_medida')
        .annotate(cantidad=Sum('cantidad'), costo_total=Sum('costo_total'))
        .order_by('-costo_total')
    )
    costo_unitario = [
        {
            'material': c['material__nombre'],
            'unidad': c['material__unidad_medida'],
            'cantidad': float(c['cantidad'] or 0),
            'costo_total': float(c['costo_total'] or 0),
            'costo_unitario': float((c['costo_total'] or 0) / c['cantidad']) if c['cantidad'] else 0,
        }
        for c in consumos_agrupados
    ]

    tendencia = (
        movs.filter(moneda='CUP')
        .annotate(mes=TruncMonth('fecha'))
        .values('mes')
        .annotate(
            ingresos_brutos=Sum(
                'monto',
                filter=Q(tipo='INGRESO')
                & ~Q_NO_INGRESO_OPERATIVO
                & ~Q_INGRESO_DIFERIDO,
            ),
            vuelto_clientes=Sum(
                'monto',
                filter=Q(tipo='EGRESO')
                & Q(categoria=CATEGORIA_VUELTO_CLIENTE),
            ),
            gastos=Sum(
                'monto',
                filter=Q(tipo='EGRESO') & ~Q_NO_GASTO_OPERATIVO,
            ),
        )
        .order_by('mes')
    )
    consumo_mensual = (
        consumos.annotate(mes=TruncMonth('fecha'))
        .values('mes')
        .annotate(total=Sum('costo_total'))
    )
    consumo_por_mes = {
        item['mes']: item['total'] or Decimal('0')
        for item in consumo_mensual
        if item['mes']
    }
    anticipo_mensual = (
        anticipos_dif.filter(moneda='CUP')
        .annotate(mes=TruncMonth('pedido__fecha_entrega_real'))
        .values('mes')
        .annotate(total=Sum('monto'))
    )
    anticipo_por_mes = {
        item['mes']: item['total'] or Decimal('0')
        for item in anticipo_mensual
        if item['mes']
    }
    tendencia_por_mes = {
        item['mes']: item for item in tendencia if item['mes']
    }
    for mes in set(consumo_por_mes) | set(anticipo_por_mes):
        if mes not in tendencia_por_mes:
            tendencia_por_mes[mes] = {
                'mes': mes,
                'ingresos_brutos': Decimal('0'),
                'vuelto_clientes': Decimal('0'),
                'gastos': Decimal('0'),
            }
    tendencia_data = [
        {
            'mes': item['mes'].strftime('%b %Y'),
            'ingresos_brutos': float(
                (item['ingresos_brutos'] or 0)
                + anticipo_por_mes.get(item['mes'], Decimal('0'))
            ),
            'vuelto_clientes': float(item['vuelto_clientes'] or 0),
            'ingresos': float(
                (item['ingresos_brutos'] or 0)
                + anticipo_por_mes.get(item['mes'], Decimal('0'))
                - (item['vuelto_clientes'] or 0)
            ),
            'gastos': float(
                (item['gastos'] or 0)
                + consumo_por_mes.get(item['mes'], Decimal('0'))
            ),
        }
        for item in sorted(
            tendencia_por_mes.values(), key=lambda x: x['mes']
        )
        if item['mes']
    ]

    ultimos = tendencia_data[-3:]
    promedio_ingresos = sum(m['ingresos'] for m in ultimos) / len(ultimos) if ultimos else 0
    promedio_gastos = sum(m['gastos'] for m in ultimos) / len(ultimos) if ultimos else 0
    proyeccion = []
    for i in range(1, 7):
        mes_futuro = (hoy.replace(day=1) + timedelta(days=30 * i)).strftime('%b %Y')
        proyeccion.append({
            'mes': mes_futuro,
            'ingresos': round(promedio_ingresos * (1 + 0.05 * i), 2),
            'gastos': round(promedio_gastos * (1 + 0.03 * i), 2),
        })

    def _mes_de_fecha(fecha):
        if not fecha:
            return None
        return timezone.localtime(fecha).date().replace(day=1)

    pedidos_entregados_ingresos = Pedido.objects.filter(
        cliente__isnull=False,
        estado__nombre='Entregado',
        fecha_entrega_real__isnull=False,
    )
    inicio_ingresos = _inicio_efectivo(desde, incluir_historial)
    if inicio_ingresos:
        pedidos_entregados_ingresos = pedidos_entregados_ingresos.filter(
            fecha_entrega_real__date__gte=inicio_ingresos
        )
    if hasta:
        pedidos_entregados_ingresos = pedidos_entregados_ingresos.filter(
            fecha_entrega_real__date__lte=hasta
        )

    ingresos_reconocidos_por_mes = {}
    pedidos_reconocidos_por_mes = {}
    ingresos_reconocidos_por_dia = {}
    for pedido in pedidos_entregados_ingresos.values(
        'fecha_entrega_real',
        'precio_venta',
        'descuento_aplicado',
        'bono_fidelidad_aplicado',
    ):
        mes = _mes_de_fecha(pedido['fecha_entrega_real'])
        if not mes:
            continue
        ingreso = (
            Decimal(str(pedido['precio_venta'] or 0))
            - Decimal(str(pedido['descuento_aplicado'] or 0))
            - Decimal(str(pedido['bono_fidelidad_aplicado'] or 0))
        )
        ingresos_reconocidos_por_mes[mes] = (
            ingresos_reconocidos_por_mes.get(mes, Decimal('0')) + ingreso
        )
        pedidos_reconocidos_por_mes[mes] = (
            pedidos_reconocidos_por_mes.get(mes, 0) + 1
        )
        dia = timezone.localtime(pedido['fecha_entrega_real']).date()
        ingresos_reconocidos_por_dia[dia] = (
            ingresos_reconocidos_por_dia.get(dia, Decimal('0')) + ingreso
        )

    ventas_mensuales_data = [
        {
            'mes': mes.strftime('%b %Y'),
            'pedidos': pedidos_reconocidos_por_mes[mes],
            'dinero': round(float(ingresos_reconocidos_por_mes[mes]), 2),
        }
        for mes in sorted(
            set(ingresos_reconocidos_por_mes) | set(pedidos_reconocidos_por_mes)
        )
    ]

    referencia_reconocidos = hasta or hoy
    serie_anual_reconocidos = []
    for desplazamiento in range(11, -1, -1):
        anio = referencia_reconocidos.year
        mes_num = referencia_reconocidos.month - desplazamiento
        while mes_num <= 0:
            mes_num += 12
            anio -= 1
        clave = date(anio, mes_num, 1)
        serie_anual_reconocidos.append({
            'label': clave.strftime('%b %Y'),
            'ingresos': round(
                float(ingresos_reconocidos_por_mes.get(clave, Decimal('0'))), 2
            ),
        })

    serie_mensual_reconocidos = []
    for desplazamiento in range(29, -1, -1):
        dia = referencia_reconocidos - timedelta(days=desplazamiento)
        serie_mensual_reconocidos.append({
            'label': dia.strftime('%d/%m'),
            'ingresos': round(
                float(ingresos_reconocidos_por_dia.get(dia, Decimal('0'))), 2
            ),
        })

    serie_semanal_reconocidos = []
    lunes_actual = referencia_reconocidos - timedelta(
        days=referencia_reconocidos.weekday()
    )
    for desplazamiento in range(7, -1, -1):
        inicio_semana = lunes_actual - timedelta(weeks=desplazamiento)
        fin_semana = inicio_semana + timedelta(days=6)
        total_semana = sum(
            (
                monto
                for dia, monto in ingresos_reconocidos_por_dia.items()
                if inicio_semana <= dia <= fin_semana
            ),
            Decimal('0'),
        )
        serie_semanal_reconocidos.append({
            'label': f'Sem {inicio_semana.strftime("%d/%m")}',
            'ingresos': round(float(total_semana), 2),
        })

    ingresos_reconocidos_data = {
        'anual': serie_anual_reconocidos,
        'mensual': serie_mensual_reconocidos,
        'semanal': serie_semanal_reconocidos,
    }

    inicio_efectivo = _inicio_efectivo(desde, incluir_historial)
    referencia_mes = (hasta or desde or hoy).replace(day=1)
    anios_grafico = [
        referencia_mes.year,
        referencia_mes.year - 1,
        referencia_mes.year - 2,
    ]

    def _ventana_meses(desplazamiento):
        fin = (referencia_mes.year - desplazamiento) * 12 + referencia_mes.month - 1
        inicio = fin - 11
        return [
            date((inicio + indice) // 12, (inicio + indice) % 12 + 1, 1)
            for indice in range(12)
        ]

    ventanas_meses = {
        anio: _ventana_meses(desplazamiento)
        for desplazamiento, anio in enumerate(anios_grafico)
    }
    inicio_consulta = min(meses[0] for meses in ventanas_meses.values())
    fin_ventana = max(meses[-1] for meses in ventanas_meses.values())
    fin_consulta = (
        date(fin_ventana.year + 1, 1, 1)
        if fin_ventana.month == 12
        else date(fin_ventana.year, fin_ventana.month + 1, 1)
    ) - timedelta(days=1)
    pedidos_creados = Pedido.objects.filter(
        fecha_pedido__date__gte=inicio_consulta,
        fecha_pedido__date__lte=fin_consulta,
    )

    conteos_por_ventana = {
        anio: {mes: 0 for mes in meses}
        for anio, meses in ventanas_meses.items()
    }
    for fecha_pedido in pedidos_creados.values_list('fecha_pedido', flat=True):
        mes = _mes_de_fecha(fecha_pedido)
        for anio, conteos in conteos_por_ventana.items():
            if mes in conteos:
                conteos[mes] += 1

    anio_actual = anios_grafico[0]
    pedidos_creados_por_mes_data = []
    for indice, mes_actual in enumerate(ventanas_meses[anio_actual]):
        fila = {'mes': mes_actual.strftime('%b %Y')}
        for anio in anios_grafico:
            fila[str(anio)] = conteos_por_ventana[anio][
                ventanas_meses[anio][indice]
            ]
        fila['pedidos'] = fila[str(anio_actual)]
        pedidos_creados_por_mes_data.append(fila)

    inicio_base = None if incluir_historial else FECHA_CORTE_FINANCIERO
    fin_base = desde - timedelta(days=1) if desde else None

    def _monto_cup_gasto_caja(fila):
        monto = Decimal(str(fila.get('monto') or 0))
        return monto * tasa if fila.get('moneda') == 'USD' else monto

    gasto_caja_mensual = {}
    gasto_caja_base = Decimal('0')
    gastos_caja_qs = movimientos_caja(inicio_efectivo, hasta).filter(
        tipo='EGRESO', categoria='COMPRA_MATERIAL'
    )
    for fila in gastos_caja_qs.values('fecha', 'moneda', 'monto'):
        mes = _mes_de_fecha(fila['fecha'])
        if mes:
            gasto_caja_mensual[mes] = (
                gasto_caja_mensual.get(mes, Decimal('0')) + _monto_cup_gasto_caja(fila)
            )
    if desde:
        gastos_caja_base_qs = movimientos_caja(inicio_base, fin_base).filter(
            tipo='EGRESO', categoria='COMPRA_MATERIAL'
        )
        for fila in gastos_caja_base_qs.values('moneda', 'monto'):
            gasto_caja_base += _monto_cup_gasto_caja(fila)

    materiales_meta = {
        fila['id']: {
            'material_id': fila['id'],
            'material': fila['nombre'],
            'unidad': fila['unidad_medida'],
        }
        for fila in Material.objects.filter(activo=True)
        .order_by('nombre')
        .values('id', 'nombre', 'unidad_medida')
    }
    gasto_caja_material_mensual = {}
    gasto_caja_material_base = {}
    entradas_qs = MovimientoInventario.objects.filter(tipo='ENTRADA')
    if inicio_efectivo:
        entradas_qs = entradas_qs.filter(fecha__date__gte=inicio_efectivo)
    if hasta:
        entradas_qs = entradas_qs.filter(fecha__date__lte=hasta)
    entradas_base_qs = MovimientoInventario.objects.none()
    if desde:
        entradas_base_qs = MovimientoInventario.objects.filter(tipo='ENTRADA')
        if inicio_base:
            entradas_base_qs = entradas_base_qs.filter(fecha__date__gte=inicio_base)
        entradas_base_qs = entradas_base_qs.filter(fecha__date__lte=fin_base)

    def _registrar_gasto_caja_material(
        material_id, nombre, unidad, mes, monto, base=False
    ):
        if material_id not in materiales_meta:
            materiales_meta[material_id] = {
                'material_id': material_id,
                'material': nombre,
                'unidad': unidad or '',
            }
        if base:
            gasto_caja_material_base[material_id] = (
                gasto_caja_material_base.get(material_id, Decimal('0')) + monto
            )
        elif mes:
            clave = (material_id, mes)
            gasto_caja_material_mensual[clave] = (
                gasto_caja_material_mensual.get(clave, Decimal('0')) + monto
            )

    campos_entrada = (
        'material_id',
        'material__nombre',
        'material__unidad_medida',
        'fecha',
        'costo_total',
    )
    for fila in entradas_qs.values(*campos_entrada):
        _registrar_gasto_caja_material(
            fila['material_id'],
            fila['material__nombre'],
            fila['material__unidad_medida'],
            _mes_de_fecha(fila['fecha']),
            Decimal(str(fila['costo_total'] or 0)),
        )
    for fila in entradas_base_qs.values(*campos_entrada):
        _registrar_gasto_caja_material(
            fila['material_id'],
            fila['material__nombre'],
            fila['material__unidad_medida'],
            None,
            Decimal(str(fila['costo_total'] or 0)),
            base=True,
        )

    gasto_material_mensual = {}
    gasto_material_base = {}
    gasto_base_total = Decimal('0')

    def _registrar_gasto_material(material_id, mes, monto, base=False):
        if base:
            gasto_material_base[material_id] = (
                gasto_material_base.get(material_id, Decimal('0')) + monto
            )
        elif mes:
            clave = (material_id, mes)
            gasto_material_mensual[clave] = (
                gasto_material_mensual.get(clave, Decimal('0')) + monto
            )

    for fila in consumos_inventario(
        desde, hasta, incluir_historial=incluir_historial
    ).values('material_id', 'fecha', 'costo_total'):
        _registrar_gasto_material(
            fila['material_id'],
            _mes_de_fecha(fila['fecha']),
            Decimal(str(fila['costo_total'] or 0)),
        )
    if desde:
        for fila in consumos_inventario(
            None, fin_base, incluir_historial=incluir_historial
        ).values('material_id', 'costo_total'):
            monto = Decimal(str(fila['costo_total'] or 0))
            gasto_base_total += monto
            _registrar_gasto_material(fila['material_id'], None, monto, base=True)

    meses_gasto_caja = sorted(
        set(gasto_caja_mensual)
        | {clave[1] for clave in gasto_caja_material_mensual}
        | {clave[1] for clave in gasto_material_mensual}
    )

    def _serie_gasto_caja(
        gastos_caja_por_mes,
        gasto_caja_inicial,
        gasto_libros_por_mes,
        gasto_libros_inicial,
    ):
        pendiente = gasto_caja_inicial - gasto_libros_inicial
        serie = []
        for mes in meses_gasto_caja:
            gasto_caja = gastos_caja_por_mes.get(mes, Decimal('0'))
            gasto_libros = gasto_libros_por_mes.get(mes, Decimal('0'))
            pendiente += gasto_caja - gasto_libros
            serie.append({
                'mes': mes.strftime('%b %Y'),
                'gasto_caja': round(float(gasto_caja), 2),
                'gasto_libros': round(float(gasto_libros), 2),
                'pendiente': round(float(pendiente), 2),
            })
        return serie

    gasto_total_por_mes = {
        mes: sum(
            (
                valor
                for (material_id, fila_mes), valor in gasto_material_mensual.items()
                if fila_mes == mes
            ),
            Decimal('0'),
        )
        for mes in meses_gasto_caja
    }
    resumen_gasto_caja = _serie_gasto_caja(
        gasto_caja_mensual,
        gasto_caja_base,
        gasto_total_por_mes,
        gasto_base_total,
    )

    materiales_gasto_caja = []
    ids_materiales = set(materiales_meta)
    ids_materiales.update(material_id for material_id, _ in gasto_caja_material_mensual)
    ids_materiales.update(gasto_material_base)
    ids_materiales.update(material_id for material_id, _ in gasto_material_mensual)
    for material_id in ids_materiales:
        meta = materiales_meta.get(material_id) or {
            'material_id': material_id,
            'material': f'Material #{material_id}',
            'unidad': '',
        }
        gastos_caja_material_por_mes = {
            mes: valor
            for (id_material, mes), valor in gasto_caja_material_mensual.items()
            if id_material == material_id
        }
        gasto_libros_material_por_mes = {
            mes: valor
            for (id_material, mes), valor in gasto_material_mensual.items()
            if id_material == material_id
        }
        serie = _serie_gasto_caja(
            gastos_caja_material_por_mes,
            gasto_caja_material_base.get(material_id, Decimal('0')),
            gasto_libros_material_por_mes,
            gasto_material_base.get(material_id, Decimal('0')),
        )
        total_gasto_caja = (
            sum(gastos_caja_material_por_mes.values(), Decimal('0'))
            + gasto_caja_material_base.get(material_id, Decimal('0'))
        )
        total_gasto_libros = (
            sum(gasto_libros_material_por_mes.values(), Decimal('0'))
            + gasto_material_base.get(material_id, Decimal('0'))
        )
        materiales_gasto_caja.append({
            **meta,
            'serie': serie,
            'totales': {
                'gasto_caja': round(float(total_gasto_caja), 2),
                'gasto_libros': round(float(total_gasto_libros), 2),
                'pendiente': round(
                    float(total_gasto_caja - total_gasto_libros), 2
                ),
            },
        })

    gasto_caja_sin_material_mensual = {}
    for mes in meses_gasto_caja:
        gasto_caja_materiales_mes = sum(
            (
                valor
                for (material_id, fila_mes), valor in gasto_caja_material_mensual.items()
                if fila_mes == mes
            ),
            Decimal('0'),
        )
        gasto_caja_sin_material_mensual[mes] = (
            gasto_caja_mensual.get(mes, Decimal('0')) - gasto_caja_materiales_mes
        )
    gasto_caja_sin_material_base = gasto_caja_base - sum(
        gasto_caja_material_base.values(), Decimal('0')
    )
    serie_gasto_caja_sin_material = _serie_gasto_caja(
        gasto_caja_sin_material_mensual,
        gasto_caja_sin_material_base,
        {},
        Decimal('0'),
    )
    total_gasto_caja_sin_material = sum(
        gasto_caja_sin_material_mensual.values(), Decimal('0')
    ) + gasto_caja_sin_material_base
    materiales_gasto_caja.append({
        'material_id': None,
        'material': 'Sin material identificado',
        'unidad': '',
        'serie': serie_gasto_caja_sin_material,
        'totales': {
            'gasto_caja': round(float(total_gasto_caja_sin_material), 2),
            'gasto_libros': 0.0,
            'pendiente': round(float(total_gasto_caja_sin_material), 2),
        },
    })
    materiales_gasto_caja.sort(
        key=lambda item: (item['material_id'] is None, item['material'])
    )
    gasto_caja_vs_gasto_libros = {
        'resumen': resumen_gasto_caja,
        'materiales': materiales_gasto_caja,
    }

    ingresos_vs_gastos_data = [
        {
            'mes': t['mes'],
            'ingresos': t['ingresos'],
            'gastos': t['gastos'],
        }
        for t in tendencia_data
    ]

    flujo_dinero_mensual = (
        movimientos_caja(desde, hasta)
        .annotate(mes=TruncMonth('fecha'))
        .values('mes', 'moneda')
        .annotate(
            entradas=Sum('monto', filter=Q(tipo='INGRESO')),
            salidas=Sum(
                'monto',
                filter=(
                    Q(tipo='EGRESO')
                    & ~Q_NO_EGRESO_OPERATIVO
                    & ~Q(categoria='AJUSTE_FALTANTE')
                ),
            ),
        )
        .order_by('mes')
    )
    flujo_dinero_por_mes = {}
    for fila in flujo_dinero_mensual:
        if not fila['mes']:
            continue
        factor = float(tasa) if fila['moneda'] == 'USD' else 1.0
        item = flujo_dinero_por_mes.setdefault(
            fila['mes'],
            {'mes': fila['mes'], 'entradas': 0.0, 'salidas': 0.0},
        )
        item['entradas'] += round(float(fila['entradas'] or 0) * factor, 2)
        item['salidas'] += round(float(fila['salidas'] or 0) * factor, 2)
    flujo_dinero_real_data = [
        {
            'mes': item['mes'].strftime('%b %Y'),
            'entradas': item['entradas'],
            'salidas': item['salidas'],
        }
        for item in sorted(
            flujo_dinero_por_mes.values(), key=lambda x: x['mes']
        )
    ]

    real_por_mes = {t['mes']: t for t in tendencia_data}
    proyeccion_por_mes = {p['mes']: p for p in proyeccion}
    tendencia_mensual_data = []
    for mes_num in range(1, 13):
        etiqueta = date(hoy.year, mes_num, 1).strftime('%b %Y')
        if etiqueta in real_por_mes:
            item = real_por_mes[etiqueta]
            tendencia_mensual_data.append({
                'mes': etiqueta,
                'ingresos': item['ingresos'],
                'gastos': item['gastos'],
                'tipo': 'real',
            })
        elif etiqueta in proyeccion_por_mes:
            item = proyeccion_por_mes[etiqueta]
            tendencia_mensual_data.append({
                'mes': etiqueta,
                'ingresos': item['ingresos'],
                'gastos': item['gastos'],
                'tipo': 'proyeccion',
            })
        else:
            tendencia_mensual_data.append({
                'mes': etiqueta,
                'ingresos': 0,
                'gastos': 0,
                'tipo': 'sin_datos',
            })

    etiquetas_tendencia = {t['mes'] for t in tendencia_mensual_data}
    for item in proyeccion:
        if item['mes'] not in etiquetas_tendencia:
            tendencia_mensual_data.append({
                'mes': item['mes'],
                'ingresos': item['ingresos'],
                'gastos': item['gastos'],
                'tipo': 'proyeccion',
            })

    semanal = (
        movs.filter(moneda='CUP')
        .annotate(semana=TruncWeek('fecha'))
        .values('semana')
        .annotate(
            ingresos_brutos=Sum(
                'monto',
                filter=Q(tipo='INGRESO')
                & ~Q_NO_INGRESO_OPERATIVO
                & ~Q_INGRESO_DIFERIDO,
            ),
            vuelto_clientes=Sum(
                'monto',
                filter=Q(tipo='EGRESO')
                & Q(categoria=CATEGORIA_VUELTO_CLIENTE),
            ),
            gastos=Sum(
                'monto',
                filter=Q(tipo='EGRESO') & ~Q_NO_GASTO_OPERATIVO,
            ),
        )
        .order_by('semana')
    )
    consumo_semanal = (
        consumos.annotate(semana=TruncWeek('fecha'))
        .values('semana')
        .annotate(total=Sum('costo_total'))
    )
    consumo_por_semana = {
        item['semana']: item['total'] or Decimal('0')
        for item in consumo_semanal
        if item['semana']
    }
    anticipo_semanal = (
        anticipos_dif.filter(moneda='CUP')
        .annotate(semana=TruncWeek('pedido__fecha_entrega_real'))
        .values('semana')
        .annotate(total=Sum('monto'))
    )
    anticipo_por_semana = {
        item['semana']: item['total'] or Decimal('0')
        for item in anticipo_semanal
        if item['semana']
    }
    semanal_por_semana = {
        item['semana']: item for item in semanal if item['semana']
    }
    for semana in set(consumo_por_semana) | set(anticipo_por_semana):
        if semana not in semanal_por_semana:
            semanal_por_semana[semana] = {
                'semana': semana,
                'ingresos_brutos': Decimal('0'),
                'vuelto_clientes': Decimal('0'),
                'gastos': Decimal('0'),
            }
    semanal_data = [
        {
            'semana': item['semana'].strftime('%d/%m') if item['semana'] else '',
            'ingresos_brutos': float(
                (item['ingresos_brutos'] or 0)
                + anticipo_por_semana.get(item['semana'], Decimal('0'))
            ),
            'vuelto_clientes': float(item['vuelto_clientes'] or 0),
            'ingresos': float(
                (item['ingresos_brutos'] or 0)
                + anticipo_por_semana.get(item['semana'], Decimal('0'))
                - (item['vuelto_clientes'] or 0)
            ),
            'gastos': float(
                (item['gastos'] or 0)
                + consumo_por_semana.get(item['semana'], Decimal('0'))
            ),
        }
        for item in sorted(
            semanal_por_semana.values(), key=lambda x: x['semana']
        )
        if item['semana']
    ]

    ingresos_por_dia = (
        movs.filter(moneda='CUP', tipo='INGRESO')
        .exclude(Q_NO_INGRESO_OPERATIVO | Q_INGRESO_DIFERIDO)
        .annotate(dia=ExtractWeekDay('fecha'))
        .values('dia')
        .annotate(total=Sum('monto'))
    )
    totales_por_dia = {
        fila['dia']: float(fila['total'] or 0)
        for fila in ingresos_por_dia
    }
    anticipos_por_dia = (
        anticipos_dif.filter(moneda='CUP')
        .annotate(dia=ExtractWeekDay('pedido__fecha_entrega_real'))
        .values('dia')
        .annotate(total=Sum('monto'))
    )
    for fila in anticipos_por_dia:
        totales_por_dia[fila['dia']] = (
            totales_por_dia.get(fila['dia'], 0)
            + float(fila['total'] or 0)
        )
    mapa_calor_dias_data = [
        {'dia': nombre, 'total': totales_por_dia.get(numero, 0)}
        for nombre, numero in (
            ('Lun', 2),
            ('Mar', 3),
            ('Mié', 4),
            ('Jue', 5),
            ('Vie', 6),
            ('Sáb', 7),
            ('Dom', 1),
        )
    ]

    calor = (
        movs.annotate(dia=ExtractWeekDay('fecha'), hora=ExtractHour('fecha'))
        .values('dia', 'hora')
        .annotate(total=Count('id'))
        .order_by('dia', 'hora')
    )
    dias_semana = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb']
    horas = list(range(0, 24))
    matriz = [[0 for _ in horas] for _ in dias_semana]
    max_valor = 0
    for c in calor:
        if c['dia'] and c['hora'] is not None:
            valor = c['total']
            matriz[c['dia'] - 1][c['hora']] = valor
            max_valor = max(max_valor, valor)
    calor_data = {
        'horas': [f'{h:02d}' for h in horas],
        'filas': [
            {'dia': dias_semana[i], 'valores': matriz[i]}
            for i in range(len(dias_semana))
        ],
        'max': max_valor,
    }

    transacciones = movs.select_related('pedido', 'proveedor', 'cliente').order_by('-fecha')[:20]
    transacciones_data = [
        {
            'fecha': t.fecha.strftime('%d/%m/%Y'),
            'tipo': t.tipo,
            'concepto': t.concepto,
            'categoria': t.get_categoria_display(),
            'monto': float(t.monto),
            'moneda': t.moneda,
        }
        for t in transacciones
    ]

    analisis = (
        movs.values('categoria', 'tipo', 'moneda')
        .annotate(total=Sum('monto'), cantidad=Count('id'))
        .order_by('-total')
    )
    analisis_data = [
        {
            'categoria': dict(MovimientoCaja.CATEGORIA_CHOICES).get(a['categoria'], a['categoria']),
            'tipo': a['tipo'],
            'moneda': a['moneda'],
            'total': float(a['total'] or 0),
            'cantidad': a['cantidad'],
        }
        for a in analisis
    ]

    consejos = []
    if margen < 20:
        consejos.append({
            'tipo': 'danger',
            'titulo': 'Margen bajo',
            'texto': f'Tu margen operativo es {margen:.1f}%. Revisa costos o precios.',
        })
    elif margen > 50:
        consejos.append({
            'tipo': 'success',
            'titulo': 'Margen saludable',
            'texto': f'Tu margen operativo es {margen:.1f}%. Vas por buen camino.',
        })
    gastos_totales_equiv = gastos_equiv_cup + depreciacion_activos_cup
    if (
        ingresos_equiv > 0
        and gastos_totales_equiv / ingresos_equiv > Decimal('0.7')
    ):
        consejos.append({
            'tipo': 'warning',
            'titulo': 'Gastos elevados',
            'texto': (
                'Tus gastos totales representan el '
                f'{(gastos_totales_equiv / ingresos_equiv * 100):.1f}% '
                'de los ingresos netos.'
            ),
        })

    deuda_clientes = (
        Pedido.objects.filter(cliente__isnull=False, saldo_pendiente__gt=0)
        .exclude(estado__nombre__in=ESTADOS_PEDIDO_INACTIVO)
        .aggregate(t=Sum('saldo_pendiente'))['t']
        or Decimal('0')
    )
    deuda_proveedores = deuda_proveedores_detalle()
    dinero_proyectado = (
        Decimal(str(total_disponible_cup))
        + deuda_clientes
        - deuda_proveedores['total']
    )

    atrasados = Pedido.objects.filter(
        fecha_entrega_prometida__lt=hoy,
        estado__es_final=False,
        cliente__isnull=False,
    ).exclude(estado__nombre__in=['Entregado', 'Cancelado']).count()
    if atrasados > 0:
        consejos.append({
            'tipo': 'danger',
            'titulo': f'{atrasados} pedidos atrasados',
            'texto': 'Tienes pedidos con fecha de entrega vencida.',
        })

    materiales_bajos = Material.objects.filter(
        activo=True, stock_actual__lte=F('stock_minimo')
    ).count()
    if materiales_bajos > 0:
        consejos.append({
            'tipo': 'warning',
            'titulo': f'{materiales_bajos} materiales con stock bajo',
            'texto': 'Revisa el inventario y repón los materiales.',
        })

    if clientes_unicos > 0 and total_pedidos / clientes_unicos < 1.5:
        consejos.append({
            'tipo': 'info',
            'titulo': 'Clientes recurrentes bajos',
            'texto': 'La mayoría de tus clientes compran una sola vez.',
        })

    kpis = {
        'ingresos_brutos_cup': monedas['CUP']['ingresos_brutos'],
        'vuelto_clientes_cup': monedas['CUP']['vuelto_clientes'],
        'ingresos_cup': monedas['CUP']['ingresos'],
        'gastos_cup': monedas['CUP']['gastos'],
        'gastos_totales_cup': float(
            Decimal(str(monedas['CUP']['gastos'])) + depreciacion_activos_cup
        ),
        'saldo_neto_cup': monedas['CUP']['saldo_neto_operativo'],
        'flujo_neto_cup': monedas['CUP']['flujo_neto'],
        'ingresos_brutos_usd': monedas['USD']['ingresos_brutos'],
        'vuelto_clientes_usd': monedas['USD']['vuelto_clientes'],
        'ingresos_usd': monedas['USD']['ingresos'],
        'gastos_usd': monedas['USD']['gastos'],
        'saldo_neto_usd': monedas['USD']['saldo_neto_operativo'],
        'flujo_neto_usd': monedas['USD']['flujo_neto'],
        'ingresos_brutos_equiv_cup': monedas['equivalente']['ingresos_brutos_cup'],
        'vuelto_clientes_equiv_cup': monedas['equivalente']['vuelto_clientes_cup'],
        'ingresos_equiv_cup': monedas['equivalente']['ingresos_cup'],
        'gastos_equiv_cup': monedas['equivalente']['gastos_cup'],
        'gastos_totales_equiv_cup': float(
            gastos_equiv_cup + depreciacion_activos_cup
        ),
        'depreciacion_activos_cup': float(depreciacion_activos_cup),
        'saldo_neto_equiv_cup': monedas['equivalente']['saldo_neto_cup'],
        'saldo_neto_contable_cup': float(saldo_contable_cup),
        'saldo_neto_equiv_usd': monedas['equivalente']['saldo_neto_usd'],
        'saldo_caja_cup': monedas['CUP']['saldo_caja'],
        'saldo_caja_usd': monedas['USD']['saldo_caja'],
        'saldo_caja_usd_equiv_cup': float(saldo_caja_usd_equiv_cup),
        'total_disponible_cup': float(total_disponible_cup),
        'reserva_divisa_porcentaje': float(reserva_divisa_porcentaje),
        'efectivo_ultimo_arqueo_cup': float(efectivo_arqueo),
        'tarjeta_ultimo_arqueo_cup': float(transferencia_arqueo),
        'total_ultimo_arqueo_cup': float(total_arqueo),
        'fecha_ultimo_arqueo': fecha_ultimo_arqueo,
        'saldo_caja_equiv_cup': monedas['equivalente']['saldo_caja_cup'],
        'saldo_caja_equiv_usd': monedas['equivalente']['saldo_caja_usd'],
        'margen': float(margen),
        'margen_operativo': float(margen_operativo),
        'margen_por_pedido_entregado': float(margen_por_pedido_entregado),
        'total_ingresos': float(ingresos_equiv),
        'total_gastos_operativos': float(gastos_equiv_cup),
        'utilidades': float(saldo_operativo_cup),
        'ingresos_operativos': float(ingresos_operativos),
        'ventas_operativas': float(ventas_operativas),
        'gastos_operativos': float(gastos_operativos),
        'utilidades_operativas': float(utilidades_operativas),
        'costo_produccion_operativo': float(costo_produccion_operativo),
        'costo_produccion_estimado_entregados': float(
            costo_produccion_entregados
        ),
        'costo_consumo_inventario_periodo': float(costo_consumo_cup),
        'gastos_operativos_generales': float(gastos_operativos_generales),
        'pagos_proveedores_operativo': float(pagos_proveedores_operativo),
        'depreciacion_operativa': float(depreciacion_operativa),
        'propinas_operativas': float(propinas_operativas),
        'gasto_fijo_operativo': float(gastos_operativos_generales),
        'mensajeria_operativa': float(mensajeria_total),
        'total_recaudado_ventas': float(total_recaudado_ventas),
        'ganancia_promedio_pedido': float(ganancia_promedio_pedido),
        'total_pedidos': total_pedidos,
        'clientes_unicos': clientes_unicos,
        'ventas': float(ventas),
        'ganancia_promedio_cup': float(ganancia_promedio_cup),
        'ganancia_promedio_usd': float(convertir_cup_a_usd(ganancia_promedio_cup, tasa)),
        'pasivos_cup': pasivos['total'],
        'pasivos_activos': pasivos['total'],
        'anticipos_cup': pasivos['anticipos'],
        'servicios_impagos_cup': pasivos['servicios_impagos'],
        'pedidos_activos': pasivos['pedidos_activos'],
        'deuda_clientes': float(deuda_clientes),
        'dinero_proyectado': float(dinero_proyectado),
        'punto_equilibrio': float(punto_equilibrio),
        'margen_contribucion': float(margen_contribucion * 100),
        'sueldo_dueno': float(sueldo_dueno),
        'flujo_caja_neto_mes': float(flujo_caja_neto_mes),
        'ingresos_caja_mes': float(ingresos_caja_mes),
        'egresos_caja_mes': float(egresos_caja_mes),
        'flujo_caja_neto': float(monedas['equivalente']['flujo_caja_cup']),
        'ingresos_caja': float(monedas['equivalente']['flujo_ingresos_cup']),
        'egresos_caja': float(monedas['equivalente']['flujo_egresos_cup']),
    }

    if incluir_historial:
        periodo_ganancia = 'todo el historial'
    elif desde and hasta:
        periodo_ganancia = f'desde {desde.isoformat()} hasta {hasta.isoformat()}'
    elif desde:
        periodo_ganancia = f'desde {desde.isoformat()}'
    else:
        periodo_ganancia = 'todo el historial'

    result = {
        'meta': {
            'desde': desde.isoformat() if desde else '',
            'hasta': hasta.isoformat() if hasta else '',
            'modo': 'global' if incluir_historial else 'anual',
            'corte_financiero': FECHA_CORTE_FINANCIERO.isoformat(),
            'referencia_corte': REFERENCIA_CORTE_FINANCIERO,
            'tasa_cambio': float(tasa),
            'advertencia_tasa': advertencia,
            'formula_ganancia': f'sum((precio_venta - descuento_aplicado - bono_fidelidad_aplicado) - costo_total_costeador) / pedidos Entregados {periodo_ganancia}',
            'formula_punto_equilibrio': '(gastos_operativos + sueldo_dueno) / margen_contribucion',
        },
        'kpis': kpis,
        'desglose_ingresos': desglose_data,
        'categorias_ingreso': desglose_data,
        'categorias_ingresos': desglose_data,
        'categorias_gastos': categorias_gastos_data,
        'costo_unitario': costo_unitario,
        'tendencia': tendencia_data,
        'ventas_mensuales': ventas_mensuales_data,
        'ingresos_reconocidos': ingresos_reconocidos_data,
        'detalle_ingresos_operativos': detalle_ingresos_operativos,
        'detalle_gastos_operativos': detalle_gastos_operativos,
        'pedidos_creados_por_mes': pedidos_creados_por_mes_data,
        'pedidos_creados_anios': anios_grafico,
        'pedidos_creados_periodo': pedidos_creados_periodo_data(
            desde,
            hasta,
            modo=modo,
            incluir_historial=incluir_historial,
        ),
        'gasto_caja_vs_gasto_libros': gasto_caja_vs_gasto_libros,
        'ingresos_vs_gastos': ingresos_vs_gastos_data,
        'flujo_dinero_real': flujo_dinero_real_data,
        'tendencia_mensual': tendencia_mensual_data,
        'proyeccion': proyeccion,
        'semanal': semanal_data,
        'mapa_calor_dias': mapa_calor_dias_data,
        'calor': calor_data,
        'transacciones': transacciones_data,
        'analisis_categorias': analisis_data,
        'consejos': consejos,
        'ticket_por_categoria': ticket_por_categoria,
    }
    result['recomendaciones'] = generar_recomendaciones_financieras(
        resumen=result,
        proyeccion=proyeccion_flujo_caja_4_semanas(),
    )
    return result


def calcular_materiales_criticos():
    from core.models import Parametro

    def _decimal(valor, default=Decimal('0')):
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal(str(default))

    def _stock(material, usar_consumo=False):
        if not material:
            return Decimal('0')
        if (
            usar_consumo
            and _decimal(material.stock_consumo) > 0
        ):
            return _decimal(material.stock_consumo)
        return _decimal(material.stock_actual)

    materiales = Material.objects.filter(activo=True)
    cache_materiales = {}

    def _buscar_material(*nombres):
        clave = tuple(nombres)
        if clave in cache_materiales:
            return cache_materiales[clave]
        encontrado = None
        for nombre in nombres:
            encontrado = materiales.filter(nombre__iexact=nombre).first()
            if encontrado:
                break
        if not encontrado:
            for nombre in nombres:
                encontrado = materiales.filter(nombre__icontains=nombre).first()
                if encontrado:
                    break
        cache_materiales[clave] = encontrado
        return encontrado

    paginas_por_hoja = max(
        1, int(_decimal(Parametro.get('paginas_por_hoja', 4)))
    )
    hojas_por_paquete = max(
        Decimal('1'), _decimal(Parametro.get('hojas_por_paquete', 500))
    )
    libros_por_pomo_tinta = max(
        Decimal('1'),
        _decimal(Parametro.get('libros_por_pomo_tinta', 15)),
    )
    libros_por_pomo_pegamento = max(
        Decimal('1'),
        _decimal(Parametro.get('libros_por_pomo_pegamento', 20)),
    )
    esquineros_por_libro = max(
        Decimal('0'),
        _decimal(Parametro.get('esquineros_por_libro', 4)),
    )

    pedidos_impresion = (
        Pedido.objects.filter(
            es_historico=False,
            estado__nombre='Pendiente a impresión',
        )
        .select_related('libro')
    )
    pedidos_tinta_pegamento = (
        Pedido.objects.filter(
            es_historico=False,
            estado__nombre__in=['Pendiente a impresión', 'Impreso'],
        )
        .select_related('libro')
    )
    pedidos_taller = (
        Pedido.objects.filter(
            es_historico=False,
            estado__nombre__in=ESTADOS_TIEMPO_ORDEN,
        )
        .filter(Q(lleva_esquineros=True) | Q(lleva_cantos_tintados=True))
        .select_related('libro')
    )

    hojas_necesarias = Decimal('0')
    for pedido in pedidos_impresion:
        paginas = max(0, int(_decimal(pedido.libro.paginas)))
        hojas_por_libro = (
            paginas + paginas_por_hoja - 1
        ) // paginas_por_hoja
        hojas_necesarias += (
            Decimal(hojas_por_libro) * _decimal(pedido.cantidad or 1)
        )
    paquetes_necesarios = hojas_necesarias / hojas_por_paquete

    libros_tinta_pegamento = sum(
        _decimal(pedido.cantidad or 1)
        for pedido in pedidos_tinta_pegamento
    )
    libros_esquineros = sum(
        _decimal(pedido.cantidad or 1)
        for pedido in pedidos_taller
    )

    def _pomos_necesarios(libros, libros_por_pomo):
        if libros <= 0:
            return Decimal('0')
        return Decimal(
            int(
                (libros + libros_por_pomo - 1) // libros_por_pomo
            )
        )

    definiciones = [
        {
            'material': 'Hojas',
            'nombres': ('Hojas', 'Resma'),
            'necesario': paquetes_necesarios,
            'unidad': 'paquete',
        },
        {
            'material': 'Tinta',
            'nombres': ('Tinta',),
            'necesario': _pomos_necesarios(
                libros_tinta_pegamento, libros_por_pomo_tinta
            ),
            'unidad': 'pomo',
            'usar_consumo': True,
        },
        {
            'material': 'Pegamento',
            'nombres': ('Pegamento',),
            'necesario': _pomos_necesarios(
                libros_tinta_pegamento, libros_por_pomo_pegamento
            ),
            'unidad': 'pomo',
        },
        {
            'material': 'Esquineros',
            'nombres': ('Esquineros', 'Esquinero'),
            'necesario': libros_esquineros * esquineros_por_libro,
            'unidad': 'unidad',
        },
    ]

    resultado = []
    for definicion in definiciones:
        material = _buscar_material(*definicion['nombres'])
        disponible = _stock(
            material, definicion.get('usar_consumo', False)
        )
        necesario = _decimal(definicion['necesario'])
        faltante = max(Decimal('0'), necesario - disponible)
        if disponible < 0:
            estado = 'CRITICO'
        elif faltante <= 0:
            estado = 'OK'
        elif necesario > 0 and faltante / necesario <= Decimal('0.20'):
            estado = 'ALERTA'
        else:
            estado = 'CRITICO'
        if disponible > 0:
            consumo_pct = min(
                Decimal('100'), necesario / disponible * Decimal('100')
            )
        else:
            consumo_pct = Decimal('100') if necesario > 0 else Decimal('0')
        resultado.append({
            'material': definicion['material'],
            'material_id': material.id if material else None,
            'disponible': round(float(disponible), 2),
            'necesario': round(float(necesario), 2),
            'faltante': round(float(faltante), 2),
            'unidad': definicion['unidad'],
            'consumo_pct': round(float(consumo_pct), 1),
            'estado': estado,
        })
    return resultado



def _indicador_operativo(valor, formula, desglose, estado, notas=None):
    return {
        'valor': valor,
        'formula_explicada': formula,
        'desglose': desglose,
        'estado': estado,
        'notas': notas or [],
    }


def dashboard_control_operativo(desde=None, hasta=None, incluir_historial=False):
    hoy = timezone.localdate()
    if not desde and not hasta and not incluir_historial:
        desde = hoy.replace(day=1)
        if hoy.month == 12:
            hasta = hoy.replace(year=hoy.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            hasta = hoy.replace(month=hoy.month + 1, day=1) - timedelta(days=1)

    estados_taller = ['Pendiente a impresión', 'Impreso', 'Cosido', 'Pegado', 'Pendiente a Portada', 'Pendiente a Carátula', 'Pendiente a Encuadernado', 'En Stock', 'Listo para Entregar']
    estados_activos_excluir = ['Entregado', 'Cancelado']

    pedidos_activos = (
        Pedido.objects.filter(cliente__isnull=False)
        .exclude(estado__nombre__in=estados_activos_excluir)
        .select_related('cliente', 'estado', 'libro')
    )
    # 1) Pedidos en taller por estado
    conteo = {e: 0 for e in estados_taller}
    for row in pedidos_activos.values('estado__nombre').annotate(total=Count('id')):
        nombre = row['estado__nombre'] or 'Sin estado'
        conteo[nombre] = row['total']
        if nombre not in estados_taller:
            # mantener visibles estados no previstos
            pass
    # incluir otros estados activos no listados al final
    por_estado = []
    vistos = set()
    for e in estados_taller:
        por_estado.append({'estado': e, 'cantidad': int(conteo.get(e, 0))})
        vistos.add(e)
    for nombre, cant in conteo.items():
        if nombre not in vistos:
            por_estado.append({'estado': nombre, 'cantidad': int(cant)})
    total_taller = sum(item['cantidad'] for item in por_estado)
    pedidos_por_estado = _indicador_operativo(
        {'total': total_taller, 'por_estado': por_estado},
        "Conteo de pedidos activos (excluye Entregado/Cancelado) agrupados por estado actual.",
        por_estado,
        'OK',
        [f'Total pedidos activos en taller: {total_taller}.'],
    )

    # 2) Lead time por etapa (HistorialEstado)
    # calcular duración por estado: desde fecha del historial hasta siguiente historial (o ahora)
    historial = (
        HistorialEstado.objects
        .filter(pedido__cliente__isnull=False)
        .select_related('pedido', 'estado_nuevo')
        .order_by('pedido_id', 'fecha', 'id')
    )
    by_pedido = {}
    for h in historial:
        by_pedido.setdefault(h.pedido_id, []).append(h)
    ahora = timezone.now()
    duraciones = {e: [] for e in estados_taller}
    for pedido_id, items in by_pedido.items():
        for i, h in enumerate(items):
            estado_nombre = h.estado_nuevo.nombre if h.estado_nuevo_id else None
            if not estado_nombre:
                continue
            inicio = h.fecha
            fin = items[i + 1].fecha if i + 1 < len(items) else ahora
            if not inicio or not fin or fin < inicio:
                continue
            dias = (fin - inicio).total_seconds() / 86400.0
            # solo considerar estados relevantes (taller) y transiciones cerradas o actuales
            if estado_nombre in duraciones:
                # para estado actual abierto, cuenta como estimado; igual lo incluimos
                duraciones.setdefault(estado_nombre, []).append(dias)
            else:
                duraciones.setdefault(estado_nombre, []).append(dias)
    lead_time_detalle = []
    cuello = None
    for estado, vals in duraciones.items():
        if estado in ('Entregado', 'Cancelado'):
            continue
        if not vals:
            continue
        prom = sum(vals) / len(vals)
        lead_time_detalle.append({
            'estado': estado,
            'promedio_dias': round(prom, 2),
            'muestras': len(vals),
        })
    lead_time_detalle.sort(key=lambda x: x['promedio_dias'], reverse=True)
    if lead_time_detalle:
        cuello = lead_time_detalle[0]['estado']
    tiene_abiertos = any(
        (items and items[-1].estado_nuevo_id and items[-1].estado_nuevo.nombre not in ('Entregado','Cancelado'))
        for items in by_pedido.values()
    )
    lead_time_estado = 'ESTIMADO' if tiene_abiertos else 'OK'
    if not lead_time_detalle:
        lead_time_estado = 'INCOMPLETO'
    lead_time = _indicador_operativo(
        {'cuello_botella': cuello, 'por_estado': lead_time_detalle},
        "Lead time por etapa = promedio (en días) de permanencia en cada estado, calculado desde HistorialEstado (fecha de entrada al estado hasta siguiente cambio; si sigue activo, hasta ahora).",
        lead_time_detalle,
        lead_time_estado,
        ([f'Cuello de botella: {cuello} (mayor promedio).'] if cuello else ['No hay historial suficiente para calcular lead time.']) +
        (['Incluye estados aún activos (tiempo en curso), por eso se marca ESTIMADO.'] if tiene_abiertos else []),
    )

    # 3) Pedidos estancados (>5 días sin cambio)
    estancados = []
    limite = ahora - timedelta(days=DIAS_ESTANCAMIENTO)
    for p in pedidos_activos:
        ultimo = HistorialEstado.objects.filter(pedido=p).order_by('-fecha', '-id').first()
        fecha_ref = ultimo.fecha if ultimo else p.fecha_pedido
        if not fecha_ref:
            continue
        if fecha_ref <= limite:
            dias = int((ahora - fecha_ref).total_seconds() / 86400)
            estancados.append({
                'pedido_id': p.id,
                'referencia': p.referencia_externa or f'#{p.id}',
                'cliente': p.cliente.nombre if p.cliente_id else '',
                'estado': p.estado.nombre if p.estado_id else '',
                'dias_en_estado': dias,
                'desde': timezone.localtime(fecha_ref).date().isoformat() if fecha_ref else None,
            })
    estancados.sort(key=lambda x: x['dias_en_estado'], reverse=True)
    pedidos_estancados = _indicador_operativo(
        {'cantidad': len(estancados), 'pedidos': estancados[:100]},
        f"Pedidos estancados = pedidos activos (no Entregado/Cancelado) cuyo último cambio de estado (o fecha de pedido) tiene más de {DIAS_ESTANCAMIENTO} días.",
        estancados[:100],
        'OK' if estancados else 'OK',
        ([f'{len(estancados)} pedido(s) estancado(s).'] if estancados else ['No hay pedidos estancados.']),
    )

    # 4) Capacidad del taller: promedio libros producidos por semana en últimos 30 días
    desde_30 = ahora - timedelta(days=30)
    producidos_qs = HistorialEstado.objects.filter(
        estado_nuevo__nombre__in=['Listo para Entregar', 'Entregado'],
        fecha__gte=desde_30,
        pedido__cliente__isnull=False,
    ).select_related('pedido')
    # contar pedidos únicos que llegaron a listo/entregado en 30 días
    producidos_ids = list(producidos_qs.values_list('pedido_id', flat=True).distinct())
    # sumar cantidades
    total_libros = 0
    for p in Pedido.objects.filter(id__in=producidos_ids):
        total_libros += int(p.cantidad or 1)
    semanas_30 = 30.0 / 7.0
    promedio_semana = (total_libros / semanas_30) if producidos_ids else None
    cap_estado = 'OK' if producidos_ids else 'INCOMPLETO'
    cap_notas = [f'Pedidos únicos producidos (llegaron a Listo/Entregado) en últimos 30 días: {len(producidos_ids)}.']
    if not producidos_ids:
        cap_notas.append('No hay datos suficientes en los últimos 30 días.')
    capacidad = _indicador_operativo(
        {
            'promedio_libros_semana': round(promedio_semana, 2) if promedio_semana is not None else None,
            'total_libros_30_dias': total_libros if producidos_ids else None,
            'pedidos_30_dias': len(producidos_ids),
        },
        "Capacidad del taller = total de libros (cantidad) de pedidos que pasaron a 'Listo para Entregar' o 'Entregado' en los últimos 30 días / 4.285 semanas.",
        [{'pedido_id': pid} for pid in producidos_ids[:100]],
        cap_estado,
        cap_notas,
    )

    # 5) Materiales críticos (Hojas, Tinta, Pegamento, Esquineros)
    materiales = calcular_materiales_criticos()
    nombres_objetivo = {
        'hojas': ['hoja', 'hojas'],
        'tinta': ['tinta'],
        'pegamento': ['pegamento'],
        'esquineros': ['esquinero', 'esquineros'],
    }
    criticos = []
    for key, aliases in nombres_objetivo.items():
        # buscar en materiales
        encontrado = None
        for m in materiales:
            nombre = str(m.get('material', '')).lower()
            if any(a in nombre for a in aliases):
                encontrado = m
                break
        if not encontrado:
            criticos.append({
                'material': key.capitalize(),
                'estado': 'INCOMPLETO',
                'stock_actual': None,
                'requerido': None,
                'deficit': None,
                'nota': 'Material no encontrado en inventario.',
            })
            continue
        stock = float(encontrado.get('stock_actual', 0) or 0)
        requerido = float(encontrado.get('cantidad_necesaria', 0) or 0)
        deficit = max(0.0, requerido - stock)
        if requerido <= 0:
            sem = 'OK'
        elif stock <= 0 and requerido > 0:
            sem = 'CRITICO'
        elif deficit > 0:
            sem = 'ALERTA'
        else:
            sem = 'OK'
        criticos.append({
            'material': encontrado.get('material') or key.capitalize(),
            'estado': sem,
            'stock_actual': stock,
            'requerido': requerido,
            'deficit': round(deficit, 2),
            'unidad': encontrado.get('unidad', ''),
        })
    # estado global (semaforo operativo) + estado indicador regla 5
    sem_general = 'OK'
    if any(c['estado'] == 'CRITICO' for c in criticos):
        sem_general = 'CRITICO'
    elif any(c['estado'] == 'ALERTA' for c in criticos):
        sem_general = 'ALERTA'
    elif any(c['estado'] == 'INCOMPLETO' for c in criticos):
        sem_general = 'INCOMPLETO'
    mat_estado = 'INCOMPLETO' if sem_general == 'INCOMPLETO' else 'OK'
    materiales_criticos_ind = _indicador_operativo(
        {'estado_general': sem_general, 'materiales': criticos},
        "Materiales críticos: compara stock actual vs. requerimiento estimado para pedidos activos (calcular_materiales_criticos). Semáforo: CRITICO/ALERTA/OK.",
        criticos,
        mat_estado,
        [c.get('nota') for c in criticos if c.get('nota')] or [f'Semáforo general: {sem_general}.'],
    )

    # 6) Cumplimiento de entrega
    entregas_qs = Pedido.objects.filter(
        cliente__isnull=False,
        estado__nombre='Entregado',
        fecha_entrega_real__isnull=False,
    ).exclude(fecha_entrega_prometida__isnull=True)
    if desde:
        entregas_qs = entregas_qs.filter(fecha_entrega_real__date__gte=desde)
    if hasta:
        entregas_qs = entregas_qs.filter(fecha_entrega_real__date__lte=hasta)
    total_entregas = entregas_qs.count()
    cumplidas = 0
    detalle_cumpl = []
    for p in entregas_qs.select_related('cliente').order_by('-fecha_entrega_real')[:200]:
        ok = p.fecha_entrega_real.date() <= p.fecha_entrega_prometida
        if ok:
            cumplidas += 1
        detalle_cumpl.append({
            'pedido_id': p.id,
            'referencia': p.referencia_externa or f'#{p.id}',
            'cliente': p.cliente.nombre if p.cliente_id else '',
            'fecha_prometida': p.fecha_entrega_prometida.isoformat() if p.fecha_entrega_prometida else None,
            'fecha_entrega_real': timezone.localtime(p.fecha_entrega_real).date().isoformat() if p.fecha_entrega_real else None,
            'cumplida': ok,
        })
    porcentaje = (cumplidas / total_entregas * 100.0) if total_entregas > 0 else None
    cumplimiento = _indicador_operativo(
        {'porcentaje': round(porcentaje, 2) if porcentaje is not None else None, 'cumplidas': cumplidas, 'total': total_entregas},
        "Cumplimiento de entrega (%) = pedidos entregados con fecha_entrega_real <= fecha_entrega_prometida / total entregados con fecha prometida * 100.",
        detalle_cumpl,
        'OK' if total_entregas > 0 else 'INCOMPLETO',
        ([] if total_entregas > 0 else ['No hay entregas con fecha prometida en el período.']),
    )

    data = {
        'meta': {
            'desde': desde.isoformat() if desde else '',
            'hasta': hasta.isoformat() if hasta else '',
            'modo': 'global' if incluir_historial and not desde and not hasta else 'personalizado',
            'fecha_actualizacion': timezone.localtime().isoformat(),
        },
        'pedidos_en_taller': pedidos_por_estado,
        'cuello_botella': lead_time,
        'pedidos_estancados': pedidos_estancados,
        'capacidad_taller': capacidad,
        'materiales_criticos': materiales_criticos_ind,
        'cumplimiento_entrega': cumplimiento,
    }
    try:
        data['catalogo'] = dashboard_analytics_catalogo(desde, hasta)
    except Exception:
        data['catalogo'] = {'resumen': {}, 'mas_visitados': [], 'mas_agregados_cesta': [], 'mas_favoritos': [], 'vistas_por_dia': []}
    return data

def dashboard_analytics_catalogo(desde=None, hasta=None, limit=10):
    from core.models import EventoCatalogo
    from django.db.models.functions import TruncDate

    qs = EventoCatalogo.objects.all()
    if desde:
        qs = qs.filter(created_at__date__gte=desde)
    if hasta:
        qs = qs.filter(created_at__date__lte=hasta)

    def _top(tipo, campo_extra=None):
        base = qs.filter(tipo=tipo, libro__isnull=False)
        ann = {'total': Count('id')}
        if tipo == 'view_libro':
            ann['sesiones'] = Count('sesion_hash', distinct=True)
        rows = (
            base.values('libro_id', 'libro__titulo', 'libro__autor')
            .annotate(**ann)
            .order_by('-total', '-sesiones' if 'sesiones' in ann else '-total')[:limit]
        )
        out = []
        for r in rows:
            item = {
                'libro_id': r['libro_id'],
                'titulo': r['libro__titulo'] or '',
                'autor': r['libro__autor'] or '',
                'total': int(r['total'] or 0),
            }
            if 'sesiones' in r:
                item['sesiones'] = int(r['sesiones'] or 0)
            out.append(item)
        return out

    total_vistas = qs.filter(tipo='view_libro').count()
    total_carrito = qs.filter(tipo='add_to_cart').count()
    total_favoritos = qs.filter(tipo='add_favorito').count()
    total_checkout = qs.filter(tipo='checkout').count()

    por_dia = []
    try:
        rows = (
            qs.filter(tipo='view_libro')
            .annotate(dia=TruncDate('created_at'))
            .values('dia')
            .annotate(total=Count('id'), sesiones=Count('sesion_hash', distinct=True))
            .order_by('dia')
        )
        por_dia = [
            {'dia': r['dia'].isoformat() if r['dia'] else '', 'total': int(r['total'] or 0), 'sesiones': int(r['sesiones'] or 0)}
            for r in rows
        ]
    except Exception:
        por_dia = []

    return {
        'resumen': {
            'vistas': int(total_vistas),
            'agregados_cesta': int(total_carrito),
            'favoritos': int(total_favoritos),
            'checkouts': int(total_checkout),
            'conversion_vista_a_cesta_pct': round((total_carrito / total_vistas) * 100, 2) if total_vistas else 0.0,
            'conversion_cesta_a_checkout_pct': round((total_checkout / total_carrito) * 100, 2) if total_carrito else 0.0,
        },
        'mas_visitados': _top('view_libro'),
        'mas_agregados_cesta': _top('add_to_cart'),
        'mas_favoritos': _top('add_favorito'),
        'vistas_por_dia': por_dia,
    }


def dashboard_produccion(desde=None, hasta=None):
    pedidos = Pedido.objects.filter(
        cliente__isnull=False,
        es_historico=False,
    ).exclude(estado__nombre='Por Confirmar')
    if desde:
        pedidos = pedidos.filter(fecha_pedido__date__gte=desde)
    if hasta:
        pedidos = pedidos.filter(fecha_pedido__date__lte=hasta)

    pedidos_totales = pedidos.count()
    libros_unicos = pedidos.values('libro').distinct().count()
    libros_con_pedidos = pedidos.values('libro').annotate(total=Count('id'))
    libros_con_un_pedido = libros_con_pedidos.filter(total=1).count()
    libros_repetidos = libros_con_pedidos.filter(total__gt=1).count()

    top10 = (
        pedidos.values('libro__titulo', 'libro__autor')
        .annotate(total_pedidos=Count('id'))
        .order_by('-total_pedidos')[:10]
    )
    top10_data = [
        {
            'titulo': l['libro__titulo'],
            'autor': l['libro__autor'] or '',
            'total': l['total_pedidos'],
        }
        for l in top10
    ]

    ranking = (
        pedidos.values('libro__titulo', 'libro__autor', 'libro__paginas')
        .annotate(
            total_pedidos=Count('id'),
            total_clientes=Count('cliente', distinct=True),
            total_ventas=Sum('precio_venta'),
        )
        .order_by('-total_pedidos')[:10]
    )
    ranking_data = [
        {
            'titulo': l['libro__titulo'],
            'autor': l['libro__autor'] or '',
            'paginas': l['libro__paginas'],
            'pedidos': l['total_pedidos'],
            'clientes': l['total_clientes'],
            'ventas': float(l['total_ventas'] or 0),
        }
        for l in ranking
    ]

    comportamiento_pedidos = {
        fila['mes']: {
            'pedidos': fila['total_pedidos'],
            'ventas': float(fila['ingreso_total'] or 0),
            'ingreso_total': float(fila['ingreso_total'] or 0),
        }
        for fila in (
            pedidos.annotate(mes=TruncMonth('fecha_pedido'))
            .values('mes')
            .annotate(total_pedidos=Count('id'), ingreso_total=Sum('precio_venta'))
        )
    }
    entregas = Pedido.objects.filter(
        cliente__isnull=False,
        es_historico=False,
        estado__nombre='Entregado',
        fecha_entrega_real__isnull=False,
    )
    if desde:
        entregas = entregas.filter(fecha_entrega_real__date__gte=desde)
    if hasta:
        entregas = entregas.filter(fecha_entrega_real__date__lte=hasta)
    entregas_por_mes = {
        fila['mes']: fila
        for fila in (
            entregas.annotate(mes=TruncMonth('fecha_entrega_real'))
            .values('mes')
            .annotate(
                entregados=Count('id'),
                ingreso_entregados=Sum('precio_venta'),
            )
        )
    }
    comportamiento_data = [
        {
            'mes': mes.strftime('%b %Y'),
            'pedidos': comportamiento_pedidos.get(mes, {}).get('pedidos', 0),
            'entregados': entregas_por_mes.get(mes, {}).get('entregados', 0),
            'ventas': comportamiento_pedidos.get(mes, {}).get('ventas', 0.0),
            'ingreso_total': comportamiento_pedidos.get(mes, {}).get('ingreso_total', 0.0),
            'ingreso_entregados': float(
                entregas_por_mes.get(mes, {}).get('ingreso_entregados') or 0
            ),
        }
        for mes in sorted(set(comportamiento_pedidos) | set(entregas_por_mes))
        if mes
    ]

    fechas_pedido = dict(pedidos.values_list('id', 'fecha_pedido'))
    fechas_entrega = dict(pedidos.values_list('id', 'fecha_entrega_real'))
    historial = (
        HistorialEstado.objects.filter(pedido__in=pedidos)
        .select_related('estado_nuevo')
        .order_by('pedido_id', 'fecha')
    )
    historial_por_pedido = {}
    for evento in historial:
        historial_por_pedido.setdefault(evento.pedido_id, []).append(evento)

    lead_time_muestras = []
    for eventos in historial_por_pedido.values():
        t_impreso = next(
            (e.fecha for e in eventos if e.estado_nuevo.nombre == 'Impreso'),
            None,
        )
        if not t_impreso:
            continue
        t_listo = next(
            (
                e.fecha
                for e in eventos
                if e.estado_nuevo.nombre == 'Listo para Entregar'
                and e.fecha >= t_impreso
            ),
            None,
        )
        if not t_listo:
            continue
        lead_time_muestras.append((t_listo - t_impreso).total_seconds() / 86400)
    lead_time_promedio = (
        round(sum(lead_time_muestras) / len(lead_time_muestras), 1)
        if lead_time_muestras
        else 0
    )

    ahora = timezone.now()
    estancados = pedidos_estancados_queryset(
        ahora
    ).order_by('fecha_ultimo_estado')
    pedidos_estancados_data = [
        {
            'id': pedido.id,
            'referencia': (
                f'#{pedido.id}'
                if pedido.referencia_externa is None
                else str(pedido.referencia_externa)
            ),
            'cliente': pedido.cliente.nombre if pedido.cliente_id else '—',
            'libro': pedido.libro.titulo if pedido.libro_id else '—',
            'estado': pedido.estado.nombre if pedido.estado_id else '—',
            'dias': max(0, (ahora - pedido.fecha_ultimo_estado).days),
            'fecha_estado': (
                timezone.localtime(pedido.fecha_ultimo_estado).strftime('%d/%m/%Y')
                if pedido.fecha_ultimo_estado
                else '—'
            ),
        }
        for pedido in estancados
    ]

    hace_30_dias = ahora - timedelta(days=DIAS_CAPACIDAD_TALLER)
    libros_producidos_30d = (
        Pedido.objects.filter(
            id__in=HistorialEstado.objects.filter(
                estado_nuevo__nombre='Listo para Entregar',
                fecha__gte=hace_30_dias,
            ).values('pedido_id'),
            es_historico=False,
        )
        .exclude(estado__nombre='Cancelado')
        .aggregate(t=Sum('cantidad'))['t']
        or 0
    )
    capacidad_semanal = round(
        float(libros_producidos_30d) * 7 / DIAS_CAPACIDAD_TALLER, 1
    )

    def _ejemplares_impresos(eventos_impreso):
        pedidos_ids = eventos_impreso.values('pedido_id')
        return (
            Pedido.objects.filter(id__in=pedidos_ids).aggregate(
                total=Sum('cantidad')
            )['total']
            or 0
        )

    eventos_impreso = HistorialEstado.objects.filter(
        estado_nuevo__nombre='Impreso',
        pedido__es_historico=False,
    )
    if desde:
        eventos_impreso = eventos_impreso.filter(fecha__date__gte=desde)
    if hasta:
        eventos_impreso = eventos_impreso.filter(fecha__date__lte=hasta)
    ejemplares_impresos = _ejemplares_impresos(eventos_impreso)

    eventos_impreso_hoy = HistorialEstado.objects.filter(
        estado_nuevo__nombre='Impreso',
        fecha__date=timezone.localdate(),
        pedido__es_historico=False,
    )
    ejemplares_impresos_hoy = _ejemplares_impresos(eventos_impreso_hoy)

    colores_estado = {
        e.nombre: e.color
        for e in Estado.objects.filter(nombre__in=ESTADOS_TIEMPO_ORDEN)
    }
    tiempos_acumulados = {}

    def _acumular_tiempo(nombre_estado, horas):
        if horas <= 0:
            return
        acumulado = tiempos_acumulados.setdefault(
            nombre_estado,
            {
                'estado': nombre_estado,
                'color': colores_estado.get(nombre_estado, '#6c757d'),
                'total_horas': 0.0,
                'pedidos': 0,
            },
        )
        acumulado['total_horas'] += horas
        acumulado['pedidos'] += 1

    for pedido_id, eventos in historial_por_pedido.items():
        inicio_pedido = fechas_pedido.get(pedido_id)
        t_impreso = next(
            (e.fecha for e in eventos if e.estado_nuevo.nombre == 'Impreso'),
            None,
        )
        if inicio_pedido and t_impreso:
            _acumular_tiempo(
                'Pendiente a impresión',
                (t_impreso - inicio_pedido).total_seconds() / 3600,
            )

        for indice, evento in enumerate(eventos):
            nombre = evento.estado_nuevo.nombre
            if nombre not in ESTADOS_TIEMPO_ORDEN or nombre == 'Pendiente a impresión':
                continue
            if indice + 1 < len(eventos):
                siguiente = eventos[indice + 1].fecha
            else:
                siguiente = fechas_entrega.get(pedido_id)
            if not siguiente:
                continue
            _acumular_tiempo(
                nombre,
                (siguiente - evento.fecha).total_seconds() / 3600,
            )

    tiempos_data = []
    for nombre in ESTADOS_TIEMPO_ORDEN:
        item = tiempos_acumulados.get(nombre)
        if not item:
            continue
        tiempos_data.append({
            'estado': item['estado'],
            'color': item['color'],
            'promedio_horas': round(
                item['total_horas'] / item['pedidos'], 1
            ) if item['pedidos'] else 0,
            'pedidos': item['pedidos'],
        })

    top10_ids = [
        l['libro']
        for l in pedidos.values('libro').annotate(total=Count('id')).order_by('-total')[:10]
    ]
    por_mes = (
        pedidos.filter(libro__id__in=top10_ids)
        .annotate(mes=TruncMonth('fecha_pedido'))
        .values('mes', 'libro__titulo')
        .annotate(total=Count('id'))
        .order_by('mes', '-total')
    )
    meses = sorted({p['mes'] for p in por_mes if p['mes']})
    series = {}
    for p in por_mes:
        if not p['mes']:
            continue
        titulo = p['libro__titulo']
        series.setdefault(titulo, {m: 0 for m in meses})
        series[titulo][p['mes']] = p['total']

    data = {
        'kpis': {
            'pedidos_totales': pedidos_totales,
            'libros_unicos': libros_unicos,
            'libros_con_un_pedido': libros_con_un_pedido,
            'libros_repetidos': libros_repetidos,
            'lead_time_dias': lead_time_promedio,
            'pedidos_estancados': len(pedidos_estancados_data),
            'capacidad_semanal': capacidad_semanal,
            'libros_producidos_30d': libros_producidos_30d,
            'ejemplares_impresos': ejemplares_impresos,
            'ejemplares_impresos_hoy': ejemplares_impresos_hoy,
        },
        'top10_data': top10_data,
        'ranking_data': ranking_data,
        'comportamiento_pedidos_mes': comportamiento_data,
        'tiempos_por_estado': tiempos_data,
        'pedidos_estancados_data': pedidos_estancados_data,
        'materiales_criticos': calcular_materiales_criticos(),
        'pedidos_mes_data': {
            'labels': [m.strftime('%b %Y') for m in meses],
            'series': [
                {
                    'label': titulo,
                    'data': [series[titulo].get(m, 0) for m in meses],
                }
                for titulo in series
            ],
        },
    }
    try:
        data['catalogo'] = dashboard_analytics_catalogo(desde, hasta)
    except Exception:
        data['catalogo'] = {
            'resumen': {},
            'mas_visitados': [],
            'mas_agregados_cesta': [],
            'mas_favoritos': [],
            'vistas_por_dia': [],
        }
    return data


def liquidez_real_data(monedas, tasa):
    arqueo = ultimo_arqueo()
    transferencia_arqueo = (
        Decimal(str(arqueo.transferencia or 0)) if arqueo else Decimal('0')
    )
    efectivo_arqueo = (
        max(Decimal('0'), Decimal(str(arqueo.efectivo_real or 0)) - transferencia_arqueo)
        if arqueo
        else Decimal('0')
    )
    saldo_sistema_cup = Decimal(str(monedas['CUP']['saldo_caja']))
    saldo_sistema_usd = Decimal(str(monedas['USD']['saldo_caja']))
    if arqueo:
        saldo_cup_real = Decimal(str(arqueo.efectivo_real or 0))
        efectivo_cup_real = max(Decimal('0'), saldo_cup_real - transferencia_arqueo)
        saldo_usd_real = Decimal(str(arqueo.efectivo_real_usd or 0))
        origen_liquidez = 'arqueo'
        fecha_ultimo_arqueo = timezone.localtime(arqueo.fecha).isoformat()
    else:
        saldo_cup_real = saldo_sistema_cup
        efectivo_cup_real = saldo_sistema_cup
        saldo_usd_real = saldo_sistema_usd
        origen_liquidez = 'sistema'
        fecha_ultimo_arqueo = None
    usd_equiv_cup_real = convertir_usd_a_cup(saldo_usd_real, tasa)
    total_cup_real = saldo_cup_real + usd_equiv_cup_real
    liquidez_real = {
        'origen': origen_liquidez,
        'saldo_cup': float(saldo_cup_real),
        'efectivo_cup': float(efectivo_cup_real),
        'transferencia_cup': float(transferencia_arqueo),
        'saldo_usd': float(saldo_usd_real),
        'usd_equiv_cup': float(usd_equiv_cup_real),
        'total_cup': float(total_cup_real),
        'saldo_sistema_cup': float(saldo_sistema_cup),
        'saldo_sistema_usd': float(saldo_sistema_usd),
        'diferencia_cup': float(saldo_cup_real - saldo_sistema_cup),
        'fecha_ultimo_arqueo': fecha_ultimo_arqueo,
    }
    return liquidez_real, efectivo_arqueo


def dashboard_finanzas(desde=None, hasta=None, incluir_historial=False):
    hoy = timezone.localdate()
    tasa, advertencia = tasa_cambio()
    consumos = consumos_inventario(desde, hasta, incluir_historial=incluir_historial)
    costo_consumo_cup = (
        consumos.aggregate(t=Sum('costo_total'))['t'] or Decimal('0')
    )
    anticipos_dif = anticipos_reconocidos(
        desde, hasta, incluir_historial=incluir_historial
    )
    anticipos_dif_cup = (
        anticipos_dif.filter(moneda='CUP').aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )
    anticipos_dif_usd = (
        anticipos_dif.filter(moneda='USD').aggregate(t=Sum('monto'))['t']
        or Decimal('0')
    )
    monedas = resumen_monedas(
        desde,
        hasta,
        costo_consumo_cup,
        anticipos_dif_cup,
        anticipos_dif_usd,
        incluir_historial,
    )
    movs = movimientos_financieros(
        desde, hasta, incluir_historial=incluir_historial
    )
    etiquetas_categoria = dict(MovimientoCaja.CATEGORIA_CHOICES)
    ingresos = Decimal('0')
    gastos = Decimal('0')
    detalle_ingresos_caja = []
    detalle_gastos_caja = []
    movimientos_caja_detalle = (
        movs.exclude(Q_TRANSFERENCIA)
        .exclude(Q_APERTURA)
        .select_related('cliente', 'proveedor', 'pedido')
        .order_by('fecha', 'id')
    )
    for movimiento in movimientos_caja_detalle:
        monto = _monto_en_cup(movimiento, tasa)
        categoria_clave = movimiento.categoria or 'OTRO'
        fila = {
            'id': movimiento.id,
            'fecha': timezone.localtime(movimiento.fecha).isoformat(),
            'categoria': etiquetas_categoria.get(
                categoria_clave, categoria_clave
            ),
            'categoria_clave': categoria_clave,
            'concepto': movimiento.concepto or '',
            'metodo': movimiento.get_metodo_display(),
            'moneda': movimiento.moneda,
            'monto': float(movimiento.monto or 0),
            'monto_cup': float(monto),
            'cliente': (
                movimiento.cliente.nombre if movimiento.cliente else ''
            ),
            'proveedor': (
                movimiento.proveedor.nombre if movimiento.proveedor else ''
            ),
            'pedido': (
                movimiento.pedido.referencia_externa
                or f'#{movimiento.pedido_id}'
                if movimiento.pedido
                else ''
            ),
        }
        if movimiento.tipo == 'INGRESO':
            ingresos += monto
            detalle_ingresos_caja.append(fila)
        elif movimiento.tipo == 'EGRESO':
            gastos += monto
            detalle_gastos_caja.append(fila)
    utilidades = ingresos - gastos
    margen_ganancia = (
        utilidades / ingresos * 100 if ingresos > 0 else Decimal('0')
    )
    pedidos_entregados = list(
        pedidos_financieros(
            desde, hasta, incluir_historial=incluir_historial
        )
        .filter(estado__nombre='Entregado')
        .select_related('libro', 'estado', 'cliente')
    )
    parametros = _parametros_para_costeador()
    total_recaudado_ventas = Decimal('0')
    ganancia_entregados = Decimal('0')
    detalle_recaudado_ventas = []
    detalle_ganancia_pedidos = []
    for pedido in pedidos_entregados:
        precio_venta = Decimal(str(pedido.precio_venta or 0))
        descuento = Decimal(str(pedido.descuento_aplicado or 0))
        bono = Decimal(str(pedido.bono_fidelidad_aplicado or 0))
        ingreso_neto = precio_venta - descuento - bono
        costo = Decimal(
            str(
                CosteadorPedido(
                    pedido, tasa_cambio=tasa, parametros=parametros
                ).calcular()['costo_total']
            )
        )
        ganancia = ingreso_neto - costo
        total_recaudado_ventas += precio_venta
        ganancia_entregados += ganancia
        referencia = pedido.referencia_externa or f'#{pedido.id}'
        cliente = pedido.cliente.nombre if pedido.cliente else ''
        fecha_entrega = (
            timezone.localtime(pedido.fecha_entrega_real).date().isoformat()
            if pedido.fecha_entrega_real
            else None
        )
        detalle_recaudado_ventas.append({
            'pedido_id': pedido.id,
            'referencia': referencia,
            'cliente': cliente,
            'fecha_entrega': fecha_entrega,
            'precio_venta': float(precio_venta),
        })
        detalle_ganancia_pedidos.append({
            'pedido_id': pedido.id,
            'referencia': referencia,
            'cliente': cliente,
            'fecha_entrega': fecha_entrega,
            'ingreso_neto': float(ingreso_neto),
            'costo_estimado': float(costo),
            'ganancia': float(ganancia),
        })
    ganancia_promedio_pedido = (
        ganancia_entregados / len(pedidos_entregados)
        if pedidos_entregados
        else Decimal('0')
    )

    pendientes_qs = list(
        pedidos_activos()
        .filter(saldo_pendiente__gt=0)
        .select_related('cliente', 'estado')
        .order_by('fecha_entrega_prometida', 'id')
    )
    pendientes_por_cobrar = sum(
        (Decimal(str(pedido.saldo_pendiente or 0)) for pedido in pendientes_qs),
        Decimal('0'),
    )
    detalle_pendientes_cobrar = [
        {
            'pedido_id': pedido.id,
            'referencia': pedido.referencia_externa or f'#{pedido.id}',
            'cliente': pedido.cliente.nombre if pedido.cliente else '',
            'estado': pedido.estado.nombre if pedido.estado else '',
            'fecha_pedido': (
                timezone.localtime(pedido.fecha_pedido).date().isoformat()
                if pedido.fecha_pedido
                else None
            ),
            'fecha_entrega_prometida': (
                pedido.fecha_entrega_prometida.isoformat()
                if pedido.fecha_entrega_prometida
                else None
            ),
            'saldo_pendiente': float(pedido.saldo_pendiente or 0),
        }
        for pedido in pendientes_qs
    ]

    deuda_proveedores = deuda_proveedores_detalle()
    pasivos = deuda_proveedores['total']
    detalle_pasivos = []
    for servicio in deuda_proveedores.get('servicios_detalle', []):
        detalle_pasivos.append({
            'categoria': 'Servicio impago',
            'concepto': (
                f"{servicio['tipo']} · {servicio['referencia']}"
                f" · {servicio['proveedor']}"
            ),
            'total': float(servicio['monto'] or 0),
        })
    if deuda_proveedores.get('proyectado_caratula'):
        detalle_pasivos.append({
            'categoria': 'Carátula',
            'concepto': (
                f"{deuda_proveedores['cantidad_caratula']} pedidos"
                " pendientes de carátula"
            ),
            'total': float(deuda_proveedores['proyectado_caratula']),
        })
    if deuda_proveedores.get('proyectado_encuadernado'):
        detalle_pasivos.append({
            'categoria': 'Encuadernado',
            'concepto': (
                f"{deuda_proveedores['cantidad_encuadernado']} pedidos"
                " pendientes de encuadernado"
            ),
            'total': float(deuda_proveedores['proyectado_encuadernado']),
        })
    if deuda_proveedores.get('proyectado_cantos'):
        detalle_pasivos.append({
            'categoria': 'Cantos pintados',
            'concepto': (
                f"{deuda_proveedores['cantidad_cantos']} pedidos"
                " pendientes de cantos"
            ),
            'total': float(deuda_proveedores['proyectado_cantos']),
        })

    liquidez_real, efectivo_arqueo = liquidez_real_data(monedas, tasa)
    deuda_clientes_proyectada = (
        Pedido.objects.filter(cliente__isnull=False, saldo_pendiente__gt=0)
        .exclude(estado__nombre__in=ESTADOS_PEDIDO_INACTIVO)
        .aggregate(t=Sum('saldo_pendiente'))['t']
        or Decimal('0')
    )
    dinero_proyectado = (
        Decimal(str(monedas['equivalente']['saldo_caja_cup']))
        + deuda_clientes_proyectada
        - deuda_proveedores['total']
    )
    if efectivo_arqueo > pasivos:
        liquidez_estado = 'perfecta'
        liquidez_mensaje = 'Efectivo suficiente para cubrir deudas actuales y proyectadas, con sobra.'
    elif efectivo_arqueo == pasivos:
        liquidez_estado = 'comprometida'
        liquidez_mensaje = 'El efectivo apenas alcanza para cubrir deudas actuales y proyectadas.'
    else:
        liquidez_estado = 'riesgo'
        liquidez_mensaje = 'El efectivo no alcanza para cubrir deudas actuales y proyectadas.'

    def caja_por_categoria(tipo):
        acumulado = {}
        for fila in (
            movs.filter(tipo=tipo)
            .exclude(Q_TRANSFERENCIA)
            .exclude(Q_APERTURA)
            .values('categoria', 'moneda')
            .annotate(total=Sum('monto'))
        ):
            factor = (
                Decimal('1')
                if fila['moneda'] == 'CUP'
                else Decimal(str(tasa))
            )
            categoria = fila['categoria'] or 'OTRO'
            acumulado[categoria] = (
                acumulado.get(categoria, Decimal('0'))
                + (fila['total'] or Decimal('0')) * factor
            )
        return [
            {
                'categoria': etiquetas_categoria.get(categoria, categoria),
                'total': round(float(total), 2),
            }
            for categoria, total in sorted(
                acumulado.items(), key=lambda item: item[1], reverse=True
            )
        ]

    gastos_caja_total = gastos
    gastos_caja_data = caja_por_categoria('EGRESO')
    ingresos_caja_data = caja_por_categoria('INGRESO')

    proyeccion_flujo = proyeccion_flujo_caja_4_semanas()
    kpis_proyeccion = proyeccion_flujo.get('kpis', {})
    saldo_actual = Decimal(
        str(kpis_proyeccion.get('saldo_inicial_cup', liquidez_real['total_cup']))
    )
    referencia_semana = hasta or hoy
    lunes_actual = referencia_semana - timedelta(days=referencia_semana.weekday())
    inicio_historial = lunes_actual - timedelta(weeks=3)
    neto_por_semana = {}
    for fila in (
        movimientos_caja(inicio_historial, referencia_semana)
        .annotate(semana=TruncWeek('fecha'))
        .values('semana', 'moneda')
        .annotate(
            ingresos=Sum(
                'monto',
                filter=Q(tipo='INGRESO') & ~Q_TRANSFERENCIA & ~Q_APERTURA,
            ),
            egresos=Sum('monto', filter=Q(tipo='EGRESO') & ~Q_TRANSFERENCIA),
        )
    ):
        if not fila['semana']:
            continue
        factor = Decimal('1') if fila['moneda'] == 'CUP' else Decimal(str(tasa))
        neto = (
            (fila['ingresos'] or Decimal('0'))
            - (fila['egresos'] or Decimal('0'))
        ) * factor
        neto_por_semana[fila['semana']] = (
            neto_por_semana.get(fila['semana'], Decimal('0')) + neto
        )

    semanas_historicas = []
    saldo_historico = saldo_actual
    for desplazamiento in range(0, 4):
        semana = lunes_actual - timedelta(weeks=desplazamiento)
        semanas_historicas.append(
            (semana, semana.strftime('%d/%m'), saldo_historico)
        )
        saldo_historico -= neto_por_semana.get(semana, Decimal('0'))
    semanas_historicas.reverse()

    puntos_proyeccion = []
    ultimo_historico = len(semanas_historicas) - 1
    for indice, (_, etiqueta, saldo_semana) in enumerate(semanas_historicas):
        puntos_proyeccion.append({
            'semana': etiqueta,
            'saldo_real': round(float(saldo_semana), 2),
            'saldo_proyectado': (
                round(float(saldo_semana), 2)
                if indice == ultimo_historico
                else None
            ),
        })
    for semana in proyeccion_flujo.get('semanas', []):
        try:
            etiqueta = date.fromisoformat(semana['desde']).strftime('%d/%m')
        except (KeyError, TypeError, ValueError):
            etiqueta = semana.get('semana', '')
        puntos_proyeccion.append({
            'semana': etiqueta,
            'saldo_real': None,
            'saldo_proyectado': round(float(semana['saldo_acumulado_cup']), 2),
        })

    proyeccion_caja = {
        'puntos': puntos_proyeccion,
        'riesgo': bool(kpis_proyeccion.get('riesgo_liquidez')),
        'semana_riesgo': kpis_proyeccion.get('semana_riesgo'),
        'saldo_minimo': float(kpis_proyeccion.get('saldo_minimo_cup', 0)),
    }

    tendencia_por_mes = {}
    for fila in (
        movs.exclude(Q_TRANSFERENCIA)
        .exclude(Q_APERTURA)
        .annotate(mes=TruncMonth('fecha'))
        .values('mes', 'moneda')
        .annotate(
            ingresos=Sum('monto', filter=Q(tipo='INGRESO')),
            gastos=Sum('monto', filter=Q(tipo='EGRESO')),
        )
    ):
        mes = fila['mes']
        if not mes:
            continue
        factor = Decimal('1') if fila['moneda'] == 'CUP' else Decimal(str(tasa))
        item = tendencia_por_mes.setdefault(
            mes, {'mes': mes, 'ingresos': Decimal('0'), 'gastos': Decimal('0')}
        )
        item['ingresos'] += (fila['ingresos'] or Decimal('0')) * factor
        item['gastos'] += (fila['gastos'] or Decimal('0')) * factor

    tendencia_data = [
        {
            'mes': item['mes'].strftime('%b %Y'),
            'ingresos': float(item['ingresos']),
            'gastos': float(item['gastos']),
        }
        for item in sorted(tendencia_por_mes.values(), key=lambda x: x['mes'])
    ]
    ultimos = tendencia_data[-3:]
    promedio_ingresos = sum(m['ingresos'] for m in ultimos) / len(ultimos) if ultimos else 0
    promedio_gastos = sum(m['gastos'] for m in ultimos) / len(ultimos) if ultimos else 0
    proyeccion = []
    for i in range(1, 7):
        mes_futuro = (hoy.replace(day=1) + timedelta(days=30 * i)).strftime('%b %Y')
        proyeccion.append({
            'mes': mes_futuro,
            'ingresos': round(promedio_ingresos * (1 + 0.05 * i), 2),
            'gastos': round(promedio_gastos * (1 + 0.03 * i), 2),
        })
    real_por_mes = {t['mes']: t for t in tendencia_data}
    proyeccion_por_mes = {p['mes']: p for p in proyeccion}
    tendencia_mensual_data = []
    for mes_num in range(1, 13):
        etiqueta = date(hoy.year, mes_num, 1).strftime('%b %Y')
        if etiqueta in real_por_mes:
            item = real_por_mes[etiqueta]
            tendencia_mensual_data.append({'mes': etiqueta, 'ingresos': item['ingresos'], 'gastos': item['gastos'], 'tipo': 'real'})
        elif etiqueta in proyeccion_por_mes:
            item = proyeccion_por_mes[etiqueta]
            tendencia_mensual_data.append({'mes': etiqueta, 'ingresos': item['ingresos'], 'gastos': item['gastos'], 'tipo': 'proyeccion'})
        else:
            tendencia_mensual_data.append({'mes': etiqueta, 'ingresos': 0, 'gastos': 0, 'tipo': 'sin_datos'})
    etiquetas_tendencia = {t['mes'] for t in tendencia_mensual_data}
    for item in proyeccion:
        if item['mes'] not in etiquetas_tendencia:
            tendencia_mensual_data.append({'mes': item['mes'], 'ingresos': item['ingresos'], 'gastos': item['gastos'], 'tipo': 'proyeccion'})

    return {
        'meta': {
            'desde': desde.isoformat() if desde else '',
            'hasta': hasta.isoformat() if hasta else '',
            'modo': 'global' if incluir_historial else 'anual',
            'corte_financiero': FECHA_CORTE_FINANCIERO.isoformat(),
            'referencia_corte': REFERENCIA_CORTE_FINANCIERO,
            'tasa_cambio': float(tasa),
            'advertencia_tasa': advertencia,
        },
        'kpis': {
            'total_ingresos': float(ingresos),
            'total_gastos': float(gastos),
            'utilidades': float(utilidades),
            'margen_ganancia': float(margen_ganancia),
            'total_recaudado_ventas': float(total_recaudado_ventas),
            'ganancia_promedio_pedido': float(ganancia_promedio_pedido),
            'pendientes_por_cobrar': float(pendientes_por_cobrar),
            'pasivos': float(pasivos),
            'dinero_proyectado': float(dinero_proyectado),
            'gastos_caja': float(gastos_caja_total),
            'efectivo_arqueo': float(efectivo_arqueo),
            'liquidez_estado': liquidez_estado,
            'liquidez_mensaje': liquidez_mensaje,
            'proyeccion_riesgo': bool(kpis_proyeccion.get('riesgo_liquidez')),
        },
        'tendencia_mensual': tendencia_mensual_data,
        'liquidez_real': liquidez_real,
        'gastos_caja_por_categoria': gastos_caja_data,
        'ingresos_caja_por_categoria': ingresos_caja_data,
        'detalle_ingresos_caja': detalle_ingresos_caja,
        'detalle_gastos_caja': detalle_gastos_caja,
        'detalle_recaudado_ventas': detalle_recaudado_ventas,
        'detalle_ganancia_pedidos': detalle_ganancia_pedidos,
        'detalle_pendientes_cobrar': detalle_pendientes_cobrar,
        'detalle_pasivos': detalle_pasivos,
        'proyeccion_caja': proyeccion_caja,
    }


def dashboard_clientes(desde=None, hasta=None):
    hoy = timezone.localdate()
    pedidos_cliente = Pedido.objects.filter(cliente=OuterRef('pk')).exclude(
        estado__nombre='Cancelado'
    )
    if desde:
        pedidos_cliente = pedidos_cliente.filter(fecha_pedido__date__gte=desde)
    if hasta:
        pedidos_cliente = pedidos_cliente.filter(fecha_pedido__date__lte=hasta)

    filtro_periodo = Q()
    if desde:
        filtro_periodo &= Q(pedidos__fecha_pedido__date__gte=desde)
    if hasta:
        filtro_periodo &= Q(pedidos__fecha_pedido__date__lte=hasta)
    filtro_pedidos = ~Q(pedidos__estado__nombre='Cancelado') & filtro_periodo

    ultimo_pedido_subquery = (
        pedidos_cliente.order_by('-fecha_pedido').values('fecha_pedido')[:1]
    )
    clientes_qs = Cliente.objects.annotate(
        total_pedidos_db=Count('pedidos', filter=filtro_pedidos),
        total_gastado_db=Sum('pedidos__precio_venta', filter=filtro_pedidos),
        fecha_ultimo_db=Subquery(ultimo_pedido_subquery),
    )

    clientes_data = []
    for c in clientes_qs:
        total_pedidos_c = c.total_pedidos_db or 0
        total_gastado = c.total_gastado_db or 0
        fecha_ultimo = None
        dias_sin_comprar = 9999
        if c.fecha_ultimo_db:
            fecha_ultimo = c.fecha_ultimo_db.date()
            dias_sin_comprar = (hoy - fecha_ultimo).days

        if total_pedidos_c == 0:
            tipo = 'sin_pedidos'
        elif total_pedidos_c == 1:
            tipo = 'nuevo'
        elif dias_sin_comprar > 90:
            tipo = 'en_riesgo'
        elif total_pedidos_c > 10:
            tipo = 'vip'
        else:
            tipo = 'recurrente'

        clientes_data.append({
            'id': c.id,
            'nombre': c.nombre,
            'telefono': c.telefono or '',
            'pedidos': total_pedidos_c,
            'total_gastado': float(total_gastado),
            'ultimo_pedido': fecha_ultimo.strftime('%d/%m/%Y') if fecha_ultimo else '—',
            'dias_sin_comprar': dias_sin_comprar if fecha_ultimo else None,
            'tipo': tipo,
        })

    total = len(clientes_data)
    nuevos = sum(1 for c in clientes_data if c['tipo'] == 'nuevo')
    recurrentes = sum(1 for c in clientes_data if c['tipo'] == 'recurrente')
    vip = sum(1 for c in clientes_data if c['tipo'] == 'vip')
    riesgo = sum(1 for c in clientes_data if c['tipo'] == 'en_riesgo')
    promedio = sum(c['pedidos'] for c in clientes_data) / total if total else 0

    vip_lista = sorted(
        [c for c in clientes_data if c['tipo'] == 'vip'],
        key=lambda x: x['total_gastado'],
        reverse=True,
    )
    riesgo_lista = sorted(
        [c for c in clientes_data if c['tipo'] == 'en_riesgo'],
        key=lambda x: x['dias_sin_comprar'],
        reverse=True,
    )

    frecuencia = {}
    for c in clientes_data:
        if c['pedidos'] > 0:
            frecuencia[c['pedidos']] = frecuencia.get(c['pedidos'], 0) + 1

    return {
        'kpis': {
            'clientes_unicos_total': total,
            'clientes_nuevos': nuevos,
            'clientes_recurrentes': recurrentes,
            'clientes_vip': vip,
            'clientes_en_riesgo': riesgo,
            'promedio_pedidos': promedio,
        },
        'tipo_cliente_data': [
            {'tipo': 'Nuevos', 'total': nuevos},
            {'tipo': 'Recurrentes', 'total': recurrentes},
            {'tipo': 'VIP', 'total': vip},
        ],
        'frecuencia_data': {
            'labels': [str(k) for k in sorted(frecuencia)],
            'data': [frecuencia[k] for k in sorted(frecuencia)],
        },
        'clientes_vip_lista': vip_lista,
        'clientes_riesgo_lista': riesgo_lista,
    }


def dashboard_leads(desde=None, hasta=None):
    from clientes.models import Lead
    from clientes.services import ServicioLeads
    from django.db.models import Count, Q
    from django.db.models.functions import TruncDate

    try:
        ServicioLeads.marcar_perdidos_por_antiguedad(30)
    except Exception:
        pass

    qs = Lead.objects.all()
    if desde:
        qs = qs.filter(fecha_creacion__date__gte=desde)
    if hasta:
        qs = qs.filter(fecha_creacion__date__lte=hasta)

    total = qs.count()
    por_estado = {k: qs.filter(estado=k).count() for k, _ in Lead.ESTADO_CHOICES}
    por_via = {k: qs.filter(via_contacto=k).count() for k, _ in Lead.VIA_CHOICES}
    convertidos = por_estado.get(Lead.ESTADO_CONVERTIDO, 0)
    tasa_conversion = round((convertidos / total * 100), 1) if total else 0
    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    base_mes = Lead.objects.all()
    mes_total = base_mes.filter(fecha_creacion__date__gte=inicio_mes).count()
    mes_convertidos = base_mes.filter(estado=Lead.ESTADO_CONVERTIDO, fecha_conversion__date__gte=inicio_mes).count()
    from datetime import timedelta
    ultimos_30 = base_mes.filter(fecha_creacion__date__gte=hoy - timedelta(days=30)).count()

    from django.db.models.functions import TruncMonth
    tendencia_qs = qs.annotate(dia=TruncDate('fecha_creacion')).values('dia').annotate(total=Count('id')).order_by('dia')
    tendencia = [{'dia': str(x['dia']), 'total': x['total']} for x in tendencia_qs]

    tendencia_mes_qs = qs.annotate(mes=TruncMonth('fecha_creacion')).values('mes').annotate(
        total=Count('id'),
        convertidos=Count('id', filter=Q(estado=Lead.ESTADO_CONVERTIDO)),
        perdidos=Count('id', filter=Q(estado=Lead.ESTADO_PERDIDO)),
    ).order_by('mes')
    tendencia_mensual = []
    for x in tendencia_mes_qs:
        t = x['total'] or 0
        c = x['convertidos'] or 0
        tendencia_mensual.append({
            'mes': x['mes'].strftime('%Y-%m') if x['mes'] else '',
            'total': t, 'convertidos': c, 'perdidos': x['perdidos'] or 0,
            'tasa_conversion': round(c / t * 100, 1) if t else 0,
        })

    conversion_por_via = []
    for k, l in Lead.VIA_CHOICES:
        tv = por_via.get(k, 0)
        cv = qs.filter(via_contacto=k, estado=Lead.ESTADO_CONVERTIDO).count()
        if tv > 0:
            conversion_por_via.append({'via': k, 'label': l, 'total': tv, 'convertidos': cv, 'tasa': round(cv/tv*100,1) if tv else 0})

    recientes = list(qs.select_related('cliente').order_by('-fecha_creacion')[:20].values(
        'id', 'nombre', 'telefono', 'via_contacto', 'estado', 'interes', 'fecha_creacion', 'cliente__nombre'
    ))
    for r in recientes:
        r['fecha_creacion'] = r['fecha_creacion'].isoformat() if r['fecha_creacion'] else None
        r['cliente_nombre'] = r.pop('cliente__nombre')

    embudo = [
        {'etapa': 'Nuevos', 'total': por_estado.get(Lead.ESTADO_NUEVO, 0)},
        {'etapa': 'Contactados', 'total': por_estado.get(Lead.ESTADO_CONTACTADO, 0)},
        {'etapa': 'Interesados', 'total': por_estado.get(Lead.ESTADO_INTERESADO, 0)},
        {'etapa': 'Convertidos', 'total': por_estado.get(Lead.ESTADO_CONVERTIDO, 0)},
    ]

    return {
        'kpis': {
            'total': total, 'convertidos': convertidos, 'tasa_conversion': tasa_conversion,
            'nuevos': por_estado.get(Lead.ESTADO_NUEVO, 0), 'contactados': por_estado.get(Lead.ESTADO_CONTACTADO, 0),
            'interesados': por_estado.get(Lead.ESTADO_INTERESADO, 0), 'perdidos': por_estado.get(Lead.ESTADO_PERDIDO, 0),
            'mes_total': mes_total, 'mes_convertidos': mes_convertidos, 'ultimos_30': ultimos_30,
        },
        'por_estado': [{'estado': k, 'label': l, 'total': por_estado.get(k, 0)} for k, l in Lead.ESTADO_CHOICES],
        'por_via': [{'via': k, 'label': l, 'total': por_via.get(k, 0)} for k, l in Lead.VIA_CHOICES],
        'tendencia': tendencia,
        'tendencia_mensual': tendencia_mensual,
        'conversion_por_via': conversion_por_via,
        'embudo': embudo,
        'recientes': recientes,
    }


def dashboard_fidelidad(desde=None, hasta=None):
    """KPIs de fidelidad. Las tarjetas son una foto actual; los pedidos respetan el filtro."""
    hoy = timezone.localdate()
    ahora = timezone.now()
    meta = ServicioFidelidad._meta()
    bono_monto = ServicioFidelidad._bono()
    dias_expiracion = ServicioFidelidad._dias_expiracion()

    total_clientes = Cliente.objects.count()
    tarjetas_qs = TarjetaFidelidad.objects.all()
    tarjetas_total = tarjetas_qs.count()

    agregados = tarjetas_qs.aggregate(
        sellos_promedio=Avg('sellos'),
        sellos_totales=Sum('sellos'),
        bono_pendiente=Sum('bono_saldo'),
    )
    sellos_promedio = agregados['sellos_promedio'] or 0
    sellos_totales = agregados['sellos_totales'] or 0
    bono_pendiente = agregados['bono_pendiente'] or 0

    tarjetas_activas = tarjetas_qs.filter(
        Q(sellos__gt=0) | Q(bono_saldo__gt=0)
    ).count()
    tarjetas_completas = tarjetas_qs.filter(sellos__gte=meta).count()
    clientes_con_bono = tarjetas_qs.filter(bono_saldo__gt=0).count()

    conteo_sellos = {
        fila['sellos']: fila['cantidad']
        for fila in tarjetas_qs.values('sellos').annotate(cantidad=Count('id'))
    }
    max_sellos = max([meta, *conteo_sellos.keys()], default=meta)
    distribucion_sellos = [
        {'sellos': sello, 'cantidad': conteo_sellos.get(sello, 0)}
        for sello in range(0, max_sellos + 1)
    ]

    limite_riesgo = ahora - timedelta(days=max(0, dias_expiracion - 7))
    limite_por_expirar = ahora - timedelta(days=max(0, dias_expiracion - 15))
    riesgo_qs = tarjetas_qs.filter(
        sellos__gt=0,
        fecha_ultima_compra__isnull=False,
        fecha_ultima_compra__lte=limite_riesgo,
    )
    clientes_en_riesgo = riesgo_qs.count()
    por_expirar_total = tarjetas_qs.filter(
        sellos__gt=0,
        fecha_ultima_compra__isnull=False,
        fecha_ultima_compra__lte=limite_por_expirar,
    ).count()
    clientes_por_expirar = max(0, por_expirar_total - clientes_en_riesgo)

    lista_riesgo_qs = (
        tarjetas_qs.select_related('cliente')
        .filter(
            sellos__gt=0,
            fecha_ultima_compra__isnull=False,
            fecha_ultima_compra__lte=limite_por_expirar,
        )
        .order_by('fecha_ultima_compra')
    )
    clientes_riesgo_lista = []
    for tarjeta in lista_riesgo_qs[:10]:
        vence = tarjeta.fecha_ultima_compra + timedelta(days=dias_expiracion)
        dias_restantes = max(0, (vence - ahora).days)
        if dias_restantes <= 7:
            urgencia = 'alta'
        elif dias_restantes <= 15:
            urgencia = 'media'
        else:
            urgencia = 'baja'
        clientes_riesgo_lista.append({
            'id': tarjeta.cliente_id,
            'nombre': tarjeta.cliente.nombre,
            'telefono': tarjeta.cliente.telefono or '',
            'sellos': tarjeta.sellos,
            'ultima_compra': (
                tarjeta.fecha_ultima_compra.date().isoformat()
                if tarjeta.fecha_ultima_compra
                else ''
            ),
            'dias_restantes': dias_restantes,
            'urgencia': urgencia,
        })

    pedidos_base = Pedido.objects.filter(cliente__isnull=False).exclude(
        estado__nombre__in=['Cancelado', 'Por Confirmar']
    )
    if desde:
        pedidos_base = pedidos_base.filter(fecha_pedido__date__gte=desde)
    if hasta:
        pedidos_base = pedidos_base.filter(fecha_pedido__date__lte=hasta)

    q_clientes_activos = (
        Q(cliente__tarjeta_fidelidad__sellos__gt=0)
        | Q(cliente__tarjeta_fidelidad__bono_saldo__gt=0)
    )
    pedidos_activos = pedidos_base.filter(q_clientes_activos)
    pedidos_inactivos = pedidos_base.exclude(q_clientes_activos)

    ticket_activo = (
        pedidos_activos.aggregate(total=Avg('precio_venta'))['total'] or 0
    )
    ticket_inactivo = (
        pedidos_inactivos.aggregate(total=Avg('precio_venta'))['total'] or 0
    )
    ingresos_activos = (
        pedidos_activos.aggregate(total=Sum('precio_venta'))['total'] or 0
    )
    ingresos_inactivos = (
        pedidos_inactivos.aggregate(total=Sum('precio_venta'))['total'] or 0
    )
    bono_canjeado = (
        pedidos_base.aggregate(total=Sum('bono_fidelidad_aplicado'))['total'] or 0
    )
    pedidos_con_bono = pedidos_base.filter(bono_fidelidad_aplicado__gt=0).count()
    total_pedidos_activos = pedidos_activos.count()
    total_pedidos_inactivos = pedidos_inactivos.count()

    eventos_qs = EventoFidelidad.objects.all()
    tarjetas_convertidas = (
        eventos_qs.filter(tipo=EventoFidelidad.Tipo.OTORGAMIENTO)
        .values('tarjeta_id')
        .distinct()
        .count()
    )
    tasa_conversion_bono = (
        (tarjetas_convertidas / tarjetas_total * 100) if tarjetas_total else 0
    )

    monto_bono_otorgado = (
        eventos_qs.filter(tipo=EventoFidelidad.Tipo.OTORGAMIENTO)
        .aggregate(total=Sum('cantidad'))['total'] or 0
    )
    monto_bono_canjeado = (
        eventos_qs.filter(tipo=EventoFidelidad.Tipo.CANJE)
        .aggregate(total=Sum('cantidad'))['total'] or 0
    )
    tasa_canje = (
        (monto_bono_canjeado / monto_bono_otorgado * 100)
        if monto_bono_otorgado
        else 0
    )

    primeros_bonos = (
        eventos_qs.filter(tipo=EventoFidelidad.Tipo.OTORGAMIENTO)
        .values('tarjeta_id')
        .annotate(primera=Min('fecha'))
    )
    fechas_creacion = dict(
        TarjetaFidelidad.objects.values_list('id', 'fecha_creacion')
    )
    dias_hasta_bono = [
        (fila['primera'] - fechas_creacion[fila['tarjeta_id']]).total_seconds()
        / 86400
        for fila in primeros_bonos
        if fila['primera'] and fila['tarjeta_id'] in fechas_creacion
    ]
    tiempo_medio_bono = (
        sum(dias_hasta_bono) / len(dias_hasta_bono) if dias_hasta_bono else 0
    )

    bonos_otorgados = eventos_qs.filter(
        tipo=EventoFidelidad.Tipo.OTORGAMIENTO
    ).count()
    eventos_expiracion = eventos_qs.filter(
        tipo=EventoFidelidad.Tipo.EXPIRACION
    ).count()
    sellos_expirados = (
        eventos_qs.filter(tipo=EventoFidelidad.Tipo.EXPIRACION)
        .aggregate(total=Sum('cantidad'))['total'] or 0
    )

    def _ingresos_ultimos(dias):
        inicio = hoy - timedelta(days=dias)
        return (
            Pedido.objects.filter(
                q_clientes_activos,
                cliente__isnull=False,
                fecha_pedido__date__gte=inicio,
            )
            .exclude(estado__nombre='Cancelado')
            .aggregate(total=Sum('precio_venta'))['total'] or 0
        )

    ingresos_activos_30d = _ingresos_ultimos(30)
    ingresos_activos_90d = _ingresos_ultimos(90)

    def _serie_ingresos(queryset):
        filas = (
            queryset.annotate(mes=TruncMonth('fecha_pedido'))
            .values('mes')
            .annotate(ingresos=Sum('precio_venta'), pedidos=Count('id'))
            .order_by('mes')
        )
        return {
            fila['mes'].strftime('%Y-%m'): {
                'ingresos': float(fila['ingresos'] or 0),
                'pedidos': fila['pedidos'],
            }
            for fila in filas
            if fila['mes']
        }

    serie_activos = _serie_ingresos(pedidos_activos)
    serie_inactivos = _serie_ingresos(pedidos_inactivos)
    meses = sorted(set(serie_activos) | set(serie_inactivos))
    tendencia_mensual = [
        {
            'mes': mes,
            'activos': serie_activos.get(mes, {}).get('ingresos', 0.0),
            'inactivos': serie_inactivos.get(mes, {}).get('ingresos', 0.0),
        }
        for mes in meses
    ]

    def _tarjeta_data(tarjeta):
        return {
            'id': tarjeta.cliente_id,
            'nombre': tarjeta.cliente.nombre,
            'telefono': tarjeta.cliente.telefono or '',
            'sellos': tarjeta.sellos,
            'bono_saldo': float(tarjeta.bono_saldo),
            'ultima_compra': (
                tarjeta.fecha_ultima_compra.date().isoformat()
                if tarjeta.fecha_ultima_compra
                else ''
            ),
            'meta': meta,
        }

    tarjetas_destacadas = [
        _tarjeta_data(tarjeta)
        for tarjeta in (
            tarjetas_qs.select_related('cliente')
            .order_by('-sellos', '-bono_saldo', 'cliente__nombre')[:10]
        )
    ]
    bonos_pendientes_lista = [
        _tarjeta_data(tarjeta)
        for tarjeta in (
            tarjetas_qs.select_related('cliente')
            .filter(bono_saldo__gt=0)
            .order_by('-bono_saldo', 'cliente__nombre')[:10]
        )
    ]

    adopcion = (tarjetas_total / total_clientes * 100) if total_clientes else 0

    return {
        'kpis': {
            'total_clientes': total_clientes,
            'tarjetas_total': tarjetas_total,
            'adopcion_tarjeta': round(adopcion, 1),
            'tarjetas_activas': tarjetas_activas,
            'tarjetas_completas': tarjetas_completas,
            'clientes_con_bono': clientes_con_bono,
            'bono_pendiente_total': float(bono_pendiente),
            'sellos_promedio': round(float(sellos_promedio), 2),
            'sellos_totales': int(sellos_totales),
            'meta_sellos': meta,
            'bono_monto': float(bono_monto),
            'dias_expiracion': dias_expiracion,
            'ticket_medio_activo': float(ticket_activo),
            'ticket_medio_inactivo': float(ticket_inactivo),
            'pedidos_activos': total_pedidos_activos,
            'pedidos_inactivos': total_pedidos_inactivos,
            'ingresos_activos': float(ingresos_activos),
            'ingresos_inactivos': float(ingresos_inactivos),
            'ingresos_activos_30d': float(ingresos_activos_30d),
            'ingresos_activos_90d': float(ingresos_activos_90d),
            'bono_canjeado_total': float(bono_canjeado),
            'pedidos_con_bono': pedidos_con_bono,
            'clientes_en_riesgo': clientes_en_riesgo,
            'clientes_por_expirar': clientes_por_expirar,
            'tasa_conversion_bono': round(tasa_conversion_bono, 1),
            'tarjetas_convertidas': tarjetas_convertidas,
            'tasa_canje': round(tasa_canje, 1),
            'monto_bono_otorgado': float(monto_bono_otorgado),
            'monto_bono_canjeado': float(monto_bono_canjeado),
            'tiempo_medio_bono': round(tiempo_medio_bono, 1),
            'bonos_otorgados': bonos_otorgados,
            'sellos_expirados': int(sellos_expirados),
            'eventos_expiracion': eventos_expiracion,
        },
        'distribucion_sellos': distribucion_sellos,
        'composicion_ingresos': [
            {'tipo': 'Activos', 'total': float(ingresos_activos)},
            {'tipo': 'Inactivos', 'total': float(ingresos_inactivos)},
        ],
        'ticket_medio_data': [
            {
                'tipo': 'Activos',
                'ticket': float(ticket_activo),
                'pedidos': total_pedidos_activos,
            },
            {
                'tipo': 'Inactivos',
                'ticket': float(ticket_inactivo),
                'pedidos': total_pedidos_inactivos,
            },
        ],
        'tendencia_mensual': tendencia_mensual,
        'clientes_riesgo_lista': clientes_riesgo_lista,
        'tarjetas_destacadas': tarjetas_destacadas,
        'bonos_pendientes_lista': bonos_pendientes_lista,
    }


def _plan_por_precio_cup(precio_cup):
    if precio_cup < 5000:
        return 'Base'
    if precio_cup <= 8000:
        return 'Medio'
    return 'Premium'


def _es_concepto_produccion(texto):
    texto = str(texto or '').lower()
    return any(clave in texto for clave in CONCEPTOS_PRODUCCION_GASTO)


def _tipo_gasto(movimiento):
    texto = f'{movimiento.categoria} {movimiento.concepto}'.lower()
    fijos = (
        'alquiler',
        'renta',
        'internet',
        'luz',
        'electricidad',
        'telefono',
        'teléfono',
        'nomina',
        'nómina',
        'salario',
        'seguro',
        'software',
        'suscripcion',
        'suscripción',
        'agua',
    )
    variables = (
        'humidificador',
        'insumo',
        'mensajeria',
        'mensajería',
        'envio',
        'envío',
        'comision',
        'comisión',
        *CONCEPTOS_PRODUCCION_GASTO,
    )
    if any(clave in texto for clave in fijos):
        return 'Fijo'
    if any(clave in texto for clave in variables):
        return 'Variable'
    if movimiento.categoria == 'PAGO_NOMINA':
        return 'Fijo'
    if movimiento.categoria in ('MENSAJERIA', 'PAGO_PROVEEDOR', 'COMPRA_MATERIAL'):
        return 'Variable'
    return 'Fijo'


def _monto_en_cup(movimiento, tasa):
    monto = Decimal(str(movimiento.monto or 0))
    if movimiento.moneda == 'CUP':
        return monto
    return monto * tasa


def _grupo_rentabilidad_ia():
    return {
        'pedidos': 0,
        'unidades': 0,
        'ingreso_total': Decimal('0'),
        'descuento_total': Decimal('0'),
        'costo_total': Decimal('0'),
        'ganancia_total': Decimal('0'),
    }


def _sumar_grupo_rentabilidad_ia(grupo, cantidad, ingreso, descuento, costo, ganancia):
    grupo['pedidos'] += 1
    grupo['unidades'] += int(cantidad or 0)
    grupo['ingreso_total'] += ingreso
    grupo['descuento_total'] += descuento
    grupo['costo_total'] += costo
    grupo['ganancia_total'] += ganancia


def _serializar_grupos_rentabilidad_ia(grupos, clave, por_ganancia=False):
    filas = []
    for nombre, grupo in grupos.items():
        filas.append({
            clave: nombre,
            'pedidos': grupo['pedidos'],
            'unidades': grupo['unidades'],
            'ingreso_total': float(grupo['ingreso_total']),
            'descuento_total': float(grupo['descuento_total']),
            'costo_total': float(grupo['costo_total']),
            'ganancia_total': float(grupo['ganancia_total']),
            'margen_%': (
                round(float(grupo['ganancia_total'] / grupo['ingreso_total'] * 100), 2)
                if grupo['ingreso_total']
                else 0.0
            ),
        })
    if por_ganancia:
        filas.sort(key=lambda fila: fila['ganancia_total'], reverse=True)
    else:
        filas.sort(key=lambda fila: fila[clave])
    return filas


def _serializar_grupos_gastos_ia(grupos, clave):
    filas = [
        {
            clave: nombre,
            'movimientos': grupo['movimientos'],
            'monto_cup': float(grupo['monto_cup']),
        }
        for nombre, grupo in grupos.items()
    ]
    filas.sort(key=lambda fila: fila['monto_cup'], reverse=True)
    return filas


def _limitar_top_ia(filas, clave, etiqueta='Otros'):
    if len(filas) <= LIMITE_TOP_IA:
        return filas
    campos = [
        campo
        for campo in (
            'pedidos',
            'unidades',
            'ingreso_total',
            'descuento_total',
            'costo_total',
            'ganancia_total',
        )
        if campo in filas[0]
    ]
    otros = {clave: etiqueta}
    otros.update({campo: 0 for campo in campos})
    for fila in filas[LIMITE_TOP_IA:]:
        for campo in campos:
            otros[campo] += fila[campo]
    if otros.get('ingreso_total'):
        otros['margen_%'] = round(
            otros['ganancia_total'] / otros['ingreso_total'] * 100,
            2,
        )
    elif 'margen_%' in filas[0]:
        otros['margen_%'] = 0.0
    return filas[:LIMITE_TOP_IA] + [otros]


def exportar_rentabilidad_para_ia(desde=None, hasta=None, incluir_historial=False):
    parametros = _parametros_para_costeador()
    tasa, _ = tasa_cambio()
    if not incluir_historial:
        desde = desde or FECHA_CORTE_FINANCIERO

    pedidos_qs = (
        Pedido.objects.filter(
            cliente__isnull=False,
            es_historico=False,
            fecha_pedido__date__gte=desde,
        )
        .exclude(estado__nombre__in=['Cancelado', 'Borrador'])
        .select_related('cliente', 'libro', 'estado')
        .order_by('fecha_pedido')
    )
    if hasta:
        pedidos_qs = pedidos_qs.filter(fecha_pedido__date__lte=hasta)
    pedidos = list(pedidos_qs)

    costos_pedidos = {}
    grupos_plan = {}
    ingresos_entregados = Decimal('0')
    costos_entregados = Decimal('0')
    for pedido in pedidos:
        ingreso = Decimal(str(pedido.precio_venta or 0))
        descuento = Decimal(str(pedido.descuento_aplicado or 0))
        costo = Decimal(
            str(
                CosteadorPedido(
                    pedido, tasa_cambio=tasa, parametros=parametros
                ).calcular()['costo_total']
            )
        )
        costos_pedidos[pedido.id] = costo
        precio_base = (
            Decimal(str(pedido.libro.precio_cup_referencia or 0))
            if pedido.libro_id and pedido.libro.precio_cup_referencia
            else ingreso
        )
        plan = _plan_por_precio_cup(precio_base)
        grupo = grupos_plan.setdefault(plan, _grupo_rentabilidad_ia())
        _sumar_grupo_rentabilidad_ia(
            grupo, pedido.cantidad, ingreso, descuento, costo, ingreso - costo
        )
        if pedido.estado_id and pedido.estado.nombre == 'Entregado':
            ingresos_entregados += ingreso
            costos_entregados += costo

    rentabilidad_por_plan = []
    for plan in ('Base', 'Medio', 'Premium'):
        grupo = grupos_plan.get(plan, _grupo_rentabilidad_ia())
        ingreso_plan = Decimal(str(grupo['ingreso_total']))
        ganancia_plan = Decimal(str(grupo['ganancia_total']))
        rentabilidad_por_plan.append({
            'plan': plan,
            'pedidos': int(grupo['pedidos']),
            'margen': round(
                float(ganancia_plan / ingreso_plan * 100)
                if ingreso_plan > 0
                else 0.0,
                2,
            ),
        })

    margen_por_pedido_entregado = (
        (ingresos_entregados - costos_entregados) / ingresos_entregados * 100
        if ingresos_entregados > 0
        else Decimal('0')
    )

    movimientos = movimientos_financieros(
        desde, hasta, None, incluir_historial=incluir_historial
    )
    gastos_qs = (
        movimientos.filter(tipo='EGRESO')
        .exclude(
            Q_TRANSFERENCIA
            | Q(
                categoria__in=[
                    'RETIRO_UTILIDADES',
                    'COMPRA_ACTIVO',
                    CATEGORIA_VUELTO_CLIENTE,
                    'COMPRA_MATERIAL',
                ]
            )
        )
        .select_related('cliente', 'proveedor', 'pedido')
    )
    total_gastos_operativos = Decimal('0')
    for movimiento in gastos_qs:
        if _es_concepto_produccion(f'{movimiento.categoria} {movimiento.concepto}'):
            continue
        total_gastos_operativos += _monto_en_cup(movimiento, tasa)

    dashboard_kpis = dashboard_resumen(
        desde, hasta, incluir_historial=incluir_historial
    )['kpis']
    saldo_caja_cup = Decimal(str(dashboard_kpis.get('saldo_caja_cup', 0) or 0))
    saldo_caja_usd = Decimal(str(dashboard_kpis.get('saldo_caja_usd', 0) or 0))
    saldo_caja_usd_equiv_cup = convertir_usd_a_cup(saldo_caja_usd, tasa)
    total_disponible_cup = saldo_caja_cup + saldo_caja_usd_equiv_cup
    reserva_divisa_porcentaje = (
        saldo_caja_usd_equiv_cup / total_disponible_cup * 100
        if total_disponible_cup > 0
        else Decimal('0')
    )
    pasivos = pasivos_operativos()
    deuda_clientes = Decimal(str(dashboard_kpis.get('deuda_clientes', 0) or 0))
    flujo_caja_neto = Decimal(str(dashboard_kpis.get('flujo_caja_neto', 0) or 0))
    utilidad_neta = (
        ingresos_entregados - costos_entregados - total_gastos_operativos
    )

    resumen_financiero = {
        'ingresos_devengados': float(ingresos_entregados),
        'gastos_operativos': float(total_gastos_operativos),
        'utilidad_neta': float(utilidad_neta),
        'margen_por_pedido_entregado': round(float(margen_por_pedido_entregado), 2),
        'flujo_caja_neto': float(flujo_caja_neto),
        'saldo_caja_cup': float(saldo_caja_cup),
        'saldo_caja_usd': float(saldo_caja_usd),
        'saldo_caja_usd_equiv_cup': float(saldo_caja_usd_equiv_cup),
        'total_disponible_cup': float(total_disponible_cup),
        'reserva_divisa_porcentaje': round(float(reserva_divisa_porcentaje), 2),
        'anticipos_pasivos': float(pasivos['anticipos']),
        'deuda_clientes': float(deuda_clientes),
        'dinero_proyectado': float(dashboard_kpis.get('dinero_proyectado', 0) or 0),
    }

    produccion = dashboard_produccion(desde, hasta)
    produccion_kpis = produccion.get('kpis', {})
    metricas_produccion = {
        'lead_time_promedio_dias': float(produccion_kpis.get('lead_time_dias') or 0),
        'pedidos_estancados': [
            item.get('id')
            for item in produccion.get('pedidos_estancados_data', [])
        ],
        'capacidad_semanal': float(produccion_kpis.get('capacidad_semanal') or 0),
        'tiempos_por_etapa': {
            item.get('estado'): round(float(item.get('promedio_horas') or 0) / 24, 2)
            for item in produccion.get('tiempos_por_estado', [])
        },
    }

    activos_qs = (
        pedidos_activos()
        .annotate(fecha_ultimo_estado=Max('historial__fecha'))
        .select_related('cliente', 'estado', 'libro')
        .order_by('fecha_pedido')
    )
    hoy = timezone.localdate()
    pedidos_activos_data = []
    for pedido in activos_qs:
        costo = costos_pedidos.get(pedido.id)
        if costo is None:
            costo = Decimal(
                str(
                    CosteadorPedido(
                        pedido, tasa_cambio=tasa, parametros=parametros
                    ).calcular()['costo_total']
                )
            )
        anticipo = Decimal(str(pedido.anticipo_recibido or 0))
        saldo_pendiente = Decimal(str(pedido.saldo_pendiente or 0))
        fecha_estado = pedido.fecha_ultimo_estado or pedido.fecha_pedido
        dias_en_estado = (
            max(0, (hoy - timezone.localtime(fecha_estado).date()).days)
            if fecha_estado
            else 0
        )
        pedidos_activos_data.append({
            'pedido_id': pedido.id,
            'cliente': pedido.cliente.nombre if pedido.cliente_id else None,
            'estado_actual': pedido.estado.nombre if pedido.estado_id else None,
            'dias_en_estado': dias_en_estado,
            'anticipo_pagado': float(anticipo),
            'costo_produccion': float(costo),
            'saldo_pendiente': float(saldo_pendiente),
            'riesgo_anticipo': bool(costo > anticipo),
        })

    historico_qs = (
        Pedido.objects.filter(cliente__isnull=False)
        .exclude(estado__nombre__in=['Cancelado', 'Borrador'])
    )
    if hasta:
        historico_qs = historico_qs.filter(fecha_pedido__date__lte=hasta)
    historico = list(
        historico_qs.values('cliente__nombre')
        .annotate(
            total_pedidos=Count('id'),
            ingreso_total=Sum('precio_venta'),
            ultima_compra=Max('fecha_pedido'),
        )
        .order_by('cliente__nombre')
    )
    clientes_en_riesgo = []
    for fila in historico:
        ultima = fila['ultima_compra']
        dias_sin_comprar = (
            max(0, (hoy - timezone.localtime(ultima).date()).days)
            if ultima
            else 0
        )
        if dias_sin_comprar > 90:
            clientes_en_riesgo.append({
                'nombre': fila['cliente__nombre'],
                'pedidos': int(fila['total_pedidos'] or 0),
                'ltv': float(fila['ingreso_total'] or 0),
                'dias_sin_comprar': dias_sin_comprar,
            })
    clientes_en_riesgo.sort(key=lambda item: item['dias_sin_comprar'], reverse=True)

    return {
        'meta': {
            'fecha_corte': (hasta or desde or FECHA_CORTE_FINANCIERO).isoformat(),
            'tasa_cambio_usd_cup': float(tasa),
            'moneda_base': 'CUP',
        },
        'resumen_financiero': resumen_financiero,
        'pedidos_activos': pedidos_activos_data,
        'metricas_produccion': metricas_produccion,
        'rentabilidad_por_plan': rentabilidad_por_plan,
        'clientes_en_riesgo': clientes_en_riesgo,
    }


def secciones_rentabilidad_ia(desde=None, hasta=None):
    """Secciones adicionales del export de IA enfocadas en rentabilidad.

    Calcula el margen real por pedido y por libro usando ``CosteadorPedido``
    con los parámetros y la tasa de cambio precargados (una sola consulta),
    y agrega nómina, servicios externos, mejores clientes, deudores, flujo por
    moneda y KPIs de fidelidad.
    """
    from empleados.models import PagoNomina
    from proveedores.models import Proveedor

    parametros = _parametros_para_costeador()
    tasa, _ = tasa_cambio()

    pedidos_qs = (
        Pedido.objects.filter(cliente__isnull=False)
        .exclude(estado__nombre__in=['Cancelado', 'Borrador'])
        .select_related('cliente', 'libro')
    )
    if desde:
        pedidos_qs = pedidos_qs.filter(fecha_pedido__date__gte=desde)
    if hasta:
        pedidos_qs = pedidos_qs.filter(fecha_pedido__date__lte=hasta)

    por_libro = {}
    grupos_rentabilidad = {
        'por_mes': {},
        'por_estado': {},
        'por_plan': {},
    }
    estados = dict(Estado.objects.values_list('id', 'nombre'))
    total_pedidos = 0
    for pedido in pedidos_qs.order_by('fecha_pedido'):
        descuento = Decimal(str(pedido.descuento_aplicado or 0))
        ingreso = Decimal(str(pedido.precio_venta or 0)) - descuento
        costo = Decimal(
            str(
                CosteadorPedido(
                    pedido, tasa_cambio=tasa, parametros=parametros
                ).calcular()['costo_total']
            )
        )
        ganancia = ingreso - costo
        titulo = pedido.libro.titulo if pedido.libro else 'Sin libro'
        mes = (
            pedido.fecha_pedido.strftime('%Y-%m')
            if pedido.fecha_pedido
            else 'sin_fecha'
        )
        estado = estados.get(pedido.estado_id, 'Sin estado')
        precio_libro = (
            Decimal(str(pedido.libro.precio_cup_referencia or 0))
            if pedido.libro_id
            else Decimal('0')
        )
        plan = _plan_por_precio_cup(precio_libro)
        for clave, nombre in (
            ('por_mes', mes),
            ('por_estado', estado),
            ('por_plan', plan),
        ):
            grupo = grupos_rentabilidad[clave].setdefault(
                nombre, _grupo_rentabilidad_ia()
            )
            _sumar_grupo_rentabilidad_ia(
                grupo, pedido.cantidad, ingreso, descuento, costo, ganancia
            )
        total_pedidos += 1

        libro_data = por_libro.setdefault(
            titulo,
            {
                'libro': titulo,
                'pedidos': 0,
                'ingreso_total': 0.0,
                'costo_total': 0.0,
                'ganancia_total': 0.0,
            },
        )
        libro_data['pedidos'] += 1
        libro_data['ingreso_total'] += float(ingreso)
        libro_data['costo_total'] += float(costo)
        libro_data['ganancia_total'] += float(ganancia)

    margenes_libro = []
    for data in por_libro.values():
        ingreso_total = data['ingreso_total']
        data['margen_%'] = (
            round(data['ganancia_total'] / ingreso_total * 100, 2)
            if ingreso_total
            else 0
        )
        margenes_libro.append(data)
    margenes_libro.sort(key=lambda item: item['ganancia_total'], reverse=True)
    margenes_libro = _limitar_top_ia(margenes_libro, 'libro', 'Otros libros')

    rentabilidad_agrupada = {
        'total_pedidos': total_pedidos,
        'por_mes': _serializar_grupos_rentabilidad_ia(
            grupos_rentabilidad['por_mes'], 'mes'
        ),
        'por_estado': _serializar_grupos_rentabilidad_ia(
            grupos_rentabilidad['por_estado'], 'estado', por_ganancia=True
        ),
        'por_plan': _serializar_grupos_rentabilidad_ia(
            grupos_rentabilidad['por_plan'], 'plan', por_ganancia=True
        ),
    }

    top_clientes = [
        {
            'cliente': fila['cliente__nombre'],
            'pedidos': fila['pedidos'],
            'ingreso': float(fila['ingreso'] or 0),
        }
        for fila in (
            pedidos_qs.values('cliente__nombre')
            .annotate(pedidos=Count('id'), ingreso=Sum('precio_venta'))
            .order_by('-ingreso')[:10]
        )
    ]

    deudores = [
        {
            'cliente': fila['cliente__nombre'],
            'pedidos_con_deuda': fila['pedidos_con_deuda'],
            'deuda': float(fila['deuda'] or 0),
        }
        for fila in (
            Pedido.objects.filter(cliente__isnull=False, saldo_pendiente__gt=0)
            .exclude(estado__nombre__in=ESTADOS_PEDIDO_INACTIVO)
            .values('cliente__nombre')
            .annotate(
                pedidos_con_deuda=Count('id'),
                deuda=Sum('saldo_pendiente'),
            )
            .order_by('-deuda')[:10]
        )
    ]

    nomina_qs = PagoNomina.objects.all()
    if desde:
        nomina_qs = nomina_qs.filter(fecha__gte=desde)
    if hasta:
        nomina_qs = nomina_qs.filter(fecha__lte=hasta)
    nomina = {
        'total_pagado': float(nomina_qs.aggregate(t=Sum('monto_pagado'))['t'] or 0),
        'por_tipo': {
            dict(PagoNomina.TIPO_PAGO).get(fila['tipo'], fila['tipo']): float(
                fila['total'] or 0
            )
            for fila in nomina_qs.values('tipo').annotate(total=Sum('monto_pagado'))
        },
        'por_moneda': {
            fila['moneda']: float(fila['total'] or 0)
            for fila in nomina_qs.values('moneda').annotate(total=Sum('monto_pagado'))
        },
    }

    servicios_qs = ServicioExterno.objects.select_related('proveedor')
    if desde:
        servicios_qs = servicios_qs.filter(fecha_solicitud__date__gte=desde)
    if hasta:
        servicios_qs = servicios_qs.filter(fecha_solicitud__date__lte=hasta)
    servicios = {
        'total': float(servicios_qs.aggregate(t=Sum('monto'))['t'] or 0),
        'por_estado': {
            dict(ServicioExterno.ESTADO_CHOICES).get(fila['estado'], fila['estado']): float(
                fila['total'] or 0
            )
            for fila in servicios_qs.values('estado').annotate(total=Sum('monto'))
        },
        'por_proveedor': [
            {
                'proveedor': fila['proveedor__nombre'],
                'tipo_proveedor': dict(Proveedor.TIPO_CHOICES).get(
                    fila['proveedor__tipo'], fila['proveedor__tipo']
                ),
                'tipo_servicio': dict(ServicioExterno.TIPO_CHOICES).get(
                    fila['tipo'], fila['tipo']
                ),
                'cantidad': fila['cantidad'],
                'monto': float(fila['monto'] or 0),
            }
            for fila in (
                servicios_qs.values('proveedor__nombre', 'proveedor__tipo', 'tipo')
                .annotate(cantidad=Count('id'), monto=Sum('monto'))
                .order_by('-monto')
            )
        ],
    }

    consumo_cup = (
        consumos_inventario(desde, hasta).aggregate(t=Sum('costo_total'))['t']
        or Decimal('0')
    )
    flujo_monedas = resumen_monedas(desde, hasta, consumo_cup=consumo_cup)

    fidelidad = dashboard_fidelidad(desde, hasta)['kpis']

    return {
        'rentabilidad_agrupada': rentabilidad_agrupada,
        'margenes_por_libro': margenes_libro,
        'top_clientes': top_clientes,
        'deudores': deudores,
        'nomina': nomina,
        'servicios_externos': servicios,
        'flujo_por_moneda': flujo_monedas,
        'fidelidad': fidelidad,
    }


class ServicioUtilidadRetirable:
    CLAVE_RESERVA = 'porcentaje_reserva_seguridad'
    CLAVE_GASTO_FIJO = 'gasto_operativo_fijo_mensual'
    CLAVES_PARTICIPACION = ('participacion_dueno_1', 'participacion_dueno_2')

    @classmethod
    def _decimal(cls, valor, default=Decimal('0')):
        if valor in (None, ''):
            return default
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return default

    @classmethod
    def _cup(cls, monto, moneda, tasa):
        monto = cls._decimal(monto)
        return monto * cls._decimal(tasa, Decimal('1')) if moneda == 'USD' else monto

    @classmethod
    def _float(cls, valor):
        return float(
            cls._decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        )

    @classmethod
    def _parametro(cls, clave, default):
        from core.models import Parametro
        return cls._decimal(Parametro.get(clave, default), default)

    @classmethod
    def propietarios(cls):
        return list(
            Empleado.objects.filter(activo=True, cargo='GERENTE').order_by('id')
        )

    @classmethod
    def participaciones(cls, disponible):
        propietarios = cls.propietarios()
        resultado = []
        total = Decimal('0')
        for indice, propietario in enumerate(propietarios):
            if indice < len(cls.CLAVES_PARTICIPACION):
                porcentaje = cls._parametro(
                    cls.CLAVES_PARTICIPACION[indice], Decimal('50')
                )
            else:
                porcentaje = Decimal('0')
            monto = (
                disponible * porcentaje / Decimal('100')
            ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            resultado.append({
                'id': propietario.id,
                'nombre': propietario.nombre,
                'porcentaje': cls._float(porcentaje),
                'monto_disponible': cls._float(monto),
            })
            total += porcentaje
        return {
            'propietarios': resultado,
            'total_porcentaje': cls._float(total),
            'valido': total == Decimal('100'),
        }

    @classmethod
    def _utilidad_acumulada(cls, desde, hasta, incluir_historial, tasa):
        inicio = parse_fecha(desde)
        fin = parse_fecha(hasta)
        if inicio and fin and inicio > fin:
            inicio, fin = fin, inicio
        if not incluir_historial:
            inicio = (
                max(FECHA_CORTE_FINANCIERO, inicio)
                if inicio
                else FECHA_CORTE_FINANCIERO
            )

        pedidos = Pedido.objects.filter(
            cliente__isnull=False,
            estado__nombre='Entregado',
            fecha_entrega_real__isnull=False,
        )
        if inicio:
            pedidos = pedidos.filter(fecha_entrega_real__date__gte=inicio)
        if fin:
            pedidos = pedidos.filter(fecha_entrega_real__date__lte=fin)

        parametros = _parametros_para_costeador()
        ingresos = Decimal('0')
        costos = Decimal('0')
        for pedido in pedidos.select_related('libro', 'estado'):
            ingreso = (
                cls._decimal(pedido.precio_venta)
                - cls._decimal(pedido.descuento_aplicado)
                - cls._decimal(pedido.bono_fidelidad_aplicado)
            )
            costo = cls._decimal(
                CosteadorPedido(
                    pedido, tasa_cambio=tasa, parametros=parametros
                ).calcular()['costo_total']
            )
            ingresos += ingreso
            costos += costo

        gastos = Decimal('0')
        egresos = (
            movimientos_caja(inicio, fin)
            .filter(tipo='EGRESO')
            .exclude(Q_NO_GASTO_OPERATIVO)
        )
        for movimiento in egresos:
            gastos += cls._cup(movimiento.monto, movimiento.moneda, tasa)

        return ingresos, costos, gastos

    @classmethod
    def _distribuciones(cls, desde, hasta, incluir_historial):
        inicio = parse_fecha(desde)
        fin = parse_fecha(hasta)
        if inicio and fin and inicio > fin:
            inicio, fin = fin, inicio
        if not incluir_historial:
            inicio = (
                max(FECHA_CORTE_FINANCIERO, inicio)
                if inicio
                else FECHA_CORTE_FINANCIERO
            )

        total = Decimal('0')
        retiros = RetiroUtilidad.objects.all()
        if inicio:
            retiros = retiros.filter(fecha__date__gte=inicio)
        if fin:
            retiros = retiros.filter(fecha__date__lte=fin)
        for retiro in retiros:
            total += cls._decimal(retiro.monto_cup_equivalente)

        pagos = PagoNomina.objects.filter(tipo='UTILIDADES')
        if inicio:
            pagos = pagos.filter(fecha__gte=inicio)
        if fin:
            pagos = pagos.filter(fecha__lte=fin)
        for pago in pagos:
            total += cls._cup(
                pago.monto_pagado,
                pago.moneda,
                cls._decimal(pago.tasa_aplicada, Decimal('1')) or Decimal('1'),
            )
        return total

    @classmethod
    def calcular(cls, desde=None, hasta=None, incluir_historial=False):
        tasa, _ = tasa_cambio()
        monedas = resumen_monedas(
            desde, hasta, incluir_historial=incluir_historial
        )
        liquidez_real, _ = liquidez_real_data(monedas, tasa)
        saldo_cup = cls._decimal(liquidez_real['saldo_cup'])
        saldo_usd = cls._decimal(liquidez_real['saldo_usd'])
        efectivo_cup = cls._decimal(liquidez_real['total_cup'])

        deudas = cls._decimal(deuda_proveedores_detalle()['servicios_impagos'])
        hoy = timezone.localdate()
        inicio_mes = hoy.replace(day=1)
        salarios_brutos = sum(
            (cls._decimal(empleado.salario_base) for empleado in Empleado.objects.filter(activo=True)),
            Decimal('0'),
        )
        salarios_pagados = Decimal('0')
        for pago in PagoNomina.objects.filter(
            tipo='SALARIO', fecha__gte=inicio_mes, fecha__lte=hoy
        ):
            salarios_pagados += cls._cup(
                pago.monto_pagado,
                pago.moneda,
                cls._decimal(pago.tasa_aplicada, Decimal('1')) or Decimal('1'),
            )
        salarios_pendientes = max(Decimal('0'), salarios_brutos - salarios_pagados)
        gasto_fijo = cls._parametro(cls.CLAVE_GASTO_FIJO, Decimal('0'))
        obligaciones = deudas + salarios_pendientes + gasto_fijo

        reserva_porcentaje = cls._parametro(cls.CLAVE_RESERVA, Decimal('50'))
        reserva = obligaciones * reserva_porcentaje / Decimal('100')
        obligaciones_ajustadas = obligaciones + reserva

        ingresos, costos, gastos = cls._utilidad_acumulada(
            desde, hasta, incluir_historial, tasa
        )
        distribuciones = cls._distribuciones(desde, hasta, incluir_historial)
        utilidad_acumulada = ingresos - costos - gastos - distribuciones
        utilidad_retirable = max(
            Decimal('0'),
            min(efectivo_cup - obligaciones_ajustadas, utilidad_acumulada),
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        return {
            'utilidad_retirable': cls._float(utilidad_retirable),
            'efectivo': {
                'saldo_cup': cls._float(saldo_cup),
                'saldo_usd': cls._float(saldo_usd),
                'tasa_cambio': float(tasa),
                'total_cup': cls._float(efectivo_cup),
            },
            'obligaciones': {
                'deuda_proveedores': cls._float(deudas),
                'salarios_brutos': cls._float(salarios_brutos),
                'salarios_pagados': cls._float(salarios_pagados),
                'salarios_pendientes': cls._float(salarios_pendientes),
                'gasto_fijo_mensual': cls._float(gasto_fijo),
                'total': cls._float(obligaciones),
                'reserva_porcentaje': cls._float(reserva_porcentaje),
                'reserva': cls._float(reserva),
                'total_con_reserva': cls._float(obligaciones_ajustadas),
            },
            'utilidad_acumulada': {
                'ingresos': cls._float(ingresos),
                'costos_produccion': cls._float(costos),
                'gastos_operativos': cls._float(gastos),
                'distribuciones': cls._float(distribuciones),
                'total': cls._float(utilidad_acumulada),
            },
            'participaciones': cls.participaciones(utilidad_retirable),
        }

    @classmethod
    @transaction.atomic
    def registrar(
        cls,
        propietario_id,
        importe,
        moneda='CUP',
        metodo='EFECTIVO',
        observaciones='',
        tasa_cambio_aplicada=None,
    ):
        from core.models import Parametro
        from finanzas.services import ServicioFinanzas

        bloqueo = Parametro.objects.select_for_update().filter(
            clave=cls.CLAVE_RESERVA
        ).first()
        if bloqueo is None:
            raise ValueError('Falta el parámetro de reserva de seguridad.')
        MovimientoCaja.objects.select_for_update().filter(
            moneda__in=['CUP', 'USD']
        ).count()

        propietario = Empleado.objects.select_for_update().filter(
            pk=propietario_id, activo=True, cargo='GERENTE'
        ).first()
        if propietario is None:
            raise ValueError('El propietario no existe o no está activo.')

        monto, monto_cup, moneda, tasa_pago = ServicioFinanzas.normalizar_pago(
            importe, moneda, tasa_cambio_aplicada
        )
        calculo = cls.calcular(incluir_historial=True)
        participacion = next(
            (
                fila
                for fila in calculo['participaciones']['propietarios']
                if fila['id'] == propietario.id
            ),
            None,
        )
        if participacion is None:
            raise ValueError('El propietario no tiene participación configurada.')
        disponible = cls._decimal(participacion['monto_disponible'])
        if monto_cup > disponible:
            raise ValueError(
                'El retiro supera la utilidad disponible de '
                f'{propietario.nombre}: {disponible} CUP.'
            )

        retiro = RetiroUtilidad.objects.create(
            fecha=timezone.now(),
            propietario=propietario,
            importe=monto,
            moneda=moneda,
            tasa_cambio=tasa_pago or Decimal('1'),
            monto_cup_equivalente=monto_cup,
            metodo=metodo,
            observaciones=observaciones or '',
        )
        MovimientoCaja.objects.create(
            tipo='EGRESO',
            categoria='RETIRO_UTILIDADES',
            monto=monto,
            moneda=moneda,
            metodo=metodo,
            concepto=f'Retiro de utilidades - {propietario.nombre}',
        )
        return retiro


def dashboard_distribucion_utilidades(desde=None, hasta=None, incluir_historial=False):
    calculo = ServicioUtilidadRetirable.calcular(desde, hasta, incluir_historial)
    inicio = parse_fecha(desde)
    fin = parse_fecha(hasta)

    retiros = RetiroUtilidad.objects.select_related('propietario')
    if inicio:
        retiros = retiros.filter(fecha__date__gte=inicio)
    if fin:
        retiros = retiros.filter(fecha__date__lte=fin)

    historial = []
    for retiro in retiros:
        historial.append({
            'id': retiro.id,
            'origen': 'RetiroUtilidad',
            'fecha': retiro.fecha.isoformat(),
            'propietario_id': retiro.propietario_id,
            'propietario': retiro.propietario.nombre,
            'importe': ServicioUtilidadRetirable._float(retiro.importe),
            'moneda': retiro.moneda,
            'tasa_cambio': float(retiro.tasa_cambio),
            'monto_cup_equivalente': ServicioUtilidadRetirable._float(
                retiro.monto_cup_equivalente
            ),
            'metodo': retiro.metodo,
            'observaciones': retiro.observaciones,
        })

    pagos = PagoNomina.objects.filter(tipo='UTILIDADES')
    if inicio:
        pagos = pagos.filter(fecha__gte=inicio)
    if fin:
        pagos = pagos.filter(fecha__lte=fin)
    for pago in pagos.select_related('empleado'):
        tasa_pago = (
            ServicioUtilidadRetirable._decimal(pago.tasa_aplicada, Decimal('1'))
            or Decimal('1')
        )
        historial.append({
            'id': pago.id,
            'origen': 'PagoNomina',
            'fecha': pago.fecha.isoformat(),
            'propietario_id': pago.empleado_id,
            'propietario': pago.empleado.nombre,
            'importe': ServicioUtilidadRetirable._float(pago.monto_pagado),
            'moneda': pago.moneda,
            'tasa_cambio': float(tasa_pago),
            'monto_cup_equivalente': ServicioUtilidadRetirable._float(
                ServicioUtilidadRetirable._cup(pago.monto_pagado, pago.moneda, tasa_pago)
            ),
            'metodo': 'EFECTIVO',
            'observaciones': pago.notas,
        })

    historial.sort(key=lambda fila: fila['fecha'], reverse=True)
    total_retirado = sum(
        (ServicioUtilidadRetirable._decimal(fila['monto_cup_equivalente']) for fila in historial),
        Decimal('0'),
    )

    return {
        'kpis': {
            'utilidad_retirable': calculo['utilidad_retirable'],
            'efectivo_cup': calculo['efectivo']['total_cup'],
            'obligaciones_cup': calculo['obligaciones']['total_con_reserva'],
            'salarios_pendientes_cup': calculo['obligaciones']['salarios_pendientes'],
            'reserva_cup': calculo['obligaciones']['reserva'],
            'utilidad_acumulada_cup': calculo['utilidad_acumulada']['total'],
            'total_retirado_cup': ServicioUtilidadRetirable._float(total_retirado),
        },
        'desglose': calculo,
        'participaciones': calculo['participaciones'],
        'historial': historial,
        'parametros': {
            'porcentaje_reserva_seguridad': calculo['obligaciones']['reserva_porcentaje'],
            'gasto_operativo_fijo_mensual': calculo['obligaciones']['gasto_fijo_mensual'],
            'tasa_cambio': calculo['efectivo']['tasa_cambio'],
            'participacion_dueno_1': ServicioUtilidadRetirable._float(
                ServicioUtilidadRetirable._parametro(
                    ServicioUtilidadRetirable.CLAVES_PARTICIPACION[0], Decimal('50')
                )
            ),
            'participacion_dueno_2': ServicioUtilidadRetirable._float(
                ServicioUtilidadRetirable._parametro(
                    ServicioUtilidadRetirable.CLAVES_PARTICIPACION[1], Decimal('50')
                )
            ),
        },
    }




def _indicador_control_financiero(valor, formula, desglose, estado='OK', notas=None):
    return {
        'valor': valor,
        'formula_explicada': formula,
        'desglose': desglose,
        'estado': estado,
        'notas': notas or [],
    }


def _decimal(valor, default=Decimal('0')):
    if valor in (None, ''):
        return default
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return default


def dashboard_control_financiero(desde=None, hasta=None, incluir_historial=False):
    """Bloque Liquidez + Rentabilidad para pestaña Control Financiero.
    Reglas: anticipos no son ventas; compras inventario no son consumo hasta
    SALIDA; servicios se reconocen al RECIBIR/PAGAR (no al solicitar); retiros
    del propietario no son gasto operativo; estimaciones se marcan.
    """
    from core.models import Parametro
    from finanzas.services import ServicioFinanzas

    hoy = timezone.localdate()
    if desde is None and hasta is None and not incluir_historial:
        desde, hasta = rango_mensual_actual()
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde

    tasa, advertencia_tasa = tasa_cambio()

    # ---------------- LIQUIDEZ ----------------
    saldo_cup = Decimal(str(ServicioFinanzas.saldo_caja('CUP')))
    saldo_usd = Decimal(str(ServicioFinanzas.saldo_caja('USD')))
    saldo_usd_equiv_cup = convertir_usd_a_cup(saldo_usd, tasa)
    saldo_disponible_total = saldo_cup + saldo_usd_equiv_cup
    reserva_divisa_pct = (
        (saldo_usd_equiv_cup / saldo_disponible_total * Decimal('100'))
        if saldo_disponible_total > 0 else Decimal('0')
    )

    # Anticipos = pasivo: saldo_pendiente de pedidos NO entregados/no finales? spec: "Suma de anticipo_recibido de pedidos NO entregados"
    pedidos_no_entregados = (
        Pedido.objects.filter(cliente__isnull=False)
        .exclude(estado__nombre='Entregado')
        .exclude(estado__nombre='Cancelado')
    )
    anticipos_qs = pedidos_no_entregados.filter(anticipo_recibido__gt=0)
    dinero_comprometido = anticipos_qs.aggregate(t=Sum('anticipo_recibido'))['t'] or Decimal('0')
    anticipos_desglose = []
    for p in anticipos_qs.select_related('cliente', 'estado', 'libro').order_by('-fecha_pedido')[:200]:
        anticipos_desglose.append({
            'pedido_id': p.id,
            'referencia': p.referencia_externa or f'#{p.id}',
            'cliente': p.cliente.nombre if p.cliente_id else '',
            'estado': p.estado.nombre if p.estado_id else '',
            'anticipo_recibido': float(p.anticipo_recibido or 0),
            'precio_venta': float(p.precio_venta or 0),
            'fecha_pedido': timezone.localtime(p.fecha_pedido).date().isoformat() if p.fecha_pedido else None,
        })

    # Proyección flujo caja (reutiliza función existente)
    proyeccion = proyeccion_flujo_caja_4_semanas(desde, hasta, incluir_historial=incluir_historial)
    kpis_proy = proyeccion.get('kpis', {})
    saldo_minimo_proyectado = Decimal(str(kpis_proy.get('saldo_minimo_cup', 0) or 0))
    semanas = proyeccion.get('semanas', [])
    origen_gastos_fijos = proyeccion.get('meta', {}).get('origen_gastos_fijos', 'gasto_operativo_fijo_mensual')
    # Gastos fijos del mes (para semáforo). Usamos el parámetro/config real.
    gasto_fijo_mensual = _decimal(Parametro.get('gasto_operativo_fijo_mensual', Decimal('0')))
    if gasto_fijo_mensual <= 0:
        # fallback: promedio últimos 30 días de GASTO_OPERATIVO (mismo criterio que proyección)
        fecha_historica = hoy - timedelta(days=30)
        movs_gf = MovimientoCaja.objects.filter(
            tipo='EGRESO', categoria='GASTO_OPERATIVO',
            fecha__date__gt=fecha_historica, fecha__date__lte=hoy,
        )
        total_gf = Decimal('0')
        for m in movs_gf:
            total_gf += (Decimal(str(m.monto or 0)) * tasa) if m.moneda == 'USD' else Decimal(str(m.monto or 0))
        gasto_fijo_mensual = total_gf
        origen_gastos_fijos = 'promedio_30_dias_gasto_operativo'

    if saldo_minimo_proyectado < 0:
        alerta_liquidez = 'ROJO'
        alerta_msg = 'El saldo mínimo proyectado cae por debajo de 0.'
    elif saldo_minimo_proyectado < gasto_fijo_mensual:
        alerta_liquidez = 'AMARILLO'
        alerta_msg = 'El saldo mínimo proyectado no cubre los gastos fijos del mes.'
    else:
        alerta_liquidez = 'VERDE'
        alerta_msg = 'El saldo mínimo proyectado cubre los gastos fijos del mes.'

    liquidez = {
        'saldo_disponible_total': _indicador_control_financiero(
            {
                'total_cup': float(saldo_disponible_total.quantize(Decimal('0.01'))),
                'saldo_cup': float(saldo_cup.quantize(Decimal('0.01'))),
                'saldo_usd': float(saldo_usd.quantize(Decimal('0.01'))),
                'saldo_usd_equiv_cup': float(saldo_usd_equiv_cup.quantize(Decimal('0.01'))),
                'tasa_cambio': float(tasa),
            },
            'Saldo Disponible Total = saldo_caja(CUP) + (saldo_caja(USD) * tasa_cambio)',
            [
                {'concepto': 'Saldo caja CUP', 'monto_cup': float(saldo_cup.quantize(Decimal('0.01')))},
                {'concepto': 'Saldo caja USD', 'monto_usd': float(saldo_usd.quantize(Decimal('0.01'))), 'tasa': float(tasa), 'equivalente_cup': float(saldo_usd_equiv_cup.quantize(Decimal('0.01')))},
            ],
            'ESTIMADO' if advertencia_tasa else 'OK',
            ['Tasa de cambio por defecto (1:1); configura Tasa_cambio.'] if advertencia_tasa else [],
        ),
        'reserva_divisa': _indicador_control_financiero(
            {
                'porcentaje': float(reserva_divisa_pct.quantize(Decimal('0.01'))),
                'saldo_usd_equiv_cup': float(saldo_usd_equiv_cup.quantize(Decimal('0.01'))),
                'saldo_disponible_total_cup': float(saldo_disponible_total.quantize(Decimal('0.01'))),
            },
            'Reserva en Divisa (%) = (saldo_caja(USD) * tasa) / Saldo Disponible Total * 100',
            [
                {'concepto': 'USD en caja (equiv. CUP)', 'monto_cup': float(saldo_usd_equiv_cup.quantize(Decimal('0.01')))},
                {'concepto': 'Saldo disponible total (CUP)', 'monto_cup': float(saldo_disponible_total.quantize(Decimal('0.01')))},
            ],
            'ESTIMADO' if advertencia_tasa else 'OK',
            ['Tasa de cambio por defecto (1:1); configura Tasa_cambio.'] if advertencia_tasa else [],
        ),
        'flujo_caja_proyectado': _indicador_control_financiero(
            {
                'saldo_minimo_proyectado_cup': float(saldo_minimo_proyectado.quantize(Decimal('0.01'))),
                'semanas': semanas,
                'saldo_inicial_cup': kpis_proy.get('saldo_inicial_cup', 0),
            },
            'Flujo proyectado (4 semanas) = saldo inicial + entradas proyectadas - salidas proyectadas por semana (reutiliza proyección existente).',
            semanas,
            'ESTIMADO',
            ['Proyección basada en pedidos activos/servicios/materiales y parámetros; no es resultado contable definitivo.'],
        ),
        'alerta_liquidez': _indicador_control_financiero(
            {
                'nivel': alerta_liquidez,
                'mensaje': alerta_msg,
                'saldo_minimo_proyectado_cup': float(saldo_minimo_proyectado.quantize(Decimal('0.01'))),
                'gastos_fijos_mes_cup': float(gasto_fijo_mensual.quantize(Decimal('0.01'))),
                'origen_gastos_fijos': origen_gastos_fijos,
            },
            "Alerta = ROJO si saldo_minimo_proyectado < 0; AMARILLO si < gastos_fijos_mes; VERDE si >= gastos_fijos_mes.",
            [
                {'concepto': 'Saldo mínimo proyectado (CUP)', 'monto_cup': float(saldo_minimo_proyectado.quantize(Decimal('0.01')))},
                {'concepto': 'Gastos fijos del mes (CUP)', 'monto_cup': float(gasto_fijo_mensual.quantize(Decimal('0.01'))), 'origen': origen_gastos_fijos},
            ],
            'ESTIMADO',
            ['Depende de proyección y del parámetro/promedio de gastos fijos.'],
        ),
        'dinero_comprometido_anticipos': _indicador_control_financiero(
            {
                'total_cup': float(Decimal(str(dinero_comprometido)).quantize(Decimal('0.01'))),
                'cantidad_pedidos': anticipos_qs.count(),
            },
            'Dinero comprometido (anticipos) = SUM(anticipo_recibido) de pedidos NO entregados (pasivo).',
            anticipos_desglose,
            'OK',
            ['Pasivo: no es venta reconocida hasta la entrega.'],
        ),
    }

    # ---------------- RENTABILIDAD (DEVENGADO) ----------------
    # Ingresos reconocidos: pedidos Entregado del período por fecha_entrega_real
    pedidos_entregados = Pedido.objects.filter(
        cliente__isnull=False,
        estado__nombre='Entregado',
    )
    if desde:
        pedidos_entregados = pedidos_entregados.filter(fecha_entrega_real__date__gte=desde)
    if hasta:
        pedidos_entregados = pedidos_entregados.filter(fecha_entrega_real__date__lte=hasta)
    pedidos_entregados = pedidos_entregados.select_related('cliente', 'libro', 'estado')
    pedidos_entregados_ids = list(pedidos_entregados.values_list('id', flat=True))

    ingresos_reconocidos = pedidos_entregados.aggregate(t=Sum('precio_venta'))['t'] or Decimal('0')
    ingresos_desglose = []
    for p in pedidos_entregados.order_by('-fecha_entrega_real', '-id')[:300]:
        ingresos_desglose.append({
            'pedido_id': p.id,
            'referencia': p.referencia_externa or f'#{p.id}',
            'cliente': p.cliente.nombre if p.cliente_id else '',
            'libro': p.libro.titulo if p.libro_id else '',
            'fecha_entrega_real': timezone.localtime(p.fecha_entrega_real).date().isoformat() if p.fecha_entrega_real else None,
            'precio_venta': float(p.precio_venta or 0),
        })

    # COGS inventario: SALIDAS reales asociadas a esos pedidos entregados
    salidas = MovimientoInventario.objects.filter(
        tipo='SALIDA', pedido_id__in=pedidos_entregados_ids
    ).select_related('material', 'pedido', 'pedido__cliente')
    cogs_inventario = salidas.aggregate(t=Sum('costo_total'))['t'] or Decimal('0')
    cogs_inv_desglose = []
    incompleto_cogs = False
    for s in salidas.order_by('-fecha')[:300]:
        costo = s.costo_total
        if costo is None:
            incompleto_cogs = True
        cogs_inv_desglose.append({
            'movimiento_id': s.id,
            'fecha': timezone.localtime(s.fecha).date().isoformat() if s.fecha else None,
            'material': s.material.nombre if s.material_id else '',
            'cantidad': float(s.cantidad or 0),
            'costo_total': float(costo or 0),
            'pedido_id': s.pedido_id,
            'pedido_referencia': (s.pedido.referencia_externa or f'#{s.pedido_id}') if s.pedido_id else '',
        })

    # COGS servicios externos: RECIBIDO o PAGADO de esos pedidos entregados
    servicios_cogs = ServicioExterno.objects.filter(
        pedido_id__in=pedidos_entregados_ids,
        estado__in=['RECIBIDO', 'PAGADO'],
    ).select_related('pedido', 'pedido__cliente', 'proveedor')
    cogs_servicios = servicios_cogs.aggregate(t=Sum('monto'))['t'] or Decimal('0')
    cogs_srv_desglose = []
    for sv in servicios_cogs.order_by('-fecha_solicitud')[:300]:
        cogs_srv_desglose.append({
            'servicio_id': sv.id,
            'tipo': sv.get_tipo_display(),
            'estado': sv.estado,
            'monto': float(sv.monto or 0),
            'pedido_id': sv.pedido_id,
            'pedido_referencia': (sv.pedido.referencia_externa or f'#{sv.pedido_id}') if sv.pedido_id else '',
            'proveedor': sv.proveedor.nombre if sv.proveedor_id else '',
            'fecha_recepcion': timezone.localtime(sv.fecha_recepcion).date().isoformat() if sv.fecha_recepcion else None,
        })
    # marca incompleto si hay servicios solicitados (no recibidos) de pedidos entregados
    servicios_pendientes = ServicioExterno.objects.filter(
        pedido_id__in=pedidos_entregados_ids, estado='SOLICITADO'
    ).count()
    if servicios_pendientes > 0:
        incompleto_cogs = True

    cogs_total = (Decimal(str(cogs_inventario)) + Decimal(str(cogs_servicios)))
    cogs_estado = 'INCOMPLETO' if incompleto_cogs else 'OK'
    cogs_notas = []
    if servicios_pendientes > 0:
        cogs_notas.append(f'Hay {servicios_pendientes} servicio(s) externo(s) aún SOLICITADO (no recibido) en pedidos entregados; costo no reconocido hasta recepción.')
    if not pedidos_entregados_ids:
        cogs_notas.append('No hay pedidos entregados en el período.')

    # Gastos operativos (generales) del período: MovimientoCaja GASTO_OPERATIVO, excluye no operativos/transferencias/retiros/compra material
    gastos_op_qs = MovimientoCaja.objects.filter(
        tipo='EGRESO', categoria='GASTO_OPERATIVO'
    )
    if desde:
        gastos_op_qs = gastos_op_qs.filter(fecha__date__gte=desde)
    if hasta:
        gastos_op_qs = gastos_op_qs.filter(fecha__date__lte=hasta)
    gastos_operativos = Decimal('0')
    gastos_op_desglose = []
    for m in gastos_op_qs.order_by('-fecha')[:300]:
        monto_cup = (Decimal(str(m.monto or 0)) * tasa) if m.moneda == 'USD' else Decimal(str(m.monto or 0))
        gastos_operativos += monto_cup
        gastos_op_desglose.append({
            'movimiento_id': m.id,
            'fecha': timezone.localtime(m.fecha).date().isoformat() if m.fecha else None,
            'concepto': m.concepto or '',
            'monto': float(m.monto or 0),
            'moneda': m.moneda,
            'monto_cup': float(monto_cup.quantize(Decimal('0.01'))),
        })

    # Nómina devengada (fija) del período: suma salarios_base de empleados activos
    empleados_activos = list(Empleado.objects.filter(activo=True).order_by('nombre'))
    nomina_devengada = sum((Decimal(str(e.salario_base or 0)) for e in empleados_activos), Decimal('0'))
    nomina_desglose = [{
        'empleado_id': e.id, 'nombre': e.nombre, 'cargo': e.get_cargo_display(),
        'salario_base': float(e.salario_base or 0),
    } for e in empleados_activos]
    nomina_estado = 'OK' if empleados_activos else 'INCOMPLETO'
    nomina_notas = [] if empleados_activos else ['No hay empleados activos con salario configurado.']

    # Depreciación del período
    depreciacion = depreciacion_activos_periodo(desde, hasta)
    activos_dep = []
    for a in ActivoFijo.objects.filter(activo=True).order_by('nombre'):
        dep_m = a.depreciacion_mensual
        if dep_m > 0:
            activos_dep.append({
                'activo_id': a.id, 'nombre': a.nombre,
                'depreciacion_mensual': float(dep_m),
                'valor_compra': float(a.valor_compra or 0),
            })
    depreciacion_estado = 'OK' if activos_dep else 'OK'
    depreciacion_notas = ['Gasto contable (depreciación); no es salida de caja.']

    utilidad_operativa = (
        Decimal(str(ingresos_reconocidos)) - cogs_total - gastos_operativos - nomina_devengada - Decimal(str(depreciacion))
    )

    # Margen por pedido entregado (%) = (Ingresos - COGS) / Ingresos * 100
    margen_pedido = (
        ((Decimal(str(ingresos_reconocidos)) - cogs_total) / Decimal(str(ingresos_reconocidos)) * Decimal('100'))
        if Decimal(str(ingresos_reconocidos)) > 0 else None
    )
    margen_estado = 'INCOMPLETO' if (ingresos_reconocidos <= 0 or incompleto_cogs) else 'OK'
    margen_notas = []
    if ingresos_reconocidos <= 0:
        margen_notas.append('Sin ingresos reconocidos en el período; margen no calculable.')
    if incompleto_cogs:
        margen_notas.append('COGS incompleto; margen puede estar sobreestimado.')

    # Punto de equilibrio = Gastos Fijos Totales / Margen de Contribución
    # Margen de contribución (ratio) = (Ingresos - COGS) / Ingresos
    margen_contribucion_ratio = (
        ((Decimal(str(ingresos_reconocidos)) - cogs_total) / Decimal(str(ingresos_reconocidos)))
        if Decimal(str(ingresos_reconocidos)) > 0 else Decimal('0')
    )
    gastos_fijos_totales = gastos_operativos + nomina_devengada + Decimal(str(depreciacion))
    punto_equilibrio = (
        (gastos_fijos_totales / margen_contribucion_ratio)
        if margen_contribucion_ratio > 0 else None
    )
    pe_estado = 'INCOMPLETO' if (margen_contribucion_ratio <= 0 or incompleto_cogs) else 'ESTIMADO'
    pe_notas = ['Usa margen de contribución del período (devengado) y gastos fijos totales (operativos + nómina devengada + depreciación).']
    if margen_contribucion_ratio <= 0:
        pe_notas.append('Margen de contribución <= 0; punto de equilibrio no calculable.')
    if incompleto_cogs:
        pe_notas.append('COGS incompleto; resultado estimado.')

    rentabilidad = {
        'ingresos_reconocidos': _indicador_control_financiero(
            float(Decimal(str(ingresos_reconocidos)).quantize(Decimal('0.01'))),
            "Ingresos reconocidos = SUM(precio_venta) de pedidos con estado 'Entregado' en el período (por fecha de entrega real). No usa caja ni anticipos.",
            ingresos_desglose,
            'OK' if pedidos_entregados_ids else 'OK',
            [f'{len(pedidos_entregados_ids)} pedido(s) entregado(s) en el período.'],
        ),
        'costos_directos_cogs': _indicador_control_financiero(
            float(cogs_total.quantize(Decimal('0.01'))),
            "COGS = SUM(costo_total) de MovimientoInventario SALIDA asociado a pedidos entregados + SUM(monto) de ServicioExterno RECIBIDO/PAGADO de esos pedidos. No usa CosteadorPedido.",
            {
                'inventario_salidas': cogs_inv_desglose,
                'servicios_externos_recibidos': cogs_srv_desglose,
                'total_inventario_cup': float(Decimal(str(cogs_inventario)).quantize(Decimal('0.01'))),
                'total_servicios_cup': float(Decimal(str(cogs_servicios)).quantize(Decimal('0.01'))),
            },
            cogs_estado,
            cogs_notas,
        ),
        'utilidad_operativa': _indicador_control_financiero(
            float(utilidad_operativa.quantize(Decimal('0.01'))),
            'Utilidad Operativa = Ingresos Reconocidos - COGS - Gastos Operativos - Nómina devengada - Depreciación.',
            [
                {'concepto': 'Ingresos reconocidos', 'monto_cup': float(Decimal(str(ingresos_reconocidos)).quantize(Decimal('0.01')))},
                {'concepto': 'COGS (inventario + servicios recibidos)', 'monto_cup': float(cogs_total.quantize(Decimal('0.01')))},
                {'concepto': 'Gastos operativos (generales)', 'monto_cup': float(gastos_operativos.quantize(Decimal('0.01')))},
                {'concepto': 'Nómina devengada', 'monto_cup': float(nomina_devengada.quantize(Decimal('0.01')))},
                {'concepto': 'Depreciación', 'monto_cup': float(Decimal(str(depreciacion)).quantize(Decimal('0.01')))},
            ],
            'INCOMPLETO' if (incompleto_cogs or nomina_estado == 'INCOMPLETO') else 'OK',
            ([*cogs_notas, *nomina_notas] or ['Cálculo devengado; no mezcla retiros del dueño ni compras de inventario no consumidas.']),
        ),
        'margen_por_pedido_entregado': _indicador_control_financiero(
            float(margen_pedido.quantize(Decimal('0.01'))) if margen_pedido is not None else None,
            'Margen por Pedido Entregado (%) = (Ingresos Reconocidos - COGS) / Ingresos Reconocidos * 100.',
            [
                {'concepto': 'Ingresos reconocidos', 'monto_cup': float(Decimal(str(ingresos_reconocidos)).quantize(Decimal('0.01')))},
                {'concepto': 'COGS', 'monto_cup': float(cogs_total.quantize(Decimal('0.01')))},
                {'concepto': 'Utilidad bruta (Ingresos-COGS)', 'monto_cup': float((Decimal(str(ingresos_reconocidos)) - cogs_total).quantize(Decimal('0.01')))},
            ],
            margen_estado,
            margen_notas,
        ),
        'punto_equilibrio': _indicador_control_financiero(
            float(punto_equilibrio.quantize(Decimal('0.01'))) if punto_equilibrio is not None else None,
            'Punto de Equilibrio (ventas CUP) = Gastos Fijos Totales / Margen de Contribución. Margen de Contribución = (Ingresos - COGS) / Ingresos.',
            [
                {'concepto': 'Gastos fijos totales (op. + nómina devengada + depreciación)', 'monto_cup': float(gastos_fijos_totales.quantize(Decimal('0.01')))},
                {'concepto': 'Margen de contribución (ratio)', 'valor': float(margen_contribucion_ratio.quantize(Decimal('0.0001'))) if ingresos_reconocidos > 0 else None},
                {'concepto': 'Gastos operativos', 'monto_cup': float(gastos_operativos.quantize(Decimal('0.01')))},
                {'concepto': 'Nómina devengada', 'monto_cup': float(nomina_devengada.quantize(Decimal('0.01')))},
                {'concepto': 'Depreciación', 'monto_cup': float(Decimal(str(depreciacion)).quantize(Decimal('0.01')))},
            ],
            pe_estado,
            pe_notas,
        ),
        'detalle_gastos_operativos': _indicador_control_financiero(
            float(gastos_operativos.quantize(Decimal('0.01'))),
            "Gastos Operativos = SUM(monto en CUP) de MovimientoCaja tipo EGRESO categoría GASTO_OPERATIVO del período (excluye retiros, compras inventario, transferencias).",
            gastos_op_desglose,
            'OK',
            [],
        ),
        'detalle_nomina_devengada': _indicador_control_financiero(
            float(nomina_devengada.quantize(Decimal('0.01'))),
            'Nómina devengada = SUM(salario_base) de empleados activos (devengo fijo del período).',
            nomina_desglose,
            nomina_estado,
            nomina_notas,
        ),
        'detalle_depreciacion': _indicador_control_financiero(
            float(Decimal(str(depreciacion)).quantize(Decimal('0.01'))),
            'Depreciación = depreciación contable de activos fijos para el período (no salida de caja).',
            activos_dep,
            depreciacion_estado,
            depreciacion_notas,
        ),
    }

    # aliases / campos esperados por frontend
    monedas_ref = resumen_monedas(None, None, incluir_historial=True)
    liquidez_real_ref, _ = liquidez_real_data(monedas_ref, tasa)
    saldo_cup = Decimal(str(liquidez_real_ref.get('saldo_cup') or 0))
    saldo_usd = Decimal(str(liquidez_real_ref.get('saldo_usd') or 0))
    saldo_cup_ind = _indicador_control_financiero(
        float(saldo_cup.quantize(Decimal('0.01'))),
        'Saldo CUP = saldo actual de caja en CUP (liquidez real / último arqueo o saldo sistema).',
        [{'concepto': 'Saldo CUP', 'monto_cup': float(saldo_cup.quantize(Decimal('0.01')))}],
        'OK',
        [],
    )
    saldo_usd_ind = _indicador_control_financiero(
        float(saldo_usd.quantize(Decimal('0.01'))),
        'Saldo USD = saldo actual de caja en USD; equivalente CUP = USD * tasa de cambio.',
        [
            {'concepto': 'Saldo USD', 'monto_usd': float(saldo_usd.quantize(Decimal('0.01')))},
            {'concepto': 'Tasa de cambio', 'valor': float(tasa)},
            {'concepto': 'Equivalente CUP', 'monto_cup': float((saldo_usd * tasa).quantize(Decimal('0.01')))},
        ],
        'OK' if not advertencia_tasa else 'ESTIMADO',
        ['La conversión a CUP depende de la tasa configurada.'] if not advertencia_tasa else ['Tasa no configurada; se usa tasa por defecto (ESTIMADO).'],
    )
    minimo_val = None
    try:
        minimo_val = liquidez['flujo_caja_proyectado']['valor'].get('saldo_minimo_proyectado_cup')
    except Exception:
        pass
    minimo_ind = _indicador_control_financiero(
        float(_decimal(minimo_val).quantize(Decimal('0.01'))) if minimo_val is not None else None,
        'Mínimo proyectado = mínimo saldo acumulado en el flujo de caja proyectado a 4 semanas.',
        liquidez['flujo_caja_proyectado'].get('desglose', []),
        liquidez['alerta_liquidez'].get('estado', 'ESTIMADO'),
        ['Derivado del flujo de caja proyectado a 4 semanas.'],
    )

    liquidez['saldo_cup'] = saldo_cup_ind
    liquidez['saldo_usd'] = saldo_usd_ind
    liquidez['flujo_proyectado_4_semanas'] = liquidez['flujo_caja_proyectado']
    liquidez['minimo_proyectado'] = minimo_ind
    liquidez['alerta'] = liquidez['alerta_liquidez']
    liquidez['dinero_comprometido'] = liquidez['dinero_comprometido_anticipos']
    rentabilidad['cogs'] = rentabilidad['costos_directos_cogs']
    rentabilidad['margen_por_pedido'] = rentabilidad['margen_por_pedido_entregado']

    return {
        'meta': {
            'desde': desde.isoformat() if desde else '',
            'hasta': hasta.isoformat() if hasta else '',
            'modo': 'global' if incluir_historial and not desde and not hasta else 'personalizado',
            'fecha_actualizacion': timezone.localtime().isoformat(),
            'tasa_cambio': float(tasa),
            'advertencia_tasa': advertencia_tasa,
        },
        'liquidez': liquidez,
        'rentabilidad': rentabilidad,
    }


def _rango_semana_anterior(fecha_referencia=None):
    hoy = timezone.localdate()
    ref = parse_fecha(fecha_referencia) or hoy
    # lunes de la semana de referencia
    lunes_ref = ref - timedelta(days=ref.weekday())
    # semana anterior: lunes a domingo
    desde = lunes_ref - timedelta(days=7)
    hasta = lunes_ref - timedelta(days=1)
    return desde, hasta, lunes_ref


def generar_informe_lunes(fecha_referencia=None):
    """Calcula el resumen semanal (semana anterior, lun-dom, America/Havana)."""
    desde, hasta, lunes_ref = _rango_semana_anterior(fecha_referencia)
    ahora_local = timezone.localtime()

    # ---------------- CEO ----------------
    pedidos_entregados = (
        Pedido.objects.filter(
            cliente__isnull=False,
            estado__nombre='Entregado',
            fecha_entrega_real__date__gte=desde,
            fecha_entrega_real__date__lte=hasta,
        )
        .select_related('cliente')
    )
    total_precio_venta = pedidos_entregados.aggregate(t=Sum('precio_venta'))['t'] or Decimal('0')
    pedidos_entregados_ids = list(pedidos_entregados.values_list('id', flat=True))

    # mensajería: entregas realizadas en la semana
    entregas_semana = Entrega.objects.filter(
        entregado=True,
        fecha_entrega_real__date__gte=desde,
        fecha_entrega_real__date__lte=hasta,
    )
    total_mensajeria = entregas_semana.aggregate(t=Sum('costo_mensajeria'))['t'] or Decimal('0')

    # propinas en la semana
    propinas_qs = MovimientoCaja.objects.filter(
        tipo='INGRESO',
        categoria='PROPINA',
        fecha__date__gte=desde,
        fecha__date__lte=hasta,
    )
    tasa, _ = tasa_cambio()
    total_propinas = sum(
        ((Decimal(str(m.monto or 0)) * tasa) if m.moneda == 'USD' else Decimal(str(m.monto or 0)))
        for m in propinas_qs
    )

    ingresos_registrados = (
        Decimal(str(total_precio_venta)) + Decimal(str(total_mensajeria)) + Decimal(str(total_propinas))
    )

    # gastos reales: salidas inventario + gastos operativos
    salidas_inv = MovimientoInventario.objects.filter(
        tipo='SALIDA',
        fecha__date__gte=desde,
        fecha__date__lte=hasta,
    )
    total_salidas_inv = salidas_inv.aggregate(t=Sum('costo_total'))['t'] or Decimal('0')

    gastos_op_qs = MovimientoCaja.objects.filter(
        tipo='EGRESO',
        categoria='GASTO_OPERATIVO',
        fecha__date__gte=desde,
        fecha__date__lte=hasta,
    )
    total_gastos_op = sum(
        ((Decimal(str(m.monto or 0)) * tasa) if m.moneda == 'USD' else Decimal(str(m.monto or 0)))
        for m in gastos_op_qs
    )

    gastos_reales = Decimal(str(total_salidas_inv)) + Decimal(str(total_gastos_op))
    margen_pct = ((ingresos_registrados - gastos_reales) / ingresos_registrados * Decimal('100')) if ingresos_registrados > 0 else None

    ceo = {
        'ingresos_registrados': float(ingresos_registrados.quantize(Decimal('0.01'))),
        'desglose_ingresos': {
            'precio_venta_pedidos_entregados': float(Decimal(str(total_precio_venta)).quantize(Decimal('0.01'))),
            'costo_mensajeria_entregas': float(Decimal(str(total_mensajeria)).quantize(Decimal('0.01'))),
            'propinas': float(Decimal(str(total_propinas)).quantize(Decimal('0.01'))),
            'cantidad_pedidos_entregados': len(pedidos_entregados_ids),
        },
        'gastos_reales': float(gastos_reales.quantize(Decimal('0.01'))),
        'desglose_gastos': {
            'salidas_inventario': float(Decimal(str(total_salidas_inv)).quantize(Decimal('0.01'))),
            'gastos_operativos': float(Decimal(str(total_gastos_op)).quantize(Decimal('0.01'))),
        },
        'resultado': float((ingresos_registrados - gastos_reales).quantize(Decimal('0.01'))),
        'margen_pct': float(margen_pct.quantize(Decimal('0.01'))) if margen_pct is not None else None,
        'formula': 'Ingresos Registrados = SUM(precio_venta pedidos entregados) + SUM(costo_mensajeria entregas realizadas) + SUM(propinas). Gastos Reales = SUM(costo_total salidas inventario) + SUM(gastos operativos de caja). Margen % = (Ingresos - Gastos) / Ingresos * 100.',
    }

    # ---------------- COO ----------------
    estancados_qs = pedidos_estancados_queryset()
    estancados = []
    for p in estancados_qs[:100]:
        ref = p.fecha_ultimo_estado or p.fecha_pedido
        dias = int((timezone.now() - ref).total_seconds() / 86400) if ref else None
        estancados.append({
            'pedido_id': p.id,
            'referencia': p.referencia_externa or f'#{p.id}',
            'cliente': p.cliente.nombre if p.cliente_id else '',
            'estado': p.estado.nombre if p.estado_id else '',
            'dias_en_estado': dias,
        })
    estancados.sort(key=lambda x: (x['dias_en_estado'] or 0), reverse=True)

    hoy = timezone.localdate()
    pedidos_retrasados = (
        Pedido.objects.filter(
            cliente__isnull=False,
            fecha_entrega_prometida__lt=hoy,
        )
        .exclude(estado__nombre__in=['Entregado', 'Cancelado'])
        .select_related('cliente', 'estado')
        .order_by('fecha_entrega_prometida')
    )
    retrasados = []
    for p in pedidos_retrasados[:100]:
        dias_retraso = (hoy - p.fecha_entrega_prometida).days if p.fecha_entrega_prometida else None
        retrasados.append({
            'pedido_id': p.id,
            'referencia': p.referencia_externa or f'#{p.id}',
            'cliente': p.cliente.nombre if p.cliente_id else '',
            'estado': p.estado.nombre if p.estado_id else '',
            'fecha_prometida': p.fecha_entrega_prometida.isoformat() if p.fecha_entrega_prometida else None,
            'dias_retraso': dias_retraso,
        })

    coo = {
        'pedidos_atascados': {
            'cantidad': estancados_qs.count(),
            'lista': estancados,
            'regla': f'> {DIAS_ESTANCAMIENTO} dias sin cambio de estado.',
        },
        'entregas_retrasadas': {
            'cantidad': pedidos_retrasados.count(),
            'lista': retrasados,
            'regla': 'Pedidos no entregados/cancelados con fecha de entrega prometida vencida.',
        },
    }

    # ---------------- CFO ----------------
    movs_semana = MovimientoCaja.objects.filter(
        fecha__date__gte=desde,
        fecha__date__lte=hasta,
    ).exclude(Q_TRANSFERENCIA)
    ingresos_reales = Decimal('0')
    egresos_reales = Decimal('0')
    for m in movs_semana:
        monto = (Decimal(str(m.monto or 0)) * tasa) if m.moneda == 'USD' else Decimal(str(m.monto or 0))
        if m.tipo == 'INGRESO':
            ingresos_reales += monto
        elif m.tipo == 'EGRESO':
            egresos_reales += monto
    flujo_caja_semanal = ingresos_reales - egresos_reales

    pasivos = pasivos_operativos()
    deuda_proveedores = Decimal(str(pasivos.get('servicios_impagos', 0) or 0))
    monedas = resumen_monedas(None, None, incluir_historial=True)
    caja_disponible = Decimal(str(monedas.get('equivalente', {}).get('saldo_caja_cup', 0) or 0))

    cfo = {
        'flujo_caja_semanal': {
            'ingresos_reales': float(ingresos_reales.quantize(Decimal('0.01'))),
            'egresos_reales': float(egresos_reales.quantize(Decimal('0.01'))),
            'flujo_neto': float(flujo_caja_semanal.quantize(Decimal('0.01'))),
            'formula': 'Flujo de caja semanal = Ingresos reales (caja, excl. transferencias) - Egresos reales (caja, excl. transferencias).',
        },
        'deuda_proveedores': float(deuda_proveedores.quantize(Decimal('0.01'))),
        'caja_disponible': float(caja_disponible.quantize(Decimal('0.01'))),
        'cobertura_caja_vs_deuda': float((caja_disponible - deuda_proveedores).quantize(Decimal('0.01'))),
        'nota_deuda': 'Deuda a proveedores = servicios externos solicitados (impagos).',
    }

    # ---------------- CMO ----------------
    leads_nuevos_qs = Lead.objects.filter(fecha_creacion__date__gte=desde, fecha_creacion__date__lte=hasta)
    leads_nuevos = list(leads_nuevos_qs.order_by('-fecha_creacion').values('id', 'nombre', 'telefono', 'estado')[:100])

    clientes_semana_ids = set(
        Pedido.objects.filter(
            cliente__isnull=False,
            fecha_pedido__date__gte=desde,
            fecha_pedido__date__lte=hasta,
        ).values_list('cliente_id', flat=True)
    )
    recurrentes = []
    for cid in clientes_semana_ids:
        tuvo_antes = Pedido.objects.filter(cliente_id=cid, fecha_pedido__date__lt=desde).exists()
        if tuvo_antes:
            c = Cliente.objects.filter(id=cid).only('id', 'nombre', 'telefono').first()
            if c:
                pedidos_semana = Pedido.objects.filter(cliente_id=cid, fecha_pedido__date__gte=desde, fecha_pedido__date__lte=hasta).count()
                recurrentes.append({'cliente_id': c.id, 'nombre': c.nombre, 'telefono': c.telefono or '', 'pedidos_semana': pedidos_semana})
    recurrentes.sort(key=lambda x: x['pedidos_semana'], reverse=True)

    cmo = {
        'clientes_nuevos': {
            'cantidad': leads_nuevos_qs.count(),
            'lista': leads_nuevos,
            'regla': 'Leads creados en la semana.',
        },
        'clientes_recurrentes': {
            'cantidad': len(recurrentes),
            'lista': recurrentes[:100],
            'regla': 'Clientes con pedidos en la semana y con pedidos anteriores.',
        },
    }

    informe = {
        'meta': {
            'generado_en': ahora_local.isoformat(),
            'semana_desde': desde.isoformat(),
            'semana_hasta': hasta.isoformat(),
            'lunes_referencia': lunes_ref.isoformat(),
            'zona': 'America/Havana',
        },
        'ceo': ceo,
        'coo': coo,
        'cfo': cfo,
        'cmo': cmo,
    }
    return informe


def _render_informe_lunes_html(informe):
    meta = informe.get('meta', {})
    ceo = informe.get('ceo', {})
    coo = informe.get('coo', {})
    cfo = informe.get('cfo', {})
    cmo = informe.get('cmo', {})
    desde = meta.get('semana_desde', '')
    hasta = meta.get('semana_hasta', '')

    def money(v):
        try:
            return f"{float(v):,.2f} CUP"
        except Exception:
            return str(v)

    def pct(v):
        if v is None:
            return 'N/D'
        try:
            return f"{float(v):.2f}%"
        except Exception:
            return str(v)

    est = coo.get('pedidos_atascados', {})
    ret = coo.get('entregas_retrasadas', {})
    flujo = cfo.get('flujo_caja_semanal', {})
    leads = cmo.get('clientes_nuevos', {})
    rec = cmo.get('clientes_recurrentes', {})

    est_rows = ''.join(
        f"<tr><td>{e.get('referencia','')}</td><td>{e.get('cliente','')}</td><td>{e.get('estado','')}</td><td>{e.get('dias_en_estado','')}</td></tr>"
        for e in (est.get('lista') or [])[:10]
    ) or '<tr><td colspan="4">Sin pedidos atascados.</td></tr>'
    ret_rows = ''.join(
        f"<tr><td>{e.get('referencia','')}</td><td>{e.get('cliente','')}</td><td>{e.get('estado','')}</td><td>{e.get('fecha_prometida','')}</td><td>{e.get('dias_retraso','')}</td></tr>"
        for e in (ret.get('lista') or [])[:10]
    ) or '<tr><td colspan="5">Sin entregas retrasadas.</td></tr>'
    rec_rows = ''.join(
        f"<tr><td>{e.get('nombre','')}</td><td>{e.get('telefono','')}</td><td>{e.get('pedidos_semana','')}</td></tr>"
        for e in (rec.get('lista') or [])[:10]
    ) or '<tr><td colspan="3">Sin clientes recurrentes en la semana.</td></tr>'

    return f"""
    <html><body style="font-family:Arial,sans-serif;color:#1f2937;line-height:1.4;">
      <h2>Informe Semanal - Vargas Editorial</h2>
      <p><strong>Semana:</strong> {desde} a {hasta} (America/Havana)<br>
      <strong>Generado:</strong> {meta.get('generado_en','')}</p>

      <h3>CEO - Resumen economico</h3>
      <ul>
        <li><strong>Ingresos Registrados:</strong> {money(ceo.get('ingresos_registrados'))}</li>
        <li>Precio venta pedidos entregados: {money(ceo.get('desglose_ingresos',{}).get('precio_venta_pedidos_entregados'))} ({ceo.get('desglose_ingresos',{}).get('cantidad_pedidos_entregados',0)} pedidos)</li>
        <li>Mensajeria (entregas realizadas): {money(ceo.get('desglose_ingresos',{}).get('costo_mensajeria_entregas'))}</li>
        <li>Propinas: {money(ceo.get('desglose_ingresos',{}).get('propinas'))}</li>
        <li><strong>Gastos Reales:</strong> {money(ceo.get('gastos_reales'))}</li>
        <li>Salidas de inventario: {money(ceo.get('desglose_gastos',{}).get('salidas_inventario'))}</li>
        <li>Gastos operativos: {money(ceo.get('desglose_gastos',{}).get('gastos_operativos'))}</li>
        <li><strong>Resultado:</strong> {money(ceo.get('resultado'))}</li>
        <li><strong>Margen:</strong> {pct(ceo.get('margen_pct'))}</li>
      </ul>
      <p style="font-size:12px;color:#6b7280;">{ceo.get('formula','')}</p>

      <h3>COO - Operaciones</h3>
      <p><strong>Pedidos atascados (&gt;5 dias):</strong> {est.get('cantidad',0)}</p>
      <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:12px;">
        <tr><th>Pedido</th><th>Cliente</th><th>Estado</th><th>Dias</th></tr>{est_rows}
      </table>
      <p><strong>Entregas retrasadas:</strong> {ret.get('cantidad',0)}</p>
      <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:12px;">
        <tr><th>Pedido</th><th>Cliente</th><th>Estado</th><th>Fecha prometida</th><th>Dias retraso</th></tr>{ret_rows}
      </table>

      <h3>CFO - Caja</h3>
      <ul>
        <li><strong>Flujo de caja semanal:</strong> {money(flujo.get('flujo_neto'))}</li>
        <li>Ingresos reales: {money(flujo.get('ingresos_reales'))}</li>
        <li>Egresos reales: {money(flujo.get('egresos_reales'))}</li>
        <li><strong>Deuda a proveedores:</strong> {money(cfo.get('deuda_proveedores'))}</li>
        <li><strong>Caja disponible:</strong> {money(cfo.get('caja_disponible'))}</li>
        <li><strong>Cobertura (caja - deuda):</strong> {money(cfo.get('cobertura_caja_vs_deuda'))}</li>
      </ul>
      <p style="font-size:12px;color:#6b7280;">{flujo.get('formula','')} {cfo.get('nota_deuda','')}</p>

      <h3>CMO - Clientes</h3>
      <p><strong>Clientes nuevos (leads semana):</strong> {leads.get('cantidad',0)}</p>
      <p><strong>Clientes recurrentes:</strong> {rec.get('cantidad',0)}</p>
      <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:12px;">
        <tr><th>Cliente</th><th>Telefono</th><th>Pedidos en semana</th></tr>{rec_rows}
      </table>
    </body></html>
    """


def enviar_informe_lunes(fecha_referencia=None, enviar=True):
    informe = generar_informe_lunes(fecha_referencia=fecha_referencia)
    meta = informe.get('meta', {})
    fecha_asunto = meta.get('lunes_referencia') or meta.get('semana_hasta') or timezone.localdate().isoformat()
    asunto = f"Informe Semanal - Vargas Editorial [{fecha_asunto}]"
    html = _render_informe_lunes_html(informe)

    cache.set('oficina_informe_lunes_latest', informe, 60 * 60 * 24 * 14)
    cache.set('oficina_informe_lunes_last_sent_at', timezone.localtime().isoformat(), 60 * 60 * 24 * 14)

    resultado = {'ok': True, 'enviado': False, 'asunto': asunto, 'informe': informe, 'error': None}
    if not enviar:
        return resultado

    try:
        from django.core.mail import EmailMultiAlternatives
        from django.conf import settings as django_settings

        destinatario = ['yandivd@gmail.com']
        from_email = getattr(django_settings, 'DEFAULT_FROM_EMAIL', None) or getattr(django_settings, 'EMAIL_HOST_USER', None) or 'no-reply@vargaseditorial.local'
        msg = EmailMultiAlternatives(
            subject=asunto,
            body=f"Informe semanal {meta.get('semana_desde','')} a {meta.get('semana_hasta','')}.",
            from_email=from_email,
            to=destinatario,
        )
        msg.attach_alternative(html, 'text/html')
        msg.send(fail_silently=False)
        resultado['enviado'] = True
    except Exception as e:
        resultado['error'] = str(e)
        logger = logging.getLogger(__name__)
        logger.exception('Error enviando informe semanal: %s', e)
    return resultado

def proyeccion_flujo_caja_4_semanas(desde=None, hasta=None, incluir_historial=False):
    from core.models import Parametro

    def _decimal(valor):
        if valor in (None, ''):
            return Decimal('0')
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal('0')

    def _float(valor):
        return float(
            _decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        )

    def _fecha_local(valor):
        if not valor:
            return None
        try:
            return timezone.localtime(valor).date()
        except (TypeError, ValueError):
            return valor.date() if hasattr(valor, 'date') else None

    hoy = timezone.localdate()
    inicio = hoy
    fin = hoy + timedelta(days=27)
    tasa, advertencia_tasa = tasa_cambio()
    parametros = _parametros_para_costeador()
    monedas = resumen_monedas(None, None, incluir_historial=True)
    liquidez_real, _ = liquidez_real_data(monedas, tasa)
    saldo_inicial = _decimal(liquidez_real['total_cup'])

    semanas = []
    for indice in range(4):
        semana_desde = inicio + timedelta(days=7 * indice)
        semana_hasta = semana_desde + timedelta(days=6)
        semanas.append({
            'numero': indice + 1,
            'semana': f'Semana {indice + 1}',
            'desde': semana_desde.isoformat(),
            'hasta': semana_hasta.isoformat(),
            'anticipos': Decimal('0'),
            'liquidaciones': Decimal('0'),
            'materiales': Decimal('0'),
            'electricidad': Decimal('0'),
            'proveedores': Decimal('0'),
            'gastos_fijos': Decimal('0'),
            'nomina': Decimal('0'),
            'pedidos_anticipo': 0,
            'pedidos_liquidacion': 0,
            'pedidos_produccion': 0,
            'servicios_proveedor': 0,
        })

    def _indice_semana(fecha):
        if not fecha:
            return None
        dias = (fecha - inicio).days
        if dias < 0 or dias > 27:
            return None
        return min(dias // 7, 3)

    pedidos_entrega = list(
        Pedido.objects.filter(
            cliente__isnull=False,
            es_historico=False,
            fecha_entrega_prometida__gte=inicio,
            fecha_entrega_prometida__lte=fin,
        )
        .exclude(estado__es_final=True)
        .exclude(estado__nombre='Por Confirmar')
        .select_related('libro', 'estado')
    )
    for pedido in pedidos_entrega:
        indice = _indice_semana(pedido.fecha_entrega_prometida)
        if indice is None:
            continue
        estado = pedido.estado.nombre
        if estado in ESTADOS_ANTICIPOS_PROYECTADOS:
            semanas[indice]['anticipos'] += _decimal(pedido.precio_venta) / Decimal('2')
            semanas[indice]['pedidos_anticipo'] += 1
        else:
            semanas[indice]['liquidaciones'] += _decimal(pedido.saldo_pendiente)
            semanas[indice]['pedidos_liquidacion'] += 1

    def _dividir(valor, denominador):
        denominador = _decimal(denominador)
        return _decimal(valor) / denominador if denominador > 0 else Decimal('0')

    def _material(*nombres):
        materiales = Material.objects.filter(activo=True)
        for nombre in nombres:
            material = materiales.filter(nombre__iexact=nombre).first()
            if material:
                return material
        for nombre in nombres:
            material = materiales.filter(nombre__icontains=nombre).first()
            if material:
                return material
        return None

    materiales_referencia = {
        'papel': _material('Hojas', 'Papel', 'Papel Bond'),
        'tinta': _material('Tinta'),
        'pegamento': _material('Pegamento'),
        'esquineros': _material('Esquineros', 'Esquinero'),
    }
    stock_inicial = [
        {
            'material_id': material.id,
            'nombre': material.nombre,
            'unidad': material.unidad_medida,
            'stock_actual': _float(material.stock_actual),
            'costo_promedio': _float(material.costo_promedio),
        }
        for material in Material.objects.filter(activo=True).order_by('nombre')
    ]

    def _pedidos_en_taller(solo_proximas_semanas):
        filtros = {
            'cliente__isnull': False,
            'es_historico': False,
            'estado__es_final': False,
            'estado__nombre__in': ESTADOS_TIEMPO_ORDEN,
        }
        if solo_proximas_semanas:
            filtros['fecha_entrega_prometida__gte'] = inicio
            filtros['fecha_entrega_prometida__lte'] = fin
        return list(
            Pedido.objects.filter(**filtros)
            .exclude(estado__nombre__in=['Borrador', 'Cancelado'])
            .select_related('libro', 'estado', 'cliente')
            .order_by('fecha_entrega_prometida', 'id')
        )

    def _calcular_compra_materiales(pedidos):
        stock_disponible = {
            material.id: _decimal(material.stock_actual)
            for material in Material.objects.filter(activo=True)
        }
        consumos_pedido = {
            (item['material_id'], item['pedido_id']): _decimal(item['total'])
            for item in MovimientoInventario.objects.filter(
                tipo='SALIDA',
                es_consumo_rango=False,
                pedido__in=pedidos,
                material__activo=True,
            )
            .values('material_id', 'pedido_id')
            .annotate(total=Sum('cantidad'))
        }
        detalle_pedidos = []
        faltantes_por_material = {}
        total_estimado = Decimal('0')
        total_cubierto = Decimal('0')
        total_faltante = Decimal('0')

        for pedido in pedidos:
            paginas = _decimal(pedido.paginas)
            libros = _decimal(pedido.cantidad or 1)
            paginas_por_hoja = max(1, int(_decimal(parametros.get('paginas_por_hoja', 4))))
            hojas = Decimal(
                (int(paginas) + paginas_por_hoja - 1) // paginas_por_hoja
            ) * libros
            necesidades = [
                {
                    'clave': 'papel',
                    'material': materiales_referencia['papel'],
                    'requerido': _dividir(
                        hojas, parametros.get('hojas_por_paquete', 500)
                    ),
                    'costo_unitario': _decimal(parametros.get('precio_papel_paquete', 1800)),
                },
                {
                    'clave': 'tinta',
                    'material': materiales_referencia['tinta'],
                    'requerido': _dividir(
                        paginas * libros, parametros.get('rinde_tinta_paginas', 35000)
                    ),
                    'costo_unitario': _decimal(parametros.get('precio_tinta_litro', 17500)),
                },
                {
                    'clave': 'pegamento',
                    'material': materiales_referencia['pegamento'],
                    'requerido': _dividir(
                        libros, parametros.get('rinde_pegamento_lomos', 70)
                    ),
                    'costo_unitario': _decimal(parametros.get('precio_pegamento', 3500)),
                },
            ]
            if pedido.lleva_esquineros or pedido.lleva_cantos_tintados:
                necesidades.append({
                    'clave': 'esquineros',
                    'material': materiales_referencia['esquineros'],
                    'requerido': libros * _decimal(
                        parametros.get('esquineros_por_libro', 4)
                    ),
                    'costo_unitario': _dividir(
                        parametros.get('precio_esquineros_paquete_usd', 6),
                        parametros.get('esquineros_por_paquete', 100),
                    ) * tasa,
                })

            detalle_materiales = []
            costo_pedido_estimado = Decimal('0')
            costo_pedido_cubierto = Decimal('0')
            costo_pedido_faltante = Decimal('0')
            for necesidad in necesidades:
                material = necesidad['material']
                material_id = material.id if material else None
                requerido = _decimal(necesidad['requerido'])
                consumido = consumos_pedido.get((material_id, pedido.id), Decimal('0'))
                pendiente = max(Decimal('0'), requerido - consumido)
                disponible = stock_disponible.get(material_id, Decimal('0')) if material else Decimal('0')
                cubierto_stock = min(pendiente, disponible)
                if material:
                    stock_disponible[material_id] = disponible - cubierto_stock
                falta = max(Decimal('0'), pendiente - cubierto_stock)
                costo_unitario = (
                    _decimal(material.costo_promedio)
                    if material and _decimal(material.costo_promedio) > 0
                    else _decimal(necesidad['costo_unitario'])
                )
                costo_estimado = requerido * costo_unitario
                costo_cubierto = min(consumido + cubierto_stock, requerido) * costo_unitario
                costo_falta = falta * costo_unitario
                costo_pedido_estimado += costo_estimado
                costo_pedido_cubierto += costo_cubierto
                costo_pedido_faltante += costo_falta
                if falta > 0:
                    acumulado = faltantes_por_material.setdefault(
                        necesidad['clave'],
                        {
                            'material': material.nombre if material else necesidad['clave'],
                            'unidad': material.unidad_medida if material else '',
                            'cantidad': Decimal('0'),
                            'costo_unitario': costo_unitario,
                            'costo': Decimal('0'),
                        },
                    )
                    acumulado['cantidad'] += falta
                    acumulado['costo'] += costo_falta
                detalle_materiales.append({
                    'clave': necesidad['clave'],
                    'material_id': material_id,
                    'material': material.nombre if material else necesidad['clave'],
                    'unidad': material.unidad_medida if material else '',
                    'requerido': _float(requerido),
                    'ya_consumido': _float(consumido),
                    'stock_aplicado': _float(cubierto_stock),
                    'falta': _float(falta),
                    'costo_unitario': _float(costo_unitario),
                    'costo_estimado_cup': _float(costo_estimado),
                    'costo_cubierto_cup': _float(costo_cubierto),
                    'costo_falta_cup': _float(costo_falta),
                })

            total_estimado += costo_pedido_estimado
            total_cubierto += costo_pedido_cubierto
            total_faltante += costo_pedido_faltante
            detalle_pedidos.append({
                'pedido_id': pedido.id,
                'pedido': str(pedido),
                'cliente': pedido.cliente.nombre if pedido.cliente_id else None,
                'libro': pedido.libro.titulo if pedido.libro_id else None,
                'estado': pedido.estado.nombre if pedido.estado_id else None,
                'fecha_entrega': (
                    pedido.fecha_entrega_prometida.isoformat()
                    if pedido.fecha_entrega_prometida
                    else None
                ),
                'paginas': int(paginas),
                'cantidad': int(libros),
                'costo_estimado_cup': _float(costo_pedido_estimado),
                'costo_cubierto_cup': _float(costo_pedido_cubierto),
                'material_faltante_cup': _float(costo_pedido_faltante),
                'suma_a_proyeccion': costo_pedido_faltante > 0,
                'materiales': detalle_materiales,
            })

        materiales_faltantes = [
            {
                'clave': clave,
                'material': datos['material'],
                'unidad': datos['unidad'],
                'cantidad': _float(datos['cantidad']),
                'costo_unitario': _float(datos['costo_unitario']),
                'costo_falta_cup': _float(datos['costo']),
            }
            for clave, datos in sorted(
                faltantes_por_material.items(),
                key=lambda item: item[1]['costo'],
                reverse=True,
            )
        ]
        return {
            'detalle': detalle_pedidos,
            'stock_inicial': stock_inicial,
            'total_estimado': total_estimado,
            'total_cubierto': total_cubierto,
            'total_faltante': total_faltante,
            'materiales_faltantes': materiales_faltantes,
            'pedidos_con_falta': sum(
                1 for item in detalle_pedidos if item['suma_a_proyeccion']
            ),
        }

    pedidos_produccion = _pedidos_en_taller(solo_proximas_semanas=True)
    resultado_materiales = _calcular_compra_materiales(pedidos_produccion)
    materiales_detalle = resultado_materiales['detalle']
    indice_por_pedido = {
        pedido.id: _indice_semana(pedido.fecha_entrega_prometida)
        for pedido in pedidos_produccion
    }
    for item in materiales_detalle:
        indice = indice_por_pedido.get(item['pedido_id'])
        if indice is None:
            continue
        semanas[indice]['pedidos_produccion'] += 1
        semanas[0]['materiales'] += _decimal(item['material_faltante_cup'])

    pedidos_taller = _pedidos_en_taller(solo_proximas_semanas=False)
    resultado_taller = _calcular_compra_materiales(pedidos_taller)

    electricidad_mensual = _decimal(
        parametros.get('electricidad_mensual', Decimal('0'))
    )
    if electricidad_mensual < 0:
        electricidad_mensual = Decimal('0')
    semanas[0]['electricidad'] = electricidad_mensual

    servicios = (
        ServicioExterno.objects.filter(
            estado__in=['SOLICITADO', 'RECIBIDO'],
            tipo__in=TIPOS_SERVICIO_PROVEEDOR_PROYECTADOS,
            pedido__cliente__isnull=False,
            pedido__es_historico=False,
            pedido__estado__es_final=False,
        )
        .exclude(pedido__estado__nombre__in=['Borrador', 'Cancelado'])
        .select_related('pedido')
    )
    for servicio in servicios:
        fecha_vencimiento = _fecha_local(
            servicio.fecha_recepcion or servicio.fecha_solicitud
        )
        if fecha_vencimiento and fecha_vencimiento < inicio:
            indice = 0
        else:
            indice = _indice_semana(fecha_vencimiento)
        if indice is None:
            continue
        semanas[indice]['proveedores'] += _decimal(servicio.monto)
        semanas[indice]['servicios_proveedor'] += 1

    pedidos_publicidad = (
        Pedido.objects.filter(
            cliente__isnull=False,
            es_historico=False,
            fecha_entrega_prometida__gte=inicio,
            fecha_entrega_prometida__lte=fin,
        )
        .exclude(estado__es_final=True)
        .exclude(estado__nombre__in=['Borrador', 'Cancelado'])
        .select_related('libro', 'estado')
    )
    servicios_existentes = set(
        ServicioExterno.objects.filter(
            pedido__in=pedidos_publicidad,
            tipo__in=TIPOS_SERVICIO_PROVEEDOR_PROYECTADOS,
        ).values_list('pedido_id', 'tipo')
    )
    for pedido in pedidos_publicidad:
        indice = _indice_semana(pedido.fecha_entrega_prometida)
        if indice is None:
            continue
        estado = pedido.estado.nombre
        monto_proyectado = Decimal('0')
        if (
            estado in ESTADOS_ANTES_CARATULA
            and (pedido.id, 'PORTADA') not in servicios_existentes
        ):
            monto_proyectado += _decimal(parametros.get('precio_portada', Decimal('1120.40')))
        if (
            estado in ESTADOS_ANTES_ENCUADERNADO
            and (pedido.id, 'ENCUADERNADO') not in servicios_existentes
        ):
            clave = (
                'precio_encuadernacion_grueso'
                if pedido.paginas > _decimal(parametros.get('paginas_para_grueso', Decimal('300')))
                else 'precio_encuadernacion'
            )
            monto_proyectado += _decimal(parametros.get(clave, Decimal('500')))
        if (
            estado in ESTADOS_ANTES_CANTOS
            and pedido.lleva_cantos_tintados
            and (pedido.id, 'CANTOS_PINTADOS') not in servicios_existentes
        ):
            monto_proyectado += _decimal(
                parametros.get('precio_cantos_pintados', Decimal('2500'))
            )
        if monto_proyectado > 0:
            semanas[indice]['proveedores'] += monto_proyectado
            semanas[indice]['servicios_proveedor'] += 1

    gasto_mensual = _decimal(Parametro.get('gasto_operativo_fijo_mensual', Decimal('0')))
    origen_gastos_fijos = 'gasto_operativo_fijo_mensual'
    if gasto_mensual <= 0:
        gasto_mensual = Decimal('0')
        fecha_historica = hoy - timedelta(days=30)
        movimientos = MovimientoCaja.objects.filter(
            tipo='EGRESO',
            categoria='GASTO_OPERATIVO',
            fecha__date__gt=fecha_historica,
            fecha__date__lte=hoy,
        )
        for movimiento in movimientos:
            factor = tasa if movimiento.moneda == 'USD' else Decimal('1')
            gasto_mensual += _decimal(movimiento.monto) * factor
        origen_gastos_fijos = 'historico_30_dias'
    gasto_semanal = gasto_mensual / Decimal('4')

    inicio_mes = hoy.replace(day=1)
    nomina_mensual_base = (
        Empleado.objects.filter(activo=True).aggregate(
            total=Sum('salario_base')
        )['total']
        or Decimal('0')
    )
    origen_nomina = 'salarios_empleados_activos'
    palabras_adicional = (
        'bono',
        'bonificacion',
        'adicional',
        'extra',
        'incentivo',
    )

    def _texto_sin_acentos(valor):
        texto = unicodedata.normalize(
            'NFKD', str(valor or '')
        ).encode('ascii', 'ignore').decode('ascii').lower()
        return texto

    bonos_adicionales = Decimal('0')
    pagos_adicionales = PagoNomina.objects.filter(
        empleado__activo=True,
        tipo='SALARIO',
        fecha__gte=inicio_mes,
        fecha__lte=hoy,
    ).select_related('empleado')
    for pago in pagos_adicionales:
        notas = _texto_sin_acentos(pago.notas)
        if not any(palabra in notas for palabra in palabras_adicional):
            continue
        tasa_pago = _decimal(pago.tasa_aplicada)
        if tasa_pago <= 0:
            tasa_pago = tasa
        factor = tasa_pago if pago.moneda == 'USD' else Decimal('1')
        bonos_adicionales += _decimal(pago.monto_pagado) * factor

    nomina_mensual = nomina_mensual_base + bonos_adicionales
    if bonos_adicionales > 0:
        origen_nomina = 'salarios_empleados_activos_mas_bonos'
    if nomina_mensual <= 0:
        nomina_mensual = _decimal(Parametro.get('sueldo_dueno', Decimal('0')))
        origen_nomina = 'sueldo_dueno'
    dia_salario = 23
    fecha_salario = date(hoy.year, hoy.month, dia_salario)
    if fecha_salario < inicio:
        if hoy.month == 12:
            fecha_salario = date(hoy.year + 1, 1, dia_salario)
        else:
            fecha_salario = date(hoy.year, hoy.month + 1, dia_salario)
    indice_nomina = _indice_semana(fecha_salario)
    nomina_semanal = (
        nomina_mensual
        if indice_nomina is not None and 0 <= indice_nomina < len(semanas)
        else Decimal('0')
    )

    saldo = saldo_inicial
    filas = []
    for semana in semanas:
        entradas = semana['anticipos'] + semana['liquidaciones']
        nomina_semana = (
            nomina_semanal
            if semana['numero'] - 1 == indice_nomina
            else Decimal('0')
        )
        salidas = (
            semana['materiales']
            + semana['electricidad']
            + semana['proveedores']
            + gasto_semanal
            + nomina_semana
        )
        flujo_neto = entradas - salidas
        saldo += flujo_neto
        semana['gastos_fijos'] = gasto_semanal
        semana['nomina'] = nomina_semana
        semana['entradas'] = entradas
        semana['salidas'] = salidas
        semana['flujo_neto'] = flujo_neto
        semana['saldo_acumulado'] = saldo
        filas.append({
            'numero': semana['numero'],
            'semana': semana['semana'],
            'desde': semana['desde'],
            'hasta': semana['hasta'],
            'pedidos_anticipo': semana['pedidos_anticipo'],
            'pedidos_liquidacion': semana['pedidos_liquidacion'],
            'pedidos_produccion': semana['pedidos_produccion'],
            'servicios_proveedor': semana['servicios_proveedor'],
            'anticipos_cup': _float(semana['anticipos']),
            'liquidaciones_cup': _float(semana['liquidaciones']),
            'materiales_cup': _float(semana['materiales']),
            'electricidad_cup': _float(semana['electricidad']),
            'proveedores_cup': _float(semana['proveedores']),
            'gastos_fijos_cup': _float(semana['gastos_fijos']),
            'nomina_cup': _float(semana['nomina']),
            'entradas_cup': _float(semana['entradas']),
            'salidas_cup': _float(semana['salidas']),
            'flujo_neto_cup': _float(semana['flujo_neto']),
            'saldo_acumulado_cup': _float(semana['saldo_acumulado']),
            'riesgo_liquidez': semana['saldo_acumulado'] < 0,
        })

    total_entradas = sum((s['entradas'] for s in semanas), Decimal('0'))
    total_salidas = sum((s['salidas'] for s in semanas), Decimal('0'))
    primera_riesgo = next(
        (fila['semana'] for fila in filas if fila['riesgo_liquidez']), None
    )
    saldo_minimo = min((s['saldo_acumulado'] for s in semanas), default=saldo_inicial)

    return {
        'meta': {
            'desde': inicio.isoformat(),
            'hasta': fin.isoformat(),
            'fecha_inicio': inicio.isoformat(),
            'fecha_fin': fin.isoformat(),
            'tasa_cambio': float(tasa),
            'advertencia_tasa': advertencia_tasa,
            'origen_saldo_inicial': liquidez_real['origen'],
            'fecha_ultimo_arqueo': liquidez_real['fecha_ultimo_arqueo'],
            'origen_gastos_fijos': origen_gastos_fijos,
            'gasto_fijo_mensual_cup': _float(gasto_mensual),
            'gasto_fijo_semanal_cup': _float(gasto_semanal),
            'origen_nomina': origen_nomina,
            'nomina_mensual_cup': _float(nomina_mensual),
            'nomina_semanal_cup': _float(nomina_semanal),
            'bonos_adicionales_mensuales_cup': _float(bonos_adicionales),
            'metodo_anticipos': '50% del precio_venta de pedidos Borrador o Pendiente a Anticipo con entrega en la semana',
            'metodo_liquidaciones': 'saldo_pendiente de pedidos en taller o listos para entregar con entrega en la semana',
            'metodo_materiales': 'solo pedidos en taller con entrega en las próximas 4 semanas; se descuentan consumos ya registrados por pedido y stock_actual de papel, tinta, pegamento y esquineros; se compra lo que falta en Semana 1',
            'metodo_electricidad': 'electricidad_mensual se paga una vez en Semana 1; diseño excluido',
            'metodo_proveedores': 'servicios de portada, encuadernado y cantos: los ya solicitados vencen según recepción o solicitud (vencidos en Semana 1) y los no creados se asignan a la semana de entrega prevista',
            'corte_financiero': FECHA_CORTE_FINANCIERO.isoformat(),
            'referencia_corte': REFERENCIA_CORTE_FINANCIERO,
        },
        'kpis': {
            'saldo_inicial_cup': _float(saldo_inicial),
            'saldo_final_cup': _float(saldo),
            'saldo_minimo_cup': _float(saldo_minimo),
            'entradas_4_semanas_cup': _float(total_entradas),
            'salidas_4_semanas_cup': _float(total_salidas),
            'flujo_neto_4_semanas_cup': _float(total_entradas - total_salidas),
            'materiales_4_semanas_cup': _float(
                sum((s['materiales'] for s in semanas), Decimal('0'))
            ),
            'pedidos_materiales_revisados': len(materiales_detalle),
            'pedidos_con_material_faltante': sum(
                1 for item in materiales_detalle if item['suma_a_proyeccion']
            ),
            'materiales_stock_suficiente': resultado_taller['total_faltante'] <= 0,
            'pedidos_en_taller': len(pedidos_taller),
            'pedidos_en_taller_con_falta': resultado_taller['pedidos_con_falta'],
            'compras_materiales_necesarias_cup': _float(resultado_taller['total_faltante']),
            'electricidad_4_semanas_cup': _float(electricidad_mensual),
            'proveedores_4_semanas_cup': _float(
                sum((s['proveedores'] for s in semanas), Decimal('0'))
            ),
            'gastos_fijos_4_semanas_cup': _float(gasto_semanal * Decimal('4')),
            'nomina_4_semanas_cup': _float(
                sum((semana['nomina'] for semana in semanas), Decimal('0'))
            ),
            'riesgo_liquidez': primera_riesgo is not None,
            'semana_riesgo': primera_riesgo,
        },
        'materiales_detalle': {
            'criterio': 'pedidos en taller con entrega en las próximas 4 semanas; falta = requerido - consumos registrados - stock_actual disponible',
            'stock_inicial': resultado_materiales['stock_inicial'],
            'pedidos': materiales_detalle,
            'total_estimado_cup': _float(resultado_materiales['total_estimado']),
            'total_cubierto_cup': _float(resultado_materiales['total_cubierto']),
            'total_faltante_cup': _float(resultado_materiales['total_faltante']),
        },
        'inventario_alerta': {
            'necesita_comprar': resultado_taller['total_faltante'] > 0,
            'criterio': 'todos los pedidos en taller, sin límite de entrega; falta = requerido - consumos registrados - stock_actual disponible',
            'pedidos_en_taller': len(pedidos_taller),
            'pedidos_con_falta': resultado_taller['pedidos_con_falta'],
            'total_a_comprar_cup': _float(resultado_taller['total_faltante']),
            'materiales_faltantes': resultado_taller['materiales_faltantes'],
            'pedidos_afectados': [
                {
                    'pedido_id': item['pedido_id'],
                    'pedido': item['pedido'],
                    'material_faltante_cup': item['material_faltante_cup'],
                }
                for item in resultado_taller['detalle']
                if item['suma_a_proyeccion']
            ],
        },
        'semanas': filas,
    }


def generar_recomendaciones_financieras(
    desde=None,
    hasta=None,
    incluir_historial=False,
    resumen=None,
    proyeccion=None,
):
    def _dec(valor, default=Decimal('0')):
        if valor is None:
            return Decimal(default)
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal(default)

    def _float(valor):
        return float(valor.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    def _texto(valor):
        return f'${_float(valor):,.2f}'

    def _bloque(recomendacion, monto, justificacion, confianza):
        return {
            'recomendacion': recomendacion,
            'monto_sugerido': _float(max(Decimal('0'), _dec(monto))),
            'justificacion': justificacion,
            'nivel_confianza': confianza,
        }

    if resumen is None:
        resumen = dashboard_resumen(desde, hasta, incluir_historial)
    if proyeccion is None:
        proyeccion = proyeccion_flujo_caja_4_semanas()

    utilidad = ServicioUtilidadRetirable.calcular(
        desde, hasta, incluir_historial
    )
    kpis_resumen = resumen.get('kpis') or {}
    kpis_proyeccion = proyeccion.get('kpis') or {}
    meta_proyeccion = proyeccion.get('meta') or {}

    nomina_mensual = _dec(meta_proyeccion.get('nomina_mensual_cup'))
    saldo_minimo = _dec(kpis_proyeccion.get('saldo_minimo_cup'))
    margen_operativo = _dec(kpis_resumen.get('margen_operativo'))
    ingresos_mensuales = max(
        Decimal('0'), _dec(kpis_resumen.get('ingresos_caja_mes'))
    )
    origen_saldo = meta_proyeccion.get('origen_saldo_inicial', '')
    confianza_datos = 'alta' if origen_saldo == 'arqueo' else 'media'

    sueldos_validos = nomina_mensual > 0 and 'saldo_minimo_cup' in kpis_proyeccion
    confianza_sueldos = confianza_datos if sueldos_validos else 'baja'
    umbral_nomina = nomina_mensual * Decimal('3')
    excedente_nomina = saldo_minimo - umbral_nomina
    if sueldos_validos and excedente_nomina > 0:
        porcentaje_sueldos = (
            Decimal('15')
            if saldo_minimo > nomina_mensual * Decimal('4')
            else Decimal('10')
        )
        monto_sueldos = nomina_mensual * porcentaje_sueldos / Decimal('100')
        recomendacion_sueldos = (
            f'Puedes aumentar la nómina un {int(porcentaje_sueldos)}% '
            f'({_texto(monto_sueldos)} mensuales).'
        )
    else:
        monto_sueldos = Decimal('0')
        recomendacion_sueldos = 'No aumentes la nómina en este momento.'
    justificacion_sueldos = (
        f'Excedente de nómina: {_texto(excedente_nomina)}. '
        f'El saldo mínimo proyectado a 4 semanas es {_texto(saldo_minimo)} '
        f'frente a 3 veces la nómina actual de {_texto(nomina_mensual)}.'
    )

    marketing_valido = (
        'margen_operativo' in kpis_resumen
        and 'ingresos_caja_mes' in kpis_resumen
        and 'saldo_minimo_cup' in kpis_proyeccion
    )
    confianza_marketing = confianza_datos if marketing_valido else 'baja'
    if (
        marketing_valido
        and margen_operativo > Decimal('40')
        and saldo_minimo > 0
        and ingresos_mensuales > 0
    ):
        porcentaje_marketing = (
            Decimal('10')
            if margen_operativo >= Decimal('50')
            and saldo_minimo >= nomina_mensual * Decimal('3')
            else Decimal('5')
        )
        monto_marketing = (
            ingresos_mensuales * porcentaje_marketing / Decimal('100')
        )
        recomendacion_marketing = (
            f'Puedes invertir {int(porcentaje_marketing)}% de los ingresos '
            f'mensuales ({_texto(monto_marketing)}) en marketing.'
        )
    else:
        monto_marketing = Decimal('0')
        recomendacion_marketing = (
            'No es recomendable aumentar el presupuesto de marketing ahora.'
        )
    justificacion_marketing = (
        f'Presupuesto de crecimiento calculado sobre ingresos de caja del mes de '
        f'{_texto(ingresos_mensuales)}. Margen operativo {_float(margen_operativo):.1f}% '
        f'y saldo mínimo proyectado {_texto(saldo_minimo)}.'
    )

    utilidad_disponible = max(
        Decimal('0'), _dec(utilidad.get('utilidad_retirable'))
    )
    efectivo = _dec((utilidad.get('efectivo') or {}).get('total_cup'))
    obligaciones = _dec(
        (utilidad.get('obligaciones') or {}).get('total_con_reserva')
    )
    utilidad_acumulada = _dec(
        (utilidad.get('utilidad_acumulada') or {}).get('total')
    )
    confianza_utilidades = (
        confianza_datos if 'utilidad_retirable' in utilidad else 'baja'
    )
    if utilidad_disponible > 0:
        monto_utilidades = utilidad_disponible * Decimal('0.5')
        recomendacion_utilidades = (
            f'Puedes retirar {_texto(monto_utilidades)} como utilidad '
            '(50% del excedente disponible).'
        )
    else:
        monto_utilidades = Decimal('0')
        recomendacion_utilidades = (
            'No puedes retirar utilidades en este momento.'
        )
    justificacion_utilidades = (
        f'Con efectivo real de {_texto(efectivo)}, obligaciones con reserva de '
        f'{_texto(obligaciones)} y utilidad acumulada de '
        f'{_texto(utilidad_acumulada)}, MIN(efectivo - obligaciones - reserva, '
        f'utilidad acumulada) da {_texto(utilidad_disponible)}.'
    )

    return {
        'sueldos': _bloque(
            recomendacion_sueldos,
            monto_sueldos,
            justificacion_sueldos,
            confianza_sueldos,
        ),
        'marketing': _bloque(
            recomendacion_marketing,
            monto_marketing,
            justificacion_marketing,
            confianza_marketing,
        ),
        'utilidades': _bloque(
            recomendacion_utilidades,
            monto_utilidades,
            justificacion_utilidades,
            confianza_utilidades,
        ),
    }


def resumen_para_ia(
    desde=None,
    hasta=None,
    incluir_historial=False,
    resumen=None,
    proyeccion=None,
    utilidad=None,
    recomendaciones=None,
    tasa=None,
    advertencia_tasa=None,
):
    def _dec(valor, default=Decimal('0')):
        if valor is None or valor == '':
            return Decimal(default)
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal(default)

    def _num(valor):
        return float(_dec(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    def _texto(valor):
        return f'${_num(valor):,.2f}'

    if tasa is None or advertencia_tasa is None:
        tasa_auto, advertencia_auto = tasa_cambio()
        tasa = tasa_auto if tasa is None else tasa
        advertencia_tasa = (
            advertencia_auto if advertencia_tasa is None else advertencia_tasa
        )
    if resumen is None:
        resumen = dashboard_resumen(desde, hasta, incluir_historial)
    if proyeccion is None:
        proyeccion = proyeccion_flujo_caja_4_semanas()
    if utilidad is None:
        utilidad = ServicioUtilidadRetirable.calcular(
            desde, hasta, incluir_historial
        )
    if recomendaciones is None:
        recomendaciones = (
            resumen.get('recomendaciones')
            or generar_recomendaciones_financieras(
                desde,
                hasta,
                incluir_historial,
                resumen=resumen,
                proyeccion=proyeccion,
            )
        )

    kpis = resumen.get('kpis') or {}
    meta_resumen = resumen.get('meta') or {}
    kpis_proyeccion = proyeccion.get('kpis') or {}
    meta_proyeccion = proyeccion.get('meta') or {}
    efectivo = utilidad.get('efectivo') or {}
    obligaciones = utilidad.get('obligaciones') or {}
    utilidad_acumulada = utilidad.get('utilidad_acumulada') or {}
    inventario = proyeccion.get('inventario_alerta') or {}

    liquidez_real = _dec(efectivo.get('total_cup'))
    nomina_mensual = _dec(meta_proyeccion.get('nomina_mensual_cup'))
    bonos = _dec(meta_proyeccion.get('bonos_adicionales_mensuales_cup'))
    gasto_fijo = _dec(meta_proyeccion.get('gasto_fijo_mensual_cup'))
    electricidad = _dec(kpis_proyeccion.get('electricidad_4_semanas_cup'))
    costo_fijo_mensual = nomina_mensual + gasto_fijo + electricidad
    obligaciones_con_reserva = _dec(obligaciones.get('total_con_reserva'))
    saldo_minimo = _dec(kpis_proyeccion.get('saldo_minimo_cup'))

    fondo_por_nomina = nomina_mensual * Decimal('3')
    fondo_operativo = costo_fijo_mensual * Decimal('3')
    fondo_integral = fondo_operativo + obligaciones_con_reserva
    brecha_operativa = fondo_operativo - liquidez_real
    brecha_integral = fondo_integral - liquidez_real

    contexto = {
        'desde': meta_resumen.get('desde', ''),
        'hasta': meta_resumen.get('hasta', ''),
        'modo': meta_resumen.get('modo', ''),
        'moneda_base': 'CUP',
        'tasa_cambio': _num(tasa),
        'advertencia_tasa': advertencia_tasa or '',
        'fecha_corte_financiero': FECHA_CORTE_FINANCIERO.isoformat(),
        'referencia_corte': REFERENCIA_CORTE_FINANCIERO,
        'generado_en': timezone.now().isoformat(),
    }
    liquidez = {
        'efectivo_real_total_cup': _num(liquidez_real),
        'saldo_caja_cup': _num(kpis.get('saldo_caja_cup')),
        'saldo_caja_usd': _num(kpis.get('saldo_caja_usd')),
        'saldo_caja_usd_equiv_cup': _num(kpis.get('saldo_caja_usd_equiv_cup')),
        'total_disponible_cup': _num(kpis.get('total_disponible_cup')),
        'efectivo_fisico_ultimo_arqueo_cup': _num(
            kpis.get('efectivo_ultimo_arqueo_cup')
        ),
        'transferencia_tarjeta_ultimo_arqueo_cup': _num(
            kpis.get('tarjeta_ultimo_arqueo_cup')
        ),
        'origen': meta_proyeccion.get('origen_saldo_inicial', ''),
        'fecha_ultimo_arqueo': (
            kpis.get('fecha_ultimo_arqueo')
            or meta_proyeccion.get('fecha_ultimo_arqueo')
            or ''
        ),
    }
    costos_mensuales = {
        'nomina_mensual_cup': _num(nomina_mensual),
        'bonos_adicionales_cup': _num(bonos),
        'origen_nomina': meta_proyeccion.get('origen_nomina', ''),
        'gasto_fijo_mensual_cup': _num(gasto_fijo),
        'origen_gastos_fijos': meta_proyeccion.get('origen_gastos_fijos', ''),
        'electricidad_mensual_cup': _num(electricidad),
        'costo_fijo_total_mensual_cup': _num(costo_fijo_mensual),
    }
    obligaciones_y_reserva = {
        'deuda_proveedores_cup': _num(obligaciones.get('deuda_proveedores')),
        'salarios_pendientes_cup': _num(obligaciones.get('salarios_pendientes')),
        'gasto_fijo_mensual_cup': _num(obligaciones.get('gasto_fijo_mensual')),
        'total_obligaciones_cup': _num(obligaciones.get('total')),
        'reserva_porcentaje': _num(obligaciones.get('reserva_porcentaje')),
        'reserva_cup': _num(obligaciones.get('reserva')),
        'total_con_reserva_cup': _num(obligaciones_con_reserva),
    }
    flujo = {
        'saldo_inicial_cup': _num(kpis_proyeccion.get('saldo_inicial_cup')),
        'saldo_minimo_cup': _num(saldo_minimo),
        'saldo_final_cup': _num(kpis_proyeccion.get('saldo_final_cup')),
        'entradas_4_semanas_cup': _num(
            kpis_proyeccion.get('entradas_4_semanas_cup')
        ),
        'salidas_4_semanas_cup': _num(
            kpis_proyeccion.get('salidas_4_semanas_cup')
        ),
        'flujo_neto_4_semanas_cup': _num(
            kpis_proyeccion.get('flujo_neto_4_semanas_cup')
        ),
        'riesgo_liquidez': bool(kpis_proyeccion.get('riesgo_liquidez')),
        'semana_riesgo': kpis_proyeccion.get('semana_riesgo'),
    }
    fondo_minimo = {
        'fondo_por_nomina_3x_cup': _num(fondo_por_nomina),
        'fondo_operativo_3_meses_cup': _num(fondo_operativo),
        'fondo_integral_con_obligaciones_cup': _num(fondo_integral),
        'fondo_recomendado_cup': _num(fondo_operativo),
        'liquidez_real_cup': _num(liquidez_real),
        'brecha_operativa_cup': _num(brecha_operativa),
        'brecha_integral_cup': _num(brecha_integral),
        'alcanza_fondo_operativo': brecha_operativa <= 0,
    }
    rentabilidad = {
        'margen_operativo_pct': _num(kpis.get('margen_operativo')),
        'ingresos_caja_mes_cup': _num(kpis.get('ingresos_caja_mes')),
        'utilidad_acumulada_cup': _num(utilidad_acumulada.get('total')),
        'utilidad_retirable_cup': _num(utilidad.get('utilidad_retirable')),
        'deuda_clientes_cup': _num(kpis.get('deuda_clientes')),
        'dinero_proyectado_cup': _num(kpis.get('dinero_proyectado')),
    }
    inventario_resumen = {
        'necesita_comprar': bool(inventario.get('necesita_comprar')),
        'pedidos_en_taller': int(inventario.get('pedidos_en_taller') or 0),
        'pedidos_con_falta': int(inventario.get('pedidos_con_falta') or 0),
        'total_a_comprar_cup': _num(inventario.get('total_a_comprar_cup')),
    }
    reglas = {
        'fondo_minimo_operativo': (
            '3 * (nomina_mensual_cup + gasto_fijo_mensual_cup + '
            'electricidad_mensual_cup)'
        ),
        'aumento_sueldos': (
            'si saldo_minimo_cup > 3 * nomina_mensual_cup, sugerir 10% o 15% '
            'de la nomina mensual'
        ),
        'marketing': (
            'si margen_operativo_pct > 40 y saldo_minimo_cup > 0, sugerir 5% o '
            '10% de ingresos_caja_mes_cup'
        ),
        'retiro_utilidades': (
            '50% de MIN(efectivo_real - obligaciones_con_reserva, '
            'utilidad_acumulada)'
        ),
        'reserva_obligaciones_pct': _num(obligaciones.get('reserva_porcentaje')),
    }
    advertencias = [
        'La liquidez real puede incluir transferencias o tarjeta cuando viene de arqueo; usa efectivo_fisico_ultimo_arqueo_cup si necesitas efectivo fisico.',
        'El saldo minimo a 4 semanas es una proyeccion con pedidos actuales y no depende de los filtros de fecha del dashboard.',
        'Si origen_gastos_fijos es historico_30_dias, el gasto fijo se estimo de movimientos recientes y no de un parametro configurado.',
        'El diseno queda excluido del flujo; la electricidad se paga una sola vez al mes en la Semana 1.',
        'La utilidad retirable ya descuenta obligaciones con reserva; no vuelvas a restar esas obligaciones al dar el consejo.',
    ]
    brecha_texto = (
        _texto(brecha_operativa) if brecha_operativa > 0 else 'sin brecha'
    )
    lineas_recomendaciones = [
        (
            f'- {clave}: {bloque.get("recomendacion", "")} '
            f'Monto {_texto(bloque.get("monto_sugerido"))}. '
            f'Confianza {bloque.get("nivel_confianza", "")}. '
            f'{bloque.get("justificacion", "")}'
        )
        for clave, bloque in (recomendaciones or {}).items()
    ]
    prompt_para_ia = '\n'.join([
        'Actua como asesor financiero conservador de una editorial y encuadernacion en Cuba.',
        'Usa solo estos datos, en CUP salvo que se indique lo contrario. No inventes cifras.',
        'Responde con: 1) fondo minimo que debe mantener, 2) si puede aumentar salarios y cuanto, 3) cuanto invertir en marketing, 4) cuanto retirar como utilidad, 5) riesgos y proximos pasos.',
        f'Liquidez real: {_texto(liquidez_real)}. Saldo minimo proyectado a 4 semanas: {_texto(saldo_minimo)}.',
        f'Nomina mensual: {_texto(nomina_mensual)}. Gasto fijo mensual: {_texto(gasto_fijo)}. Electricidad mensual: {_texto(electricidad)}.',
        f'Obligaciones con reserva: {_texto(obligaciones_con_reserva)}. Margen operativo: {_num(kpis.get("margen_operativo")):.1f}%. Ingresos de caja del mes: {_texto(kpis.get("ingresos_caja_mes"))}.',
        f'Fondo operativo minimo calculado: {_texto(fondo_operativo)}. Fondo integral con obligaciones: {_texto(fondo_integral)}. Brecha operativa: {brecha_texto}.',
        'Reglas del negocio: ' + ' '.join(f'{clave} = {valor}.' for clave, valor in reglas.items()),
        'Recomendaciones ya calculadas por el sistema:',
        *lineas_recomendaciones,
        'Advertencias: ' + ' '.join(advertencias),
    ])

    return {
        'instrucciones': (
            'Este resumen es compacto y autosuficiente. Usalo como contexto para '
            'asesorar sobre liquidez, salarios, marketing y retiro de utilidades.'
        ),
        'prompt_para_ia': prompt_para_ia,
        'contexto': contexto,
        'liquidez': liquidez,
        'costos_mensuales': costos_mensuales,
        'obligaciones_y_reserva': obligaciones_y_reserva,
        'flujo_proyectado_4_semanas': flujo,
        'fondo_minimo': fondo_minimo,
        'rentabilidad': rentabilidad,
        'inventario': inventario_resumen,
        'recomendaciones': recomendaciones,
        'reglas_usadas': reglas,
        'advertencias': advertencias,
    }
