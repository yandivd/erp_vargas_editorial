from django.contrib import admin
from .models import Material, MovimientoInventario


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        'nombre', 'stock_actual', 'unidad_medida',
        'costo_promedio', 'stock_bajo', 'consumo_por_rango', 'activo'
    )
    list_filter = ('activo', 'unidad_medida', 'consumo_por_rango')
    search_fields = ('nombre',)
    
    # Organizamos el formulario por secciones para que no se vea amontonado
    fieldsets = (
        ('Información Básica', {
            'fields': ('nombre', 'unidad_medida', 'activo')
        }),
        ('Inventario (Compras)', {
            'fields': (
                'stock_actual',
                'stock_minimo',
                'costo_promedio',
                'consumo_por_rango',
            )
        }),
    )


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = (
        'fecha', 'tipo', 'material', 'cantidad',
        'costo_unitario', 'costo_total', 'pedido', 'pedido_hasta',
        'es_consumo_rango', 'proveedor', 'usuario'
    )
    list_filter = ('tipo', 'material', 'es_consumo_rango')
    search_fields = ('material__nombre', 'motivo')
    readonly_fields = ('fecha', 'costo_total')
    date_hierarchy = 'fecha'
