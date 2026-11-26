from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from clientes.models import Cliente, EmpresaCliente

from .models import Oportunidad, Seguimiento


def oportunidades_visibles(usuario, empresa):
    """Las del ejecutivo, o todas si tiene ver_todas_oportunidades (jefatura, administración)."""
    consulta = Oportunidad.objects.filter(empresa=empresa)
    if not usuario.has_perm("comercial.ver_todas_oportunidades", empresa):
        consulta = consulta.filter(ejecutivo=usuario)
    return consulta


def _abierta_bloqueada(empresa, cliente):
    # Bloquea la fila del cliente: dos registros simultáneos no pueden crear
    # dos oportunidades abiertas. MariaDB no tiene índices únicos parciales,
    # así que esta regla vive aquí y no en la base de datos.
    Cliente.objects.select_for_update().get(pk=cliente.pk)
    return Oportunidad.objects.filter(empresa=empresa, cliente=cliente, cerrado_en__isnull=True).first()


@transaction.atomic
def registrar_contacto(*, usuario, empresa, datos_cliente, medio, nota="", fecha=None, proximo_contacto=None):
    """Primer contacto con un posible cliente: lo registra (si es nuevo), abre su
    oportunidad y deja el contacto en la bitácora."""
    cliente, _ = Cliente.objects.get_or_create(rut=datos_cliente["rut"], defaults=datos_cliente)
    EmpresaCliente.objects.get_or_create(
        empresa=empresa, cliente=cliente,
        defaults={"ejecutivo": usuario, "estado": EmpresaCliente.Estado.PROSPECTO},
    )
    if _abierta_bloqueada(empresa, cliente):
        raise ValidationError("Este cliente ya tiene una oportunidad abierta. Agrega el contacto a su bitácora.")

    fecha = fecha or timezone.now()
    oportunidad = Oportunidad.objects.create(
        empresa=empresa, cliente=cliente, ejecutivo=usuario, contactado_en=fecha,
        proximo_contacto=proximo_contacto,
    )
    Seguimiento.objects.create(oportunidad=oportunidad, fecha=fecha, medio=medio, nota=nota, usuario=usuario)
    return oportunidad


def registrar_cotizacion(*, vendedor, empresa, cliente):
    """Se llama al crear una propuesta (dentro de su transacción).

    Usa la oportunidad abierta del cliente o abre una nueva si no había
    (el vendedor cotizó en el primer contacto), y marca la etapa Cotizado.
    """
    ahora = timezone.now()
    oportunidad = _abierta_bloqueada(empresa, cliente)
    if oportunidad is None:
        return Oportunidad.objects.create(
            empresa=empresa, cliente=cliente, ejecutivo=vendedor, contactado_en=ahora, cotizado_en=ahora
        )
    if oportunidad.cotizado_en is None:
        oportunidad.cotizado_en = ahora
        oportunidad.save(update_fields=["cotizado_en"])
    return oportunidad


# Cada etapa marcada a mano exige haber pasado por la anterior.
_ETAPAS_MANUALES = {
    Oportunidad.Etapa.NEGOCIADO: ("negociado_en", "cotizado_en", "Primero debe enviarse una propuesta."),
    Oportunidad.Etapa.CERRADO: ("cerrado_en", "negociado_en", "Primero debe pasar por negociación."),
}


@transaction.atomic
def avanzar(*, oportunidad, etapa):
    """Marca Negociado o Cerrado. Al cerrar, el cliente queda activo en la empresa."""
    if etapa not in _ETAPAS_MANUALES:
        raise ValidationError("Solo se puede marcar a mano «negociado» o «cerrado».")
    oportunidad = Oportunidad.objects.select_for_update().get(pk=oportunidad.pk)
    campo, requisito, mensaje = _ETAPAS_MANUALES[etapa]

    if oportunidad.cerrado_en:
        raise ValidationError("La oportunidad ya está cerrada.")
    if getattr(oportunidad, campo):
        raise ValidationError("La oportunidad ya está en esa etapa.")
    if getattr(oportunidad, requisito) is None:
        raise ValidationError(mensaje)

    setattr(oportunidad, campo, timezone.now())
    cambios = [campo]
    if etapa == Oportunidad.Etapa.CERRADO:
        oportunidad.proximo_contacto = None  # ya no hay a quién llamar
        cambios.append("proximo_contacto")
    oportunidad.save(update_fields=cambios)

    if etapa == Oportunidad.Etapa.CERRADO:
        EmpresaCliente.objects.filter(empresa=oportunidad.empresa, cliente=oportunidad.cliente).update(
            estado=EmpresaCliente.Estado.ACTIVO
        )
    return oportunidad

def ejecutivos_de(empresa):
    """Usuarios activos que pueden registrar oportunidades en la empresa (los que llevan metas)."""
    from usuarios.models import AsignacionRol, Usuario

    con_rol = (
        AsignacionRol.objects.vigentes().para_empresa(empresa)
        .filter(rol__permissions__content_type__app_label="comercial",
                rol__permissions__codename="add_oportunidad")
        .values("usuario")
    )
    return Usuario.objects.filter(pk__in=con_rol, is_active=True).order_by("first_name", "username")


def por_contactar(empresa, hasta):
    """Oportunidades abiertas con próximo contacto en `hasta` o antes (incluye las atrasadas)."""
    return (
        Oportunidad.objects.filter(empresa=empresa, cerrado_en__isnull=True, proximo_contacto__lte=hasta)
        .select_related("cliente", "ejecutivo")
        .order_by("proximo_contacto")
    )
