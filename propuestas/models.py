from django.conf import settings
from django.db import models


class Servicio(models.Model):
    """Un servicio del tarifario. Los precios se editan desde el admin."""

    codigo = models.PositiveIntegerField("código", unique=True)
    nombre = models.CharField(max_length=200)
    descripcion = models.CharField("descripción", max_length=300, blank=True)
    categoria = models.CharField("categoría", max_length=100, blank=True)
    precio_neto = models.PositiveIntegerField(
        "precio neto", null=True, blank=True, help_text="Vacío si no tiene precio fijo."
    )
    precio_texto = models.CharField(
        "precio en texto", max_length=100, blank=True, help_text='Para precios sin monto fijo, ej. "UF 3".'
    )
    es_plan_mensual = models.BooleanField(
        "plan de contabilidad mensual", default=False, help_text="Solo se puede elegir un plan por propuesta."
    )
    activo = models.BooleanField(default=True, help_text="Los inactivos no aparecen en la app.")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "servicio"
        verbose_name_plural = "servicios (tarifario)"
        ordering = ["codigo"]

    def __str__(self):
        return f"{self.codigo} · {self.nombre}"


class Propuesta(models.Model):
    """Propuesta de servicios enviada a un cliente.

    El número lo asigna el servidor, así nunca se repite entre vendedores.
    El contenido (secciones, líneas, montos y notas) se guarda completo, para
    poder volver a generar el PDF o reportar sin depender del teléfono.
    """

    empresa = models.ForeignKey("clientes.Empresa", on_delete=models.PROTECT, related_name="propuestas")
    cliente = models.ForeignKey("clientes.Cliente", on_delete=models.PROTECT, related_name="propuestas")
    vendedor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="propuestas")
    numero = models.PositiveIntegerField("número")
    servicio_principal = models.ForeignKey(Servicio, on_delete=models.PROTECT, related_name="+")
    oportunidad = models.ForeignKey(
        "comercial.Oportunidad", on_delete=models.PROTECT, null=True, blank=True, related_name="propuestas"
    )
    contacto_nombre = models.CharField("contacto", max_length=200)
    contacto_rut = models.CharField("RUT del contacto", max_length=12)
    contacto_telefono = models.CharField("teléfono", max_length=20)
    contacto_correo = models.EmailField("correo")
    contenido = models.JSONField(help_text="Secciones, líneas, montos y notas tal como salieron en el PDF.")
    neto = models.PositiveIntegerField(help_text="Suma de los montos fijos de todas las líneas.")
    autoriza_uso_credenciales = models.BooleanField(default=False)
    pdf = models.FileField(upload_to="propuestas/%Y/%m/", blank=True, help_text="PDF tal como se envió al cliente.")
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "propuesta"
        verbose_name_plural = "propuestas"
        ordering = ["-numero"]
        constraints = [
            models.UniqueConstraint(fields=["empresa", "numero"], name="uniq_numero_propuesta_por_empresa"),
        ]
        permissions = [
            ("ver_todas_propuestas", "Puede ver las propuestas de todos los vendedores"),
        ]

    def __str__(self):
        return f"Propuesta {self.numero_propuesta} · {self.cliente.nombre}"

    @property
    def numero_propuesta(self):
        return f"{self.numero}-{self.servicio_principal.codigo}"


class PropuestaServicio(models.Model):
    """Servicios incluidos en una propuesta, con el monto que se ofreció (para reportes)."""

    propuesta = models.ForeignKey(Propuesta, on_delete=models.CASCADE, related_name="servicios")
    servicio = models.ForeignKey(Servicio, on_delete=models.PROTECT, related_name="+")
    monto_neto = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["propuesta", "servicio"], name="uniq_servicio_en_propuesta"),
        ]


class EnvioPropuesta(models.Model):
    """Cada intento de enviar una propuesta por correo, exitoso o no."""

    class Estado(models.TextChoices):
        ENVIADO = "enviado", "Enviado"
        ERROR = "error", "Error"

    propuesta = models.ForeignKey(Propuesta, on_delete=models.CASCADE, related_name="envios")
    destinatario = models.EmailField()
    copia = models.EmailField(blank=True)
    enviado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    estado = models.CharField(max_length=10, choices=Estado.choices)
    error = models.CharField(max_length=500, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "envío por correo"
        verbose_name_plural = "envíos por correo"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.get_estado_display()} a {self.destinatario}"
