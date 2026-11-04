from django.contrib.auth.models import Permission

from clientes.models import Empresa

from .models import AsignacionRol


class PermisosPorEmpresaBackend:
    """Permisos según los roles vigentes del usuario.

    - user.has_perm("app.codigo", empresa): roles de esa empresa + roles globales.
    - user.has_perm("app.codigo"): solo roles globales.

    Se consulta la base de datos en cada llamada (sin caché), para que
    revocar un rol tenga efecto inmediato.
    """

    def authenticate(self, request, **credentials):
        return None  # este backend no autentica, solo autoriza

    def get_all_permissions(self, user_obj, obj=None):
        if not user_obj.is_active or user_obj.is_anonymous:
            return set()
        if obj is not None and not isinstance(obj, Empresa):
            return set()

        asignaciones = AsignacionRol.objects.vigentes().filter(usuario=user_obj)
        if obj is None:
            asignaciones = asignaciones.globales()
        else:
            asignaciones = asignaciones.para_empresa(obj)

        permisos = Permission.objects.filter(
            group__asignaciones__in=asignaciones
        ).values_list("content_type__app_label", "codename")
        return {f"{app}.{codigo}" for app, codigo in permisos}

    def has_perm(self, user_obj, perm, obj=None):
        return perm in self.get_all_permissions(user_obj, obj)
