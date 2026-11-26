"""Bloqueo temporal de cuentas tras varios intentos fallidos de inicio de sesión.

Se guarda en la base de datos (no en caché) porque en el hosting corren varios
procesos y cada uno tiene su propia caché: así el conteo es el mismo para todos.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import Usuario

MAX_INTENTOS = getattr(settings, "LOGIN_MAX_INTENTOS", 5)
MINUTOS_BLOQUEO = getattr(settings, "LOGIN_MINUTOS_BLOQUEO", 15)


def buscar(username):
    return Usuario.objects.filter(username__iexact=username).first() if username else None


def esta_bloqueado(usuario):
    return usuario is not None and usuario.bloqueado


def registrar_fallo(usuario):
    """Suma un intento fallido; al llegar al máximo, bloquea la cuenta por un rato."""
    if usuario is None:
        return
    Usuario.objects.filter(pk=usuario.pk).update(intentos_fallidos=F("intentos_fallidos") + 1)
    usuario.refresh_from_db(fields=["intentos_fallidos"])
    if usuario.intentos_fallidos >= MAX_INTENTOS:
        Usuario.objects.filter(pk=usuario.pk).update(
            intentos_fallidos=0, bloqueado_hasta=timezone.now() + timedelta(minutes=MINUTOS_BLOQUEO)
        )


def registrar_exito(usuario):
    if usuario.intentos_fallidos or usuario.bloqueado_hasta:
        Usuario.objects.filter(pk=usuario.pk).update(intentos_fallidos=0, bloqueado_hasta=None)


def desbloquear(usuario):
    Usuario.objects.filter(pk=usuario.pk).update(intentos_fallidos=0, bloqueado_hasta=None)
