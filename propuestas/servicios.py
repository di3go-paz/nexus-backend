from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from comercial.servicios import registrar_cotizacion
from clientes.models import Cliente, Empresa, EmpresaCliente
from credenciales import servicios as credenciales
from credenciales.models import Credencial

from .models import Propuesta, PropuestaServicio, Servicio


def _validar_secciones(secciones):
    if not secciones:
        raise ValidationError("Elige al menos un servicio.")
    codigos = [s["codigo"] for s in secciones]
    if len(set(codigos)) != len(codigos):
        raise ValidationError("Un servicio aparece dos veces en la propuesta.")
    for seccion in secciones:
        if not seccion["lineas"]:
            raise ValidationError("Cada servicio debe tener al menos una línea.")


def _siguiente_numero(empresa):
    """Número correlativo por empresa. Se bloquea la fila de la empresa para que
    dos vendedores que envían al mismo tiempo no reciban el mismo número."""
    Empresa.objects.select_for_update().get(pk=empresa.pk)
    ultimo = Propuesta.objects.filter(empresa=empresa).aggregate(m=Max("numero"))["m"] or 0
    return max(ultimo + 1, settings.PROPUESTAS_NUMERO_INICIAL)


@transaction.atomic
def crear_propuesta(*, vendedor, empresa, datos):
    """Registra la propuesta, el cliente si es nuevo, y las claves cifradas.

    `datos` llega ya validado por el serializador (RUT normalizados, montos enteros).
    """
    secciones = datos["secciones"]
    _validar_secciones(secciones)

    codigos = [s["codigo"] for s in secciones]
    servicios = {s.codigo: s for s in Servicio.objects.filter(codigo__in=codigos, activo=True)}
    faltantes = [c for c in codigos if c not in servicios]
    if faltantes:
        raise ValidationError(f"Servicios que no existen o están inactivos: {faltantes}")
    if sum(1 for c in codigos if servicios[c].es_plan_mensual) > 1:
        raise ValidationError("Solo se puede elegir un plan de contabilidad mensual.")

    # El cliente es la empresa que recibe la propuesta; si ya existe (por RUT), se reutiliza
    cliente, _ = Cliente.objects.get_or_create(
        rut=datos["empresa_rut"],
        defaults={"tipo_persona": Cliente.TipoPersona.JURIDICA, "nombre": datos["empresa_razon_social"]},
    )
    EmpresaCliente.objects.get_or_create(
        empresa=empresa, cliente=cliente,
        defaults={"ejecutivo": vendedor, "estado": EmpresaCliente.Estado.PROSPECTO},
    )

    contenido = {
        "secciones": [
            {
                "codigo": s["codigo"],
                "titulo": servicios[s["codigo"]].nombre,
                "lineas": s["lineas"],
                "nota": s.get("nota", ""),
            }
            for s in secciones
        ],
        "nota_general": datos.get("nota_general", ""),
    }
    neto = sum(l["monto"] or 0 for s in secciones for l in s["lineas"])
    principal = next((c for c in codigos if servicios[c].es_plan_mensual), codigos[0])
    oportunidad = registrar_cotizacion(vendedor=vendedor, empresa=empresa, cliente=cliente)
    propuesta = Propuesta.objects.create(
        empresa=empresa,
        oportunidad=oportunidad,
        cliente=cliente,
        vendedor=vendedor,
        numero=_siguiente_numero(empresa),
        servicio_principal=servicios[principal],
        contacto_nombre=datos["contacto_nombre"],
        contacto_rut=datos["contacto_rut"],
        contacto_telefono=datos["contacto_telefono"],
        contacto_correo=datos["contacto_correo"],
        contenido=contenido,
        neto=neto,
        autoriza_uso_credenciales=datos["autoriza_uso_credenciales"],
    )
    for s in secciones:
        montos = [l["monto"] for l in s["lineas"] if l["monto"] is not None]
        PropuestaServicio.objects.create(
            propuesta=propuesta, servicio=servicios[s["codigo"]], monto_neto=sum(montos) if montos else None
        )

    # Las claves quedan cifradas en el servidor. El vendedor puede ingresarlas, no verlas.
    motivo = f"Ingresada en la propuesta {propuesta.numero_propuesta}"
    for plataforma, clave in (
        (Credencial.Plataforma.SII, datos.get("clave_sii")),
        (Credencial.Plataforma.CLAVE_UNICA, datos.get("clave_unica")),
    ):
        if clave:
            if not datos["autoriza_uso_credenciales"]:
                raise ValidationError("Falta la autorización del cliente para usar sus claves.")
            credenciales.registrar(
                usuario=vendedor, empresa=empresa, titular=cliente,
                plataforma=plataforma, secreto=clave, motivo=motivo,
            )
    return propuesta
