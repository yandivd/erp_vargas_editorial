import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    Q,
    Count,
    Sum,
    F,
    IntegerField,
    Max,
    Prefetch,
    ProtectedError,
)
from django.db.models.functions import Cast
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from datetime import timedelta
from rest_framework import status, viewsets
from rest_framework.decorators import (
    action,
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from clientes.models import Cliente, Lead, TarjetaFidelidad
from clientes.services import (
    ServicioFidelidad,
    ServicioLeads,
    distribucion_clientes_occidente,
)
from core.anulaciones import ServicioAnulacion
from core.api import obtener_dashboard_data
from core.api_utils import payload_paginacion
from core.busqueda import expresion_busqueda, normalizar_busqueda
from core.models import Banner, Parametro, EventoCatalogo
from core.oficina import generar_briefing_oficina, generar_respuesta_oficina
from core.services import (
    CATEGORIA_VUELTO_CLIENTE,
    Q_NO_EGRESO_OPERATIVO,
    Q_NO_INGRESO_OPERATIVO,
    calcular_materiales_criticos,
    dashboard_distribucion_utilidades,
    depreciacion_activos_mensual,
    generar_recomendaciones_financieras,
    movimientos_para_kpi,
    parse_fecha,
    pedidos_estancados_queryset,
    ServicioUtilidadRetirable,
    total_para_kpi,
    dashboard_control_financiero,
    dashboard_control_operativo,
    normalizar_periodo,
)
from empleados.models import Empleado, PagoNomina
from finanzas.models import ActivoFijo, CierreCaja, GastoOperativo, MovimientoCaja, RetiroUtilidad
from finanzas.services import ServicioFinanzas
from inventario.models import Material, MovimientoInventario
from inventario.services import ServicioInventario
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
from pedidos.services import (
    PROVEEDOR_POR_SERVICIO,
    CosteadorPedido,
    ProveedorServicioRequerido,
    ServicioPedido,
    costo_mensajeria_para_cliente,
    costo_mensajeria_para_municipio,
    obtener_historial_medidas_lomo,
    precio_usd_recomendado,
    procesar_medidas_lomo,
    provincia_para_municipio,
    redondear_cup_50,
    ubicacion_para_cliente,
)
from proveedores.models import Proveedor

from .serializers import (
    DENOMINACIONES_BILLETES,
    ESTADOS_NO_TALLER,
    ActivoFijoV1Serializer,
    AjusteFidelidadSerializer,
    AnticipoV1Serializer,
    CambiarEstadoMasivoSerializer,
    CambiarEstadoSerializer,
    CierreCajaV1Serializer,
    ClienteCreateV1Serializer,
    ClienteDetailV1Serializer,
    ClienteListV1Serializer,
    ConfirmarEntregaSerializer,
    EmpleadoV1Serializer,
    CrearEntregaSerializer,
    EntregaDetailV1Serializer,
    EntregaListV1Serializer,
    EstadoParaleloSerializer,
    EstadoV1Serializer,
    LeadV1Serializer,
    LibroListV1Serializer,
    LoteServicioV1Serializer,
    MovimientoCajaV1Serializer,
    PagarEmpleadoSerializer,
    PagoNominaV1Serializer,
    PedidoCreateSerializer,
    PedidoDetailV1Serializer,
    PedidoListV1Serializer,
    ProcesarLomosSerializer,
    CheckoutPublicoSerializer,
    ConfirmarPagoPedidoSerializer,
    ConfirmarPedidosMasivoSerializer,
    ProveedorV1Serializer,
    RegistrarAnticipoSerializer,
    RegistrarArqueoSerializer,
    RegistrarCompraDivisaSerializer,
    RegistrarMovimientoCajaSerializer,
    RegistrarVentaDivisaSerializer,
    RegistrarRetiroUtilidadSerializer,
    RetiroUtilidadV1Serializer,
    TiendaPedidoSerializer,
)


logger = logging.getLogger(__name__)


def _rol_usuario(user):
    if user.is_superuser:
        return 'admin'
    if user.is_staff:
        return 'staff'
    grupo = user.groups.first()
    return grupo.name if grupo else 'usuario'


def _nombre_usuario(user):
    if not user:
        return ''
    nombre = user.get_full_name().strip()
    return nombre or user.username


def _nombre_por_grupo(grupos, fallback=''):
    User = get_user_model()
    for grupo in grupos:
        user = (
            User.objects.filter(groups__name__iexact=grupo)
            .order_by('id')
            .first()
        )
        if user:
            return _nombre_usuario(user)
    return fallback


def _es_verdadero(value):
    if value is None:
        return False
    return str(value).strip().lower() in ('1', 'true', 'yes', 'si', 'sí')


def _mes_actual_texto():
    meses = (
        'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
        'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
    )
    hoy = timezone.localdate()
    return f'{meses[hoy.month - 1]} {hoy.year}'


def _parametros_costo():
    tasa = float(ServicioFinanzas.obtener_tasa_usd_cup())
    return {
        'paginas_por_hoja': int(Parametro.get('paginas_por_hoja', 4)),
        'precio_papel_paquete_usd': float(Parametro.get('precio_papel_paquete_usd', 4)),
        'hojas_por_paquete': float(Parametro.get('hojas_por_paquete', 500)),
        'precio_tinta_litro_usd': float(Parametro.get('precio_tinta_litro_usd', 40)),
        'rinde_tinta_paginas': float(Parametro.get('rinde_tinta_paginas', 35000)),
        'precio_pegamento_usd': float(Parametro.get('precio_pegamento_usd', 8)),
        'rinde_pegamento_lomos': float(Parametro.get('rinde_pegamento_lomos', 70)),
        'esquineros_por_libro': float(Parametro.get('esquineros_por_libro', 4)),
        'esquineros_por_paquete': float(Parametro.get('esquineros_por_paquete', 100)),
        'precio_esquineros_paquete_usd': float(Parametro.get('precio_esquineros_paquete_usd', 6)),
        'precio_cantos_pintados_usd': float(Parametro.get('precio_cantos_pintados_usd', 5)),
        'precio_portada_usd': float(Parametro.get('precio_portada_usd', 2)),
        'paginas_para_grueso': float(Parametro.get('paginas_para_grueso', 300)),
        'precio_encuadernacion_usd': float(Parametro.get('precio_encuadernacion_usd', 1)),
        'precio_encuadernacion_grueso_usd': float(Parametro.get('precio_encuadernacion_grueso_usd', 1)),
        'electricidad_mensual_usd': float(Parametro.get('electricidad_mensual_usd', 2)),
        'libros_por_mes_estimado': float(Parametro.get('libros_por_mes_estimado', 30)),
        'precio_diseno_usd': float(Parametro.get('precio_diseno_usd', 1)),
        'paginas_min': float(Parametro.get('paginas_min', 100)),
        'paginas_max': float(Parametro.get('paginas_max', 1000)),
        'margen_min': float(Parametro.get('margen_min', 0.8)),
        'margen_max': float(Parametro.get('margen_max', 2.0)),
        'tasa_cambio': tasa,
        # Compatibilidad temporal CUP
        'precio_papel_paquete': float(Parametro.get('precio_papel_paquete', 1800)),
        'precio_tinta_litro': float(Parametro.get('precio_tinta_litro', 17500)),
        'precio_pegamento': float(Parametro.get('precio_pegamento', 3500)),
        'precio_cantos_pintados': float(Parametro.get('precio_cantos_pintados', 2500)),
        'precio_portada': float(Parametro.get('precio_portada', Decimal('1120.40'))),
        'precio_encuadernacion': float(Parametro.get('precio_encuadernacion', 500)),
        'precio_encuadernacion_grueso': float(Parametro.get('precio_encuadernacion_grueso', 500)),
        'electricidad_mensual': float(Parametro.get('electricidad_mensual', 1000)),
        'precio_diseno': float(Parametro.get('precio_diseno', 500)),
    }


def _calcular_costo_paginas(paginas, lleva_cantos_tintados=False, lleva_esquineros=False):
    libro_temp = Book(paginas=paginas)
    pedido_temp = Pedido(
        libro=libro_temp,
        lleva_cantos_tintados=lleva_cantos_tintados,
        lleva_esquineros=lleva_esquineros,
        cantidad=1,
        precio_venta=0,
    )
    costeador = CosteadorPedido(pedido_temp)
    resultado = costeador.calcular()
    precio_sugerido = costeador.calcular_precio_sugerido()
    resultado['paginas'] = paginas
    resultado['precio_sugerido'] = float(precio_sugerido)
    resultado['precio_sugerido_usd'] = float(precio_usd_recomendado(precio_sugerido))
    resultado['anticipo_sugerido'] = float(round(precio_sugerido / 2, 2))
    return resultado


def _primer_error_serializer(errors):
    for value in errors.values():
        if isinstance(value, (list, tuple)) and value:
            return str(value[0])
        return str(value)
    return 'Datos inválidos.'


def _proveedores_para_seleccion(proveedores):
    return [
        {
            'id': proveedor.id,
            'nombre': proveedor.nombre,
            'tipo': proveedor.tipo,
            'tipo_label': proveedor.get_tipo_display(),
        }
        for proveedor in proveedores
    ]


def _datos_mensaje_confirmacion(pedido):
    return {
        'pedido_id': pedido.id,
        'referencia_externa': pedido.referencia_externa,
        'cliente_id': pedido.cliente_id,
        'cliente_nombre': pedido.cliente.nombre if pedido.cliente_id else '',
        'cliente_telefono': pedido.cliente.telefono if pedido.cliente_id else '',
        'tipo_entrega': pedido.tipo_entrega,
        'direccion_entrega': pedido.direccion_completa,
        'nombre_receptor': pedido.nombre_receptor,
        'telefono_receptor': pedido.telefono_receptor,
        'libro_titulo': pedido.libro.titulo if pedido.libro_id else 'Stock',
        'cantidad': pedido.cantidad,
    }


def _siguiente_referencia():
    ultima = (
        Pedido.objects.filter(referencia_externa__regex=r'^\d+$')
        .annotate(ref_num=Cast('referencia_externa', output_field=IntegerField()))
        .order_by('-ref_num')
        .values_list('ref_num', flat=True)
        .first()
    )
    return (ultima + 1) if ultima else 1


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def me(request):
    user = request.user
    return Response({
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'rol': _rol_usuario(user),
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
        'groups': list(user.groups.values_list('name', flat=True)),
    })


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def fidelidad_publica(request, token):
    tarjeta = get_object_or_404(
        TarjetaFidelidad.objects.select_related('cliente'),
        token=token,
    )
    estado = ServicioFidelidad.estado(tarjeta.cliente)

    return Response({
        'ok': True,
        'data': {
            'cliente_nombre': tarjeta.cliente.nombre,
            'fecha_actualizacion': tarjeta.fecha_actualizacion,
            **estado,
        },
    })


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def fidelidad_buscar_por_telefono(request):
    telefono = (request.query_params.get('telefono') or '').strip()
    digitos = ''.join(caracter for caracter in telefono if caracter.isdigit())

    if len(digitos) < 6:
        return Response(
            {'ok': False, 'error': 'No encontramos una tarjeta con ese número'},
            status=status.HTTP_404_NOT_FOUND,
        )

    tarjeta_encontrada = None
    tarjetas = TarjetaFidelidad.objects.select_related('cliente').order_by('id')
    for tarjeta in tarjetas:
        digitos_cliente = ''.join(
            caracter
            for caracter in (tarjeta.cliente.telefono or '')
            if caracter.isdigit()
        )
        coincide = digitos in digitos_cliente
        if not coincide and len(digitos) >= 8 and len(digitos_cliente) >= 8:
            coincide = digitos[-8:] == digitos_cliente[-8:]
        if coincide:
            tarjeta_encontrada = tarjeta
            break

    if tarjeta_encontrada is None:
        return Response(
            {'ok': False, 'error': 'No encontramos una tarjeta con ese número'},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response({
        'ok': True,
        'data': {
            'token': str(tarjeta_encontrada.token),
            'cliente_id': tarjeta_encontrada.cliente_id,
            'cliente_nombre': tarjeta_encontrada.cliente.nombre,
        },
    })


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def tarjeta_qr(request):
    from erp.utils.qr import generar_qr_png

    url = f"{settings.FRONTEND_URL.rstrip('/')}/tarjeta"
    response = HttpResponse(generar_qr_png(url), content_type='image/png')
    response['Content-Disposition'] = 'attachment; filename="qr-tarjeta.png"'
    return response


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def materiales_criticos(request):
    return Response({'ok': True, 'data': calcular_materiales_criticos()})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def dashboard_control_operativo_view(request):
    desde_raw = request.GET.get('desde', '')
    hasta_raw = request.GET.get('hasta', '')
    modo_raw = request.GET.get('modo', '')
    if not desde_raw and not hasta_raw and not modo_raw:
        modo_raw = 'mensual'
    desde, hasta, modo = normalizar_periodo(desde_raw, hasta_raw, modo_raw)
    incluir_historial = str(request.GET.get('incluir_historial', '')).lower() in ('1', 'true', 'yes', 'si', 'sí')
    if modo == 'global':
        incluir_historial = True
    data = dashboard_control_operativo(desde, hasta, incluir_historial=incluir_historial)
    data.setdefault('meta', {})
    data['meta'].update({
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'modo': modo,
    })
    return Response({'ok': True, 'data': data})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def dashboard_control_financiero_view(request):
    desde, hasta, modo = normalizar_periodo(
        request.GET.get('desde', ''),
        request.GET.get('hasta', ''),
        request.GET.get('modo', ''),
    )
    incluir_historial = str(request.GET.get('incluir_historial', '')).lower() in ('1', 'true', 'yes', 'si', 'sí')
    if modo == 'global':
        incluir_historial = True
    data = dashboard_control_financiero(desde, hasta, incluir_historial=incluir_historial)
    data.setdefault('meta', {})
    data['meta'].update({
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'modo': modo,
    })
    return Response({'ok': True, 'data': data})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def dashboard(request, tab='resumen'):
    try:
        data = obtener_dashboard_data(
            tab,
            request.GET.get('desde', ''),
            request.GET.get('hasta', ''),
            request.GET.get('modo', ''),
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response({'ok': True, 'data': data})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def oficina_briefing(request):
    try:
        agentes = generar_briefing_oficina(
            request.GET.get('desde', ''),
            request.GET.get('hasta', ''),
            request.GET.get('modo', ''),
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception as error:
        logger.exception('Error inesperado generando el briefing de oficina')
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return Response({'ok': True, 'data': agentes})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def oficina_informe_lunes(request):
    from django.core.cache import cache
    from core.services import generar_informe_lunes
    informe = cache.get('oficina_informe_lunes_latest')
    if not informe:
        try:
            informe = generar_informe_lunes()
            cache.set('oficina_informe_lunes_latest', informe, 60 * 60 * 24 * 14)
        except Exception as error:
            logger.exception('Error generando informe semanal lunes')
            return Response({'ok': False, 'error': str(error)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return Response({'ok': True, 'data': informe})


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def oficina_chat(request):
    payload = request.data if isinstance(request.data, dict) else {}
    mensaje = payload.get('mensaje')
    if not isinstance(mensaje, str) or not mensaje.strip():
        return Response(
            {'ok': False, 'error': 'El campo "mensaje" es obligatorio.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    historial = payload.get('historial') or []
    if not isinstance(historial, list):
        historial = []

    try:
        respuesta = generar_respuesta_oficina(
            mensaje.strip(),
            historial=historial,
            desde_str=request.GET.get('desde', ''),
            hasta_str=request.GET.get('hasta', ''),
            modo_str=request.GET.get('modo', ''),
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception as error:
        logger.exception('Error inesperado en el chat de oficina')
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return Response({'ok': True, 'data': respuesta})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def recomendaciones_financieras(request):
    data = generar_recomendaciones_financieras(
        desde=parse_fecha(request.GET.get('desde')),
        hasta=parse_fecha(request.GET.get('hasta')),
        incluir_historial=request.GET.get('modo') == 'global',
    )
    return Response({'ok': True, 'data': data})


@api_view(['GET', 'POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def retiros_utilidades(request):
    if request.method == 'GET':
        data = dashboard_distribucion_utilidades(
            request.GET.get('desde', ''),
            request.GET.get('hasta', ''),
            incluir_historial=request.GET.get('modo') == 'global',
        )
        return Response({'ok': True, 'data': data})

    serializer = RegistrarRetiroUtilidadSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    try:
        retiro = ServicioUtilidadRetirable.registrar(
            propietario_id=datos['propietario_id'],
            importe=datos['importe'],
            moneda=datos['moneda'],
            metodo=datos['metodo'],
            observaciones=datos.get('observaciones', ''),
            tasa_cambio_aplicada=datos.get('tasa'),
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {'ok': True, 'data': RetiroUtilidadV1Serializer(retiro).data},
        status=status.HTTP_201_CREATED,
    )


class CatalogoPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'per_page'
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response({
            'ok': True,
            'data': data,
            'pagination': {
                'count': self.page.paginator.count,
                'page': self.page.number,
                'num_pages': self.page.paginator.num_pages,
                'per_page': self.page.paginator.per_page,
                'start_index': self.page.start_index(),
                'end_index': self.page.end_index(),
                'has_next': self.page.has_next(),
                'has_previous': self.page.has_previous(),
            },
        })


def _libro_publico_data(libro, request):
    return {
        'id': libro.id,
        'titulo': libro.titulo,
        'autor': libro.autor or '',
        'descripcion': libro.descripcion or '',
        'paginas': libro.paginas,
        'precio': str(libro.precio),
        'precio_usd': str(libro.precio_usd),
        'precio_cup_referencia': int(getattr(libro, 'precio_cup_referencia', libro.precio or 0)),
        'imagen': (
            request.build_absolute_uri(libro.imagen.url)
            if libro.imagen
            else None
        ),
        'imagen_base': libro.imagen_base or None,
        'imagen_con_esquineros': libro.imagen_con_esquineros or None,
        'imagen_con_cantos': libro.imagen_con_cantos or None,
        'disponible': libro.disponible,
        'edicion_especial': bool(getattr(libro, 'edicion_especial', False)),
    }


def _libros_comprados_junto_a(libro_ids, excluir_ids):
    if not libro_ids:
        return Book.objects.none()

    clientes = (
        Pedido.objects.filter(
            libro_id__in=libro_ids,
            cliente__isnull=False,
        )
        .values_list('cliente_id', flat=True)
        .distinct()
    )

    return (
        Book.objects.filter(
            pedidos__cliente_id__in=clientes,
            pedidos__cliente__isnull=False,
            disponible=True,
            oculto_catalogo=False,
        )
        .exclude(id__in=excluir_ids)
        .annotate(compras=Count('pedidos__cliente', distinct=True))
        .order_by('-compras', 'titulo', 'id')
    )


@api_view(['GET'])
@permission_classes([AllowAny])
def catalogo(request):
    libros = Book.objects.filter(oculto_catalogo=False)
    if _es_verdadero(request.query_params.get('edicion_especial')):
        libros = libros.filter(edicion_especial=True)
    busqueda = request.query_params.get('q', '').strip()
    if busqueda:
        termino = normalizar_busqueda(busqueda)
        libros = libros.annotate(
            busqueda_titulo=expresion_busqueda('titulo'),
            busqueda_autor=expresion_busqueda('autor'),
        ).filter(
            Q(busqueda_titulo__contains=termino) | Q(busqueda_autor__contains=termino)
        )

    ordering = request.query_params.get('ordering', '').strip()
    seed = request.query_params.get('seed', '').strip()

    if ordering == '-ventas':
        libros = libros.annotate(
            ventas=Count(
                'pedidos',
                filter=~Q(
                    pedidos__estado__nombre__in=['Cancelado', 'Borrador']
                ),
            )
        ).order_by('-ventas', 'titulo', 'id')
        paginador = CatalogoPagination()
        pagina = paginador.paginate_queryset(libros, request, view=catalogo)
        data = [_libro_publico_data(libro, request) for libro in pagina]
        return paginador.get_paginated_response(data)

    if ordering == 'random':
        import random

        ids = list(libros.values_list('id', flat=True))
        rng = random.Random(seed or 'catalogo')
        rng.shuffle(ids)

        from django.core.paginator import Paginator

        paginador = CatalogoPagination()
        try:
            per_page = paginador.get_page_size(request)
        except Exception:
            per_page = paginador.page_size

        paginator = Paginator(ids, per_page)
        page_number = paginador.get_page_number(request, paginator)
        page = paginator.get_page(page_number)

        page_ids = list(page.object_list)
        libros_by_id = {
            libro.id: libro
            for libro in Book.objects.filter(id__in=page_ids, oculto_catalogo=False)
        }
        page_books = [libros_by_id[i] for i in page_ids if i in libros_by_id]
        data = [_libro_publico_data(libro, request) for libro in page_books]

        return Response({
            'ok': True,
            'data': data,
            'pagination': {
                'count': paginator.count,
                'page': page.number,
                'num_pages': paginator.num_pages,
                'per_page': paginator.per_page,
                'start_index': page.start_index() if paginator.count else 0,
                'end_index': page.end_index() if paginator.count else 0,
                'has_next': page.has_next(),
                'has_previous': page.has_previous(),
            },
        })

    libros = libros.order_by('titulo', 'id')
    paginador = CatalogoPagination()
    pagina = paginador.paginate_queryset(libros, request, view=catalogo)
    data = [_libro_publico_data(libro, request) for libro in pagina]

    return paginador.get_paginated_response(data)


@api_view(['GET'])
@permission_classes([AllowAny])
def catalogo_libro(request, pk):
    libro = get_object_or_404(Book, pk=pk, oculto_catalogo=False)
    return Response({'ok': True, 'data': _libro_publico_data(libro, request)})


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def catalogo_consejos(request):
    from core.models import ConsejoCatalogo

    consejos = ConsejoCatalogo.objects.filter(activo=True).order_by('orden', 'id')
    return Response({
        'ok': True,
        'data': [
            {'id': consejo.id, 'texto': consejo.texto}
            for consejo in consejos
        ],
    })


def _consejo_data(consejo):
    return {
        'id': consejo.id,
        'texto': consejo.texto,
        'activo': consejo.activo,
        'orden': consejo.orden,
    }


def _consejo_texto(payload):
    return str(payload.get('texto', '') or '').strip()[:280]


def _consejo_orden(payload, default=0):
    try:
        return max(0, int(payload.get('orden', default) or 0))
    except (ValueError, TypeError):
        return max(0, int(default or 0))


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def configuracion_consejos(request):
    from core.models import ConsejoCatalogo

    if request.method == 'POST':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        texto = _consejo_texto(request.data)
        if not texto:
            return Response({'ok': False, 'error': 'El texto del consejo es obligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        consejo = ConsejoCatalogo.objects.create(
            texto=texto,
            activo=_config_bool(request.data.get('activo', True), True),
            orden=_consejo_orden(request.data),
        )
        return Response(
            {'ok': True, 'data': {'consejo': _consejo_data(consejo)}},
            status=status.HTTP_201_CREATED,
        )

    todos = _config_bool(request.query_params.get('todos', False))
    consejos = ConsejoCatalogo.objects.all() if todos else ConsejoCatalogo.objects.filter(activo=True)
    return Response({
        'ok': True,
        'data': {'consejos': [_consejo_data(consejo) for consejo in consejos.order_by('orden', 'id')]},
    })


@api_view(['PUT', 'PATCH', 'DELETE'])
@permission_classes([AllowAny])
def configuracion_consejo_detalle(request, pk):
    from core.models import ConsejoCatalogo

    if not request.user or not request.user.is_authenticated:
        return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
    consejo = get_object_or_404(ConsejoCatalogo, pk=pk)

    if request.method == 'DELETE':
        consejo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    if 'texto' in request.data:
        texto = _consejo_texto(request.data)
        if not texto:
            return Response({'ok': False, 'error': 'El texto del consejo es obligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        consejo.texto = texto
    if 'activo' in request.data:
        consejo.activo = _config_bool(request.data.get('activo'), consejo.activo)
    if 'orden' in request.data:
        consejo.orden = _consejo_orden(request.data, consejo.orden)
    consejo.save()
    return Response({'ok': True, 'data': {'consejo': _consejo_data(consejo)}})


def _catalogo_sesion_hash(request, payload=None):
    # Identificador anónimo estable por cliente para dedupe simple.
    raw = (
        request.headers.get('X-Catalog-Session')
        or (payload or {}).get('sesion')
        or request.COOKIES.get('vargas_catalogo_sid')
        or (request.META.get('REMOTE_ADDR') or '')
    )
    raw = str(raw).strip()[:128]
    if not raw:
        return ''
    import hashlib
    return hashlib.sha256(raw.encode('utf-8', errors='ignore')).hexdigest()


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def catalogo_evento(request):
    TIPOS = {'view_libro', 'add_to_cart', 'add_favorito', 'checkout'}
    payload = request.data if isinstance(request.data, dict) else {}
    tipo = str(payload.get('tipo') or '').strip()
    if tipo not in TIPOS:
        return Response({'ok': False, 'error': 'Tipo de evento inválido.'}, status=status.HTTP_400_BAD_REQUEST)

    libro = None
    libro_id = payload.get('libro_id')
    if libro_id in (None, '', 0, '0'):
        libro_id = None
    if libro_id is not None:
        try:
            libro_id = int(libro_id)
        except (TypeError, ValueError):
            return Response({'ok': False, 'error': 'libro_id inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        libro = Book.objects.filter(pk=libro_id, oculto_catalogo=False).first()
        if not libro:
            return Response({'ok': False, 'error': 'Libro no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
    elif tipo in {'view_libro', 'add_to_cart', 'add_favorito'}:
        return Response({'ok': False, 'error': 'libro_id es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

    meta = payload.get('meta')
    if not isinstance(meta, dict):
        meta = {}
    # meta pequeña y segura
    meta_limpia = {}
    for k, v in list(meta.items())[:10]:
        if isinstance(k, str) and isinstance(v, (str, int, float, bool)) and len(k) <= 40:
            meta_limpia[k[:40]] = v if not isinstance(v, str) else v[:120]

    sesion_hash = _catalogo_sesion_hash(request, payload)

    # Dedupe vistas: 1 por libro+sesión cada 30 minutos
    if tipo == 'view_libro' and libro and sesion_hash:
        desde = timezone.now() - timedelta(minutes=30)
        ya = EventoCatalogo.objects.filter(
            tipo=tipo, libro=libro, sesion_hash=sesion_hash, created_at__gte=desde,
        ).exists()
        if ya:
            return Response({'ok': True, 'data': {'deduped': True}})

    ev = EventoCatalogo.objects.create(
        tipo=tipo,
        libro=libro,
        sesion_hash=sesion_hash,
        meta=meta_limpia,
    )
    return Response({'ok': True, 'data': {'id': ev.id}}, status=status.HTTP_201_CREATED)

@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def checkout_publico(request):
    if not _catalogo_config()['habilitado']:
        return Response({'ok': False, 'error': 'El catálogo está cerrado en este momento.'}, status=status.HTTP_403_FORBIDDEN)
    serializer = CheckoutPublicoSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = serializer.validated_data
    try:
        resultado = ServicioPedido.crear_pedido_por_confirmar(
            cliente_nombre=data['nombre'],
            telefono=data['telefono'],
            provincia=data.get('provincia', ''),
            municipio=data.get('municipio', ''),
            direccion=data.get('direccion', ''),
            notas=data.get('notas', ''),
            items=data.get('items', []),
            mensaje_cliente=data.get('mensaje_cliente', ''),
            calle=data.get('calle', ''),
            entre_calles=data.get('entre_calles', ''),
            edificio=data.get('edificio', ''),
            apto_o_casa=data.get('apto_o_casa', ''),
            es_edificio=data.get('es_edificio', False),
            tipo_entrega=data.get('tipo_entrega', 'DOMICILIO_PROPIO'),
            entrega_otra_persona=data.get('entrega_otra_persona', False),
            nombre_receptor=data.get('nombre_receptor', ''),
            telefono_receptor=data.get('telefono_receptor', ''),
            direccion_receptor=data.get('direccion_receptor', ''),
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception:
        logger.exception('Error creando pedido por confirmar desde checkout público')
        return Response(
            {
                'ok': False,
                'error': 'No se pudo registrar el pedido. Inténtalo de nuevo.',
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    pedidos = resultado['pedidos']
    return Response(
        {
            'ok': True,
            'data': {
                'pedido_ids': [p.id for p in pedidos],
                'total_cup': float(resultado['total_cup']),
                'estado': 'Por Confirmar',
            },
        },
        status=status.HTTP_201_CREATED,
    )


TEMA_DECORACION_MAP = {'1': 'navidad', '2': 'halloween', '0': 'ninguno'}
TEMA_DECORACION_REVERSE = {v: k for k, v in TEMA_DECORACION_MAP.items()}


def _acabados_config():
    from inventario.services import ServicioInventario

    def _on(clave, default=True):
        val = Parametro.get(clave, Decimal('1') if default else Decimal('0'))
        try:
            return Decimal(str(val)) != Decimal('0')
        except Exception:
            return default
    stock_bajo = ServicioInventario.esquineros_stock_bajo()
    esquineros_config = _on('acabado_esquineros_habilitado', True)
    cantos_config = _on('acabado_cantos_pintados_habilitado', True)
    return {
        'esquineros': esquineros_config and not stock_bajo,
        'cantos_pintados': False,
        'esquineros_configurado': esquineros_config,
        'cantos_pintados_configurado': cantos_config,
        'esquineros_stock_bajo': stock_bajo,
    }


CATALOGO_MENSAJE_DEFAULT = "Hoy estamos cerrados. Pero pronto volveremos. Gracias."


def _catalogo_config():
    raw = Parametro.get('catalogo_habilitado', Decimal('1'))
    try:
        habilitado = Decimal(str(raw)) != Decimal('0')
    except Exception:
        habilitado = str(raw).strip() not in ('0', '0.0', '0.0000', 'false', 'False')
    p = Parametro.objects.filter(clave='catalogo_mensaje_cerrado').first()
    mensaje = ((p.descripcion or '').strip() if p else '') or CATALOGO_MENSAJE_DEFAULT
    return {'habilitado': habilitado, 'mensaje': mensaje}


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def configuracion_mensajeria(request):
    from core.models import TarifaMensajeria
    from core.ubicaciones import MUNICIPIOS_POR_PROVINCIA
    if request.method == 'PUT':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        items = request.data.get('tarifas', [])
        if not isinstance(items, list):
            return Response({'ok': False, 'error': 'Formato inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        for item in items:
            provincia = str(item.get('provincia', '')).strip()
            municipio = str(item.get('municipio', '')).strip()
            if provincia not in MUNICIPIOS_POR_PROVINCIA or municipio not in MUNICIPIOS_POR_PROVINCIA[provincia]:
                continue
            try:
                costo = Decimal(str(item.get('costo', 0)))
            except Exception:
                costo = Decimal('0')
            TarifaMensajeria.objects.update_or_create(
                provincia=provincia, municipio=municipio,
                defaults={'costo': max(Decimal('0'), costo)},
            )
    tarifas = []
    existentes = {(t.provincia, t.municipio): float(t.costo) for t in TarifaMensajeria.objects.all()}
    for provincia, municipios in MUNICIPIOS_POR_PROVINCIA.items():
        for municipio in municipios:
            tarifas.append({
                'provincia': provincia,
                'municipio': municipio,
                'costo': existentes.get((provincia, municipio), 0),
            })
    return Response({'ok': True, 'data': {'tarifas': tarifas}})


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def configuracion_decoracion(request):
    if request.method == 'PUT':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        tema = str(request.data.get('tema', '')).strip().lower()
        if tema not in TEMA_DECORACION_REVERSE:
            return Response({'ok': False, 'error': 'Tema inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        Parametro.objects.update_or_create(
            clave='decoracion_tema',
            defaults={'valor': Decimal(TEMA_DECORACION_REVERSE[tema]), 'descripcion': 'Tema visual del catálogo/fidelidad'},
        )
        return Response({'ok': True, 'data': {'tema': tema}})

    valor = Parametro.get('decoracion_tema', Decimal('1'))
    try:
        key = str(int(Decimal(str(valor))))
    except Exception:
        key = '1'
    tema = TEMA_DECORACION_MAP.get(key, 'navidad')
    return Response({'ok': True, 'data': {'tema': tema}})


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def configuracion_acabados(request):
    if request.method == 'PUT':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        esquineros = _config_bool(request.data.get('esquineros'), True)
        cantos = _config_bool(request.data.get('cantos_pintados'), True)
        Parametro.objects.update_or_create(
            clave='acabado_esquineros_habilitado',
            defaults={'valor': Decimal('1') if esquineros else Decimal('0'), 'descripcion': 'Habilitar opción de esquineros en catálogo'},
        )
        Parametro.objects.update_or_create(
            clave='acabado_cantos_pintados_habilitado',
            defaults={'valor': Decimal('1') if cantos else Decimal('0'), 'descripcion': 'Habilitar opción de cantos pintados en catálogo'},
        )
        return Response({'ok': True, 'data': _acabados_config()})

    return Response({'ok': True, 'data': _acabados_config()})


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def configuracion_catalogo(request):
    if request.method == 'PUT':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        habilitado = _config_bool(request.data.get('habilitado'), True)
        mensaje = str(request.data.get('mensaje', '') or '').strip() or CATALOGO_MENSAJE_DEFAULT
        Parametro.objects.update_or_create(
            clave='catalogo_habilitado',
            defaults={'valor': Decimal('1') if habilitado else Decimal('0'), 'descripcion': 'Habilitar catálogo público'},
        )
        # Guardamos el mensaje en descripcion para no requerir migración de esquema.
        Parametro.objects.update_or_create(
            clave='catalogo_mensaje_cerrado',
            defaults={'valor': Decimal('0'), 'descripcion': mensaje},
        )
        return Response({'ok': True, 'data': {'habilitado': habilitado, 'mensaje': mensaje}})

    return Response({'ok': True, 'data': _catalogo_config()})


def _config_bool(valor, default=False):
    if isinstance(valor, bool):
        return valor
    texto = str(valor or '').strip().lower()
    if texto in ('1', 'true', 'si', 'sí', 'yes', 'on'):
        return True
    if texto in ('0', 'false', 'no', 'off'):
        return False
    return default


def _banner_imagen_url(banner, request):
    valor = str(banner.imagen_url or '').strip()
    if not valor:
        return ''
    if valor.startswith('/'):
        return request.build_absolute_uri(valor)
    return valor


def _banner_data(banner, request):
    imagen = _banner_imagen_url(banner, request)
    return {
        'id': banner.id,
        'titulo': banner.titulo,
        'imagen': imagen,
        'imagen_url': banner.imagen_url,
        'activo': banner.activo,
        'orden': banner.orden,
    }


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def configuracion_parametros(request):
    if request.method == 'PUT':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        if isinstance(request.data, list):
            items = request.data
        elif isinstance(request.data, dict):
            items = request.data.get('parametros', [])
        else:
            items = []
        if not isinstance(items, list):
            return Response({'ok': False, 'error': 'Formato inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        guardados = []
        for item in items:
            if not isinstance(item, dict):
                continue
            clave = str(item.get('clave', '')).strip()[:100]
            if not clave:
                continue
            try:
                valor = Decimal(str(item.get('valor', 0)))
            except (InvalidOperation, ValueError, TypeError):
                return Response(
                    {'ok': False, 'error': f'Valor inválido para {clave}.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            Parametro.objects.update_or_create(
                clave=clave,
                defaults={
                    'valor': valor,
                    'descripcion': str(item.get('descripcion', ''))[:300],
                },
            )
            guardados.append(clave)
        return Response({'ok': True, 'data': {'guardados': guardados}})

    parametros = [
        {
            'clave': parametro.clave,
            'valor': float(parametro.valor),
            'descripcion': parametro.descripcion,
            'fecha_actualizacion': parametro.fecha_actualizacion.isoformat(),
        }
        for parametro in Parametro.objects.all().order_by('clave')
    ]
    return Response({'ok': True, 'data': {'parametros': parametros}})


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def configuracion_banners(request):
    if request.method == 'POST':
        if not request.user or not request.user.is_authenticated:
            return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
        imagen_url = str(request.data.get('imagen_url', '') or '').strip()[:500]
        if not imagen_url:
            return Response({'ok': False, 'error': 'La URL de la imagen es obligatoria.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            orden = int(request.data.get('orden', 0) or 0)
        except (ValueError, TypeError):
            orden = 0
        banner = Banner.objects.create(
            titulo=str(request.data.get('titulo', ''))[:200],
            activo=_config_bool(request.data.get('activo', True), True),
            orden=max(0, orden),
            imagen_url=imagen_url,
        )
        return Response(
            {'ok': True, 'data': {'banner': _banner_data(banner, request)}},
            status=status.HTTP_201_CREATED,
        )

    todos = _config_bool(request.query_params.get('todos', False))
    banners = Banner.objects.all() if todos else Banner.objects.filter(activo=True)
    data = []
    for banner in banners:
        if not todos and not banner.imagen_url:
            continue
        data.append(_banner_data(banner, request))
    return Response({'ok': True, 'data': {'banners': data}})


@api_view(['PUT', 'PATCH', 'DELETE'])
@permission_classes([AllowAny])
def configuracion_banner_detalle(request, pk):
    if not request.user or not request.user.is_authenticated:
        return Response({'ok': False, 'error': 'Autenticación requerida.'}, status=status.HTTP_401_UNAUTHORIZED)
    banner = get_object_or_404(Banner, pk=pk)

    if request.method == 'DELETE':
        banner.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    if 'titulo' in request.data:
        banner.titulo = str(request.data.get('titulo', ''))[:200]
    if 'activo' in request.data:
        banner.activo = _config_bool(request.data.get('activo'), banner.activo)
    if 'orden' in request.data:
        try:
            banner.orden = max(0, int(request.data.get('orden') or 0))
        except (ValueError, TypeError):
            pass
    if 'imagen_url' in request.data:
        banner.imagen_url = str(request.data.get('imagen_url', '') or '').strip()[:500]
    banner.save()
    return Response({'ok': True, 'data': {'banner': _banner_data(banner, request)}})


@api_view(['GET'])
@permission_classes([AllowAny])
def catalogo_recomendaciones(request, pk):
    libro = get_object_or_404(Book, pk=pk, oculto_catalogo=False)

    favoritos_ids = []
    for valor in request.query_params.get('favoritos', '').split(','):
        valor = valor.strip()
        if valor.isdigit():
            favoritos_ids.append(int(valor))
    favoritos_ids = [
        favorito_id
        for favorito_id in dict.fromkeys(favoritos_ids)
        if favorito_id != libro.id
    ]

    excluir_ids = {libro.id, *favoritos_ids}
    recomendados = []

    def agregar(queryset):
        for candidato in queryset:
            if candidato.id in excluir_ids:
                continue
            excluir_ids.add(candidato.id)
            recomendados.append(candidato)
            if len(recomendados) >= 3:
                return

    agregar(_libros_comprados_junto_a([libro.id], excluir_ids))

    if len(recomendados) < 3 and favoritos_ids:
        agregar(_libros_comprados_junto_a(favoritos_ids, excluir_ids))

    if len(recomendados) < 3 and libro.autor:
        agregar(
            Book.objects.filter(
                autor__iexact=libro.autor,
                disponible=True,
                oculto_catalogo=False,
            )
            .exclude(id__in=excluir_ids)
            .order_by('?')
        )

    categoria = getattr(libro, 'categoria', None)
    if len(recomendados) < 3 and categoria:
        agregar(
            Book.objects.filter(
                categoria=categoria,
                disponible=True,
                oculto_catalogo=False,
            )
            .exclude(id__in=excluir_ids)
            .order_by('?')
        )

    if len(recomendados) < 3 and favoritos_ids:
        autores_favoritos = (
            Book.objects.filter(id__in=favoritos_ids, oculto_catalogo=False)
            .exclude(autor='')
            .values_list('autor', flat=True)
        )
        agregar(
            Book.objects.filter(
                autor__in=autores_favoritos,
                disponible=True,
                oculto_catalogo=False,
            )
            .exclude(id__in=excluir_ids)
            .order_by('?')
        )

    if len(recomendados) < 3:
        agregar(
            Book.objects.filter(disponible=True, oculto_catalogo=False)
            .exclude(id__in=excluir_ids)
            .order_by('?')
        )

    return Response({
        'ok': True,
        'data': [
            _libro_publico_data(item, request)
            for item in recomendados[:3]
        ],
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def inventario(request):
    busqueda = request.query_params.get('search', '').strip()
    materiales = Material.objects.filter(activo=True).order_by('nombre')

    if busqueda:
        materiales = materiales.filter(Q(nombre__icontains=busqueda))

    if str(request.query_params.get('all') or '') == '1':
        data = [
            {
                'id': material.id,
                'nombre': material.nombre,
                'unidad_medida': material.unidad_medida,
                'stock_actual': float(material.stock_actual),
                'stock_minimo': float(material.stock_minimo),
                'stock_bajo': bool(material.stock_bajo),
                'alerta': bool(material.stock_bajo),
                'consumo_por_rango': bool(material.consumo_por_rango),
            }
            for material in materiales
        ]
        return Response({'ok': True, 'data': {'materiales': data}})

    paginador = Paginator(materiales, int(request.query_params.get('per_page') or 20))
    pagina = paginador.get_page(request.query_params.get('page'))

    data = [
        {
            'id': material.id,
            'nombre': material.nombre,
            'unidad_medida': material.unidad_medida,
            'stock_actual': float(material.stock_actual),
            'stock_minimo': float(material.stock_minimo),
            'stock_bajo': bool(material.stock_bajo),
            'alerta': bool(material.stock_bajo),
            'consumo_por_rango': bool(material.consumo_por_rango),
        }
        for material in pagina
    ]

    return Response({
        'ok': True,
        'data': {'materiales': data},
        'pagination': {
            'count': paginador.count,
            'page': pagina.number,
            'num_pages': paginador.num_pages,
            'per_page': paginador.per_page,
            'start_index': pagina.start_index() if paginador.count else 0,
            'end_index': pagina.end_index() if paginador.count else 0,
            'has_next': pagina.has_next(),
            'has_previous': pagina.has_previous(),
        },
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def inventario_movimiento(request):
    try:
        material_id = int(request.data.get('material_id'))
        tipo = str(request.data.get('tipo') or '').strip().upper()
        cantidad = Decimal(str(request.data.get('cantidad') or 0))
        motivo = str(request.data.get('motivo') or '')
        pedido_id = request.data.get('pedido_id') or None
        pedido_hasta_id = request.data.get('pedido_hasta_id') or None
        consumo_por_rango_raw = request.data.get('consumo_por_rango', None)
        if consumo_por_rango_raw is None:
            consumo_por_rango = None
        elif isinstance(consumo_por_rango_raw, str):
            consumo_por_rango = consumo_por_rango_raw.strip().lower() in (
                '1', 'true', 'on', 'yes', 'si', 'sí',
            )
        else:
            consumo_por_rango = bool(consumo_por_rango_raw)
        costo_unitario = Decimal(str(request.data.get('costo_unitario') or 0))
        proveedor_id = request.data.get('proveedor_id') or None
    except (ValueError, TypeError, InvalidOperation):
        return Response(
            {'ok': False, 'error': 'Datos inválidos para el movimiento de inventario.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if tipo not in ('ENTRADA', 'SALIDA', 'AJUSTE'):
        return Response(
            {'ok': False, 'error': 'El tipo debe ser ENTRADA, SALIDA o AJUSTE.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if tipo == 'AJUSTE':
        if cantidad < 0:
            return Response(
                {'ok': False, 'error': 'El stock ajustado no puede ser negativo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    elif cantidad <= 0:
        return Response(
            {'ok': False, 'error': 'La cantidad debe ser mayor a cero.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    material = get_object_or_404(Material, id=material_id)

    proveedor = None
    if proveedor_id is not None and str(proveedor_id) != '':
        proveedor = get_object_or_404(Proveedor, id=proveedor_id)

    if tipo == 'SALIDA' and cantidad > material.stock_actual:
        return Response(
            {'ok': False, 'error': 'No hay suficiente stock para la salida.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    pedido = None
    if tipo == 'SALIDA' and pedido_id is not None and str(pedido_id) != '':
        pedido = get_object_or_404(Pedido, id=pedido_id)

    pedido_hasta = None
    if tipo == 'SALIDA' and pedido_hasta_id is not None and str(pedido_hasta_id) != '':
        if pedido is None:
            return Response(
                {
                    'ok': False,
                    'error': (
                        'Selecciona el pedido inicial antes del pedido final.'
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        pedido_hasta = get_object_or_404(Pedido, id=pedido_hasta_id)

    try:
        with transaction.atomic():
            if tipo == 'SALIDA':
                movimiento = ServicioInventario.registrar_consumo(
                    material,
                    cantidad,
                    pedido,
                    motivo=motivo,
                    usuario=request.user,
                    consumo_por_rango=consumo_por_rango,
                    pedido_hasta=pedido_hasta,
                )
            else:
                movimiento = MovimientoInventario.objects.create(
                    material=material,
                    tipo=tipo,
                    cantidad=cantidad,
                    costo_unitario=(
                        costo_unitario
                        if tipo == 'ENTRADA' and costo_unitario > 0
                        else material.costo_promedio
                    ),
                    pedido=pedido,
                    motivo=motivo,
                    usuario=request.user,
                )

            if tipo == 'ENTRADA' and costo_unitario > 0:
                MovimientoCaja.objects.create(
                    tipo='EGRESO',
                    categoria='COMPRA_MATERIAL',
                    monto=cantidad * costo_unitario,
                    metodo='EFECTIVO',
                    concepto=f'Compra de {material.nombre} ({cantidad} {material.unidad_medida})',
                    proveedor=proveedor,
                )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response({
        'ok': True,
        'data': {
            'movimiento': {
                'id': movimiento.id,
                'tipo': movimiento.tipo,
                'cantidad': float(movimiento.cantidad),
                'costo_total': float(movimiento.costo_total),
                'motivo': movimiento.motivo,
                'pedido_id': movimiento.pedido_id,
                'pedido_hasta_id': movimiento.pedido_hasta_id,
                'es_consumo_rango': movimiento.es_consumo_rango,
            },
            'material': {
                'id': material.id,
                'stock_actual': float(material.stock_actual),
                'stock_minimo': float(material.stock_minimo),
                'stock_bajo': bool(material.stock_bajo),
                'alerta': bool(material.stock_bajo),
            },
        },
    }, status=status.HTTP_201_CREATED)


@api_view(['POST', 'PATCH'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def inventario_movimiento_costo(request, movimiento_id):
    movimiento = get_object_or_404(
        MovimientoInventario.objects.select_related('material'),
        id=movimiento_id,
    )

    raw_costo = request.data.get('costo_unitario')
    if raw_costo is None or str(raw_costo).strip() == '':
        return Response(
            {'ok': False, 'error': 'Indica el costo unitario a corregir.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        costo_unitario = Decimal(str(raw_costo))
    except (ValueError, TypeError, InvalidOperation):
        return Response(
            {'ok': False, 'error': 'El costo unitario no es válido.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if costo_unitario < 0:
        return Response(
            {'ok': False, 'error': 'El costo unitario no puede ser negativo.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    material = movimiento.material
    costo_anterior = movimiento.costo_unitario

    with transaction.atomic():
        movimiento.costo_unitario = costo_unitario
        movimiento.costo_total = movimiento.cantidad * costo_unitario
        movimiento.save(update_fields=['costo_unitario', 'costo_total'])

        if movimiento.tipo == 'ENTRADA' and material.stock_actual > 0:
            material.refresh_from_db()
            delta = (costo_unitario - costo_anterior) * movimiento.cantidad
            promedio = material.costo_promedio + delta / material.stock_actual
            material.costo_promedio = max(promedio, Decimal('0'))
            material.save(update_fields=['costo_promedio'])

        material.refresh_from_db()

    cache.clear()

    return Response({
        'ok': True,
        'data': {
            'movimiento': {
                'id': movimiento.id,
                'tipo': movimiento.tipo,
                'cantidad': float(movimiento.cantidad),
                'costo_unitario': float(movimiento.costo_unitario),
                'costo_total': float(movimiento.costo_total),
            },
            'material': {
                'id': material.id,
                'stock_actual': float(material.stock_actual),
                'costo_promedio': float(material.costo_promedio),
            },
        },
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def inventario_historial(request, material_id):
    material = get_object_or_404(Material, id=material_id)
    movimientos = (
        MovimientoInventario.objects.filter(material=material)
        .select_related('pedido', 'pedido_hasta', 'usuario')
        .order_by('-fecha')
    )

    data = [
        {
            'id': movimiento.id,
            'fecha': movimiento.fecha.isoformat(),
            'tipo': movimiento.tipo,
            'tipo_label': movimiento.get_tipo_display(),
            'cantidad': float(movimiento.cantidad),
            'costo_unitario': float(movimiento.costo_unitario),
            'costo_total': float(movimiento.costo_total),
            'motivo': movimiento.motivo,
            'es_consumo_rango': movimiento.es_consumo_rango,
            'pedido': (
                {
                    'id': movimiento.pedido_id,
                    'referencia_externa': movimiento.pedido.referencia_externa,
                }
                if movimiento.pedido_id
                else None
            ),
            'pedido_hasta': (
                {
                    'id': movimiento.pedido_hasta_id,
                    'referencia_externa': (
                        movimiento.pedido_hasta.referencia_externa
                    ),
                }
                if movimiento.pedido_hasta_id
                else None
            ),
            'usuario': (
                {
                    'id': movimiento.usuario_id,
                    'nombre': _nombre_usuario(movimiento.usuario),
                }
                if movimiento.usuario_id
                else None
            ),
        }
        for movimiento in movimientos
    ]

    return Response({
        'ok': True,
        'data': {
            'material': {
                'id': material.id,
                'nombre': material.nombre,
                'unidad_medida': material.unidad_medida,
                'stock_actual': float(material.stock_actual),
                'stock_minimo': float(material.stock_minimo),
                'stock_bajo': bool(material.stock_bajo),
                'costo_promedio': float(material.costo_promedio),
                'consumo_por_rango': bool(material.consumo_por_rango),
            },
            'movimientos': data,
        },
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def inventario_orden_trabajo(request, movimiento_id):
    movimiento = get_object_or_404(
        MovimientoInventario.objects.select_related(
            'material',
            'pedido',
            'pedido_hasta',
            'usuario',
        ),
        id=movimiento_id,
    )
    solicitante = _nombre_usuario(movimiento.usuario)
    almacenero = _nombre_por_grupo(
        ('ALMACENERO', 'ALMACEN', 'ALMACÉN'),
        fallback=getattr(settings, 'ALMACENERO_NOMBRE', '') or solicitante,
    )
    ceo = _nombre_por_grupo(
        ('CEO', 'GERENTE', 'DIRECTOR'),
        fallback=getattr(settings, 'CEO_NOMBRE', ''),
    )

    return Response({
        'ok': True,
        'data': {
            'movimiento': {
                'id': movimiento.id,
                'tipo': movimiento.tipo,
                'tipo_label': movimiento.get_tipo_display(),
                'fecha': movimiento.fecha.isoformat(),
                'cantidad': float(movimiento.cantidad),
                'motivo': movimiento.motivo,
            },
            'material': {
                'id': movimiento.material_id,
                'nombre': movimiento.material.nombre,
                'unidad_medida': movimiento.material.unidad_medida,
            },
            'pedido': (
                {
                    'id': movimiento.pedido_id,
                    'referencia_externa': movimiento.pedido.referencia_externa,
                }
                if movimiento.pedido_id
                else None
            ),
            'pedido_hasta': (
                {
                    'id': movimiento.pedido_hasta_id,
                    'referencia_externa': (
                        movimiento.pedido_hasta.referencia_externa
                    ),
                }
                if movimiento.pedido_hasta_id
                else None
            ),
            'es_consumo_rango': movimiento.es_consumo_rango,
            'solicitante': solicitante,
            'almacenero': almacenero,
            'ceo': ceo,
        },
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def tienda(request):
    pedidos = (
        Pedido.objects.filter(
            estado__nombre='En Stock',
            cliente__isnull=True,
        )
        .select_related('cliente', 'libro', 'estado')
        .order_by('-fecha_pedido')
    )
    data = TiendaPedidoSerializer(pedidos, many=True, context={'request': request}).data
    return Response({'ok': True, 'data': data})


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def tienda_vender(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk)
    monto_cup = Decimal(str(request.data.get('monto_cup') or 0))
    monto_usd = Decimal(str(request.data.get('monto_usd') or 0))
    tasa_aplicada = request.data.get('tasa_aplicada')
    metodo = request.data.get('metodo') or 'EFECTIVO'
    cliente_id = request.data.get('cliente_id')

    resultado = ServicioPedido.vender_stock(
        pedido,
        monto_cup=monto_cup,
        monto_usd=monto_usd,
        tasa_aplicada=tasa_aplicada,
        metodo=metodo,
        usuario=request.user.username,
        notas=request.data.get('notas') or 'Venta en tienda',
        cliente_id=cliente_id,
    )

    return Response({
        'ok': True,
        'data': {
            'pedido': PedidoDetailV1Serializer(pedido).data,
            # Convertimos el objeto MovimientoCaja a un diccionario
            'movimiento': {
                'id': resultado['movimiento'].id,
                'monto': float(resultado['movimiento'].monto),
                'moneda': resultado['movimiento'].moneda,
                'concepto': resultado['movimiento'].concepto,
            },
            # Hacemos lo mismo con la lista de movimientos (si existe)
            'movimientos': [
                {
                    'id': mov.id,
                    'monto': float(mov.monto),
                    'moneda': mov.moneda,
                    'concepto': mov.concepto,
                }
                for mov in resultado['movimientos']
            ],
            'monto_cup': float(resultado['monto_cup']),
            'monto_usd': float(resultado['monto_usd']),
            'total_cup': float(resultado['total_cup']),
            'aplicado_cup': float(resultado['aplicado_cup']),
            'vuelto_cup': float(resultado['vuelto_cup']),
            'tasa': float(resultado['tasa']) if resultado['tasa'] is not None else None,
        },
    }, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def entregas(request):
    tab = request.query_params.get('tab', 'pendientes')
    queryset = (
        Entrega.objects.select_related('cliente')
        .prefetch_related('pedidos')
        .order_by('-fecha_creacion')
    )

    if tab == 'historial':
        queryset = queryset.filter(entregado=True)
    elif tab == 'pendientes':
        queryset = queryset.filter(entregado=False)

    data = EntregaListV1Serializer(queryset, many=True).data
    return Response({'ok': True, 'data': data})


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def entrega_pedidos_disponibles(request):
    pedidos = (
        Pedido.objects.filter(
            estado__nombre='Listo para Entregar',
            cliente__isnull=False,
        )
        .exclude(entregas__isnull=False)
        .select_related('cliente', 'libro', 'estado')
        .order_by(
            'cliente__nombre',
            F('referencia_externa').asc(nulls_last=True),
            'id',
        )
    )
    return Response({
        'ok': True,
        'data': PedidoListV1Serializer(pedidos, many=True).data,
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def entrega_detalle(request, pk):
    entrega = get_object_or_404(
        Entrega.objects.select_related('cliente').prefetch_related(
            'pedidos__libro',
            'pedidos__estado',
            'pedidos__cliente',
            'pedidos__servicios_externos__proveedor',
            'pedidos__servicios_externos__lote',
        ),
        pk=pk,
    )
    return Response({
        'ok': True,
        'data': EntregaDetailV1Serializer(entrega).data,
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def entrega_confirmar(request, pk):
    entrega = get_object_or_404(Entrega, pk=pk)
    serializer = ConfirmarEntregaSerializer(data=request.data)

    if not serializer.is_valid():
        return Response(
            {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data

    try:
        resultado = ServicioPedido.confirmar_entrega(
            entrega,
            monto_cup=datos.get('monto_cup') or Decimal('0'),
            monto_usd=datos.get('monto_usd') or Decimal('0'),
            tasa_aplicada=datos.get('tasa_aplicada'),
            metodo=datos.get('metodo') or 'EFECTIVO',
            usuario=request.user.username,
            notas=datos.get('notas') or '',
        )
    except (ValueError, Estado.DoesNotExist) as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    entrega = (
        Entrega.objects.select_related('cliente').prefetch_related(
            'pedidos__libro',
            'pedidos__estado',
            'pedidos__cliente',
            'pedidos__servicios_externos__proveedor',
            'pedidos__servicios_externos__lote',
        ).get(pk=entrega.pk)
    )

    return Response({
        'ok': True,
        'data': {
            'entrega': EntregaDetailV1Serializer(entrega).data,
            'pago': {
                'monto_cup': float(resultado['monto_cup']),
                'monto_usd': float(resultado['monto_usd']),
                'total_cup': float(resultado['total_cup']),
                'aplicado_cup': float(resultado['aplicado_cup']),
                'excedente_cup': float(resultado['excedente_cup']),
                'vuelto_cup': float(resultado['vuelto_cup']),
                'propina_cup': float(resultado['propina_cup']),
                'tasa': (
                    float(resultado['tasa'])
                    if resultado['tasa'] is not None
                    else None
                ),
                'saldo_pedidos': float(resultado['saldo_pedidos']),
                'costo_mensajeria': float(resultado['costo_mensajeria']),
                'total_a_cobrar': float(resultado['total_a_cobrar']),
            },
            'movimientos': AnticipoV1Serializer(
                resultado['movimientos'],
                many=True,
            ).data,
        },
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def entrega_crear(request):
    serializer = CrearEntregaSerializer(data=request.data)

    if not serializer.is_valid():
        return Response(
            {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    pedidos = list(
        Pedido.objects.filter(id__in=datos['pedido_ids'])
        .select_related('cliente', 'estado')
    )

    if len(pedidos) != len(datos['pedido_ids']):
        return Response(
            {'ok': False, 'error': 'Algunos pedidos no existen.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if Pedido.objects.filter(
        id__in=datos['pedido_ids'],
        entregas__isnull=False,
    ).exists():
        return Response(
            {
                'ok': False,
                'error': 'Algunos pedidos ya pertenecen a otra entrega.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if any(
        pedido.estado is None
        or pedido.estado.nombre != 'Listo para Entregar'
        for pedido in pedidos
    ):
        return Response(
            {
                'ok': False,
                'error': 'Solo se pueden entregar pedidos en estado '
                '"Listo para Entregar".',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    clientes = {pedido.cliente_id for pedido in pedidos if pedido.cliente_id}
    if len(clientes) > 1:
        return Response(
            {
                'ok': False,
                'error': 'Todos los pedidos deben ser del mismo cliente.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not clientes:
        return Response(
            {
                'ok': False,
                'error': 'Los pedidos deben tener un cliente asignado.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    cliente = next((pedido.cliente for pedido in pedidos if pedido.cliente_id), None)
    provincia = (datos.get('provincia') or '').strip()
    municipio = (datos.get('municipio') or '').strip()

    provincia_cliente, municipio_cliente = ubicacion_para_cliente(cliente)
    if not provincia:
        provincia = provincia_cliente
    if not municipio:
        municipio = municipio_cliente
    if municipio and not provincia:
        provincia = provincia_para_municipio(municipio)

    costo_mensajeria = datos.get('costo_mensajeria')
    if costo_mensajeria is None:
        if municipio:
            costo_mensajeria = costo_mensajeria_para_municipio(
                municipio,
                provincia,
            )
        else:
            costo_mensajeria = costo_mensajeria_para_cliente(cliente)

    direccion = (datos.get('direccion') or '').strip()
    if not direccion:
        direccion = (cliente.direccion or '').strip()
    if not direccion:
        return Response(
            {
                'ok': False,
                'error': (
                    'El cliente no tiene dirección registrada. '
                    'Indica una dirección de entrega.'
                ),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        entrega = Entrega.objects.create(
            cliente=cliente,
            direccion=direccion,
            provincia=provincia,
            municipio=municipio,
            costo_mensajeria=costo_mensajeria,
            fecha_entrega=datos.get('fecha_entrega'),
            notas=datos.get('notas') or '',
        )
        entrega.pedidos.set(pedidos)

    entrega = (
        Entrega.objects.select_related('cliente').prefetch_related(
            'pedidos__libro',
            'pedidos__estado',
            'pedidos__cliente',
            'pedidos__servicios_externos__proveedor',
            'pedidos__servicios_externos__lote',
        ).get(pk=entrega.pk)
    )

    return Response(
        {
            'ok': True,
            'data': EntregaDetailV1Serializer(entrega).data,
        },
        status=status.HTTP_201_CREATED,
    )


class PedidoPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'per_page'
    max_page_size = 10000

    def get_paginated_response(self, data):
        return Response({
            'ok': True,
            'data': data,
            'pagination': {
                'count': self.page.paginator.count,
                'page': self.page.number,
                'num_pages': self.page.paginator.num_pages,
                'per_page': self.page.paginator.per_page,
                'start_index': self.page.start_index(),
                'end_index': self.page.end_index(),
                'has_next': self.page.has_next(),
                'has_previous': self.page.has_previous(),
            },
        })


class PedidoViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    pagination_class = PedidoPagination
    queryset = Pedido.objects.select_related(
        'cliente', 'cliente__tarjeta_fidelidad', 'libro', 'estado'
    ).all()

    ORDENES = {
        'ref_asc': (F('referencia_externa').asc(nulls_last=True), 'id'),
        'ref_desc': (F('referencia_externa').desc(nulls_last=True), '-id'),
        'cliente_asc': ('cliente__nombre', 'id'),
        'cliente_desc': ('-cliente__nombre', '-id'),
        'libro_asc': ('libro__titulo', 'id'),
        'libro_desc': ('-libro__titulo', '-id'),
        'estado_asc': ('estado__orden', 'estado__nombre', 'id'),
        'estado_desc': ('-estado__orden', '-estado__nombre', '-id'),
        'fecha_pedido_asc': ('fecha_pedido', 'id'),
        'fecha_pedido_desc': ('-fecha_pedido', '-id'),
        'entrega_asc': (
            F('fecha_entrega_prometida').asc(nulls_last=True),
            'id',
        ),
        'entrega_desc': (
            F('fecha_entrega_prometida').desc(nulls_last=True),
            '-id',
        ),
        'saldo_asc': (F('saldo_pendiente').asc(nulls_last=True), 'id'),
        'saldo_desc': (F('saldo_pendiente').desc(nulls_last=True), '-id'),
    }

    def get_serializer_class(self):
        if self.action in ('retrieve', 'cambiar_estado', 'registrar_anticipo', 'confirmar_pago'):
            return PedidoDetailV1Serializer
        return PedidoListV1Serializer

    def get_queryset(self):
        queryset = super().get_queryset()

        if _es_verdadero(self.request.query_params.get('estancados', '')):
            queryset = queryset.filter(
                pk__in=pedidos_estancados_queryset().order_by().values('pk')
            )

        if _es_verdadero(self.request.query_params.get('en_taller', '')):
            queryset = queryset.exclude(
                Q(estado__es_final=True)
                | Q(estado__activo=False)
                | Q(estado__nombre__in=ESTADOS_NO_TALLER)
            )

        acabado = self.request.query_params.get('acabado', '').strip().lower()
        if acabado == 'cantos':
            queryset = queryset.filter(lleva_cantos_tintados=True)
        elif acabado == 'esquineros':
            queryset = queryset.filter(lleva_esquineros=True)

        search = self.request.query_params.get('search', '').strip()
        if search:
            termino = normalizar_busqueda(search)
            queryset = queryset.annotate(
                busqueda_cliente=expresion_busqueda('cliente__nombre'),
                busqueda_titulo=expresion_busqueda('libro__titulo'),
                busqueda_autor=expresion_busqueda('libro__autor'),
                busqueda_estado=expresion_busqueda('estado__nombre'),
                busqueda_estado_paralelo=expresion_busqueda(
                    'estados_paralelos__estado__nombre'
                ),
            )
            filtros = (
                Q(busqueda_cliente__contains=termino)
                | Q(busqueda_titulo__contains=termino)
                | Q(busqueda_autor__contains=termino)
                | Q(busqueda_estado__contains=termino)
                | Q(
                    estados_paralelos__activo=True,
                    busqueda_estado_paralelo__contains=termino,
                )
            )
            if search.isdigit():
                filtros |= Q(id=int(search)) | Q(referencia_externa=int(search))
            queryset = queryset.filter(filtros).distinct()

        estado = self.request.query_params.get('estado', '').strip()
        if estado:
            if estado.isdigit():
                queryset = queryset.filter(
                    Q(estado_id=int(estado))
                    | Q(
                        estados_paralelos__estado_id=int(estado),
                        estados_paralelos__activo=True,
                    )
                ).distinct()
            else:
                queryset = queryset.filter(
                    Q(estado__nombre=estado)
                    | Q(
                        estados_paralelos__estado__nombre=estado,
                        estados_paralelos__activo=True,
                    )
                ).distinct()

        orden = self.request.query_params.get('orden', 'ref_asc')
        queryset = queryset.order_by(
            *self.ORDENES.get(orden, self.ORDENES['ref_asc'])
        )
        return queryset.prefetch_related(
            Prefetch(
                'estados_paralelos',
                queryset=PedidoEstadoParalelo.objects.filter(
                    activo=True
                ).select_related('estado'),
                to_attr='estados_paralelos_activos',
            )
        )

    def create(self, request, *args, **kwargs):
        serializer = PedidoCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            cliente = None
            if data.get('cliente_id'):
                cliente = Cliente.objects.get(pk=data['cliente_id'])
            else:
                cliente = Cliente.objects.create(
                    nombre=data.get('cliente_nombre') or '',
                    telefono=data.get('cliente_telefono') or '',
                    direccion=data.get('cliente_direccion') or '',
                    provincia=data.get('cliente_provincia') or '',
                    municipio=data.get('cliente_municipio') or '',
                )
                try:
                    ServicioLeads.convertir_por_telefono(cliente)
                    if cliente_creado_en_pedido and not Lead.objects.filter(cliente=cliente).exists():
                        Lead.objects.create(
                            nombre=cliente.nombre or '',
                            telefono=cliente.telefono or '',
                            via_contacto=Lead.VIA_WHATSAPP,
                            estado=Lead.ESTADO_CONVERTIDO,
                            interes='Pedido creado directamente',
                            cliente=cliente,
                            fecha_conversion=timezone.now(),
                        )
                except Exception:
                    pass

            libro = None
            if data.get('libro_id'):
                libro = Book.objects.get(pk=data['libro_id'])
            else:
                precio_usd_enviado = data.get('libro_precio_usd')
                if precio_usd_enviado not in (None, '', 0, '0'):
                    precio_usd_libro = Decimal(str(precio_usd_enviado)).quantize(
                        Decimal('0.1'), rounding=ROUND_HALF_UP
                    )
                    precio_cup = precio_usd_libro * Decimal('930')
                else:
                    precio_cup = Decimal(str(data.get('precio_venta') or 0))
                    precio_usd_libro = (precio_cup / Decimal('930')).quantize(
                        Decimal('0.1'), rounding=ROUND_HALF_UP
                    )
                libro = Book.objects.create(
                    titulo=data.get('libro_titulo') or '',
                    autor=data.get('libro_autor') or '',
                    paginas=int(data.get('libro_paginas') or 0),
                    precio=precio_cup,
                    precio_usd=precio_usd_libro,
                )

            cod_obj = None
            descuento = Decimal(str(data.get('descuento_aplicado') or 0))
            codigo_str = str(data.get('codigo_descuento') or '').strip().upper()
            if codigo_str:
                cod_obj = CodigoDescuento.objects.get(codigo__iexact=codigo_str)
                if not cod_obj.vigente:
                    return Response(
                        {'ok': False, 'error': 'El código está expirado o inactivo.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if not cod_obj.aplica_a_libro(libro):
                    return Response(
                        {'ok': False, 'error': 'El código no aplica a este libro.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            bono_solicitado = Decimal(
                str(data.get('bono_fidelidad_aplicado') or 0)
            )
            if bono_solicitado > 0:
                tarjeta = ServicioFidelidad.obtener_tarjeta(cliente, crear=False)
                if tarjeta is None or bono_solicitado > tarjeta.bono_saldo:
                    return Response(
                        {
                            'ok': False,
                            'error': (
                                'El cliente no tiene saldo suficiente en su '
                                'bono de fidelidad.'
                            ),
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            estado_inicial = Estado.objects.get(nombre='Pendiente a impresión')
            anticipo = Decimal(str(data.get('anticipo_requerido') or 0))
            monto_anticipo = Decimal(str(data.get('monto_anticipo') or 0))
            moneda_anticipo = data.get('moneda_anticipo') or 'CUP'
            tasa_anticipo = data.get('tasa_cambio')
            tasa_pedido = ServicioFinanzas.obtener_tasa_usd_cup()
            precio_usd = Decimal(str(getattr(libro, 'precio_usd', 0) or 0)).quantize(Decimal('0.1'))
            precio_venta_calculado = Decimal(
                redondear_cup_50(precio_usd * tasa_pedido)
            )
            precio_venta_solicitado = Decimal(
                str(data.get('precio_venta') or 0)
            )
            precio_venta_cup = (
                precio_venta_solicitado
                if precio_venta_solicitado > 0
                else precio_venta_calculado
            )

            cantidad_pedidos = max(1, int(data.get('cantidad') or 1))
            pedidos_creados = []
            tipo_entrega = data.get('tipo_entrega') or 'DOMICILIO_PROPIO'
            es_otra = tipo_entrega == 'DOMICILIO_OTRO'
            if tipo_entrega == 'LOCAL':
                direccion_final = ''
                direccion_entrega_completa = ''
                telefono_entrega = cliente.telefono or ''
            else:
                partes_dir = []
                if data.get('calle'):
                    partes_dir.append(f"Calle {data.get('calle')}")
                if data.get('entre_calles'):
                    partes_dir.append(f"e/ {data.get('entre_calles')}")
                if data.get('es_edificio') and data.get('edificio'):
                    partes_dir.append(f"Edif. {data.get('edificio')}")
                if data.get('apto_o_casa'):
                    partes_dir.append(("Apto " if data.get('es_edificio') else "Casa ") + data.get('apto_o_casa'))
                direccion_final = ', '.join(partes_dir).strip() or (data.get('cliente_direccion') or '')
                direccion_entrega_completa = data.get('direccion_receptor') or direccion_final
                telefono_alt = (data.get('telefono') or '').strip()
                telefono_entrega = data.get('telefono_receptor') if es_otra else (telefono_alt or cliente.telefono or '')

            for idx in range(cantidad_pedidos):
                siguiente_ref = _siguiente_referencia()
                bono_pedido = bono_solicitado if idx == 0 else Decimal('0')
                pedido = Pedido.objects.create(
                    cliente=cliente,
                    libro=libro,
                    cantidad=1,
                    lleva_cantos_tintados=bool(libro.edicion_especial) or bool(data.get('lleva_cantos_tintados')),
                    lleva_esquineros=bool(libro.edicion_especial) or bool(data.get('lleva_esquineros')),
                    precio_usd=precio_usd,
                    tasa_cambio_pedido=Decimal(str(tasa_pedido)),
                    precio_venta=precio_venta_cup,
                    descuento_aplicado=descuento,
                    bono_fidelidad_aplicado=bono_pedido,
                    codigo_descuento=cod_obj,
                    anticipo_requerido=anticipo,
                    estado=estado_inicial,
                    tipo_entrega=tipo_entrega,
                    direccion_entrega=direccion_final,
                    telefono_entrega=telefono_entrega,
                    calle='' if tipo_entrega == 'LOCAL' else (data.get('calle') or ''),
                    entre_calles='' if tipo_entrega == 'LOCAL' else (data.get('entre_calles') or ''),
                    edificio='' if tipo_entrega == 'LOCAL' or not data.get('es_edificio') else (data.get('edificio') or ''),
                    apto_o_casa='' if tipo_entrega == 'LOCAL' else (data.get('apto_o_casa') or ''),
                    es_edificio=False if tipo_entrega == 'LOCAL' else bool(data.get('es_edificio')),
                    nombre_receptor=data.get('nombre_receptor') if es_otra else '',
                    telefono_receptor=data.get('telefono_receptor') if es_otra else '',
                    direccion_entrega_completa=direccion_entrega_completa,
                    notas=data.get('notas') or '',
                    referencia_externa=siguiente_ref,
                )
                pedido.calcular_fecha_entrega()
                ServicioPedido.consumir_materiales(pedido, momento='CONFIRMACION')

                if bono_pedido > 0:
                    descuento_bono = ServicioFidelidad.aplicar_bono(
                        cliente,
                        bono_pedido,
                        pedido=pedido,
                    )
                    if descuento_bono != bono_pedido:
                        transaction.set_rollback(True)
                        return Response(
                            {
                                'ok': False,
                                'error': (
                                    'No se pudo aplicar el bono de fidelidad. '
                                    'El saldo pudo haber cambiado.'
                                ),
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                else:
                    ServicioFidelidad.registrar_compra(pedido)

                if cod_obj:
                    cod_obj.usos_actuales += 1
                    cod_obj.save(update_fields=['usos_actuales'])

                if monto_anticipo > 0:
                    ServicioFinanzas.registrar_pago_mixto(
                        pedido,
                        monto_cup=(
                            Decimal('0')
                            if moneda_anticipo == 'USD'
                            else monto_anticipo
                        ),
                        monto_usd=(
                            monto_anticipo
                            if moneda_anticipo == 'USD'
                            else Decimal('0')
                        ),
                        tasa_aplicada=tasa_anticipo,
                        metodo='EFECTIVO',
                        categoria='ANTICIPO_CLIENTE',
                        permitir_vuelto=True,
                    )
                pedidos_creados.append(pedido.pk)

        pedidos = list(
            Pedido.objects.select_related('cliente', 'libro', 'estado')
            .filter(pk__in=pedidos_creados)
            .order_by('id')
        )
        return Response(
            {
                'ok': True,
                'data': {
                    'pedido': PedidoDetailV1Serializer(pedidos[0]).data,
                    'pedidos': PedidoDetailV1Serializer(pedidos, many=True).data,
                },
            },
            status=status.HTTP_201_CREATED,
        )

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response({'ok': True, 'data': serializer.data})

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response({'ok': True, 'data': serializer.data})

    @action(detail=False, methods=['get'], url_path='parametros-costo')
    def parametros_costo(self, request):
        return Response({'ok': True, 'data': {'parametros': _parametros_costo()}})

    @action(detail=False, methods=['get'], url_path='calcular-costo')
    def calcular_costo(self, request):
        try:
            paginas = int(request.query_params.get('paginas') or 0)
            lleva_cantos_tintados = _es_verdadero(
                request.query_params.get('lleva_cantos_tintados') or ''
            )
            lleva_esquineros = _es_verdadero(
                request.query_params.get('lleva_esquineros') or ''
            )

            if paginas <= 0:
                return Response(
                    {'ok': False, 'error': 'Páginas inválidas'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            resultado = _calcular_costo_paginas(
                paginas,
                lleva_cantos_tintados=lleva_cantos_tintados,
                lleva_esquineros=lleva_esquineros,
            )

            return Response({'ok': True, 'data': {'costo': resultado}})
        except Exception as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=False, methods=['get'], url_path='codigos-vigentes')
    def codigos_vigentes(self, request):
        hoy = timezone.now().date()
        codigos = CodigoDescuento.objects.filter(
            activo=True,
        ).filter(
            Q(fecha_inicio__isnull=True) | Q(fecha_inicio__lte=hoy),
        ).filter(
            Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=hoy),
        ).filter(
            Q(usos_maximos__isnull=True) | Q(usos_actuales__lt=F('usos_maximos')),
        ).order_by('codigo')

        data = [
            {
                'id': codigo.id,
                'codigo': codigo.codigo,
                'descripcion': codigo.descripcion,
                'porcentaje': float(codigo.porcentaje),
                'categoria': codigo.categoria,
            }
            for codigo in codigos
        ]
        return Response({'ok': True, 'data': {'codigos': data}})

    @action(detail=False, methods=['get'], url_path='validar-descuento')
    def validar_descuento(self, request):
        codigo = str(request.query_params.get('codigo') or '').strip().upper()
        precio = Decimal(str(request.query_params.get('precio') or 0))
        libro_id = request.query_params.get('libro_id')

        if not codigo:
            return Response(
                {'ok': False, 'error': 'Ingresa un código'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            codigo_descuento = CodigoDescuento.objects.get(codigo__iexact=codigo)
        except CodigoDescuento.DoesNotExist:
            return Response(
                {'ok': False, 'error': 'Código no válido'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not codigo_descuento.vigente:
            return Response(
                {'ok': False, 'error': 'Código expirado o inactivo'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        libro = None
        if libro_id:
            try:
                libro = Book.objects.get(id=libro_id)
            except Book.DoesNotExist:
                return Response(
                    {'ok': False, 'error': 'El libro no existe'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if libro and not codigo_descuento.aplica_a_libro(libro):
                return Response(
                    {'ok': False, 'error': 'El código no aplica a este libro'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        descuento = precio * (codigo_descuento.porcentaje / Decimal('100'))
        precio_final = precio - descuento
        return Response({
            'ok': True,
            'data': {
                'porcentaje': float(codigo_descuento.porcentaje),
                'descuento': float(descuento),
                'precio_final': float(precio_final),
                'descripcion': codigo_descuento.descripcion,
            },
        })

    @action(detail=False, methods=['get'], url_path='estados')
    def estados(self, request):
        estados = Estado.objects.all().order_by('orden', 'nombre')
        return Response({
            'ok': True,
            'data': EstadoV1Serializer(estados, many=True).data,
        })

    @action(detail=True, methods=['post'], url_path='cambiar-estado')
    def cambiar_estado(self, request, pk=None):
        pedido = self.get_object()
        serializer = CambiarEstadoSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        datos = serializer.validated_data

        if datos['estado'] == 'Entregado':
            return Response(
                {
                    'ok': False,
                    'error': 'El estado Entregado solo se aplica desde Confirmar entrega.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                ServicioPedido.cambiar_estado(
                    pedido,
                    datos['estado'],
                    usuario=request.user.username,
                    notas=datos.get('notas', ''),
                    proveedor_id=datos.get('proveedor_id'),
                )
        except Estado.DoesNotExist:
            return Response(
                {'ok': False, 'error': 'El estado indicado no existe.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ProveedorServicioRequerido as error:
            return Response(
                {
                    'ok': False,
                    'error': str(error),
                    'data': {
                        'tipo_servicio': error.tipo,
                        'proveedores': _proveedores_para_seleccion(error.proveedores),
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedido.refresh_from_db()
        return Response({
            'ok': True,
            'data': self.get_serializer(pedido).data,
        })

    @action(detail=True, methods=['post'], url_path='activar-estado-paralelo')
    def activar_estado_paralelo(self, request, pk=None):
        pedido = self.get_object()
        serializer = EstadoParaleloSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        datos = serializer.validated_data

        try:
            with transaction.atomic():
                ServicioPedido.activar_estado_paralelo(
                    pedido,
                    datos['estado'],
                    usuario=request.user.username,
                    notas=datos.get('notas', ''),
                    proveedor_id=datos.get('proveedor_id'),
                )
        except Estado.DoesNotExist:
            return Response(
                {'ok': False, 'error': 'El estado indicado no existe.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ProveedorServicioRequerido as error:
            return Response(
                {
                    'ok': False,
                    'error': str(error),
                    'data': {
                        'tipo_servicio': error.tipo,
                        'proveedores': _proveedores_para_seleccion(error.proveedores),
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedido.refresh_from_db()
        pedido.estados_paralelos_activos = list(
            pedido.estados_paralelos.filter(
                activo=True
            ).select_related('estado')
        )
        return Response({
            'ok': True,
            'data': PedidoDetailV1Serializer(
                pedido,
                context=self.get_serializer_context(),
            ).data,
        })

    @action(detail=True, methods=['post'], url_path='cerrar-estado-paralelo')
    def cerrar_estado_paralelo(self, request, pk=None):
        pedido = self.get_object()
        serializer = EstadoParaleloSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        datos = serializer.validated_data

        with transaction.atomic():
            registro = ServicioPedido.cerrar_estado_paralelo(
                pedido,
                datos['estado'],
                usuario=request.user.username,
                notas=datos.get('notas', ''),
            )

        if registro is None:
            return Response(
                {
                    'ok': False,
                    'error': 'El pedido no tiene activo ese estado paralelo.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedido.refresh_from_db()
        pedido.estados_paralelos_activos = list(
            pedido.estados_paralelos.filter(
                activo=True
            ).select_related('estado')
        )
        return Response({
            'ok': True,
            'data': PedidoDetailV1Serializer(
                pedido,
                context=self.get_serializer_context(),
            ).data,
        })

    @action(detail=False, methods=['post'], url_path='cambiar-estado-masivo')
    def cambiar_estado_masivo(self, request):
        serializer = CambiarEstadoMasivoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        nuevo_estado = Estado.objects.filter(pk=datos['estado_id']).first()
        if not nuevo_estado:
            return Response(
                {'ok': False, 'error': 'El estado indicado no existe.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if nuevo_estado.nombre == 'Entregado':
            return Response(
                {
                    'ok': False,
                    'error': 'El estado Entregado solo se aplica desde Confirmar entrega.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedidos = list(
            Pedido.objects.filter(id__in=datos['pedido_ids'])
            .select_related('estado')
            .order_by('id')
        )
        try:
            ServicioPedido.validar_proveedores_para_cambio(
                pedidos,
                nuevo_estado.nombre,
                datos.get('proveedor_id'),
            )
        except ProveedorServicioRequerido as error:
            return Response(
                {
                    'ok': False,
                    'error': str(error),
                    'data': {
                        'tipo_servicio': error.tipo,
                        'proveedores': _proveedores_para_seleccion(error.proveedores),
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        encontrados = {pedido.id for pedido in pedidos}
        errores = [
            f'Pedido {pedido_id}: no encontrado.'
            for pedido_id in datos['pedido_ids']
            if pedido_id not in encontrados
        ]
        actualizados = 0
        inicio = timezone.now()

        for pedido in pedidos:
            if pedido.estado_id == nuevo_estado.id:
                continue

            try:
                ServicioPedido.cambiar_estado(
                    pedido,
                    nuevo_estado.nombre,
                    usuario=request.user.username,
                    notas=datos.get('notas') or 'Cambio masivo',
                    proveedor_id=datos.get('proveedor_id'),
                )
                actualizados += 1
            except Exception as error:
                errores.append(f'Pedido {pedido.id}: {error}')

        lotes_pendientes = []
        lote_ids = list(
            ServicioExterno.objects.filter(
                pedido_id__in=[pedido.id for pedido in pedidos],
                proveedor__isnull=True,
                lote__isnull=False,
                lote__estado='PENDIENTE_ASIGNACION',
                fecha_solicitud__gte=inicio,
            ).values_list('lote_id', flat=True).distinct()
        )
        for lote in LoteServicio.objects.filter(id__in=lote_ids).order_by('id'):
            tipo_proveedor = PROVEEDOR_POR_SERVICIO.get(lote.tipo)
            proveedores = Proveedor.objects.filter(
                tipo=tipo_proveedor, activo=True
            ).order_by('nombre') if tipo_proveedor else Proveedor.objects.none()
            lotes_pendientes.append({
                'lote_id': lote.id,
                'numero': lote.numero,
                'tipo': lote.tipo,
                'tipo_label': lote.get_tipo_display(),
                'proveedores': [
                    {
                        'id': proveedor.id,
                        'nombre': proveedor.nombre,
                        'tipo': proveedor.tipo,
                        'tipo_label': proveedor.get_tipo_display(),
                    }
                    for proveedor in proveedores
                ],
            })

        return Response({
            'ok': True,
            'data': {
                'actualizados': actualizados,
                'estado': {
                    'id': nuevo_estado.id,
                    'nombre': nuevo_estado.nombre,
                },
                'errores': errores,
                'lotes_pendientes': lotes_pendientes,
            },
        })

    @action(detail=False, methods=['post'], url_path='procesar-lomos')
    def procesar_lomos(self, request):
        serializer = ProcesarLomosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({
            'ok': True,
            'data': procesar_medidas_lomo(
                serializer.validated_data['texto'],
                usuario=getattr(request.user, 'username', ''),
            ),
        })

    @action(detail=False, methods=['get'], url_path='historial-lomos')
    def historial_lomos(self, request):
        return Response({
            'ok': True,
            'data': {
                'registros': obtener_historial_medidas_lomo(),
            },
        })

    @action(detail=False, methods=['get'], url_path='tasa-cambio')
    def tasa_cambio_actual(self, request):
        tasa = ServicioFinanzas.obtener_tasa_usd_cup()
        return Response({
            'ok': True,
            'data': {
                'tasa_cambio': float(tasa),
                'moneda_base': 'CUP',
                'moneda_extranjera': 'USD',
            },
        })

    @action(detail=True, methods=['post'], url_path='registrar-anticipo')
    def registrar_anticipo(self, request, pk=None):
        pedido = self.get_object()
        serializer = RegistrarAnticipoSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        datos = serializer.validated_data

        try:
            with transaction.atomic():
                resultado = ServicioFinanzas.registrar_pago_mixto(
                    pedido,
                    monto_cup=datos.get('monto_cup') or Decimal('0'),
                    monto_usd=datos.get('monto_usd') or Decimal('0'),
                    tasa_aplicada=datos.get('tasa_aplicada'),
                    metodo=datos.get('metodo') or 'EFECTIVO',
                    categoria='ANTICIPO_CLIENTE',
                    permitir_vuelto=True,
                )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        movimiento = resultado['movimiento']
        pedido.refresh_from_db()
        return Response({
            'ok': True,
            'data': {
                'pedido': self.get_serializer(pedido).data,
                'movimiento_id': movimiento.id if movimiento else None,
                'total_cup': float(resultado['total_cup']),
                'vuelto_cup': float(resultado['vuelto_cup']),
            },
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='confirmar-pago')
    def confirmar_pago(self, request, pk=None):
        pedido = self.get_object()
        serializer = ConfirmarPagoPedidoSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        datos = serializer.validated_data
        try:
            pedido, resultado_pago, bono_aplicado = ServicioPedido.confirmar_pago_pedido(
                pedido,
                metodo=datos.get('metodo') or 'EFECTIVO',
                monto_cup=datos.get('monto_cup') or Decimal('0'),
                monto_usd=datos.get('monto_usd') or Decimal('0'),
                tasa_aplicada=datos.get('tasa_aplicada'),
                usuario=request.user.username,
                aplicar_bono_fidelidad=bool(datos.get('aplicar_bono_fidelidad')),
            )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        payload = {
            'pedido': self.get_serializer(pedido).data,
            'bono_aplicado': float(bono_aplicado or 0),
        }
        if resultado_pago:
            mov = resultado_pago.get('movimiento')
            payload['movimiento_id'] = mov.id if mov else None
            payload['total_cup'] = float(resultado_pago.get('total_cup') or 0)
        return Response({'ok': True, 'data': payload})

    @action(detail=False, methods=['post'], url_path='confirmar-masivo')
    def confirmar_masivo(self, request):
        serializer = ConfirmarPedidosMasivoSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'ok': False, 'error': _primer_error_serializer(serializer.errors)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        datos = serializer.validated_data
        try:
            confirmados = ServicioPedido.confirmar_pedidos_masivo(
                datos['pedido_ids'],
                metodo=datos.get('metodo') or 'EFECTIVO',
                usuario=request.user.username,
            )
        except ValueError as error:
            return Response(
                {'ok': False, 'error': str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            'ok': True,
            'data': {
                'total': len(confirmados),
                'confirmados': [
                    _datos_mensaje_confirmacion(pedido)
                    for pedido, _resultado_pago, _bono_aplicado in confirmados
                ],
            },
        })

    def destroy(self, request, *args, **kwargs):
        pedido = self.get_object()
        estado = pedido.estado.nombre if pedido.estado_id else ''
        if estado != 'Por Confirmar':
            return Response(
                {'ok': False, 'error': 'Solo se pueden eliminar pedidos en estado "Por Confirmar".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        pedido.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)






class ClienteViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ClienteListV1Serializer
    http_method_names = ['get', 'post', 'patch', 'put', 'head', 'options']

    ESTADOS_EXCLUIDOS = ('Entregado', 'Cancelado', 'Por Confirmar')

    ORDENES = {
        'nombre_asc': ('nombre', 'id'),
        'nombre_desc': ('-nombre', '-id'),
        'pedidos_asc': ('pedidos_totales', 'nombre'),
        'pedidos_desc': ('-pedidos_totales', '-nombre'),
        'ultimo_pedido_asc': (
            F('ultimo_pedido_db').asc(nulls_last=True),
            'nombre',
        ),
        'ultimo_pedido_desc': (
            F('ultimo_pedido_db').desc(nulls_last=True),
            'nombre',
        ),
        'dias_sin_comprar_asc': (
            F('ultimo_pedido_db').desc(nulls_last=True),
            'nombre',
        ),
        'dias_sin_comprar_desc': (
            F('ultimo_pedido_db').asc(nulls_first=True),
            'nombre',
        ),
        'saldo_asc': (
            F('saldo_pendiente_total_db').asc(nulls_last=True),
            'nombre',
        ),
        'saldo_desc': (
            F('saldo_pendiente_total_db').desc(nulls_last=True),
            '-nombre',
        ),
    }

    def get_queryset(self):
        return Cliente.objects.select_related('tarjeta_fidelidad').annotate(
            pedidos_totales=Count(
                'pedidos',
                distinct=True,
                filter=~Q(pedidos__estado__nombre__in=['Cancelado', 'Por Confirmar']),
            ),
            saldo_pendiente_total_db=Sum(
                'pedidos__saldo_pendiente',
                filter=~Q(pedidos__estado__nombre__in=self.ESTADOS_EXCLUIDOS),
            ),
            ultimo_pedido_db=Max(
                'pedidos__fecha_pedido',
                filter=~Q(pedidos__estado__nombre__in=['Cancelado', 'Por Confirmar']),
            ),
        ).order_by('nombre')

    def _filtrar(self, queryset, request):
        nombre = request.query_params.get('nombre', '').strip()
        telefono = request.query_params.get('telefono', '').strip()
        deuda = request.query_params.get('deuda', '')
        orden = request.query_params.get('orden', 'nombre_asc')
        search = request.query_params.get('search', '').strip()

        if nombre:
            queryset = queryset.annotate(
                busqueda_nombre=expresion_busqueda('nombre')
            ).filter(busqueda_nombre__contains=normalizar_busqueda(nombre))
        if telefono:
            queryset = queryset.filter(telefono__icontains=telefono)
        if deuda == 'con_deuda':
            queryset = queryset.filter(saldo_pendiente_total_db__gt=0)
        elif deuda == 'al_dia':
            queryset = queryset.filter(saldo_pendiente_total_db=0)
        if search:
            queryset = queryset.annotate(
                busqueda_texto=expresion_busqueda('nombre')
            ).filter(busqueda_texto__contains=normalizar_busqueda(search))

        return queryset.order_by(
            *self.ORDENES.get(orden, self.ORDENES['nombre_asc'])
        )

    def _per_page(self, request):
        try:
            valor = int(request.query_params.get('per_page') or 10)
        except (TypeError, ValueError):
            valor = 10
        return valor if 1 <= valor <= 500 else 10

    def list(self, request, *args, **kwargs):
        queryset = self._filtrar(self.get_queryset(), request)
        if str(request.query_params.get('all') or '') == '1':
            clientes = ClienteListV1Serializer(queryset, many=True).data
            return Response({
                'ok': True,
                'data': {'clientes': clientes},
                'meta': {'total_clientes': len(clientes)},
            })
        paginator = Paginator(queryset, self._per_page(request))
        page_obj = paginator.get_page(request.query_params.get('page') or 1)
        clientes = ClienteListV1Serializer(page_obj.object_list, many=True).data

        return Response({
            'ok': True,
            'data': {'clientes': clientes},
            'pagination': payload_paginacion(paginator, page_obj),
            'meta': {
                'total_clientes': paginator.count,
                'filtros': {
                    'nombre': request.query_params.get('nombre', ''),
                    'telefono': request.query_params.get('telefono', ''),
                    'deuda': request.query_params.get('deuda', ''),
                    'orden': request.query_params.get('orden', 'nombre_asc'),
                },
            },
        })

    def retrieve(self, request, *args, **kwargs):
        cliente = self.get_object()
        serializer = ClienteDetailV1Serializer(cliente)
        return Response({'ok': True, 'data': serializer.data})

    def create(self, request, *args, **kwargs):
        serializer = ClienteCreateV1Serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cliente = serializer.save()
        try:
            ServicioLeads.convertir_por_telefono(cliente)
            if not Lead.objects.filter(cliente=cliente).exists():
                Lead.objects.create(
                    nombre=cliente.nombre or '',
                    telefono=cliente.telefono or '',
                    via_contacto=Lead.VIA_WHATSAPP,
                    estado=Lead.ESTADO_CONVERTIDO,
                    interes='Cliente creado directamente',
                    cliente=cliente,
                    fecha_conversion=timezone.now(),
                )
        except Exception:
            pass
        return Response(
            {
                'ok': True,
                'data': ClienteListV1Serializer(cliente).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        cliente = self.get_object()
        serializer = ClienteCreateV1Serializer(cliente, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cliente = serializer.save()
        return Response({'ok': True, 'data': ClienteListV1Serializer(cliente).data})

    def update(self, request, *args, **kwargs):
        cliente = self.get_object()
        serializer = ClienteCreateV1Serializer(cliente, data=request.data)
        serializer.is_valid(raise_exception=True)
        cliente = serializer.save()
        return Response({'ok': True, 'data': ClienteListV1Serializer(cliente).data})

    @action(detail=False, methods=['get'], url_path='mapa-distribucion')
    def mapa_distribucion(self, request):
        return Response(distribucion_clientes_occidente())

    @action(detail=True, methods=['post'], url_path='ajustar-fidelidad')
    def ajustar_fidelidad(self, request, pk=None):
        cliente = self.get_object()
        serializer = AjusteFidelidadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        tarjeta = ServicioFidelidad.ajustar(
            cliente,
            sellos=datos.get('sellos'),
            bono_saldo=datos.get('bono_saldo'),
        )

        return Response({
            'ok': True,
            'data': {
                'fidelidad': ServicioFidelidad.estado(tarjeta.cliente),
                'tarjeta': {
                    'id': tarjeta.id,
                    'sellos': tarjeta.sellos,
                    'bono_saldo': float(tarjeta.bono_saldo),
                },
            },
        })


class LibroViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    queryset = Book.objects.all().order_by('titulo')
    serializer_class = LibroListV1Serializer
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    @action(detail=False, methods=['get'], url_path='parametros-costo')
    def parametros_costo(self, request):
        return Response({'ok': True, 'data': {'parametros': _parametros_costo()}})

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        search = request.query_params.get('search', '').strip()
        if search:
            termino = normalizar_busqueda(search)
            queryset = queryset.annotate(
                busqueda_titulo=expresion_busqueda('titulo'),
                busqueda_autor=expresion_busqueda('autor'),
            ).filter(
                Q(busqueda_titulo__contains=termino)
                | Q(busqueda_autor__contains=termino)
            )
        serializer = self.get_serializer(queryset, many=True)
        return Response({'ok': True, 'data': serializer.data})

    def retrieve(self, request, *args, **kwargs):
        libro = self.get_object()
        serializer = self.get_serializer(libro)
        return Response({'ok': True, 'data': serializer.data})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer.save()
        return Response(
            {'ok': True, 'data': serializer.data},
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        libro = self.get_object()
        serializer = self.get_serializer(
            libro,
            data=request.data,
            partial=partial,
        )
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer.save()
        return Response({'ok': True, 'data': serializer.data})

    def destroy(self, request, *args, **kwargs):
        libro = self.get_object()
        libro.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _proveedores_queryset():
    return Proveedor.objects.annotate(
        deuda_total_db=Sum(
            'servicioexterno__monto',
            filter=Q(servicioexterno__estado__in=['SOLICITADO', 'RECIBIDO']),
        )
    ).order_by('nombre')


def _lotes_queryset():
    return LoteServicio.objects.select_related('proveedor').prefetch_related(
        'servicios__pedido__libro',
        'servicios__pedido__cliente',
    )


def _pedidos_asociados_lote(lote):
    pedidos = {}

    for servicio in lote.servicios.all():
        pedido = servicio.pedido
        if pedido.id not in pedidos:
            pedidos[pedido.id] = {
                'pedido_id': pedido.id,
                'referencia_externa': pedido.referencia_externa,
                'libro_titulo': pedido.libro.titulo,
                'cantidad': pedido.cantidad,
                'cliente_nombre': (
                    pedido.cliente.nombre
                    if pedido.cliente
                    else 'Stock / Venta Directa'
                ),
                'monto': 0.0,
                'servicios': 0,
            }
        pedidos[pedido.id]['monto'] += float(servicio.monto)
        pedidos[pedido.id]['servicios'] += 1

    return sorted(pedidos.values(), key=lambda item: item['pedido_id'])


class EmpleadoViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = EmpleadoV1Serializer
    http_method_names = [
        'get',
        'post',
        'put',
        'patch',
        'delete',
        'head',
        'options',
    ]

    def get_queryset(self):
        queryset = Empleado.objects.prefetch_related('pagos').order_by(
            'nombre', 'id'
        )
        search = self.request.query_params.get('search', '').strip()
        activo = self.request.query_params.get('activo', '')

        if search:
            queryset = queryset.filter(
                Q(nombre__icontains=search) | Q(telefono__icontains=search)
            )
        if activo in ('1', 'true'):
            queryset = queryset.filter(activo=True)
        elif activo in ('0', 'false'):
            queryset = queryset.filter(activo=False)

        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        if str(request.query_params.get('all') or '') == '1':
            return Response({
                'ok': True,
                'data': {'empleados': EmpleadoV1Serializer(queryset, many=True).data},
                'meta': {'total_empleados': queryset.count()},
            })
        try:
            per_page = int(request.query_params.get('per_page') or 10)
        except (TypeError, ValueError):
            per_page = 10
        per_page = per_page if 1 <= per_page <= 500 else 10
        paginator = Paginator(queryset, per_page)
        page_obj = paginator.get_page(request.query_params.get('page') or 1)
        empleados = EmpleadoV1Serializer(page_obj.object_list, many=True).data

        return Response({
            'ok': True,
            'data': {'empleados': empleados},
            'pagination': payload_paginacion(paginator, page_obj),
            'meta': {'total_empleados': paginator.count},
        })

    def retrieve(self, request, *args, **kwargs):
        empleado = self.get_object()
        return Response({
            'ok': True,
            'data': EmpleadoV1Serializer(empleado).data,
        })

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        empleado = serializer.save()
        return Response(
            {
                'ok': True,
                'data': EmpleadoV1Serializer(empleado).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        empleado = self.get_object()
        serializer = self.get_serializer(
            empleado,
            data=request.data,
            partial=partial,
        )
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        empleado = serializer.save()
        return Response({
            'ok': True,
            'data': EmpleadoV1Serializer(empleado).data,
        })

    def destroy(self, request, *args, **kwargs):
        empleado = self.get_object()
        try:
            empleado.delete()
        except ProtectedError:
            return Response(
                {
                    'ok': False,
                    'error': (
                        'No se puede eliminar el empleado porque tiene '
                        'pagos registrados.'
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'], url_path='utilidades-disponibles')
    def utilidades_disponibles(self, request):
        disponible = ServicioFinanzas.calcular_utilidades_disponibles()
        data = {
            'disponible_cup': float(disponible['disponible_cup']),
            'disponible_usd': float(disponible['disponible_usd']),
            'tasa_actual': float(disponible['tasa_actual']),
            'saldo_cup': float(disponible['saldo_cup']),
            'saldo_usd': float(disponible['saldo_usd']),
            'anticipos': float(disponible['anticipos']),
            'deudas': float(disponible['deudas']),
            'pasivos': float(disponible['pasivos']),
            'mensaje': disponible['mensaje'],
            'fecha_calculo': disponible['fecha_calculo'].isoformat(),
        }
        return Response({'ok': True, 'data': data})

    @action(detail=True, methods=['post'], url_path='pagar')
    def pagar(self, request, pk=None):
        empleado = self.get_object()
        serializer = PagarEmpleadoSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        datos = serializer.validated_data
        monto = datos['monto']
        moneda = datos['moneda']
        tipo = datos.get('concepto', 'SALARIO')

        if tipo == 'UTILIDADES':
            disponible = ServicioFinanzas.calcular_utilidades_disponibles()
            limite = (
                disponible['disponible_cup']
                if moneda == 'CUP'
                else disponible['disponible_usd']
            )
            if monto > limite:
                return Response(
                    {
                        'ok': False,
                        'error': (
                            'No hay suficientes utilidades disponibles en '
                            f'{moneda}. Disponible: {limite} {moneda}.'
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        categoria = (
            'RETIRO_UTILIDADES' if tipo == 'UTILIDADES' else 'PAGO_NOMINA'
        )
        etiqueta = (
            'Retiro de utilidades' if tipo == 'UTILIDADES' else 'Pago de salario'
        )
        mes = datos.get('mes_correspondiente') or _mes_actual_texto()
        concepto_caja = f'{etiqueta} - {empleado.nombre}'
        if moneda == 'USD' and datos.get('tasa'):
            concepto_caja += f' (tasa {datos["tasa"]} CUP/USD)'

        with transaction.atomic():
            pago = PagoNomina.objects.create(
                empleado=empleado,
                tipo=tipo,
                fecha=timezone.localdate(),
                mes_correspondiente=mes,
                monto_pagado=monto,
                moneda=moneda,
                tasa_aplicada=datos.get('tasa'),
                notas=datos.get('notas', ''),
            )
            movimiento = MovimientoCaja.objects.create(
                tipo='EGRESO',
                categoria=categoria,
                monto=monto,
                moneda=moneda,
                metodo=datos.get('metodo', 'EFECTIVO'),
                concepto=concepto_caja,
            )

        return Response(
            {
                'ok': True,
                'data': {
                    'pago': PagoNominaV1Serializer(pago).data,
                    'movimiento': MovimientoCajaV1Serializer(movimiento).data,
                },
            },
            status=status.HTTP_201_CREATED,
        )



class LeadViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = LeadV1Serializer
    queryset = Lead.objects.select_related('cliente').all().order_by('-fecha_creacion')
    http_method_names = ['get', 'post', 'patch', 'put', 'delete', 'head', 'options']

    def get_queryset(self):
        try:
            ServicioLeads.marcar_perdidos_por_antiguedad(30)
        except Exception:
            pass
        qs = super().get_queryset()
        search = self.request.query_params.get('search', '').strip()
        estado = self.request.query_params.get('estado', '').strip()
        via = self.request.query_params.get('via', '').strip()
        if search:
            qs = qs.filter(Q(nombre__icontains=search) | Q(telefono__icontains=search) | Q(interes__icontains=search) | Q(notas__icontains=search))
        if estado:
            qs = qs.filter(estado=estado)
        if via:
            qs = qs.filter(via_contacto=via)
        return qs

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(qs, many=True)
        return Response({'ok': True, 'data': {'leads': serializer.data}})

    def retrieve(self, request, *args, **kwargs):
        return Response({'ok': True, 'data': self.get_serializer(self.get_object()).data})

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        lead = ser.save()
        # auto-convert if matching cliente exists
        tel = (lead.telefono or '').strip()
        if tel:
            digits = ''.join(ch for ch in tel if ch.isdigit())
            if len(digits) >= 6:
                candidatos = Cliente.objects.exclude(telefono='').all()
                match = None
                for c in candidatos:
                    cd = ''.join(ch for ch in (c.telefono or '') if ch.isdigit())
                    if cd and (cd == digits or cd.endswith(digits[-8:]) or digits.endswith(cd[-8:])):
                        match = c; break
                if match:
                    lead.estado = Lead.ESTADO_CONVERTIDO
                    lead.cliente = match
                    lead.fecha_conversion = timezone.now()
                    lead.save(update_fields=['estado','cliente','fecha_conversion','fecha_actualizacion'])
        return Response({'ok': True, 'data': self.get_serializer(lead).data}, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        lead = self.get_object()
        ser = self.get_serializer(lead, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        lead = ser.save()
        if lead.estado == Lead.ESTADO_CONVERTIDO and not lead.fecha_conversion:
            lead.fecha_conversion = timezone.now(); lead.save(update_fields=['fecha_conversion','fecha_actualizacion'])
        return Response({'ok': True, 'data': self.get_serializer(lead).data})

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        self.get_object().delete()
        return Response({'ok': True, 'data': None})

    @action(detail=False, methods=['get'], url_path='estadisticas')
    def estadisticas(self, request):
        qs = Lead.objects.all()
        total = qs.count()
        por_estado = {k: qs.filter(estado=k).count() for k,_ in Lead.ESTADO_CHOICES}
        por_via = {k: qs.filter(via_contacto=k).count() for k,_ in Lead.VIA_CHOICES}
        convertidos = por_estado.get(Lead.ESTADO_CONVERTIDO, 0)
        tasa = round((convertidos / total * 100), 1) if total else 0
        hoy = timezone.localdate()
        inicio_mes = hoy.replace(day=1)
        mes_total = qs.filter(fecha_creacion__date__gte=inicio_mes).count()
        mes_convertidos = qs.filter(estado=Lead.ESTADO_CONVERTIDO, fecha_conversion__date__gte=inicio_mes).count()
        ultimos_30 = qs.filter(fecha_creacion__date__gte=hoy - timezone.timedelta(days=30)).count()
        return Response({'ok': True, 'data': {
            'total': total,
            'por_estado': por_estado,
            'por_via': por_via,
            'tasa_conversion': tasa,
            'convertidos': convertidos,
            'mes_total': mes_total,
            'mes_convertidos': mes_convertidos,
            'ultimos_30': ultimos_30,
        }})


class ProveedorViewSetV1(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ProveedorV1Serializer
    http_method_names = [
        'get',
        'post',
        'put',
        'patch',
        'delete',
        'head',
        'options',
    ]

    def get_queryset(self):
        queryset = _proveedores_queryset()
        search = self.request.query_params.get('search', '').strip()
        activo = self.request.query_params.get('activo', '')

        if search:
            queryset = queryset.filter(
                Q(nombre__icontains=search) | Q(telefono__icontains=search)
            )
        if activo in ('1', 'true'):
            queryset = queryset.filter(activo=True)
        elif activo in ('0', 'false'):
            queryset = queryset.filter(activo=False)

        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        if str(request.query_params.get('all') or '') == '1':
            return Response({
                'ok': True,
                'data': {'proveedores': ProveedorV1Serializer(queryset, many=True).data},
                'meta': {'total_proveedores': queryset.count()},
            })
        try:
            per_page = int(request.query_params.get('per_page') or 10)
        except (TypeError, ValueError):
            per_page = 10
        per_page = per_page if 1 <= per_page <= 500 else 10
        paginator = Paginator(queryset, per_page)
        page_obj = paginator.get_page(request.query_params.get('page') or 1)
        proveedores = ProveedorV1Serializer(page_obj.object_list, many=True).data

        return Response({
            'ok': True,
            'data': {'proveedores': proveedores},
            'pagination': payload_paginacion(paginator, page_obj),
            'meta': {'total_proveedores': paginator.count},
        })

    def retrieve(self, request, *args, **kwargs):
        proveedor = self.get_object()
        return Response({
            'ok': True,
            'data': ProveedorV1Serializer(proveedor).data,
        })

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        proveedor = serializer.save()
        return Response(
            {
                'ok': True,
                'data': ProveedorV1Serializer(proveedor).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        proveedor = self.get_object()
        serializer = self.get_serializer(
            proveedor,
            data=request.data,
            partial=partial,
        )
        if not serializer.is_valid():
            return Response(
                {
                    'ok': False,
                    'error': _primer_error_serializer(serializer.errors),
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        proveedor = serializer.save()
        return Response({
            'ok': True,
            'data': ProveedorV1Serializer(proveedor).data,
        })

    def destroy(self, request, *args, **kwargs):
        proveedor = self.get_object()
        try:
            proveedor.delete()
        except ProtectedError:
            return Response(
                {
                    'ok': False,
                    'error': (
                        'No se puede eliminar el proveedor porque tiene '
                        'servicios o lotes asociados.'
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def proveedor_lotes(request, proveedor_id):
    proveedor = get_object_or_404(
        _proveedores_queryset(),
        pk=proveedor_id,
    )
    lotes = _lotes_queryset().filter(proveedor=proveedor)
    abiertos = lotes.filter(estado__in=['ABIERTO', 'CERRADO'])
    pagados = lotes.filter(estado='PAGADO')

    return Response({
        'ok': True,
        'data': {
            'proveedor': ProveedorV1Serializer(proveedor).data,
            'abiertos': LoteServicioV1Serializer(abiertos, many=True).data,
            'pagados': LoteServicioV1Serializer(pagados, many=True).data,
        },
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def proveedor_lote_pagar(request, lote_id):
    metodo = (request.data.get('metodo') or 'EFECTIVO').strip().upper()
    metodos_validos = dict(MovimientoCaja.METODO_CHOICES)
    if metodo not in metodos_validos:
        return Response(
            {'ok': False, 'error': 'El método de pago no es válido.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        monto_cup = Decimal(str(request.data.get('monto_cup') or 0))
        monto_usd = Decimal(str(request.data.get('monto_usd') or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Response(
            {'ok': False, 'error': 'Los montos del pago no son válidos.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        lote = get_object_or_404(
            LoteServicio.objects.select_for_update().select_related('proveedor'),
            pk=lote_id,
        )

        if lote.estado == 'PAGADO':
            return Response(
                {'ok': False, 'error': 'Este lote ya está pagado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if lote.estado == 'CANCELADO':
            return Response(
                {'ok': False, 'error': 'No se puede pagar un lote cancelado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not lote.proveedor_id:
            return Response(
                {'ok': False, 'error': 'El lote está pendiente de asignación de proveedor.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        servicios = list(
            lote.servicios.filter(
                estado__in=['SOLICITADO', 'RECIBIDO']
            ).select_related('pedido')
        )
        if not servicios:
            return Response(
                {
                    'ok': False,
                    'error': 'El lote no tiene servicios pendientes de pago.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        total_pendiente = sum(
            (servicio.monto for servicio in servicios),
            Decimal('0'),
        )

        if monto_cup > 0 or monto_usd > 0:
            try:
                _, _, total_recibido_cup, tasa_aplicada = (
                    ServicioFinanzas.normalizar_pago_mixto(
                        monto_cup=monto_cup,
                        monto_usd=monto_usd,
                        tasa_aplicada=request.data.get('tasa_aplicada'),
                    )
                )
            except ValueError as error:
                return Response(
                    {'ok': False, 'error': str(error)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if total_recibido_cup + Decimal('0.005') < total_pendiente:
                faltante = total_pendiente - total_recibido_cup
                return Response(
                    {
                        'ok': False,
                        'error': (
                            f'Faltan ${faltante:.2f} CUP para pagar el lote.'
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            vuelto_cup = max(
                Decimal('0'),
                total_recibido_cup - total_pendiente,
            )
        else:
            total_recibido_cup = total_pendiente
            vuelto_cup = Decimal('0')
            tasa_aplicada = None

        sin_vuelto = _es_verdadero(str(request.data.get('sin_vuelto', '')))
        excedente_cup = vuelto_cup if sin_vuelto else Decimal('0')

        ahora = timezone.now()
        movimientos = []

        for servicio in servicios:
            movimiento = MovimientoCaja.objects.create(
                tipo='EGRESO',
                categoria='PAGO_PROVEEDOR',
                monto=servicio.monto,
                metodo=metodo,
                moneda='CUP',
                concepto=(
                    f'Pago {servicio.get_tipo_display()} - '
                    f'Pedido #{servicio.pedido_id} ({lote.numero})'
                )[:200],
                proveedor=lote.proveedor,
                pedido=servicio.pedido,
            )
            movimientos.append(movimiento)

            servicio.estado = 'PAGADO'
            servicio.fecha_pago = ahora
            if not servicio.fecha_recepcion:
                servicio.fecha_recepcion = ahora
            servicio.save(
                update_fields=[
                    'estado',
                    'fecha_pago',
                    'fecha_recepcion',
                ]
            )

        if excedente_cup > 0:
            movimientos.append(MovimientoCaja.objects.create(
                tipo='EGRESO',
                categoria='GASTO_OPERATIVO',
                monto=excedente_cup,
                metodo=metodo,
                moneda='CUP',
                concepto=(
                    f'Sin vuelto pago proveedor - {lote.proveedor.nombre} '
                    f'({lote.numero}, pagado ${total_recibido_cup:.2f} de ${total_pendiente:.2f})'
                )[:200],
                proveedor=lote.proveedor,
            ))

        lote.estado = 'PAGADO'
        lote.fecha_pago = ahora
        if not lote.fecha_cierre:
            lote.fecha_cierre = ahora
        lote.save(update_fields=['estado', 'fecha_pago', 'fecha_cierre'])

        lote_actualizado = _lotes_queryset().get(pk=lote.pk)
        movimientos_data = MovimientoCajaV1Serializer(
            movimientos,
            many=True,
        ).data

        return Response({
            'ok': True,
            'data': {
                'lote': LoteServicioV1Serializer(lote_actualizado).data,
                'movimiento': (
                    movimientos_data[0]
                    if len(movimientos_data) == 1
                    else None
                ),
                'movimientos': movimientos_data,
                'total_pagado': float(total_pendiente),
                'total_recibido_cup': float(total_recibido_cup),
                'vuelto_cup': float(vuelto_cup),
                'excedente_sin_vuelto_cup': float(excedente_cup),
                'tasa_aplicada': (
                    float(tasa_aplicada)
                    if tasa_aplicada is not None
                    else None
                ),
            },
        })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def proveedor_lote_orden(request, lote_id):
    lote = get_object_or_404(_lotes_queryset(), pk=lote_id)

    return Response({
        'ok': True,
        'data': {
            'lote': LoteServicioV1Serializer(lote).data,
            'proveedor': (
                ProveedorV1Serializer(lote.proveedor).data
                if lote.proveedor_id
                else None
            ),
            'pedidos': _pedidos_asociados_lote(lote),
        },
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def lote_asignar_proveedor(request, lote_id):
    """Asigna un proveedor a un lote que quedó pendiente de asignación."""
    proveedor_id = request.data.get('proveedor_id')
    if not proveedor_id:
        return Response(
            {'ok': False, 'error': 'Selecciona un proveedor.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        lote = get_object_or_404(
            LoteServicio.objects.select_for_update(),
            pk=lote_id,
        )
        if lote.estado != 'PENDIENTE_ASIGNACION':
            return Response(
                {
                    'ok': False,
                    'error': 'El lote ya tiene un proveedor asignado.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        proveedor = get_object_or_404(
            Proveedor,
            pk=proveedor_id,
            activo=True,
        )
        tipo_esperado = PROVEEDOR_POR_SERVICIO.get(lote.tipo)
        if tipo_esperado and proveedor.tipo != tipo_esperado:
            return Response(
                {
                    'ok': False,
                    'error': (
                        'El proveedor seleccionado no corresponde al tipo '
                        'de servicio del lote.'
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        lote.proveedor = proveedor
        lote.estado = 'ABIERTO'
        lote.save(update_fields=['proveedor', 'estado'])

        cambios_servicios = {'proveedor': proveedor}
        if proveedor.cobra_en_usd:
            nuevo_monto = ServicioPedido.monto_servicio_para_proveedor(
                proveedor
            )
            if nuevo_monto > 0:
                cambios_servicios['monto'] = nuevo_monto
        lote.servicios.filter(proveedor__isnull=True).update(
            **cambios_servicios
        )

    lote_actualizado = _lotes_queryset().get(pk=lote.pk)
    return Response({
        'ok': True,
        'data': {
            'lote': LoteServicioV1Serializer(lote_actualizado).data,
        },
    })


def _kpi_param(request):
    valor = (request.query_params.get('kpi') or '').strip().lower()
    return valor if valor in ('ingresos', 'gastos') else ''


def _caja_moneda_param(request):
    moneda = (request.query_params.get('moneda') or '').strip().upper()
    return moneda if moneda in ('CUP', 'USD') else None


def _material_param(request):
    valor = (request.query_params.get('material') or '').strip()
    try:
        return int(valor) if valor else None
    except ValueError:
        return None


def _texto_param(request, nombre='concepto'):
    return (request.query_params.get(nombre) or '').strip()


def _caja_queryset(request):
    queryset = MovimientoCaja.objects.select_related(
        'pedido',
        'proveedor',
        'cliente',
    )
    desde = parse_fecha(request.query_params.get('desde'))
    hasta = parse_fecha(request.query_params.get('hasta'))
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde
    if desde:
        queryset = queryset.filter(fecha__date__gte=desde)
    if hasta:
        queryset = queryset.filter(fecha__date__lte=hasta)

    categoria = (request.query_params.get('categoria') or '').strip()
    if categoria:
        queryset = queryset.filter(categoria=categoria)

    concepto = _texto_param(request)
    if concepto:
        queryset = queryset.filter(
            Q(concepto__icontains=concepto)
            | Q(proveedor__nombre__icontains=concepto)
        )

    tipo = (request.query_params.get('tipo') or '').strip().upper()
    if tipo == 'GASTO':
        tipo = 'EGRESO'
    if tipo in ('INGRESO', 'EGRESO'):
        queryset = queryset.filter(tipo=tipo)

    moneda = (request.query_params.get('moneda') or '').strip().upper()
    if moneda in ('CUP', 'USD'):
        queryset = queryset.filter(moneda=moneda)

    return queryset.order_by('-fecha', '-id')


def _per_page_caja(request):
    try:
        valor = int(request.query_params.get('per_page') or 10)
    except (TypeError, ValueError):
        valor = 10
    return valor if 1 <= valor <= 500 else 10


def _paginacion_caja(paginator, page_obj):
    pagination = payload_paginacion(paginator, page_obj)
    pagination['count'] = pagination['total']
    return pagination


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_caja(request):
    kpi = _kpi_param(request)
    material = _material_param(request)
    concepto = _texto_param(request)
    if kpi:
        desde = parse_fecha(request.query_params.get('desde'))
        hasta = parse_fecha(request.query_params.get('hasta'))
        if desde and hasta and desde > hasta:
            desde, hasta = hasta, desde
        movimientos_qs = movimientos_para_kpi(
            kpi,
            desde,
            hasta,
            _caja_moneda_param(request),
            material if kpi == 'gastos' else None,
            concepto,
        )
    else:
        movimientos_qs = _caja_queryset(request)

    paginator = Paginator(movimientos_qs, _per_page_caja(request))
    page_obj = paginator.get_page(request.query_params.get('page') or 1)
    if kpi:
        movimientos = list(page_obj.object_list)
    else:
        movimientos = MovimientoCajaV1Serializer(
            page_obj.object_list,
            many=True,
        ).data

    meta = {
        'categorias': [
            {'value': value, 'label': label}
            for value, label in MovimientoCaja.CATEGORIA_CHOICES
        ],
        'materiales': [
            {'value': material_obj.pk, 'label': material_obj.nombre}
            for material_obj in Material.objects.filter(activo=True).order_by('nombre')
        ],
        'concepto': concepto,
    }
    if kpi:
        meta.update({
            'kpi': kpi,
            'kpi_total': float(total_para_kpi(
                kpi,
                desde,
                hasta,
                _caja_moneda_param(request),
                material if kpi == 'gastos' else None,
                concepto,
            )),
        })

    return Response({
        'ok': True,
        'data': {'movimientos': movimientos},
        'pagination': _paginacion_caja(paginator, page_obj),
        'meta': meta,
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_caja_resumen(request):
    movimientos = _caja_queryset(request)
    tasa = ServicioFinanzas.obtener_tasa_usd_cup()

    def _equiv(qs):
        cup = qs.filter(moneda='CUP').aggregate(t=Sum('monto'))['t'] or Decimal('0')
        usd = qs.filter(moneda='USD').aggregate(t=Sum('monto'))['t'] or Decimal('0')
        return cup + (usd * tasa)

    ingresos_brutos = _equiv(movimientos.filter(tipo='INGRESO').exclude(Q_NO_INGRESO_OPERATIVO))
    vueltos = _equiv(movimientos.filter(tipo='EGRESO', categoria=CATEGORIA_VUELTO_CLIENTE))
    total_egresos = _equiv(movimientos.filter(tipo='EGRESO').exclude(Q_NO_EGRESO_OPERATIVO))

    data = {
        'total_ingresos': float(ingresos_brutos - vueltos),
        'total_egresos': float(total_egresos),
        'saldo_actual_cup': float(ServicioFinanzas.saldo_caja('CUP')),
        'saldo_actual_usd': float(ServicioFinanzas.saldo_caja('USD')),
        'tasa_usd': float(tasa),
        'depreciacion_activos_mensual': float(depreciacion_activos_mensual()),
    }

    kpi = _kpi_param(request)
    material = _material_param(request)
    concepto = _texto_param(request)
    if kpi:
        desde = parse_fecha(request.query_params.get('desde'))
        hasta = parse_fecha(request.query_params.get('hasta'))
        if desde and hasta and desde > hasta:
            desde, hasta = hasta, desde
        total_kpi = float(total_para_kpi(
            kpi,
            desde,
            hasta,
            _caja_moneda_param(request),
            material if kpi == 'gastos' else None,
            concepto,
        ))
        data['kpi_total'] = total_kpi
        if kpi == 'ingresos':
            data['total_ingresos'] = total_kpi
        else:
            data['total_egresos'] = total_kpi

    return Response({
        'ok': True,
        'data': data,
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_activos(request):
    queryset = ActivoFijo.objects.all().order_by('-fecha_compra', '-id')
    estado = request.query_params.get('estado', '').strip().lower()
    if estado == 'activos':
        queryset = queryset.filter(activo=True)
    elif estado == 'inactivos':
        queryset = queryset.filter(activo=False)

    activos = list(queryset)
    resumen = {
        'cantidad': len(activos),
        'cantidad_activos': sum(1 for activo in activos if activo.activo),
        'total_valor_compra': float(
            sum((activo.valor_compra for activo in activos), Decimal('0'))
        ),
        'total_depreciacion_mensual': float(
            sum(
                (activo.depreciacion_mensual for activo in activos),
                Decimal('0'),
            )
        ),
        'total_depreciacion_acumulada': float(
            sum(
                (
                    activo.depreciacion_acumulada_calculada
                    for activo in activos
                ),
                Decimal('0'),
            )
        ),
        'total_valor_en_libros': float(
            sum((activo.valor_en_libros for activo in activos), Decimal('0'))
        ),
    }

    return Response({
        'ok': True,
        'data': {
            'activos': ActivoFijoV1Serializer(activos, many=True).data,
            'resumen': resumen,
        },
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_activo_detalle(request, pk):
    activo = get_object_or_404(ActivoFijo, pk=pk)
    return Response({
        'ok': True,
        'data': ActivoFijoV1Serializer(activo).data,
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_caja_movimiento(request):
    serializer = RegistrarMovimientoCajaSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    with transaction.atomic():
        movimiento = MovimientoCaja.objects.create(
            tipo=datos['tipo'],
            categoria=datos['categoria'],
            monto=datos['monto'],
            moneda=datos.get('moneda', 'CUP'),
            metodo=datos.get('metodo', 'EFECTIVO'),
            concepto=datos['concepto'],
        )
        if (
            datos['tipo'] == 'EGRESO'
            and datos['categoria'] == 'GASTO_OPERATIVO'
            and datos.get('moneda', 'CUP') == 'CUP'
        ):
            hoy = timezone.localdate()
            GastoOperativo.objects.create(
                concepto=datos['concepto'],
                monto=datos['monto'],
                fecha=hoy,
                mes_imputacion=hoy.replace(day=1),
            )

    return Response(
        {
            'ok': True,
            'data': {
                'movimiento': MovimientoCajaV1Serializer(movimiento).data,
            },
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_arqueo(request):
    serializer = RegistrarArqueoSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    efectivo_cup = datos['efectivo_cup'].quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )
    transferencias = datos['transferencias'].quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )
    total_real_cup = (efectivo_cup + transferencias).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )
    esperado_cup = Decimal(
        str(ServicioFinanzas.saldo_caja('CUP'))
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    esperado_usd = Decimal(
        str(ServicioFinanzas.saldo_caja('USD'))
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    diferencia_cup = (total_real_cup - esperado_cup).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )

    efectivo_usd_dato = datos.get('efectivo_usd')
    incluye_usd = efectivo_usd_dato is not None
    if incluye_usd:
        efectivo_usd = efectivo_usd_dato.quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )
        diferencia_usd = (efectivo_usd - esperado_usd).quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )
    else:
        efectivo_usd = esperado_usd
        diferencia_usd = Decimal('0.00')

    cantidades = datos.get('cantidades') or {}
    cantidades_db = {
        f'b_{denominacion}': int(cantidades.get(str(denominacion), 0))
        for denominacion in DENOMINACIONES_BILLETES
    }

    with transaction.atomic():
        cierre = CierreCaja.objects.create(
            usuario=(request.user.get_username() or '')[:100],
            saldo_sistema=esperado_cup,
            efectivo_real=total_real_cup,
            diferencia=diferencia_cup,
            transferencia=transferencias,
            saldo_sistema_usd=esperado_usd,
            efectivo_real_usd=efectivo_usd,
            diferencia_usd=diferencia_usd,
            notas=datos.get('notas', ''),
            **cantidades_db,
        )

        ajustes = []
        monedas_ajuste = [('CUP', diferencia_cup)]
        if incluye_usd:
            monedas_ajuste.append(('USD', diferencia_usd))

        for moneda, diferencia in monedas_ajuste:
            if diferencia == 0:
                continue
            es_sobrante = diferencia > 0
            concepto = (
                f'Ajuste por arqueo #{cierre.id} - '
                f'{"Sobrante" if es_sobrante else "Faltante"} {moneda}'
            )
            ajustes.append(
                MovimientoCaja.objects.create(
                    tipo='INGRESO' if es_sobrante else 'EGRESO',
                    categoria=(
                        'AJUSTE_SOBRANTE'
                        if es_sobrante
                        else 'AJUSTE_FALTANTE'
                    ),
                    monto=abs(diferencia),
                    moneda=moneda,
                    metodo='EFECTIVO',
                    concepto=concepto,
                )
            )

    return Response(
        {
            'ok': True,
            'data': {
                'arqueo': CierreCajaV1Serializer(cierre).data,
                'ajustes': MovimientoCajaV1Serializer(
                    ajustes,
                    many=True,
                ).data,
            },
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_arqueos(request):
    queryset = CierreCaja.objects.all().order_by('-fecha', '-id')
    paginator = Paginator(queryset, _per_page_caja(request))
    page_obj = paginator.get_page(request.query_params.get('page') or 1)
    arqueos = CierreCajaV1Serializer(page_obj.object_list, many=True).data

    return Response({
        'ok': True,
        'data': {'arqueos': arqueos},
        'pagination': _paginacion_caja(paginator, page_obj),
    })


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_arqueo_detalle(request, pk):
    cierre = get_object_or_404(CierreCaja, pk=pk)
    return Response({
        'ok': True,
        'data': CierreCajaV1Serializer(cierre).data,
    })


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_divisas_compra(request):
    serializer = RegistrarCompraDivisaSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    try:
        lote = ServicioFinanzas.comprar_divisa(
            monto_usd=datos['monto_usd'],
            tasa_cambio=datos['tasa_cambio'],
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {
            'ok': True,
            'data': {
                'operacion': 'COMPRA_DIVISA',
                'monto_usd': float(datos['monto_usd']),
                'tasa_cambio': float(datos['tasa_cambio']),
                'monto_total_cup': float(datos['monto_usd'] * datos['tasa_cambio']),
                'lote': {
                    'id': lote.id,
                    'cantidad_disponible': float(lote.cantidad_disponible),
                    'precio_compra': float(lote.precio_compra),
                },
            },
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(['POST'])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def finanzas_divisas_venta(request):
    serializer = RegistrarVentaDivisaSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                'ok': False,
                'error': _primer_error_serializer(serializer.errors),
                'details': serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    datos = serializer.validated_data
    try:
        ganancia = ServicioFinanzas.vender_divisa(
            monto_usd=datos['monto_usd'],
            tasa_cambio=datos['tasa_cambio'],
        )
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {
            'ok': True,
            'data': {
                'operacion': 'VENTA_DIVISA',
                'monto_usd': float(datos['monto_usd']),
                'tasa_cambio': float(datos['tasa_cambio']),
                'monto_total_cup': float(datos['monto_usd'] * datos['tasa_cambio']),
                'ganancia': float(ganancia),
            },
        },
        status=status.HTTP_201_CREATED,
    )


# ============================================================
# EDITOR DE BASE DE DATOS (solo superusuarios)
# ============================================================
DB_EDITOR_MODELOS = (
    'pedido',
    'movimiento_caja',
    'movimiento_inventario',
    'servicio_externo',
)


def _db_editor_es_superusuario(request):
    user = getattr(request, 'user', None)
    return bool(user and user.is_authenticated and user.is_superuser)


def _db_editor_datos_pedidos(request):
    q = (request.query_params.get('q') or '').strip()
    qs = Pedido.all_objects.select_related('cliente', 'libro', 'estado').order_by(
        '-fecha_pedido'
    )
    if q:
        filtro = (
            Q(cliente__nombre__icontains=q)
            | Q(libro__titulo__icontains=q)
            | Q(estado__nombre__icontains=q)
        )
        if q.isdigit():
            filtro |= Q(id=int(q))
        qs = qs.filter(filtro)
    return [
        {
            'id': pedido.id,
            'referencia': f'#{pedido.id}',
            'cliente': pedido.cliente.nombre if pedido.cliente else 'Stock / Venta directa',
            'libro': pedido.libro.titulo if pedido.libro else '',
            'cantidad': pedido.cantidad,
            'precio_venta': float(pedido.precio_venta or 0),
            'saldo_pendiente': float(pedido.saldo_pendiente or 0),
            'estado': pedido.estado.nombre if pedido.estado else '',
            'fecha': pedido.fecha_pedido.isoformat() if pedido.fecha_pedido else None,
            'es_historico': pedido.es_historico,
            'anulado': pedido.anulado,
        }
        for pedido in qs[:200]
    ]


def _db_editor_datos_movimientos_caja(request):
    q = (request.query_params.get('q') or '').strip()
    qs = MovimientoCaja.all_objects.select_related(
        'proveedor', 'servicio_externo'
    ).order_by('-fecha')
    if q:
        filtro = (
            Q(concepto__icontains=q)
            | Q(categoria__icontains=q)
            | Q(proveedor__nombre__icontains=q)
            | Q(tipo__icontains=q)
        )
        if q.isdigit():
            filtro |= Q(pedido_id=int(q))
        qs = qs.filter(filtro)
    return [
        {
            'id': movimiento.id,
            'fecha': movimiento.fecha.isoformat() if movimiento.fecha else None,
            'tipo': movimiento.tipo,
            'categoria': movimiento.categoria,
            'monto': float(movimiento.monto or 0),
            'moneda': movimiento.moneda,
            'metodo': movimiento.metodo,
            'concepto': movimiento.concepto,
            'pedido_id': movimiento.pedido_id,
            'proveedor': movimiento.proveedor.nombre if movimiento.proveedor else '',
            'servicio_externo_id': movimiento.servicio_externo_id,
            'anulado': movimiento.anulado,
        }
        for movimiento in qs[:200]
    ]


def _db_editor_datos_movimientos_inventario(request):
    q = (request.query_params.get('q') or '').strip()
    qs = MovimientoInventario.all_objects.select_related('material').order_by('-fecha')
    if q:
        filtro = Q(material__nombre__icontains=q) | Q(motivo__icontains=q)
        if q.isdigit():
            filtro |= Q(id=int(q)) | Q(pedido_id=int(q))
        qs = qs.filter(filtro)
    return [
        {
            'id': movimiento.id,
            'fecha': movimiento.fecha.isoformat() if movimiento.fecha else None,
            'tipo': movimiento.tipo,
            'material': movimiento.material.nombre if movimiento.material else '',
            'cantidad': float(movimiento.cantidad or 0),
            'costo_total': float(movimiento.costo_total or 0),
            'pedido_id': movimiento.pedido_id,
            'motivo': movimiento.motivo,
            'anulado': movimiento.anulado,
        }
        for movimiento in qs[:200]
    ]


def _db_editor_datos_servicios_externos(request):
    q = (request.query_params.get('q') or '').strip()
    qs = ServicioExterno.all_objects.select_related(
        'proveedor', 'pedido'
    ).order_by('-fecha_solicitud')
    if q:
        filtro = (
            Q(tipo__icontains=q)
            | Q(estado__icontains=q)
            | Q(proveedor__nombre__icontains=q)
        )
        if q.isdigit():
            filtro |= Q(pedido_id=int(q))
        qs = qs.filter(filtro)
    return [
        {
            'id': servicio.id,
            'tipo': servicio.tipo,
            'pedido_id': servicio.pedido_id,
            'proveedor': servicio.proveedor.nombre if servicio.proveedor else '',
            'monto': float(servicio.monto or 0),
            'estado': servicio.estado,
            'fecha': (
                servicio.fecha_solicitud.isoformat()
                if servicio.fecha_solicitud
                else None
            ),
            'anulado': servicio.anulado,
        }
        for servicio in qs[:200]
    ]


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def db_editor(request):
    if not _db_editor_es_superusuario(request):
        return Response(
            {'ok': False, 'error': 'Solo un superusuario puede acceder.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    modelo = (request.query_params.get('modelo') or 'pedido').strip()
    if modelo not in DB_EDITOR_MODELOS:
        return Response(
            {'ok': False, 'error': 'Modelo no soportado.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    constructores = {
        'pedido': _db_editor_datos_pedidos,
        'movimiento_caja': _db_editor_datos_movimientos_caja,
        'movimiento_inventario': _db_editor_datos_movimientos_inventario,
        'servicio_externo': _db_editor_datos_servicios_externos,
    }
    registros = constructores[modelo](request)
    return Response(
        {
            'ok': True,
            'data': {
                'modelo': modelo,
                'total': len(registros),
                'registros': registros,
            },
        }
    )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def db_editor_anular(request):
    if not _db_editor_es_superusuario(request):
        return Response(
            {'ok': False, 'error': 'Solo un superusuario puede anular registros.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    modelo = str(request.data.get('modelo', '')).strip()
    if modelo not in DB_EDITOR_MODELOS:
        return Response(
            {'ok': False, 'error': 'Modelo no soportado.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        pk = int(request.data.get('id'))
    except (TypeError, ValueError):
        return Response(
            {'ok': False, 'error': 'Identificador inválido.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if modelo == 'pedido':
        registro = get_object_or_404(Pedido.all_objects, pk=pk)
        ServicioAnulacion.anular_pedido(registro)
    elif modelo == 'movimiento_caja':
        registro = get_object_or_404(MovimientoCaja.all_objects, pk=pk)
        ServicioAnulacion.anular_movimiento_caja(registro)
    elif modelo == 'movimiento_inventario':
        registro = get_object_or_404(MovimientoInventario.all_objects, pk=pk)
        ServicioAnulacion.anular_movimiento_inventario(registro)
    else:
        registro = get_object_or_404(ServicioExterno.all_objects, pk=pk)
        ServicioAnulacion.anular_servicio_externo(registro)

    return Response(
        {'ok': True, 'data': {'modelo': modelo, 'id': pk, 'anulado': True}}
    )
