from django.db import transaction
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.db.models import Sum, Q
from django.utils import timezone
from finanzas.services import ServicioFinanzas
from pedidos.models import ServicioExterno
from pedidos.services import ServicioPedido
from .models import Proveedor
from finanzas.models import MovimientoCaja
from decimal import Decimal
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.db import transaction
from finanzas.models import MovimientoCaja

def lista_proveedores(request):
    """Muestra el directorio de proveedores y cuánto se les debe."""
    proveedores = Proveedor.objects.filter(activo=True).order_by('nombre')
    
    # Calculamos la deuda total (servicios que no están pagados)
    for p in proveedores:
        p.deuda_total = p.servicioexterno_set.filter(estado__in=['SOLICITADO', 'RECIBIDO']).aggregate(total=Sum('monto'))['total'] or 0
        
    return render(request, 'proveedores/lista.html', {'proveedores': proveedores})


def cuentas_por_pagar(request):
    servicios = ServicioExterno.objects.filter(
        estado__in=['SOLICITADO', 'RECIBIDO']
    ).select_related('proveedor', 'pedido', 'pedido__libro').order_by(
        'proveedor__nombre',           # 1º por proveedor
        'pedido__referencia_externa',  # 2º por referencia del pedido
    )
    
    total_deuda = servicios.aggregate(total=Sum('monto'))['total'] or 0
    saldo_caja = ServicioFinanzas.saldo_caja('CUP')
    
    return render(request, 'proveedores/cuentas_por_pagar.html', {
        'servicios': servicios,
        'total_deuda': total_deuda,
        'saldo_caja': saldo_caja,
    })


def recibir_servicio(request, pk):
    """Marca un servicio como RECIBIDO (ej. ya tengo la portada en mis manos)."""
    servicio = get_object_or_404(ServicioExterno, pk=pk)
    if request.method == 'POST' and servicio.estado == 'SOLICITADO':
        servicio.estado = 'RECIBIDO'
        servicio.fecha_recepcion = timezone.now()
        servicio.save()
        messages.success(request, f'Servicio {servicio.get_tipo_display()} marcado como recibido.')
    return redirect('proveedores:cuentas_por_pagar')


def pagar_servicio(request, pk):
    """Registra el pago de un servicio y lo resta de la caja."""
    servicio = get_object_or_404(ServicioExterno, pk=pk)
    
    if request.method == 'POST' and servicio.estado != 'PAGADO':
        if not servicio.proveedor_id:
            messages.error(request, 'El servicio está pendiente de asignación de proveedor. Asigna el proveedor antes de pagarlo.')
            return redirect('proveedores:cuentas_por_pagar')

        monto_pagado_raw = (request.POST.get('monto_pagado') or '').strip()
        try:
            monto_pagado = Decimal(monto_pagado_raw) if monto_pagado_raw else servicio.monto
        except Exception:
            messages.error(request, 'El monto pagado no es válido.')
            return redirect('proveedores:cuentas_por_pagar')

        if monto_pagado < servicio.monto:
            messages.error(request, 'El monto pagado no puede ser menor que la deuda del servicio.')
            return redirect('proveedores:cuentas_por_pagar')

        propina = (monto_pagado - servicio.monto).quantize(Decimal('0.01'))
        with transaction.atomic():
            servicio.estado = 'PAGADO'
            servicio.fecha_pago = timezone.now()
            if not servicio.fecha_recepcion:
                servicio.fecha_recepcion = timezone.now()
            servicio.save()

            MovimientoCaja.objects.create(
                tipo='EGRESO',
                categoria='PAGO_PROVEEDOR',
                monto=servicio.monto,
                concepto=f'Pago {servicio.get_tipo_display()} - Pedido #{servicio.pedido.id} ({servicio.proveedor.nombre})',
                proveedor=servicio.proveedor,
                pedido=servicio.pedido
            )

            if propina > 0:
                MovimientoCaja.objects.create(
                    tipo='EGRESO',
                    categoria='GASTO_OPERATIVO',
                    monto=propina,
                    concepto=f'Propina por pago a proveedor - {servicio.proveedor.nombre} (Pedido #{servicio.pedido.id}, pagado ${monto_pagado:.2f} de ${servicio.monto:.2f})',
                    proveedor=servicio.proveedor,
                    pedido=servicio.pedido,
                )

            if servicio.lote:
                ServicioPedido.verificar_y_cerrar_lote(servicio.lote)

            if propina > 0:
                messages.success(request, f'Pago de ${servicio.monto} registrado a {servicio.proveedor.nombre}. Propina: ${propina:.2f}.')
            else:
                messages.success(request, f'Pago de ${servicio.monto} registrado a {servicio.proveedor.nombre}.')
            
    return redirect('proveedores:cuentas_por_pagar')

