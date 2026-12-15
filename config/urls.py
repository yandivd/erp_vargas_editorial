from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from rest_framework import routers
from pedidos.api import PedidoViewSet

# 1. INSTANCIAR EL ROUTER (Te faltaba esto)
router = routers.DefaultRouter()
router.register(r'pedidos', PedidoViewSet)

# El backend Django ya no sirve las vistas con plantillas: solo el admin y la
# API. Cualquier otra ruta se redirige al frontend Next.js.
urlpatterns = [
    path('admin/', admin.site.urls),

    # La PWA (manifest / service worker) debe ir antes de la redirección.
    path('', include('pwa.urls')),

    # API v1 (nueva, aislada de las rutas antiguas)
    path('api/v1/', include('api.v1.urls')),

    # API antigua (se mantiene para la app actual)
    path('api/core/', include('core.endpoint')),
    path('api/clientes/', include('clientes.endpoint')),
    path('api/finanzas/', include('finanzas.endpoint')),
    path('api/empleados/', include('empleados.endpoint')),
    path('api/inventario/', include('inventario.endpoint')),
    path('api/proveedores/', include('proveedores.endpoint')),
    path('api/compras/', include('compras.endpoint')),
    path('api/', include(router.urls)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns += [
    path(
        '',
        RedirectView.as_view(url=settings.FRONTEND_URL, permanent=False),
        name='frontend_redirect',
    ),
    re_path(
        r'^(?P<resto>(?!admin(?:/|$)).+)$',
        RedirectView.as_view(url=settings.FRONTEND_URL, permanent=False),
        name='frontend_redirect_catchall',
    ),
]
