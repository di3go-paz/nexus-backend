from django.conf import settings
from django.db import models
from django.utils import timezone


class Oportunidad(models.Model):

    class Etapa(models.TextChoices):
        CONTACTADO = "contactado", "Contactado"
        COTIZADO = "cotizado", "Cotizado"
        NEGOCIADO = "negociado", "Negociado"
        CERRADO = "cerrado", "Cerrado (aceptó)"

    empresa = models.ForeignKey("clientes.Empresa", on_delete=models.PROTECT, related_name="oportunidades")
    cliente = models.ForeignKey("clientes.Cliente", on_delete=models.PROTECT, related_name="oportunidades")
    ejecutivo = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="oportunidades")
    contactado_en = models.DateTimeField("contactado el", default=timezone.now)
    cotizado_en = models.DateTimeField("cotizado el", null=True, blank=True)
    negociado_en = models.DateTimeField("negociado el", null=True, blank=True)
    cerrado_en = models.DateTimeField("cerrado el", null=True, blank=True)
    proximo_contacto = models.DateField(
        "próximo contacto", null=True, blank=True,
        help_text="Cuándo hay que volver a contactar al cliente. Se borra al cerrar.",
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "oportunidad"
        verbose_name_plural = "oportunidades"
        ordering = ["-contactado_en"]
        indexes = [models.Index(fields=["empresa", "contactado_en"])]
        permissions = [
            ("ver_todas_oportunidades", "Puede ver las oportunidades y el forecast de todos los ejecutivos"),
            ("definir_metas", "Puede definir las metas mensuales de los ejecutivos"),
        ]

    def __str__(self):
        return f"{self.cliente.nombre} · {self.get_etapa_display()}"

    @property
    def etapa(self):
        if self.cerrado_en:
            return self.Etapa.CERRADO
        if self.negociado_en:
            return self.Etapa.NEGOCIADO
        if self.cotizado_en:
            return self.Etapa.COTIZADO
        return self.Etapa.CONTACTADO

    def get_etapa_display(self):
        return self.Etapa(self.etapa).label

    @property
    def abierta(self):
        return self.cerrado_en is None


class Seguimiento(models.Model):
    """Bitácora: cada contacto con el cliente dentro de una oportunidad."""

    class Medio(models.TextChoices):
        LLAMADA = "llamada", "Llamada"
        CORREO = "correo", "Correo"
        REUNION = "reunion", "Reunión"
        WHATSAPP = "whatsapp", "WhatsApp"
        OTRO = "otro", "Otro"

    oportunidad = models.ForeignKey(Oportunidad, on_delete=models.PROTECT, related_name="seguimientos")
    fecha = models.DateTimeField(default=timezone.now)
    medio = models.CharField(max_length=10, choices=Medio.choices)
    nota = models.CharField(max_length=1000, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "seguimiento"
        verbose_name_plural = "seguimientos"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.get_medio_display()} · {self.fecha:%d-%m-%Y}"


class MetaMensual(models.Model):
    """Cuántos clientes nuevos (oportunidades cerradas) se espera que consiga un ejecutivo en un mes."""

    empresa = models.ForeignKey("clientes.Empresa", on_delete=models.PROTECT, related_name="metas")
    ejecutivo = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="metas")
    mes = models.DateField("mes", help_text="Siempre el día 1 del mes.")
    cierres = models.PositiveIntegerField("clientes nuevos")
    definida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "meta mensual"
        verbose_name_plural = "metas mensuales"
        ordering = ["-mes"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "ejecutivo", "mes"], name="uniq_meta_ejecutivo_mes"),
        ]

    def __str__(self):
        return f"{self.ejecutivo} · {self.mes:%m-%Y} · {self.cierres}"
