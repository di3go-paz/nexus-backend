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
    # Ficha (FIBC): datos generales, compartidos por todas las empresas del grupo
    nombre_fantasia = models.CharField("nombre de fantasía", max_length=200, blank=True)
    direccion = models.CharField("dirección", max_length=200, blank=True)
    sector = models.CharField("sector o villa", max_length=100, blank=True)
    comuna = models.CharField("comuna", max_length=100, blank=True)
    ciudad = models.CharField("ciudad", max_length=100, blank=True)
    pais = models.CharField("país", max_length=60, blank=True, default="Chile")
    sitio_web = models.CharField("sitio web", max_length=200, blank=True)
    descripcion_negocio = models.TextField("descripción del negocio", blank=True)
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
    numero_cliente = models.CharField(
        "N° cliente", max_length=20, null=True, blank=True,
        help_text="Identificador visible del cliente en la empresa (el de la ficha FIBC). Único por empresa.",
    )
    tipo_cliente = models.CharField("tipo de cliente", max_length=60, blank=True)
    captado_por = models.CharField("captado por", max_length=120, blank=True)
    observaciones = models.TextField("observaciones", blank=True)
    fecha_alta = models.DateField("fecha de alta", default=timezone.localdate)
    actualizado_en = models.DateTimeField("actualizado en", auto_now=True)

    class Meta:
        verbose_name = "relacion empresa-cliente"
        verbose_name_plural = "relaciones empresa-cliente"
        constraints = [
            models.UniqueConstraint(fields=["empresa", "cliente"], name="uniq_empresa_cliente"),
            # MariaDB permite varios NULL en un índice único: los que aún no tienen número no chocan
            models.UniqueConstraint(fields=["empresa", "numero_cliente"], name="uniq_numero_cliente_por_empresa"),

        ]

    def __str__(self):
        return f"{self.cliente.nombre} en {self.empresa} ({self.get_estado_display()})"


class Giro(models.Model):
    """Actividad económica del cliente ante el SII. Uno es el principal."""

    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name="giros")
    codigo_sii = models.CharField("código SII", max_length=6, blank=True)
    descripcion = models.CharField("descripción", max_length=200)
    principal = models.BooleanField("principal", default=False)

    class Meta:
        verbose_name = "giro"
        verbose_name_plural = "giros"
        ordering = ["-principal", "id"]

    def __str__(self):
        return f"{self.codigo_sii} {self.descripcion}".strip()


class Contacto(models.Model):
    """Personas del cliente: representantes legales y contactos por área."""

    class Tipo(models.TextChoices):
        REPRESENTANTE = "representante", "Representante legal"
        COMERCIAL = "comercial", "Contacto comercial"
        FINANZAS = "finanzas", "Contacto finanzas"
        DESPACHO = "despacho", "Contacto despacho"
        OTRO = "otro", "Otro"

    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name="contactos")
    tipo = models.CharField("tipo", max_length=15, choices=Tipo.choices)
    nombre = models.CharField("nombre", max_length=200)
    rut = models.CharField("RUT", max_length=12, blank=True)
    cargo = models.CharField("cargo", max_length=100, blank=True)
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    celular = models.CharField("celular", max_length=20, blank=True)
    correo = models.EmailField("correo empresa", blank=True)
    correo_personal = models.EmailField("correo personal", blank=True)
    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)

    class Meta:
        verbose_name = "contacto"
        verbose_name_plural = "contactos"
        ordering = ["tipo", "nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"

    def save(self, *args, **kwargs):
        if self.rut:
            self.rut = normalizar_rut(self.rut)
        super().save(*args, **kwargs)


class Socio(models.Model):
    """Participación en la sociedad."""

    class Rol(models.TextChoices):
        GESTOR = "gestor", "Gestor"
        PROPIETARIO = "propietario", "Propietario"

    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name="socios")
    rut = models.CharField("RUT", max_length=12, blank=True)
    nombre = models.CharField("nombre", max_length=200)
    porcentaje = models.DecimalField("% participación", max_digits=5, decimal_places=2, null=True, blank=True)
    rol = models.CharField("rol", max_length=12, choices=Rol.choices, blank=True)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        verbose_name = "socio"
        verbose_name_plural = "socios"
        ordering = ["-porcentaje", "nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.porcentaje or '?'} %)"

    def save(self, *args, **kwargs):
        if self.rut:
            self.rut = normalizar_rut(self.rut)
        super().save(*args, **kwargs)


class VentaAnual(models.Model):
    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name="ventas")
    anio = models.PositiveSmallIntegerField("año")
    monto_miles = models.PositiveBigIntegerField("monto (miles de $)")

    class Meta:
        verbose_name = "venta anual"
        verbose_name_plural = "ventas anuales"
        ordering = ["-anio"]
        constraints = [models.UniqueConstraint(fields=["cliente", "anio"], name="uniq_venta_por_anio")]

    def __str__(self):
        return f"{self.anio}: M$ {self.monto_miles}"


class NotaCliente(models.Model):
    """Bitácora general del cliente en una empresa (fuera de las oportunidades de venta)."""

    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, related_name="+")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="notas")
    fecha = models.DateTimeField(default=timezone.now)
    texto = models.CharField("actividad", max_length=1000)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "nota del cliente"
        verbose_name_plural = "notas del cliente"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.fecha:%d-%m-%Y} · {self.texto[:40]}"
