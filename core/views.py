from django.shortcuts import render
from django.db.models import Sum, Count, Q, F, Max, OuterRef, Subquery, Avg
from django.db.models.functions import TruncMonth, TruncWeek, ExtractWeekDay, ExtractHour
from django.utils import timezone
from datetime import datetime, timedelta
from django.core.cache import cache
from django.http import JsonResponse
import json

from pedidos.models import Pedido, CodigoDescuento
from pedidos.services import obtener_ganancia_promedio
from clientes.models import Cliente
from inventario.models import Material, MovimientoInventario
from finanzas.models import MovimientoCaja
from .services import (
    CATEGORIA_VUELTO_CLIENTE,
    FECHA_CORTE_FINANCIERO,
    Q_NO_EGRESO_OPERATIVO,
    Q_NO_INGRESO_OPERATIVO,
    REFERENCIA_CORTE_FINANCIERO,
    dashboard_clientes,
    dashboard_fidelidad,
    dashboard_finanzas,
    dashboard_leads,
    dashboard_produccion,
    dashboard_resumen,
    depreciacion_activos_mensual,
    exportar_rentabilidad_para_ia,
    normalizar_periodo,
    parse_fecha,
    proyeccion_flujo_caja_4_semanas,
    tasa_cambio,
)


def dashboard(request):
    # ==========================================
    # FILTROS (Si no hay fechas, mostramos TODO)
    # ==========================================
    hoy = timezone.now().date()
    desde_str = request.GET.get('desde', '')
    hasta_str = request.GET.get('hasta', '')

    # Clave de caché: si no hay fechas, la clave es "todo"
    cache_key = f'dashboard_v2_{desde_str or "todo"}_{hasta_str or "todo"}'
    context = cache.get(cache_key)

    if context is None:
        # Querysets base
        movimientos = MovimientoCaja.objects.all()
        pedidos_qs = Pedido.objects.filter(cliente__isnull=False).exclude(estado__nombre='Por Confirmar')
        pedidos_todos = Pedido.objects.exclude(estado__nombre='Por Confirmar')
        pedidos_prod = Pedido.objects.filter(cliente__isnull=False, es_historico=False).exclude(estado__nombre='Por Confirmar')

        # Aplicar filtros solo si el usuario envió fechas
        if desde_str and hasta_str:
            desde = datetime.strptime(desde_str, '%Y-%m-%d').date()
            hasta = datetime.strptime(hasta_str, '%Y-%m-%d').date()
            
            movimientos = movimientos.filter(fecha__date__gte=desde, fecha__date__lte=hasta)
            pedidos_qs = pedidos_qs.filter(fecha_pedido__date__gte=desde, fecha_pedido__date__lte=hasta)
            pedidos_todos = pedidos_todos.filter(fecha_pedido__date__gte=desde, fecha_pedido__date__lte=hasta)
            pedidos_prod = pedidos_prod.filter(fecha_pedido__date__gte=desde, fecha_pedido__date__lte=hasta)

        # ==========================================
        # 1. KPIs PRINCIPALES
        # ==========================================
        CATEGORIAS_TRANSFERENCIA = ['COMPRA_DIVISA', 'VENTA_DIVISA']
        CATEGORIAS_EXCLUIDAS = ['COMPRA_DIVISA', 'VENTA_DIVISA', 'SALDO_INICIAL', 'APERTURA']

        ingresos = movimientos.filter(tipo='INGRESO').exclude(
            categoria__in=CATEGORIAS_EXCLUIDAS
        ).aggregate(t=Sum('monto'))['t'] or 0

        gastos = movimientos.filter(tipo='EGRESO').exclude(
            categoria__in=CATEGORIAS_TRANSFERENCIA
        ).aggregate(t=Sum('monto'))['t'] or 0

        depreciacion_activos = depreciacion_activos_mensual()
        saldo_neto = ingresos - gastos
        saldo_neto_contable = saldo_neto - depreciacion_activos
        gastos_totales = gastos + depreciacion_activos
        margen_operativo = (
            (saldo_neto / ingresos * 100) if ingresos > 0 else 0
        )
        margen = (
            (saldo_neto_contable / ingresos * 100)
            if ingresos > 0
            else 0
        )

        total_pedidos = pedidos_qs.count()
        clientes_unicos = pedidos_qs.values('cliente').distinct().count()

        ventas = pedidos_todos.aggregate(t=Sum('precio_venta'))['t'] or 0
        ganancia_promedio = obtener_ganancia_promedio()

        # ==========================================
        # 2. DESGLOSE POR TIPO DE INGRESO
        # ==========================================
        desglose_ingresos = movimientos.filter(tipo='INGRESO').exclude(
            categoria__in=CATEGORIAS_TRANSFERENCIA
        ).values('categoria').annotate(total=Sum('monto')).order_by('-total')

        desglose_ingresos_data = [
            {'categoria': dict(MovimientoCaja.CATEGORIA_CHOICES).get(d['categoria'], d['categoria']), 'total': float(d['total'])}
            for d in desglose_ingresos
        ]

        # ==========================================
        # 3. COSTO UNITARIO POR CONSUMO
        # ==========================================
        consumos = MovimientoInventario.objects.filter(tipo='SALIDA')
        if desde_str and hasta_str:
            consumos = consumos.filter(fecha__date__gte=desde, fecha__date__lte=hasta)
            
        consumos = consumos.values('material__nombre', 'material__unidad_medida').annotate(
            cantidad=Sum('cantidad'), costo_total=Sum('costo_total'),
        ).order_by('-costo_total')

        costo_unitario_data = [
            {
                'material': c['material__nombre'],
                'unidad': c['material__unidad_medida'],
                'cantidad': float(c['cantidad'] or 0),
                'costo_total': float(c['costo_total'] or 0),
                'costo_unitario': float((c['costo_total'] or 0) / c['cantidad']) if c['cantidad'] else 0,
            }
            for c in consumos
        ]

        # ==========================================
        # 4. TENDENCIA MENSUAL Y PROYECCIÓN
        # ==========================================
        tendencia = movimientos.annotate(mes=TruncMonth('fecha')).values('mes').annotate(
            ingresos=Sum('monto', filter=Q(tipo='INGRESO')),
            gastos=Sum('monto', filter=Q(tipo='EGRESO')),
        ).order_by('mes')

        tendencia_data = []
        for t in tendencia:
            if t['mes']:
                tendencia_data.append({
                    'mes': t['mes'].strftime('%b %Y'),
                    'ingresos': float(t['ingresos'] or 0),
                    'gastos': float(t['gastos'] or 0),
                })

        ultimos = tendencia_data[-3:] if len(tendencia_data) >= 3 else tendencia_data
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

        # ==========================================
        # 5. INGRESOS VS GASTOS POR SEMANA
        # ==========================================
        semanal = movimientos.annotate(semana=TruncWeek('fecha')).values('semana').annotate(
            ingresos=Sum('monto', filter=Q(tipo='INGRESO')),
            gastos=Sum('monto', filter=Q(tipo='EGRESO')),
        ).order_by('semana')

        semanal_data = [
            {
                'semana': s['semana'].strftime('%d/%m') if s['semana'] else '',
                'ingresos': float(s['ingresos'] or 0),
                'gastos': float(s['gastos'] or 0),
            }
            for s in semanal
        ]

        # ==========================================
        # 6. MAPA DE CALOR
        # ==========================================
        calor = movimientos.annotate(
            dia=ExtractWeekDay('fecha'), hora=ExtractHour('fecha'),
        ).values('dia', 'hora').annotate(total=Count('id')).order_by('dia', 'hora')

        dias_semana = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb']
        horas = list(range(0, 24))
        matriz = [[0 for _ in horas] for _ in dias_semana]
        max_valor = 0

        for c in calor:
            if c['dia'] and c['hora'] is not None:
                valor = c['total']
                matriz[c['dia'] - 1][c['hora']] = valor
                if valor > max_valor:
                    max_valor = valor

        calor_data = {
            'horas': [f'{h:02d}' for h in horas],
            'filas': [{'dia': dias_semana[i], 'valores': matriz[i]} for i in range(len(dias_semana))],
            'max': max_valor,
        }

        # ==========================================
        # 7. TRANSACCIONES Y ANÁLISIS POR CATEGORÍA
        # ==========================================
        transacciones = movimientos.select_related('pedido', 'proveedor', 'cliente').order_by('-fecha')[:20]

        analisis_categorias = movimientos.values('categoria', 'tipo').annotate(
            total=Sum('monto'), cantidad=Count('id'),
        ).order_by('-total')

        analisis_data = [
            {
                'categoria': dict(MovimientoCaja.CATEGORIA_CHOICES).get(a['categoria'], a['categoria']),
                'tipo': a['tipo'],
                'total': float(a['total'] or 0),
                'cantidad': a['cantidad'],
            }
            for a in analisis_categorias
        ]

        # ==========================================
        # 8. CONSEJOS
        # ==========================================
        consejos = []
        if margen < 20:
            consejos.append({'tipo': 'danger', 'titulo': 'Margen bajo', 'texto': f'Tu margen neto es {margen:.1f}%. Revisa tus costos o aumenta precios.'})
        elif margen > 50:
            consejos.append({'tipo': 'success', 'titulo': 'Margen saludable', 'texto': f'Tu margen neto es {margen:.1f}%. Vas por buen camino.'})

        if ingresos > 0 and (gastos / ingresos) > 0.7:
            consejos.append({'tipo': 'warning', 'titulo': 'Gastos elevados', 'texto': f'Tus gastos representan el {(gastos/ingresos*100):.1f}% de los ingresos.'})

        atrasados = Pedido.objects.filter(
            fecha_entrega_prometida__lt=hoy, estado__es_final=False, cliente__isnull=False,
        ).exclude(estado__nombre__in=['Entregado', 'Cancelado']).count()

        if atrasados > 0:
            consejos.append({'tipo': 'danger', 'titulo': f'{atrasados} pedidos atrasados', 'texto': 'Tienes pedidos con fecha de entrega vencida.'})

        materiales_bajos = Material.objects.filter(activo=True, stock_actual__lte=F('stock_minimo')).count()
        if materiales_bajos > 0:
            consejos.append({'tipo': 'warning', 'titulo': f'{materiales_bajos} materiales con stock bajo', 'texto': 'Revisa el inventario y repón los materiales.'})

        if clientes_unicos > 0 and total_pedidos / clientes_unicos < 1.5:
            consejos.append({'tipo': 'info', 'titulo': 'Clientes recurrentes bajos', 'texto': 'La mayoría de tus clientes compran una sola vez.'})

        # ==========================================
        # 9. DATOS PARA LA PESTAÑA PRODUCCIÓN
        # ==========================================
        pedidos_totales = pedidos_prod.count()
        libros_unicos = pedidos_prod.values('libro').distinct().count()

        libros_con_pedidos = pedidos_prod.values('libro').annotate(total=Count('id'))
        libros_con_un_pedido = libros_con_pedidos.filter(total=1).count()
        libros_repetidos = libros_con_pedidos.filter(total__gt=1).count()

        top10_libros = pedidos_prod.values('libro__titulo', 'libro__autor').annotate(
            total_pedidos=Count('id')
        ).order_by('-total_pedidos')[:10]

        top10_data = [{'titulo': l['libro__titulo'], 'autor': l['libro__autor'] or '', 'total': l['total_pedidos']} for l in top10_libros]

        ranking_libros = pedidos_prod.values('libro__titulo', 'libro__autor', 'libro__paginas').annotate(
            total_pedidos=Count('id'),
            total_clientes=Count('cliente', distinct=True),
            total_ventas=Sum('precio_venta'),
        ).order_by('-total_pedidos')[:30]

        ranking_data = [{
            'titulo': l['libro__titulo'], 'autor': l['libro__autor'] or '', 'paginas': l['libro__paginas'],
            'pedidos': l['total_pedidos'], 'clientes': l['total_clientes'], 'ventas': float(l['total_ventas'] or 0),
        } for l in ranking_libros]

        libros_recientes = pedidos_prod.values('libro', 'libro__titulo', 'libro__autor').annotate(
            fecha_reciente=Max('fecha_pedido'),
            total_pedidos=Count('id'),
            total_clientes=Count('cliente', distinct=True),
        ).order_by('-fecha_reciente')[:10]

        recientes_data = [{
            'id': l['libro'], 'titulo': l['libro__titulo'], 'autor': l['libro__autor'] or '',
            'fecha': l['fecha_reciente'].strftime('%d/%m/%Y') if l['fecha_reciente'] else '—',
            'pedidos': l['total_pedidos'], 'clientes': l['total_clientes'],
        } for l in libros_recientes]

        top10_ids = [l['libro'] for l in pedidos_prod.values('libro').annotate(total=Count('id')).order_by('-total')[:10]]

        pedidos_por_mes_top10 = pedidos_prod.filter(libro__id__in=top10_ids).annotate(
            mes=TruncMonth('fecha_pedido')
        ).values('mes', 'libro__titulo').annotate(total=Count('id')).order_by('mes', '-total')

        meses = sorted(set(p['mes'] for p in pedidos_por_mes_top10 if p['mes']))
        meses_labels = [m.strftime('%b %Y') for m in meses]

        series_libros = {}
        for p in pedidos_por_mes_top10:
            if not p['mes']: continue
            titulo = p['libro__titulo']
            if titulo not in series_libros:
                series_libros[titulo] = {m: 0 for m in meses}
            series_libros[titulo][p['mes']] = p['total']

        pedidos_mes_data = {
            'labels': meses_labels,
            'series': [{'label': titulo, 'data': [series_libros[titulo].get(m, 0) for m in meses]} for titulo in series_libros]
        }

        # ==========================================
        # 10. DATOS PARA LA PESTAÑA CLIENTES
        # ==========================================
        ultimo_pedido_subquery = Pedido.objects.filter(
            cliente=OuterRef('pk')
        ).order_by('-fecha_pedido').values('fecha_pedido')[:1]

        clientes_qs = Cliente.objects.annotate(
            total_pedidos_db=Count('pedidos', filter=~Q(pedidos__estado__nombre='Cancelado')),
            total_gastado_db=Sum('pedidos__precio_venta', filter=~Q(pedidos__estado__nombre='Cancelado')),
            fecha_ultimo_db=Subquery(ultimo_pedido_subquery)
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
            elif total_pedidos_c >= 5 or total_gastado >= 20000:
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

        clientes_unicos_total = len(clientes_data)
        clientes_nuevos = sum(1 for c in clientes_data if c['tipo'] == 'nuevo')
        clientes_recurrentes = sum(1 for c in clientes_data if c['tipo'] == 'recurrente')
        clientes_vip = sum(1 for c in clientes_data if c['tipo'] == 'vip')
        clientes_en_riesgo = sum(1 for c in clientes_data if c['tipo'] == 'en_riesgo')
        
        promedio_pedidos = (
            sum(c['pedidos'] for c in clientes_data) / clientes_unicos_total
            if clientes_unicos_total > 0 else 0
        )

        clientes_vip_lista = sorted([c for c in clientes_data if c['tipo'] == 'vip'], key=lambda x: x['total_gastado'], reverse=True)
        clientes_riesgo_lista = sorted([c for c in clientes_data if c['tipo'] == 'en_riesgo'], key=lambda x: x['dias_sin_comprar'], reverse=True)

        tipo_cliente_data = [
            {'tipo': 'Nuevos', 'total': clientes_nuevos},
            {'tipo': 'Recurrentes', 'total': clientes_recurrentes},
            {'tipo': 'VIP', 'total': clientes_vip},
        ]

        frecuencia = {}
        for c in clientes_data:
            if c['pedidos'] > 0:
                frecuencia[c['pedidos']] = frecuencia.get(c['pedidos'], 0) + 1

        frecuencia_data = {
            'labels': [str(k) for k in sorted(frecuencia.keys())],
            'data': [frecuencia[k] for k in sorted(frecuencia.keys())],
        }

        # ==========================================
        # GUARDAR EN CACHÉ
        # ==========================================
        context = {
            'desde': desde_str, 'hasta': hasta_str,
            'ingresos': ingresos, 'gastos': gastos, 'saldo_neto': saldo_neto,
            'depreciacion_activos': depreciacion_activos,
            'gastos_totales': gastos_totales,
            'saldo_neto_contable': saldo_neto_contable,
            'margen': margen, 'margen_operativo': margen_operativo,
            'total_pedidos': total_pedidos, 'clientes_unicos': clientes_unicos, 'ventas': ventas,
            'ganancia_promedio': ganancia_promedio, 'ganancia_promedio_entregados': ganancia_promedio,
            'desglose_ingresos': desglose_ingresos_data, 'costo_unitario': costo_unitario_data, 'categorias_ingreso': desglose_ingresos_data,
            'analisis_categorias': analisis_data, 'tendencia': tendencia_data, 'proyeccion': proyeccion, 'semanal': semanal_data,
            'calor': calor_data, 'transacciones': transacciones, 'consejos': consejos,
            'pedidos_totales': pedidos_totales, 'libros_unicos': libros_unicos, 'libros_con_un_pedido': libros_con_un_pedido, 'libros_repetidos': libros_repetidos,
            'top10_data': top10_data, 'ranking_data': ranking_data, 'recientes_data': recientes_data, 'pedidos_mes_data': pedidos_mes_data,
            'clientes_unicos_total': clientes_unicos_total, 'clientes_nuevos': clientes_nuevos, 'clientes_recurrentes': clientes_recurrentes,
            'clientes_vip': clientes_vip, 'clientes_en_riesgo': clientes_en_riesgo, 'promedio_pedidos': promedio_pedidos,
            'clientes_vip_lista': clientes_vip_lista, 'clientes_riesgo_lista': clientes_riesgo_lista,
            'tipo_cliente_data': tipo_cliente_data, 'frecuencia_data': frecuencia_data,
        }
        
        cache.set(cache_key, context, 300)

    return render(request, 'dashboard.html', context)


EXPLICACIONES_DASHBOARD_IA = {
    'general': (
        'Este archivo contiene unicamente los datos que alimentan las pestanas '
        'del dashboard del ERP. La clave "dashboard" tiene una entrada por '
        'pestana y "explicaciones" describe que representa cada seccion y cada '
        'KPI. Los montos estan en CUP salvo que el nombre de la clave indique '
        'USD o "equiv_cup". No hay secciones de rentabilidad ni resumenes '
        'adicionales fuera del dashboard.'
    ),
    'meta': {
        'periodo': (
            'Fechas y modo del periodo seleccionado en el dashboard. "global" '
            'significa historial completo sin filtro de fechas.'
        ),
        'corte_financiero': (
            'Fecha desde la cual se consideran los datos financieros del '
            'dashboard. Los movimientos anteriores son historial.'
        ),
        'referencia_corte': 'Numero de referencia del corte financiero.',
        'tasa_cambio': 'CUP por 1 USD usados para consolidar montos.',
        'advertencia_tasa': (
            'Aviso cuando la tasa de cambio no esta configurada o es 1.00.'
        ),
        'generado_en': 'Fecha y hora en que se genero el archivo.',
    },
    'resumen': {
        'descripcion': (
            'Pestana Resumen: KPIs financieros y operativos del periodo, '
            'desgloses de ingresos y gastos, tendencias, pedidos creados, '
            'flujo de dinero y recomendaciones.'
        ),
        'secciones': {
            'meta': 'Contexto del calculo: fechas, modo, corte y tasa.',
            'kpis': 'Indicadores principales del periodo y saldos actuales.',
            'desglose_ingresos': 'Ingresos operativos agrupados por concepto.',
            'categorias_ingreso': 'Alias de desglose_ingresos.',
            'categorias_ingresos': 'Alias de desglose_ingresos.',
            'categorias_gastos': 'Gastos operativos agrupados por categoria.',
            'costo_unitario': 'Costo unitario estimado por concepto de produccion.',
            'tendencia': 'Ingresos y gastos por mes dentro del periodo.',
            'ventas_mensuales': 'Ventas y pedidos entregados por mes.',
            'ingresos_reconocidos': (
                'Ingresos reconocidos por dia, mes y semana para el grafico de '
                'ingresos.'
            ),
            'detalle_ingresos_operativos': (
                'Filas que componen los ingresos operativos: ventas '
                'entregadas, mensajeria y propinas.'
            ),
            'detalle_gastos_operativos': (
                'Filas que componen los gastos operativos: costo de produccion, '
                'gastos generales, proveedores y depreciacion.'
            ),
            'pedidos_creados_por_mes': (
                'Serie historica de pedidos creados por mes (ventana de 3 anos). '
                'Se mantiene por compatibilidad; el dashboard usa '
                'pedidos_creados_periodo.'
            ),
            'pedidos_creados_anios': (
                'Anios incluidos en pedidos_creados_por_mes.'
            ),
            'pedidos_creados_periodo': (
                'Pedidos creados en el periodo seleccionado, agrupados por dia, '
                'semana o mes, con el periodo anterior para comparar.'
            ),
            'gasto_caja_vs_gasto_libros': (
                'Comparacion entre el gasto real de caja y el gasto imputado a '
                'libros, con pendiente por imputar y detalle por material.'
            ),
            'ingresos_vs_gastos': 'Ingresos contra gastos por mes.',
            'flujo_dinero_real': (
                'Entradas y salidas reales de caja por mes, excluyendo '
                'transferencias entre monedas y ajustes.'
            ),
            'tendencia_mensual': (
                'Serie mensual que mezcla datos reales y proyeccion para el '
                'grafico de tendencia.'
            ),
            'proyeccion': 'Proyeccion simple de ingresos y gastos a 6 meses.',
            'semanal': 'Ingresos, vueltos y gastos agrupados por semana.',
            'mapa_calor_dias': 'Ingresos por dia de la semana.',
            'calor': 'Conteo de movimientos por dia de la semana y hora.',
            'transacciones': 'Ultimas 20 transacciones de caja.',
            'analisis_categorias': (
                'Totales y cantidad de movimientos por categoria, tipo y moneda.'
            ),
            'consejos': 'Alertas automaticas generadas a partir de los KPIs.',
            'ticket_por_categoria': (
                'Ticket promedio de ventas por categoria de ingreso.'
            ),
            'recomendaciones': (
                'Sugerencias automaticas de sueldos, marketing y utilidades.'
            ),
        },
        'kpis': {
            'ingresos_brutos_cup': 'Cobros brutos en CUP antes de vueltos.',
            'vuelto_clientes_cup': 'Vueltos entregados a clientes en CUP.',
            'ingresos_cup': 'Ingresos netos de caja en CUP.',
            'gastos_cup': 'Gastos de caja en CUP.',
            'gastos_totales_cup': 'Gastos de caja mas depreciacion, en CUP.',
            'saldo_neto_cup': 'Ingresos netos menos gastos totales en CUP.',
            'flujo_neto_cup': 'Ingresos netos menos gastos de caja en CUP.',
            'ingresos_brutos_usd': 'Cobros brutos en USD antes de vueltos.',
            'vuelto_clientes_usd': 'Vueltos entregados a clientes en USD.',
            'ingresos_usd': 'Ingresos netos de caja en USD.',
            'gastos_usd': 'Gastos de caja en USD.',
            'saldo_neto_usd': 'Ingresos netos menos gastos totales en USD.',
            'flujo_neto_usd': 'Ingresos netos menos gastos de caja en USD.',
            'ingresos_brutos_equiv_cup': (
                'Cobros brutos de ambas monedas convertidos a CUP.'
            ),
            'vuelto_clientes_equiv_cup': (
                'Vueltos de ambas monedas convertidos a CUP.'
            ),
            'ingresos_equiv_cup': 'Ingresos netos consolidados en CUP.',
            'gastos_equiv_cup': 'Gastos de caja consolidados en CUP.',
            'gastos_totales_equiv_cup': (
                'Gastos consolidados mas depreciacion, en CUP.'
            ),
            'depreciacion_activos_cup': 'Depreciacion de activos fijos en CUP.',
            'saldo_neto_equiv_cup': (
                'Saldo neto operativo consolidado en CUP.'
            ),
            'saldo_neto_contable_cup': (
                'Saldo neto contable incluyendo depreciacion, en CUP.'
            ),
            'saldo_neto_equiv_usd': 'Saldo neto operativo consolidado en USD.',
            'saldo_caja_cup': 'Saldo actual de caja en CUP.',
            'saldo_caja_usd': 'Saldo actual de caja en USD.',
            'saldo_caja_usd_equiv_cup': 'Saldo de caja USD convertido a CUP.',
            'total_disponible_cup': 'Total disponible consolidado en CUP.',
            'reserva_divisa_porcentaje': (
                'Porcentaje de la caja mantenido en divisa.'
            ),
            'efectivo_ultimo_arqueo_cup': (
                'Efectivo fisico del ultimo arqueo, en CUP.'
            ),
            'tarjeta_ultimo_arqueo_cup': (
                'Monto en transferencia o tarjeta del ultimo arqueo, en CUP.'
            ),
            'total_ultimo_arqueo_cup': 'Total del ultimo arqueo, en CUP.',
            'fecha_ultimo_arqueo': 'Fecha del ultimo arqueo de caja.',
            'saldo_caja_equiv_cup': 'Saldo de caja consolidado en CUP.',
            'saldo_caja_equiv_usd': 'Saldo de caja consolidado en USD.',
            'margen': 'Margen porcentual de caja del periodo.',
            'margen_operativo': (
                'Utilidades operativas entre ingresos operativos, en porcentaje.'
            ),
            'margen_por_pedido_entregado': (
                'Margen promedio por pedido entregado.'
            ),
            'total_ingresos': 'Ingresos operativos consolidados.',
            'total_gastos_operativos': 'Gastos operativos consolidados.',
            'utilidades': 'Utilidad operativa del periodo.',
            'ingresos_operativos': (
                'Ventas entregadas netas mas mensajeria mas propinas.'
            ),
            'ventas_operativas': 'Ventas entregadas netas del periodo.',
            'gastos_operativos': (
                'Costo de produccion mas gastos generales, proveedores y '
                'depreciacion.'
            ),
            'utilidades_operativas': (
                'Ingresos operativos menos gastos operativos.'
            ),
            'costo_produccion_operativo': (
                'Costo real de inventario asignado a los pedidos entregados, '
                'incluyendo el reparto de envases de consumo por rango.'
            ),
            'costo_produccion_estimado_entregados': (
                'Costo estimado de produccion de los pedidos entregados '
                'calculado con el costeador.'
            ),
            'costo_consumo_inventario_periodo': (
                'Consumo total de inventario registrado en el periodo.'
            ),
            'gastos_operativos_generales': (
                'Gastos fijos y generales del periodo.'
            ),
            'pagos_proveedores_operativo': (
                'Pagos a proveedores incluidos como gasto operativo.'
            ),
            'depreciacion_operativa': (
                'Depreciacion incluida en el gasto operativo.'
            ),
            'propinas_operativas': 'Propinas recibidas en el periodo.',
            'gasto_fijo_operativo': (
                'Alias de gastos_operativos_generales.'
            ),
            'mensajeria_operativa': 'Ingresos por mensajeria.',
            'total_recaudado_ventas': (
                'Precio de venta total de pedidos entregados.'
            ),
            'ganancia_promedio_pedido': (
                'Ganancia promedio por pedido entregado.'
            ),
            'total_pedidos': 'Cantidad de pedidos del periodo.',
            'clientes_unicos': 'Clientes distintos con pedidos en el periodo.',
            'ventas': 'Suma de precio_venta de los pedidos del periodo.',
            'ganancia_promedio_cup': 'Ganancia promedio por pedido en CUP.',
            'ganancia_promedio_usd': 'Ganancia promedio por pedido en USD.',
            'pasivos_cup': 'Pasivos operativos totales en CUP.',
            'pasivos_activos': 'Alias de pasivos_cup.',
            'anticipos_cup': 'Anticipos pendientes de reconocer, en CUP.',
            'servicios_impagos_cup': 'Servicios externos impagos, en CUP.',
            'pedidos_activos': 'Pedidos activos con deuda o en proceso.',
            'deuda_clientes': 'Saldo pendiente total de clientes, en CUP.',
            'dinero_proyectado': (
                'Disponible mas deuda de clientes menos deuda de proveedores.'
            ),
            'punto_equilibrio': 'Ventas necesarias para cubrir los costos fijos.',
            'margen_contribucion': 'Margen de contribucion en porcentaje.',
            'sueldo_dueno': 'Sueldo del dueno considerado en los costos.',
            'flujo_caja_neto_mes': 'Flujo neto de caja del mes.',
            'ingresos_caja_mes': 'Ingresos de caja del mes.',
            'egresos_caja_mes': 'Egresos de caja del mes.',
            'flujo_caja_neto': 'Flujo neto de caja del periodo.',
            'ingresos_caja': 'Ingresos de caja del periodo.',
            'egresos_caja': 'Egresos de caja del periodo.',
        },
    },
    'finanzas': {
        'descripcion': (
            'Pestana Finanzas: movimientos reales de caja, liquidez, detalles '
            'de cobros y pagos y proyeccion de caja.'
        ),
        'secciones': {
            'meta': 'Contexto del calculo financiero.',
            'kpis': 'Indicadores de caja, deuda y liquidez.',
            'tendencia_mensual': 'Ingresos y gastos reales por mes.',
            'liquidez_real': (
                'Saldo real de caja por moneda, efectivo, transferencia y '
                'diferencia contra el sistema.'
            ),
            'gastos_caja_por_categoria': (
                'Egresos de caja agrupados por categoria.'
            ),
            'ingresos_caja_por_categoria': (
                'Ingresos de caja agrupados por categoria.'
            ),
            'detalle_ingresos_caja': 'Movimientos individuales de ingreso.',
            'detalle_gastos_caja': 'Movimientos individuales de egreso.',
            'detalle_recaudado_ventas': (
                'Pedidos entregados con el precio de venta recaudado.'
            ),
            'detalle_ganancia_pedidos': (
                'Ganancia estimada por pedido entregado.'
            ),
            'detalle_pendientes_cobrar': (
                'Pedidos con saldo pendiente de cobro.'
            ),
            'detalle_pasivos': 'Deudas y compromisos que forman los pasivos.',
            'proyeccion_caja': 'Proyeccion de caja de las proximas semanas.',
        },
        'kpis': {
            'total_ingresos': 'Ingresos de caja del periodo.',
            'total_gastos': 'Gastos de caja del periodo.',
            'utilidades': 'Ingresos de caja menos gastos de caja.',
            'margen_ganancia': 'Utilidades entre ingresos, en porcentaje.',
            'total_recaudado_ventas': (
                'Precio de venta total de pedidos entregados.'
            ),
            'ganancia_promedio_pedido': (
                'Ganancia promedio por pedido entregado.'
            ),
            'pendientes_por_cobrar': 'Saldo total pendiente de cobro.',
            'pasivos': 'Total de pasivos operativos.',
            'dinero_proyectado': (
                'Disponible mas deuda de clientes menos deuda de proveedores.'
            ),
            'gastos_caja': 'Gastos de caja del periodo.',
            'efectivo_arqueo': 'Efectivo fisico del ultimo arqueo.',
            'liquidez_estado': (
                'Estado de liquidez: perfecta, comprometida o riesgo.'
            ),
            'liquidez_mensaje': 'Explicacion del estado de liquidez.',
            'proyeccion_riesgo': (
                'Indica si la proyeccion detecta riesgo de liquidez.'
            ),
        },
    },
    'flujo_caja_proyectado': {
        'descripcion': (
            'Pestana Flujo de caja proyectado: estimacion semanal a 4 semanas '
            'con entradas, salidas, materiales, nomina y riesgo de liquidez.'
        ),
        'secciones': {
            'meta': 'Supuestos y metodos usados en la proyeccion.',
            'kpis': 'Totales y alertas de la proyeccion a 4 semanas.',
            'materiales_detalle': (
                'Necesidad de materiales de pedidos en taller con entrega en '
                'las proximas 4 semanas y stock disponible.'
            ),
            'inventario_alerta': (
                'Faltantes de material para todos los pedidos en taller, sin '
                'limite de fecha de entrega.'
            ),
            'semanas': 'Detalle semanal de entradas, salidas y saldo acumulado.',
        },
        'kpis': {
            'saldo_inicial_cup': 'Saldo de caja al iniciar la proyeccion.',
            'saldo_final_cup': 'Saldo estimado al final de las 4 semanas.',
            'saldo_minimo_cup': (
                'Saldo mas bajo estimado durante las 4 semanas.'
            ),
            'entradas_4_semanas_cup': 'Entradas de caja proyectadas.',
            'salidas_4_semanas_cup': 'Salidas de caja proyectadas.',
            'flujo_neto_4_semanas_cup': 'Entradas menos salidas proyectadas.',
            'materiales_4_semanas_cup': 'Compra de materiales proyectada.',
            'pedidos_materiales_revisados': (
                'Pedidos revisados para calcular materiales.'
            ),
            'pedidos_con_material_faltante': (
                'Pedidos con faltante de material en las proximas 4 semanas.'
            ),
            'materiales_stock_suficiente': (
                'Indica si el stock cubre todos los pedidos en taller.'
            ),
            'pedidos_en_taller': 'Pedidos actualmente en taller.',
            'pedidos_en_taller_con_falta': (
                'Pedidos en taller con material faltante.'
            ),
            'compras_materiales_necesarias_cup': (
                'Costo de materiales faltantes para todos los pedidos en taller.'
            ),
            'electricidad_4_semanas_cup': 'Electricidad proyectada.',
            'proveedores_4_semanas_cup': (
                'Pagos a proveedores de servicios proyectados.'
            ),
            'gastos_fijos_4_semanas_cup': 'Gastos fijos proyectados.',
            'nomina_4_semanas_cup': 'Nomina proyectada.',
            'riesgo_liquidez': (
                'Indica si el saldo proyectado cae por debajo de cero.'
            ),
            'semana_riesgo': 'Primera semana con riesgo de liquidez.',
        },
    },
    'produccion': {
        'descripcion': (
            'Pestana Produccion: carga de trabajo, tiempos por estado, libros '
            'mas pedidos, pedidos estancados y materiales criticos.'
        ),
        'secciones': {
            'kpis': 'Indicadores de produccion y capacidad.',
            'top10_data': 'Los 10 libros con mas pedidos.',
            'ranking_data': 'Ranking de libros por pedidos, clientes y ventas.',
            'comportamiento_pedidos_mes': (
                'Pedidos, entregas, ventas e ingresos por mes.'
            ),
            'tiempos_por_estado': (
                'Tiempo promedio que los pedidos pasan en cada estado.'
            ),
            'pedidos_estancados_data': (
                'Pedidos con demasiado tiempo en el estado actual.'
            ),
            'materiales_criticos': (
                'Materiales con stock bajo o insuficiente para la produccion.'
            ),
            'pedidos_mes_data': (
                'Series de pedidos por libro y mes para el grafico.'
            ),
        },
        'kpis': {
            'pedidos_totales': 'Pedidos del periodo.',
            'libros_unicos': 'Libros distintos con pedidos.',
            'libros_con_un_pedido': 'Libros con un solo pedido.',
            'libros_repetidos': 'Libros con mas de un pedido.',
            'lead_time_dias': 'Dias promedio desde el pedido hasta la entrega.',
            'pedidos_estancados': 'Pedidos estancados en su estado actual.',
            'capacidad_semanal': 'Libros que el taller puede producir por semana.',
            'libros_producidos_30d': 'Libros producidos en los ultimos 30 dias.',
        },
    },
    'clientes': {
        'descripcion': (
            'Pestana Clientes: cantidad y tipo de clientes, frecuencia de '
            'compra y listas de clientes VIP y en riesgo.'
        ),
        'secciones': {
            'kpis': 'Indicadores de la base de clientes.',
            'tipo_cliente_data': 'Clientes nuevos, recurrentes y VIP.',
            'frecuencia_data': (
                'Cantidad de clientes segun numero de pedidos.'
            ),
            'clientes_vip_lista': 'Clientes con mayor valor de compra.',
            'clientes_riesgo_lista': (
                'Clientes que llevan mucho tiempo sin comprar.'
            ),
        },
        'kpis': {
            'clientes_unicos_total': 'Clientes distintos en el periodo.',
            'clientes_nuevos': 'Clientes cuya primera compra es del periodo.',
            'clientes_recurrentes': 'Clientes con compras anteriores.',
            'clientes_vip': 'Clientes de mayor valor.',
            'clientes_en_riesgo': 'Clientes sin comprar desde hace tiempo.',
            'promedio_pedidos': 'Pedidos promedio por cliente.',
        },
    },
    'fidelidad': {
        'descripcion': (
            'Pestana Fidelidad: estado del programa de tarjetas, sellos, '
            'bonos, canjes, expiraciones y clientes en riesgo.'
        ),
        'secciones': {
            'kpis': 'Indicadores del programa de fidelidad.',
            'distribucion_sellos': (
                'Cantidad de tarjetas segun sellos acumulados.'
            ),
            'composicion_ingresos': (
                'Ingresos generados por clientes activos e inactivos.'
            ),
            'ticket_medio_data': (
                'Ticket promedio y pedidos de clientes activos e inactivos.'
            ),
            'tendencia_mensual': (
                'Bonos otorgados y canjeados por mes.'
            ),
            'clientes_riesgo_lista': (
                'Clientes cuyos sellos estan por expirar.'
            ),
            'tarjetas_destacadas': 'Tarjetas con mas actividad.',
            'bonos_pendientes_lista': 'Clientes con bonos por canjear.',
        },
        'kpis': {
            'total_clientes': 'Clientes registrados en el sistema.',
            'tarjetas_total': 'Tarjetas de fidelidad emitidas.',
            'adopcion_tarjeta': (
                'Porcentaje de clientes con tarjeta de fidelidad.'
            ),
            'tarjetas_activas': 'Tarjetas con sellos o bonos vigentes.',
            'tarjetas_completas': 'Tarjetas que alcanzaron la meta de sellos.',
            'clientes_con_bono': 'Clientes con bono disponible.',
            'bono_pendiente_total': 'Monto total de bonos pendientes.',
            'sellos_promedio': 'Sellos promedio por tarjeta.',
            'sellos_totales': 'Sellos acumulados en todas las tarjetas.',
            'meta_sellos': 'Sellos necesarios para completar una tarjeta.',
            'bono_monto': 'Valor del bono al completar la tarjeta.',
            'dias_expiracion': 'Dias antes de que expiren los sellos.',
            'ticket_medio_activo': (
                'Ticket promedio de clientes con tarjeta activa.'
            ),
            'ticket_medio_inactivo': (
                'Ticket promedio de clientes sin tarjeta activa.'
            ),
            'pedidos_activos': 'Pedidos de clientes con tarjeta activa.',
            'pedidos_inactivos': 'Pedidos de clientes sin tarjeta activa.',
            'ingresos_activos': (
                'Ingresos de clientes con tarjeta activa.'
            ),
            'ingresos_inactivos': (
                'Ingresos de clientes sin tarjeta activa.'
            ),
            'ingresos_activos_30d': (
                'Ingresos de clientes activos en los ultimos 30 dias.'
            ),
            'ingresos_activos_90d': (
                'Ingresos de clientes activos en los ultimos 90 dias.'
            ),
            'bono_canjeado_total': 'Monto total de bonos canjeados.',
            'pedidos_con_bono': 'Pedidos que usaron bono.',
            'clientes_en_riesgo': 'Clientes con sellos proximos a expirar.',
            'clientes_por_expirar': 'Clientes con sellos por expirar.',
            'tasa_conversion_bono': (
                'Porcentaje de tarjetas que generaron bono.'
            ),
            'tarjetas_convertidas': 'Tarjetas que generaron bono.',
            'tasa_canje': 'Porcentaje de bonos que fueron canjeados.',
            'monto_bono_otorgado': 'Monto total de bonos otorgados.',
            'monto_bono_canjeado': 'Monto total de bonos canjeados.',
            'tiempo_medio_bono': (
                'Dias promedio entre otorgar y canjear un bono.'
            ),
            'bonos_otorgados': 'Cantidad de bonos otorgados.',
            'sellos_expirados': 'Cantidad de sellos expirados.',
            'eventos_expiracion': 'Cantidad de eventos de expiracion.',
        },
    },
    'leads': {
        'descripcion': (
            'Pestana Leads: embudo de prospectos, conversion por estado y via '
            'de contacto, tendencia y ultimos leads registrados.'
        ),
        'secciones': {
            'kpis': 'Indicadores del embudo de leads.',
            'por_estado': 'Leads agrupados por estado.',
            'por_via': 'Leads agrupados por via de contacto.',
            'tendencia': 'Leads creados por dia.',
            'tendencia_mensual': (
                'Leads, convertidos, perdidos y tasa de conversion por mes.'
            ),
            'conversion_por_via': (
                'Tasa de conversion segun via de contacto.'
            ),
            'embudo': 'Etapas del embudo de ventas.',
            'recientes': 'Ultimos 20 leads registrados.',
        },
        'kpis': {
            'total': 'Leads del periodo.',
            'convertidos': 'Leads que se convirtieron en clientes.',
            'tasa_conversion': 'Porcentaje de leads convertidos.',
            'nuevos': 'Leads en estado nuevo.',
            'contactados': 'Leads contactados.',
            'interesados': 'Leads interesados.',
            'perdidos': 'Leads perdidos.',
            'mes_total': 'Leads creados en el mes actual.',
            'mes_convertidos': 'Leads convertidos en el mes actual.',
            'ultimos_30': 'Leads creados en los ultimos 30 dias.',
        },
    },
}


def _descripcion_periodo(desde, hasta, modo):
    rango = (
        f'{desde.isoformat()} al {hasta.isoformat()}'
        if desde and hasta
        else 'Historial completo'
    )
    etiquetas = {
        'global': 'Historial completo (sin filtro de fechas)',
        'anual': f'Año actual: {rango}',
        'mensual': f'Mes actual: {rango}',
        'semanal': f'Semana actual: {rango}',
        'personalizado': f'Rango personalizado: {rango}',
    }
    return etiquetas.get(modo, rango)


def exportar_datos_ia(request):
    desde_str = request.GET.get('desde', '')
    hasta_str = request.GET.get('hasta', '')
    desde, hasta, modo = normalizar_periodo(
        desde_str, hasta_str, request.GET.get('modo', '')
    )
    incluir_historial = modo == 'global'

    tasa_valor, advertencia_tasa = tasa_cambio()
    dashboard_data = {
        'resumen': dashboard_resumen(
            desde,
            hasta,
            incluir_historial=incluir_historial,
            modo=modo,
        ),
        'finanzas': dashboard_finanzas(
            desde,
            hasta,
            incluir_historial=incluir_historial,
        ),
        'flujo_caja_proyectado': proyeccion_flujo_caja_4_semanas(
            desde,
            hasta,
            incluir_historial=incluir_historial,
        ),
        'produccion': dashboard_produccion(desde, hasta),
        'clientes': dashboard_clientes(desde, hasta),
        'fidelidad': dashboard_fidelidad(desde, hasta),
        'leads': dashboard_leads(desde, hasta),
    }

    data = {
        'meta': {
            'periodo': {
                'desde': desde.isoformat() if desde else None,
                'hasta': hasta.isoformat() if hasta else None,
                'modo': modo,
                'descripcion': _descripcion_periodo(desde, hasta, modo),
            },
            'moneda_base': 'CUP',
            'corte_financiero': FECHA_CORTE_FINANCIERO.isoformat(),
            'referencia_corte': REFERENCIA_CORTE_FINANCIERO,
            'tasa_cambio': float(tasa_valor),
            'advertencia_tasa': advertencia_tasa,
            'generado_en': timezone.now().isoformat(),
        },
        'explicacion_general': EXPLICACIONES_DASHBOARD_IA['general'],
        'explicaciones': {
            clave: valor
            for clave, valor in EXPLICACIONES_DASHBOARD_IA.items()
            if clave != 'general'
        },
        'dashboard': dashboard_data,
    }

    response = JsonResponse(data, json_dumps_params={'indent': 2, 'ensure_ascii': False})
    filename = (
        f'dashboard_ia_{desde}_{hasta}.json'
        if desde and hasta
        else 'dashboard_ia_completo.json'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def exportar_rentabilidad_ia(request):
    desde, hasta, modo = normalizar_periodo(
        request.GET.get('desde', ''),
        request.GET.get('hasta', ''),
        request.GET.get('modo', ''),
    )
    data = exportar_rentabilidad_para_ia(
        desde, hasta, incluir_historial=modo == 'global'
    )
    response = JsonResponse(data, json_dumps_params={'indent': 2, 'ensure_ascii': False})
    response['Content-Disposition'] = 'attachment; filename="rentabilidad_para_ia.json"'
    return response
