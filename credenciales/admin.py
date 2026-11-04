from django.contrib import admin

from .models import AccesoCredencial, Credencial


@admin.register(Credencial)
class CredencialAdmin(admin.ModelAdmin):
    """Solo muestra que la credencial existe. El secreto nunca aparece aquí."""

    list_display = ["titular", "plataforma", "usuario", "actualizado_por", "actualizado_en"]
    list_filter = ["plataforma"]
    search_fields = ["titular__nombre", "titular__rut"]
    readonly_fields = ["titular", "plataforma", "usuario", "actualizado_por", "actualizado_en"]

    def has_add_permission(self, request):
        return False  # se crean con servicios.guardar(), que cifra y registra

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccesoCredencial)
class AccesoCredencialAdmin(admin.ModelAdmin):
    list_display = ["fecha", "usuario", "accion", "credencial", "empresa", "motivo"]
    list_filter = ["accion", "empresa"]
    search_fields = ["usuario__username", "credencial__titular__nombre", "credencial__titular__rut"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
