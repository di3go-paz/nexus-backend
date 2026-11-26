from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied, ValidationError

from .models import AsignacionRol, Usuario
from .servicios import otorgar_rol, revocar_asignacion

@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    # Se quitan "Grupos" y "Permisos de usuario": asignarlos aquí daría permisos
    # globales sin dejar historial. Los roles se otorgan en "Asignaciones de rol".
    fieldsets = [
        (None, {"fields": ["username", "password"]}),
        ("Información personal", {"fields": ["first_name", "last_name", "email"]}),
        ("Estado", {"fields": ["is_active", "is_staff", "is_superuser", "intentos_fallidos", "bloqueado_hasta"]}),
        ("Fechas importantes", {"fields": ["last_login", "date_joined"]}),
    ]
    list_filter = ["is_staff", "is_superuser", "is_active"]


@admin.register(AsignacionRol)
class AsignacionRolAdmin(admin.ModelAdmin):
    list_display = ["usuario", "rol", "empresa", "otorgado_por", "otorgado_en", "vigente", "revocado_en"]
    list_filter = ["rol", "empresa", ("revocado_en", admin.EmptyFieldListFilter)]
    search_fields = ["usuario__username", "usuario__first_name", "usuario__last_name"]
    fields = ["usuario", "rol", "empresa"]
    actions = ["revocar"]

    @admin.display(boolean=True, description="vigente")
    def vigente(self, obj):
        return obj.vigente

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "usuario":
            kwargs["queryset"] = Usuario.objects.filter(is_active=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return False  # una asignación no se edita: se revoca y se otorga otra

    def has_delete_permission(self, request, obj=None):
        return False  # nunca se borra: es el historial

    def save_model(self, request, obj, form, change):
        try:
            asignacion = otorgar_rol(
                admin=request.user, usuario=obj.usuario, rol=obj.rol, empresa=obj.empresa
            )
            obj.pk = asignacion.pk
        except (PermissionDenied, ValidationError) as error:
            self.message_user(request, str(error), level=messages.ERROR)

    @admin.action(description="Revocar las asignaciones seleccionadas")
    def revocar(self, request, queryset):
        revocadas = 0
        for asignacion in queryset.filter(revocado_en__isnull=True):
            try:
                revocar_asignacion(admin=request.user, asignacion=asignacion)
                revocadas += 1
            except (PermissionDenied, ValidationError) as error:
                self.message_user(request, f"{asignacion}: {error}", level=messages.ERROR)
        self.message_user(request, f"{revocadas} asignación(es) revocada(s).")
