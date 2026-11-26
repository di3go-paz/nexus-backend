from django.contrib import admin

from .models import Cliente, Contacto, Empresa, EmpresaCliente, Giro, Socio, VentaAnual


class EmpresaClienteInline(admin.TabularInline):
    model = EmpresaCliente
    extra = 0
    autocomplete_fields = ["empresa"]
    fields = ["empresa", "numero_cliente", "estado", "ejecutivo", "tipo_cliente", "captado_por", "fecha_alta"]


class GiroInline(admin.TabularInline):
    model = Giro
    extra = 0


class ContactoInline(admin.StackedInline):
    model = Contacto
    extra = 0


class SocioInline(admin.TabularInline):
    model = Socio
    extra = 0


class VentaInline(admin.TabularInline):
    model = VentaAnual
    extra = 0


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ["razon_social", "nombre_fantasia", "rut", "activa"]
    list_filter = ["activa"]
    search_fields = ["razon_social", "nombre_fantasia", "rut"]


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ["nombre", "rut", "tipo_persona", "correo"]
    list_filter = ["tipo_persona", "relaciones__empresa", "relaciones__estado"]
    search_fields = ["nombre", "nombre_fantasia", "rut", "correo"]
    inlines = [EmpresaClienteInline, GiroInline, ContactoInline, SocioInline, VentaInline]