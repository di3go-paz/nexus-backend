from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import AsignacionRol


def _puede_administrar(admin, empresa):
    return admin.is_active and admin.has_perm("usuarios.administrar_roles", empresa)


@transaction.atomic
def otorgar_rol(*, admin, usuario, rol, empresa=None):
    """Otorga un rol. Si ya hay una asignación vigente igual, la devuelve sin duplicar."""
    if not _puede_administrar(admin, empresa):
        raise PermissionDenied("No tienes permiso para administrar roles en esta empresa.")
    if not usuario.is_active:
        raise ValidationError("No se pueden otorgar roles a un usuario desactivado.")

    # Bloquea la fila del usuario para que dos solicitudes simultáneas
    # no creen dos asignaciones iguales. MariaDB no tiene índices únicos
    # parciales, así que esta regla vive aquí y no en la base de datos.
    type(usuario).objects.select_for_update().get(pk=usuario.pk)

    existente = AsignacionRol.objects.vigentes().filter(
        usuario=usuario, rol=rol, empresa=empresa
    ).first()
    if existente:
        return existente

    return AsignacionRol.objects.create(
        usuario=usuario, rol=rol, empresa=empresa, otorgado_por=admin
    )


@transaction.atomic
def revocar_asignacion(*, admin, asignacion):
    """Revoca una asignación vigente. No la borra: queda en el historial."""
    if not _puede_administrar(admin, asignacion.empresa):
        raise PermissionDenied("No tienes permiso para administrar roles en esta empresa.")
    if not asignacion.vigente:
        raise ValidationError("Esa asignación ya estaba revocada.")

    asignacion.revocado_por = admin
    asignacion.revocado_en = timezone.now()
    asignacion.save(update_fields=["revocado_por", "revocado_en"])
    return asignacion
