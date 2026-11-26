from django.conf import settings
from django.contrib.auth.models import AbstractUser, Group
from django.db import models
from django.db.models import Q


class Usuario(AbstractUser):
    """Usuario del sistema."""

    # Bloqueo por intentos fallidos (ver usuarios/bloqueo.py)
    intentos_fallidos = models.PositiveSmallIntegerField("intentos fallidos seguidos", default=0)
    bloqueado_hasta = models.DateTimeField("bloqueado hasta", null=True, blank=True)

    class Meta:
        permissions = [
            ("administrar_roles", "Puede otorgar y revocar roles"),
        ]

    def __str__(self):
        nombre = self.get_full_name()
        return f"{nombre} ({self.username})" if nombre else self.username

    @property
    def bloqueado(self):
        from django.utils import timezone
        return self.bloqueado_hasta is not None and self.bloqueado_hasta > timezone.now()


class AsignacionRolQuerySet(models.QuerySet):
    def vigentes(self):
        return self.filter(revocado_en__isnull=True)

    def para_empresa(self, empresa):
        """Asignaciones que aplican a esa empresa: las de la empresa y las globales."""
        return self.filter(Q(empresa=empresa) | Q(empresa__isnull=True))

    def globales(self):
        return self.filter(empresa__isnull=True)


class AsignacionRol(models.Model):
    """Un rol (grupo de Django) otorgado a un usuario, en una empresa o en todas.

    Nunca se borra: revocar es llenar revocado_en. La tabla es el historial.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="asignaciones"
    )
    rol = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="asignaciones")
    empresa = models.ForeignKey(
        "clientes.Empresa",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="asignaciones",
        help_text="Vacío = el rol aplica en todas las empresas.",
    )
    otorgado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="roles_otorgados"
    )
    otorgado_en = models.DateTimeField(auto_now_add=True)
    revocado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roles_revocados",
    )
    revocado_en = models.DateTimeField(null=True, blank=True)

    objects = AsignacionRolQuerySet.as_manager()

    class Meta:
        verbose_name = "asignación de rol"
        verbose_name_plural = "asignaciones de rol"
        ordering = ["-otorgado_en"]

    def __str__(self):
        alcance = self.empresa or "todas las empresas"
        return f"{self.usuario} · {self.rol} · {alcance}"

    @property
    def vigente(self):
        return self.revocado_en is None