@require_POST
def recibir_lote(request):
    """Marca varios servicios como RECIBIDOS a la vez."""
    ids = request.POST.getlist('servicios_ids')
    if ids:
        recibidos = 0
        with transaction.atomic():
            servicios = ServicioExterno.objects.filter(
                id__in=ids,
                estado='SOLICITADO',
            )
            for servicio in servicios:
                servicio.estado = 'RECIBIDO'
                servicio.fecha_recepcion = timezone.now()
                servicio.save(
                    update_fields=['estado', 'fecha_recepcion']
                )
                recibidos += 1
        messages.success(request, f'Se marcaron {recibidos} servicios como recibidos.')
    else:
        messages.warning(request, 'No seleccionaste ningún servicio.')
    return redirect('proveedores:cuentas_por_pagar')

@require_POST
def pagar_lote(request):
    """Paga varios servicios a la vez y los resta de la caja."""
    ids = request.POST.getlist('servicios_ids')
    if ids:
        servicios = list(ServicioExterno.objects.filter(id__in=ids, estado__in=['SOLICITADO', 'RECIBIDO']))
        if any(servicio.proveedor_id is None for servicio in servicios):
            messages.error(request, 'Hay servicios sin proveedor asignado. Asigna el proveedor antes de pagar.')
            return redirect('proveedores:cuentas_por_pagar')

        lotes_afectados = set()

        monto_pagado_raw = (request.POST.get('monto_pagado') or '').strip()
        try:
            monto_pagado = Decimal(monto_pagado_raw) if monto_pagado_raw else None
        except Exception:
            messages.error(request, 'El monto pagado no es válido.')
            return redirect('proveedores:cuentas_por_pagar')

        total_deuda = sum((s.monto for s in servicios), Decimal('0'))
        if monto_pagado is not None and monto_pagado < total_deuda:
            messages.error(request, 'El monto pagado no puede ser menor que la deuda seleccionada.')
            return redirect('proveedores:cuentas_por_pagar')

        propina_total = ((monto_pagado - total_deuda).quantize(Decimal('0.01')) if monto_pagado is not None else Decimal('0.00'))

        with transaction.atomic():
            total_pagado = Decimal('0')

            for s in servicios:
                MovimientoCaja.objects.create(
                    tipo='EGRESO',
                    categoria='PAGO_PROVEEDOR',
                    monto=s.monto,
                    concepto=f'Pago {s.get_tipo_display()} - Pedido #{s.pedido.id} ({s.proveedor.nombre})',
                    proveedor=s.proveedor,
                    pedido=s.pedido
                )
                total_pagado += s.monto

                s.estado = 'PAGADO'
                s.fecha_pago = timezone.now()
                if not s.fecha_recepcion:
                    s.fecha_recepcion = timezone.now()
                s.save()

                if s.lote:
                    lotes_afectados.add(s.lote)

            if propina_total > 0:
                proveedores_ids = {s.proveedor_id for s in servicios}
                proveedor = servicios[0].proveedor if len(proveedores_ids) == 1 else None
                detalle = (
                    f'Propina por pago a proveedor - {servicios[0].proveedor.nombre}'
                    if len(proveedores_ids) == 1
                    else f'Propina por pago masivo a proveedores ({len(servicios)} servicios)'
                )
                MovimientoCaja.objects.create(
                    tipo='EGRESO',
                    categoria='GASTO_OPERATIVO',
                    monto=propina_total,
                    concepto=f'{detalle} (pagado ${monto_pagado:.2f} de ${total_deuda:.2f})',
                    proveedor=proveedor,
                )

            for lote in lotes_afectados:
                ServicioPedido.verificar_y_cerrar_lote(lote)

        if propina_total > 0:
            messages.success(request, f'Se pagaron {len(servicios)} servicios por ${total_pagado:.2f}. Propina: ${propina_total:.2f}.')
        else:
            messages.success(request, f'Se pagaron {len(servicios)} servicios por un total de ${total_pagado:.2f}.')
    else:
        messages.warning(request, 'No seleccionaste ningún servicio para pagar.')
    return redirect('proveedores:cuentas_por_pagar')

def editar_monto_servicio(request, pk):
    """Permite ajustar el monto real de un servicio externo."""
    servicio = get_object_or_404(ServicioExterno, pk=pk)
    
    if request.method == 'POST':
        nuevo_monto = Decimal(request.POST.get('monto', 0))
        if nuevo_monto > 0:
            servicio.monto = nuevo_monto
            servicio.save()
            messages.success(request, f'Monto actualizado a ${nuevo_monto}.')
        else:
            messages.error(request, 'El monto debe ser mayor a 0.')
            
    return redirect('proveedores:cuentas_por_pagar')