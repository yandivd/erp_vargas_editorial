from django.contrib import admin
from .models import Proveedor


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo', 'telefono', 'activo', 'cobra_en_usd', 'costo_base_usd')
    list_filter = ('tipo', 'activo', 'cobra_en_usd')
    search_fields = ('nombre', 'telefono')