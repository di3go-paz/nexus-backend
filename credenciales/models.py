from django.conf import settings
from django.db import models


class Credencial(models.Model):
    """Clave de una persona o empresa en una plataforma externa (SII, ClaveÚnica, etc.).

    El secreto se guarda cifrado. Nunca se lee directamente: se revela
    con servicios.revelar(), que verifica permisos y deja registro.
    """

    class Plataforma(models.TextChoices):
        CLAVE_UNICA = "clave_unica", "ClaveÚnica"
        SII = "sii", "SII"
        DT = "dt", "Dirección del Trabajo"
        PREVIRED = "previred", "Previred"
        MERCADO_PUBLICO = "mercado_publico", "Mercado Público"

    titular = models.ForeignKey(
        "clientes.Cliente", on_delete=models.PROTECT, related_name="credenciales",
        help_text="Persona o empresa dueña de la clave.",
    )
    plataforma = models.CharField(max_length=20, choices=Plataforma.choices)
    usuario = models.CharField(
        "usuario en la plataforma", max_length=100, blank=True,
        help_text="Vacío si la plataforma usa el RUT del titular.",
    )
    secreto_cifrado = models.TextField(editable=False)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "credencial"
        verbose_name_plural = "credenciales"
        constraints = [
            models.UniqueConstraint(fields=["titular", "plataforma"], name="uniq_credencial_plataforma"),
        ]
        permissions = [
            ("revelar_credencial", "Puede ver el secreto de una credencial"),
        ]

    def __str__(self):
        return f"{self.get_plataforma_display()} de {self.titular}"


class AccesoCredencial(models.Model):
    """Registro inmutable de cada vez que alguien guarda o revela un secreto."""

    class Accion(models.TextChoices):
        GUARDAR = "guardar", "Guardó o cambió el secreto"
        REVELAR = "revelar", "Reveló el secreto"

    credencial = models.ForeignKey(Credencial, on_delete=models.PROTECT, related_name="accesos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    empresa = models.ForeignKey(
        "clientes.Empresa", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    accion = models.CharField(max_length=10, choices=Accion.choices)
    motivo = models.CharField(max_length=200, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "acceso a credencial"
        verbose_name_plural = "accesos a credenciales"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} · {self.usuario} · {self.get_accion_display()} · {self.credencial}"
