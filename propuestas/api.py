from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from clientes.api import EnEmpresaMixin

from .correo import PdfInvalido, enviar_propuesta, guardar_pdf
from .models import Propuesta, Servicio
from .serializers import NuevaPropuestaSerializer, PropuestaSerializer, ServicioSerializer
from .servicios import crear_propuesta


class ServiciosLista(generics.ListAPIView):
    """Tarifario vigente. La app lo descarga y lo guarda para trabajar sin conexión."""

    serializer_class = ServicioSerializer
    pagination_class = None
    queryset = Servicio.objects.filter(activo=True)


class PropuestasLista(EnEmpresaMixin, generics.ListCreateAPIView):
    """GET: propuestas de la empresa (el vendedor ve solo las suyas). POST: registrar una propuesta."""

    serializer_class = PropuestaSerializer
    permisos_por_metodo = {
        "GET": "propuestas.view_propuesta",
        "HEAD": "propuestas.view_propuesta",
        "OPTIONS": "propuestas.view_propuesta",
        "POST": "propuestas.add_propuesta",
    }

    def get_queryset(self):
        empresa = self.get_empresa()
        consulta = Propuesta.objects.filter(empresa=empresa).select_related(
            "cliente", "vendedor", "servicio_principal"
        )
        if not self.request.user.has_perm("propuestas.ver_todas_propuestas", empresa):
            consulta = consulta.filter(vendedor=self.request.user)
        return consulta

    def create(self, request, *args, **kwargs):
        entrada = NuevaPropuestaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            propuesta = crear_propuesta(vendedor=request.user, empresa=self.get_empresa(), datos=entrada.validated_data)
        except DjangoValidationError as error:
            raise ValidationError({"detail": error.messages[0]})
        return Response(PropuestaSerializer(propuesta).data, status=status.HTTP_201_CREATED)



class EnvioEntradaSerializer(serializers.Serializer):
    pdf_base64 = serializers.CharField(required=False, allow_blank=True)


class EnviarPropuesta(EnEmpresaMixin, generics.GenericAPIView):
    """POST: guarda el PDF (si viene) y envía la propuesta por correo al cliente.

    Sin pdf_base64, reenvía el PDF que ya está guardado.
    """

    serializer_class = EnvioEntradaSerializer
    permisos_por_metodo = {"POST": "propuestas.add_propuesta"}

    def post(self, request, *args, **kwargs):
        empresa = self.get_empresa()
        propuestas = Propuesta.objects.filter(empresa=empresa)
        if not request.user.has_perm("propuestas.ver_todas_propuestas", empresa):
            propuestas = propuestas.filter(vendedor=request.user)
        propuesta = get_object_or_404(propuestas, pk=kwargs["propuesta_id"])

        entrada = EnvioEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        if entrada.validated_data.get("pdf_base64"):
            try:
                guardar_pdf(propuesta, entrada.validated_data["pdf_base64"])
            except PdfInvalido as error:
                raise ValidationError({"detail": str(error)})

        envio = enviar_propuesta(propuesta, request.user)
        return Response(
            {"estado": envio.estado, "destinatario": envio.destinatario, "copia": envio.copia, "error": envio.error},
            status=status.HTTP_200_OK,
        )
