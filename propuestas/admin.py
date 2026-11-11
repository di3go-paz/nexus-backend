from django.contrib import admin

from .models import Propuesta, PropuestaServicio, Servicio


@admin.register(Servicio)
class ServicioAdmin(admin.ModelAdmin):
    """El tarifario. Los cambios de precio llegan a los celulares la próxima vez que abran la app."""

    list_display = ["codigo", "nombre", "categoria", "precio_neto", "precio_texto", "es_plan_mensual", "activo"]
    list_editable = ["precio_neto", "precio_texto", "activo"]
    list_filter = ["categoria", "es_plan_mensual", "activo"]
    search_fields = ["nombre", "codigo"]


class PropuestaServicioInline(admin.TabularInline):
    model = PropuestaServicio
    extra = 0
    can_delete = False
    readonly_fields = ["servicio", "monto_neto"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Propuesta)
class PropuestaAdmin(admin.ModelAdmin):
    """Solo lectura: una propuesta enviada al cliente no se modifica."""

    list_display = ["numero_propuesta", "cliente", "contacto_nombre", "vendedor", "neto", "creada_en"]
    list_filter = ["empresa", "vendedor"]
    search_fields = ["numero", "cliente__nombre", "cliente__rut", "contacto_nombre"]
    inlines = [PropuestaServicioInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
