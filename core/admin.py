from django.contrib import admin
from .models import Banner, ConsejoCatalogo, Parametro


@admin.register(Parametro)
class ParametroAdmin(admin.ModelAdmin):
    list_display = ('clave', 'valor', 'descripcion', 'fecha_actualizacion')
    search_fields = ('clave', 'descripcion')


@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'activo', 'orden', 'imagen_url')
    list_editable = ('activo', 'orden')
    list_filter = ('activo',)
    search_fields = ('titulo',)


@admin.register(ConsejoCatalogo)
class ConsejoCatalogoAdmin(admin.ModelAdmin):
    list_display = ('texto', 'activo', 'orden')
    list_editable = ('activo', 'orden')
    list_filter = ('activo',)
    search_fields = ('texto',)
