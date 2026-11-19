from django.contrib import admin

from .models import Oportunidad, Seguimiento


class SeguimientoInline(admin.TabularInline):
    model = Seguimiento
    extra = 0
    fields = ["fecha", "medio", "nota", "usuario"]


@admin.register(Oportunidad)
class OportunidadAdmin(admin.ModelAdmin):
    list_display = ["cliente", "empresa", "ejecutivo", "etapa_texto", "contactado_en", "cerrado_en"]
    list_filter = ["empresa", "ejecutivo"]
    search_fields = ["cliente__nombre", "cliente__rut"]
    inlines = [SeguimientoInline]

    @admin.display(description="etapa")
    def etapa_texto(self, obj):
        return obj.get_etapa_display()