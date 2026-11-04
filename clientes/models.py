from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from .rut import normalizar_rut, validar_rut

class RutNormalizadoMixin:
    def clean(self):
        try:
            self.rut = normalizar_rut(self.rut)
        except ValidationError:
            pass

    def save(self, *args, **kwargs):
        self.rut = normalizar_rut(self.rut)
        super().save(*args, **kwargs)

class Empresa(RutNormalizadoMixin, models.Model):
    rut = models.CharField("RUT", max_length=12, unique=True, validators=[validar_rut])
    razon_social = models.CharField("razon social", max_length=200)
    nombre_fantasia = models.CharField("nombre de fantasia", max_length=200, blank=True)
    activa = models.BooleanField("activa", default=True)
    creado_en = models.DateTimeField("creado en", auto_now_add=True)
    actualizado_en = models.DateTimeField("actualziado en", auto_now=True)

    class Meta:
        verbose_name = "empresa"
        verbose_name_plural = "empresas"
        ordering = ["razon_social"]

    def __str__(self):
        return self.nombre_fantasia or self.razon_social

class Cliente(RutNormalizadoMixin, models.Model):
    class TipoPersona(models.TextChoices):
        NATURAL = "natural","Persona natural"
        JURIDICA = "juridica", "Persona juridica"

    rut = models.CharField("RUT", max_length=12, unique=True, validators=[validar_rut])
    tipo_persona = models.CharField("tipo de persona", max_length=10, choices=TipoPersona.choices)
    nombre = models.CharField("nombre o razon social", max_length=200)
    telefono = models.CharField("telefono", max_length=20, blank=True)
    correo = models.EmailField("correo", blank=True)
    empresas = models.ManyToManyField(
        Empresa, through="EmpresaCliente", related_name="clientes", verbose_name="empresas"
    )
    creado_en = models.DateTimeField("creado en", auto_now_add=True)
    actualizado_en = models.DateTimeField("actualizdo en", auto_now=True)

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.rut})"

class EmpresaCliente(models.Model):
    class Estado(models.TextChoices):
        PROSPECTO = "prospecto", "Prospecto"
        ACTIVO = "activo", "Cliente activo"
        PERDIDO = "perdido", "Perdido"
        EX_CLIENTE = "ex_cliente", "Ex cliente"

    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, related_name="relaciones")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="relaciones")
    ejecutivo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="clientes_asignados",
    )
    estado = models.CharField("estado", max_length=12, choices=Estado.choices, default=Estado.PROSPECTO)
    fecha_alta = models.DateField("fecha de alta", default=timezone.localdate)
    actualizado_en = models.DateTimeField("actualizado en", auto_now=True)

    class Meta:
        verbose_name = "relacion empresa-cliente"
        verbose_name_plural = "relaciones empresa-cliente"
        constraints = [
            models.UniqueConstraint(fields=["empresa", "cliente"], name="uniq_empresa_cliente"),

        ]

    def __str__(self):
        return f"{self.cliente.nombre} en {self.empresa} ({self.get_estado_display()})"