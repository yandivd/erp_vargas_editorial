from django.urls import path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from core import views as core_views

from . import views
from .auth import AccessTokenRefreshView


app_name = 'api_v1'

router = DefaultRouter()
router.register(r'clientes', views.ClienteViewSetV1, basename='clientes')
router.register(r'libros', views.LibroViewSetV1, basename='libros')
router.register(r'pedidos', views.PedidoViewSetV1, basename='pedidos')
router.register(r'empleados', views.EmpleadoViewSetV1, basename='empleados')
router.register(r'leads', views.LeadViewSetV1, basename='leads')
router.register(r'proveedores', views.ProveedorViewSetV1, basename='proveedores')

urlpatterns = [
    path('auth/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path(
        'auth/refresh-access/',
        AccessTokenRefreshView.as_view(),
        name='token_refresh_access',
    ),
    path('auth/verify/', TokenVerifyView.as_view(), name='token_verify'),
    path('auth/me/', views.me, name='me'),
    path(
        'fidelidad/publica/<uuid:token>/',
        views.fidelidad_publica,
        name='fidelidad_publica',
    ),
    path(
        'fidelidad/buscar-por-telefono/',
        views.fidelidad_buscar_por_telefono,
        name='fidelidad_buscar_por_telefono',
    ),
    path('tarjeta/qr/', views.tarjeta_qr, name='tarjeta_qr'),
    path('exportar-ia/', core_views.exportar_datos_ia, name='exportar_datos_ia'),
    path('oficina/briefing/', views.oficina_briefing, name='oficina_briefing'),
    path('oficina/chat/', views.oficina_chat, name='oficina_chat'),
    path('oficina/informe-lunes/', views.oficina_informe_lunes, name='oficina_informe_lunes'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/control-financiero/', views.dashboard_control_financiero_view, name='dashboard_control_financiero'),
    path('dashboard/control-operativo/', views.dashboard_control_operativo_view, name='dashboard_control_operativo'),
    path('dashboard/resumen/', views.dashboard, {'tab': 'resumen'}, name='dashboard_resumen'),
    path('dashboard/finanzas/', views.dashboard, {'tab': 'finanzas'}, name='dashboard_finanzas'),
    path(
        'dashboard/recomendaciones/',
        views.recomendaciones_financieras,
        name='dashboard_recomendaciones',
    ),
    path(
        'dashboard/flujo-caja-proyectado/',
        views.dashboard,
        {'tab': 'flujo_caja_proyectado'},
        name='dashboard_flujo_caja_proyectado',
    ),
    path('dashboard/produccion/', views.dashboard, {'tab': 'produccion'}, name='dashboard_produccion'),
    path(
        'dashboard/materiales-criticos/',
        views.materiales_criticos,
        name='dashboard_materiales_criticos',
    ),
    path('dashboard/clientes/', views.dashboard, {'tab': 'clientes'}, name='dashboard_clientes'),
    path('dashboard/fidelidad/', views.dashboard, {'tab': 'fidelidad'}, name='dashboard_fidelidad'),
    path('dashboard/leads/', views.dashboard, {'tab': 'leads'}, name='dashboard_leads'),
    path(
        'dashboard/distribucion-utilidades/',
        views.dashboard,
        {'tab': 'distribucion_utilidades'},
        name='dashboard_distribucion_utilidades',
    ),
    path('retiros-utilidades/', views.retiros_utilidades, name='retiros_utilidades'),
    path('catalogo/', views.catalogo, name='catalogo'),
    path('catalogo/checkout/', views.checkout_publico, name='catalogo_checkout'),
    path('catalogo/consejos/', views.catalogo_consejos, name='catalogo_consejos'),
    path(
        'catalogo/libros/<int:pk>/recomendaciones/',
        views.catalogo_recomendaciones,
        name='catalogo_recomendaciones',
    ),
    path(
        'catalogo/libros/<int:pk>/',
        views.catalogo_libro,
        name='catalogo_libro',
    ),
    path('catalogo/eventos/', views.catalogo_evento, name='catalogo_evento'),
    path('configuracion/decoracion/', views.configuracion_decoracion, name='configuracion_decoracion'),
    path('configuracion/banners/', views.configuracion_banners, name='configuracion_banners'),
    path('configuracion/banners/<int:pk>/', views.configuracion_banner_detalle, name='configuracion_banner_detalle'),
    path('configuracion/parametros/', views.configuracion_parametros, name='configuracion_parametros'),
    path('configuracion/acabados/', views.configuracion_acabados, name='configuracion_acabados'),
    path('configuracion/catalogo/', views.configuracion_catalogo, name='configuracion_catalogo'),
    path('configuracion/consejos/', views.configuracion_consejos, name='configuracion_consejos'),
    path(
        'configuracion/consejos/<int:pk>/',
        views.configuracion_consejo_detalle,
        name='configuracion_consejo_detalle',
    ),
    path('configuracion/mensajeria/', views.configuracion_mensajeria, name='configuracion_mensajeria'),
    path('configuracion/db-editor/', views.db_editor, name='db_editor'),
    path('configuracion/db-editor/anular/', views.db_editor_anular, name='db_editor_anular'),
    path('tienda/', views.tienda, name='tienda'),
    path('tienda/<int:pk>/vender/', views.tienda_vender, name='tienda_vender'),
    path('entregas/', views.entregas, name='entregas'),
    path('entregas/crear/', views.entrega_crear, name='entrega_crear'),
    path('entregas/pedidos-disponibles/', views.entrega_pedidos_disponibles, name='entrega_pedidos_disponibles'),
    path('entregas/<int:pk>/', views.entrega_detalle, name='entrega_detalle'),
    path('entregas/<int:pk>/confirmar/', views.entrega_confirmar, name='entrega_confirmar'),
    path('inventario/', views.inventario, name='inventario'),
    path('inventario/movimiento/', views.inventario_movimiento, name='inventario_movimiento'),
    path('inventario/<int:material_id>/historial/', views.inventario_historial, name='inventario_historial'),
    path('inventario/movimiento/<int:movimiento_id>/costo/', views.inventario_movimiento_costo, name='inventario_movimiento_costo'),
    path('inventario/movimiento/<int:movimiento_id>/orden-trabajo/', views.inventario_orden_trabajo, name='inventario_orden_trabajo'),
    path('proveedores/<int:proveedor_id>/lotes/', views.proveedor_lotes, name='proveedor_lotes'),
    path('proveedores/lotes/<int:lote_id>/asignar-proveedor/', views.lote_asignar_proveedor, name='lote_asignar_proveedor'),
    path('proveedores/lotes/<int:lote_id>/pagar/', views.proveedor_lote_pagar, name='proveedor_lote_pagar'),
    path('proveedores/lotes/<int:lote_id>/orden/', views.proveedor_lote_orden, name='proveedor_lote_orden'),
    path('finanzas/activos/', views.finanzas_activos, name='finanzas_activos'),
    path('finanzas/activos/<int:pk>/', views.finanzas_activo_detalle, name='finanzas_activo_detalle'),
    path('finanzas/caja/', views.finanzas_caja, name='finanzas_caja'),
    path('finanzas/caja/resumen/', views.finanzas_caja_resumen, name='finanzas_caja_resumen'),
    path('finanzas/caja/movimiento/', views.finanzas_caja_movimiento, name='finanzas_caja_movimiento'),
    path('finanzas/arqueo/', views.finanzas_arqueo, name='finanzas_arqueo'),
    path('finanzas/arqueos/', views.finanzas_arqueos, name='finanzas_arqueos'),
    path('finanzas/arqueos/<int:pk>/', views.finanzas_arqueo_detalle, name='finanzas_arqueo_detalle'),
    path('finanzas/divisas/compra/', views.finanzas_divisas_compra, name='finanzas_divisas_compra'),
    path('finanzas/divisas/venta/', views.finanzas_divisas_venta, name='finanzas_divisas_venta'),
] + router.urls
