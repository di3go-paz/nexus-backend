from django.contrib import admin

from .models import MetaMensual, Oportunidad, Seguimiento


class SeguimientoInline(admin.TabularInline):
    model = Seguimiento
    extra = 0
    fields = ["fecha", "medio", "nota", "usuario"]


@admin.register(Oportunidad)
class OportunidadAdmin(admin.ModelAdmin):
    list_display = ["cliente", "empresa", "ejecutivo", "etapa_texto", "contactado_en", "proximo_contacto", "cerrado_en"]
    list_filter = ["empresa", "ejecutivo"]
    search_fields = ["cliente__nombre", "cliente__rut"]
    inlines = [SeguimientoInline]

    @admin.display(description="etapa")
    def etapa_texto(self, obj):
        return obj.get_etapa_display()


@admin.register(MetaMensual)
class MetaMensualAdmin(admin.ModelAdmin):
    list_display = ["ejecutivo", "empresa", "mes", "cierres", "definida_por", "actualizado_en"]
    list_filter = ["empresa", "mes"]
    readonly_fields = ["definida_por"]

    def save_model(self, request, obj, form, change):
        obj.definida_por = request.user
        super().save_model(request, obj, form, change)
