from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .cifrado import cifrar, descifrar
from .models import AccesoCredencial, Credencial


def _verificar_acceso(usuario, credencial_titular, empresa, permiso):
    """El usuario necesita el permiso en una empresa donde el titular tenga relación."""
    if empresa is None:
        raise PermissionDenied("Debes indicar desde qué empresa accedes a la credencial.")
    if not credencial_titular.relaciones.filter(empresa=empresa).exists():
        raise PermissionDenied("El titular no tiene relación con esa empresa.")
    if not usuario.has_perm(permiso, empresa):
        raise PermissionDenied("No tienes permiso para esta acción en esta empresa.")


@transaction.atomic
def guardar(*, usuario, empresa, titular, plataforma, secreto, usuario_plataforma=""):
    """Crea o reemplaza la credencial de un titular en una plataforma."""
    _verificar_acceso(usuario, titular, empresa, "credenciales.change_credencial")
    return registrar(
        usuario=usuario, empresa=empresa, titular=titular, plataforma=plataforma,
        secreto=secreto, usuario_plataforma=usuario_plataforma,
    )


@transaction.atomic
def registrar(*, usuario, empresa, titular, plataforma, secreto, usuario_plataforma="", motivo=""):
    """Guarda una credencial SIN revisar permisos: solo para flujos del propio sistema,
    como el vendedor que la ingresa al hacer una propuesta (puede ingresarla, no verla)."""
    if not secreto:
        raise ValidationError("El secreto no puede estar vacío.")

    credencial, _ = Credencial.objects.update_or_create(
        titular=titular,
        plataforma=plataforma,
        defaults={
            "usuario": usuario_plataforma,
            "secreto_cifrado": cifrar(secreto),
            "actualizado_por": usuario,
        },
    )
    AccesoCredencial.objects.create(
        credencial=credencial, usuario=usuario, empresa=empresa,
        accion=AccesoCredencial.Accion.GUARDAR, motivo=motivo,
    )
    return credencial


@transaction.atomic
def revelar(*, usuario, empresa, credencial, motivo):
    """Devuelve el secreto en texto plano y deja registro de quién, cuándo, desde dónde y por qué."""
    if not motivo or not motivo.strip():
        raise ValidationError("Indica el motivo para ver la credencial.")
    _verificar_acceso(usuario, credencial.titular, empresa, "credenciales.revelar_credencial")

    AccesoCredencial.objects.create(
        credencial=credencial, usuario=usuario, empresa=empresa,
        accion=AccesoCredencial.Accion.REVELAR, motivo=motivo.strip(),
    )
    return descifrar(credencial.secreto_cifrado)
