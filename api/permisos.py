from rest_framework.permissions import BasePermission


class PermisoEnEmpresa(BasePermission):
    """Exige, en la empresa de la URL, el permiso que la vista asocia al método HTTP.

    La vista define `permisos_por_metodo` y `get_empresa()`. Un método sin
    permiso asociado queda prohibido: es más seguro olvidar abrir algo que
    olvidar cerrarlo.
    """

    message = "No tienes permiso para esta acción en esta empresa."

    def has_permission(self, request, view):
        codigo = view.permisos_por_metodo.get(request.method)
        if codigo is None:
            return False
        return request.user.has_perm(codigo, view.get_empresa())


class PermisoGlobal(BasePermission):
    """Como PermisoEnEmpresa, pero para datos que no pertenecen a una empresa (ej. el tarifario).

    Exige el permiso con un rol global (asignado a "todas las empresas") o ser superusuario.
    """

    message = "No tienes permiso para esta acción."

    def has_permission(self, request, view):
        codigo = view.permisos_por_metodo.get(request.method)
        if codigo is None:
            return False
        return request.user.has_perm(codigo)
