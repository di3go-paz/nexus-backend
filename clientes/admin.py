from django.contrib import admin

from .models import Cliente, Empresa, EmpresaCliente


class EmpresaClienteInline(admin.TabularInline):
    model = EmpresaCliente
    extra = 0
    autocomplete_fields = ["empresa"]


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ["razon_social", "nombre_fantasia", "rut", "activa"]
    list_filter = ["activa"]
    search_fields = ["razon_social", "nombre_fantasia", "rut"]


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ["nombre", "rut", "tipo_persona", "correo"]
    list_filter = ["tipo_persona", "relaciones__empresa", "relaciones__estado"]
    search_fields = ["nombre", "rut", "correo"]
    inlines = [EmpresaClienteInline]