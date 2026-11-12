import base64
import binascii

from django.core.files.base import ContentFile
from django.core.mail import EmailMessage

from .models import EnvioPropuesta

TAMANO_MAXIMO_PDF = 10 * 1024 * 1024  # 10 MB


class PdfInvalido(ValueError):
    pass


def guardar_pdf(propuesta, pdf_base64):
    """Guarda el PDF que generó el teléfono. Verifica que realmente sea un PDF."""
    try:
        contenido = base64.b64decode(pdf_base64, validate=True)
    except (binascii.Error, ValueError):
        raise PdfInvalido("El archivo no viene en un formato válido.")
    if not contenido.startswith(b"%PDF"):
        raise PdfInvalido("El archivo no es un PDF.")
    if len(contenido) > TAMANO_MAXIMO_PDF:
        raise PdfInvalido("El PDF supera los 10 MB.")
    if propuesta.pdf:
        propuesta.pdf.delete(save=False)
    propuesta.pdf.save(f"propuesta_{propuesta.numero_propuesta}.pdf", ContentFile(contenido), save=True)


def _texto(propuesta):
    nombre = propuesta.contacto_nombre.split(" ")[0]
    vendedor = propuesta.vendedor.get_full_name() or propuesta.vendedor.username
    return (
        f"Estimado/a {nombre}:\n\n"
        f"Junto con saludarle, adjuntamos la propuesta de servicios N° {propuesta.numero_propuesta} "
        f"conversada en su visita.\n\n"
        f"Quedamos atentos a cualquier consulta. Puede responder directamente a este correo.\n\n"
        f"Saludos cordiales,\n{vendedor}\nMi Contabilidad en Línea SpA"
    )


def enviar_propuesta(propuesta, usuario):
    """Envía la propuesta al cliente con el PDF adjunto y copia al vendedor.

    Siempre deja registro del intento. Devuelve el EnvioPropuesta (enviado o con error).
    """
    correo_vendedor = propuesta.vendedor.email or ""
    envio = EnvioPropuesta(
        propuesta=propuesta,
        destinatario=propuesta.contacto_correo,
        copia=correo_vendedor,
        enviado_por=usuario,
    )
    if not propuesta.pdf:
        envio.estado = EnvioPropuesta.Estado.ERROR
        envio.error = "La propuesta no tiene PDF."
        envio.save()
        return envio

    mensaje = EmailMessage(
        subject=f"Propuesta de servicios N° {propuesta.numero_propuesta} - Mi Contabilidad en Línea",
        body=_texto(propuesta),
        to=[propuesta.contacto_correo],
        cc=[correo_vendedor] if correo_vendedor else [],
        # Si el cliente responde, la respuesta le llega al vendedor
        reply_to=[correo_vendedor] if correo_vendedor else [],
    )
    with propuesta.pdf.open("rb") as archivo:
        mensaje.attach(f"Propuesta_{propuesta.numero_propuesta}.pdf", archivo.read(), "application/pdf")

    try:
        mensaje.send(fail_silently=False)
        envio.estado = EnvioPropuesta.Estado.ENVIADO
    except Exception as error:  # SMTP, red, autenticación...
        envio.estado = EnvioPropuesta.Estado.ERROR
        envio.error = str(error)[:500]
    envio.save()
    return envio
