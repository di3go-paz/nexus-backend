from django.contrib import admin, messages

from .correo import enviar_propuesta
from .models import EnvioPropuesta, Propuesta, PropuestaServicio, Servicio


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


class EnvioPropuestaInline(admin.TabularInline):
    model = EnvioPropuesta
    extra = 0
    can_delete = False
    readonly_fields = ["fecha", "estado", "destinatario", "copia", "enviado_por", "error"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Propuesta)
class PropuestaAdmin(admin.ModelAdmin):
    """Solo lectura: una propuesta enviada al cliente no se modifica."""

    list_display = ["numero_propuesta", "cliente", "contacto_nombre", "vendedor", "neto", "ultimo_envio", "creada_en"]
    list_filter = ["empresa", "vendedor"]
    search_fields = ["numero", "cliente__nombre", "cliente__rut", "contacto_nombre"]
    inlines = [PropuestaServicioInline, EnvioPropuestaInline]
    actions = ["reenviar"]

    @admin.display(description="último envío")
    def ultimo_envio(self, obj):
        envio = obj.envios.first()
        return envio.get_estado_display() if envio else "Sin enviar"

    @admin.action(description="Reenviar por correo al cliente")
    def reenviar(self, request, queryset):
        for propuesta in queryset:
            envio = enviar_propuesta(propuesta, request.user)
            nivel = messages.SUCCESS if envio.estado == EnvioPropuesta.Estado.ENVIADO else messages.ERROR
            texto = envio.error or f"enviada a {envio.destinatario}"
            self.message_user(request, f"{propuesta.numero_propuesta}: {texto}", level=nivel)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
