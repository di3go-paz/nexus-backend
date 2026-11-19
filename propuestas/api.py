from datetime import datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from api.permisos import PermisoGlobal
from clientes.api import EnEmpresaMixin

from .correo import PdfInvalido, enviar_propuesta, guardar_pdf
from .models import Propuesta, Servicio
from .serializers import NuevaPropuestaSerializer, PropuestaSerializer, ServicioSerializer, TarifarioSerializer
from .servicios import crear_propuesta


class ServiciosLista(generics.ListAPIView):
    """Tarifario vigente. La app lo descarga y lo guarda para trabajar sin conexión."""

    serializer_class = ServicioSerializer
    pagination_class = None
    queryset = Servicio.objects.filter(activo=True)


def propuestas_visibles(usuario, empresa):
    """Propuestas que el usuario puede ver: las suyas, o todas si tiene ver_todas_propuestas."""
    consulta = Propuesta.objects.filter(empresa=empresa)
    if not usuario.has_perm("propuestas.ver_todas_propuestas", empresa):
        consulta = consulta.filter(vendedor=usuario)
    return consulta


VER_TARIFARIO = "propuestas.view_servicio"
EDITAR_TARIFARIO = "propuestas.change_servicio"


class TarifarioLista(generics.ListCreateAPIView):
    """Mantención del tarifario (panel web). GET incluye inactivos; filtros ?q= y ?activo=. POST: servicio nuevo."""

    serializer_class = TarifarioSerializer
    pagination_class = None
    permission_classes = [IsAuthenticated, PermisoGlobal]
    permisos_por_metodo = {
        "GET": VER_TARIFARIO, "HEAD": VER_TARIFARIO, "OPTIONS": VER_TARIFARIO,
        "POST": "propuestas.add_servicio",
    }

    def get_queryset(self):
        consulta = Servicio.objects.all()
        texto = self.request.query_params.get("q", "").strip()
        if texto:
            filtro = Q(nombre__icontains=texto) | Q(categoria__icontains=texto)
            if texto.isdigit():
                filtro |= Q(codigo=int(texto))
            consulta = consulta.filter(filtro)
        activo = self.request.query_params.get("activo")
        if activo in ("true", "false"):
            consulta = consulta.filter(activo=activo == "true")
        return consulta


class TarifarioDetalle(generics.RetrieveUpdateAPIView):
    """GET y PATCH de un servicio por código. No se borran: se desactivan (activo=false),
    porque las propuestas antiguas los referencian."""

    serializer_class = TarifarioSerializer
    queryset = Servicio.objects.all()
    lookup_field = "codigo"
    permission_classes = [IsAuthenticated, PermisoGlobal]
    permisos_por_metodo = {
        "GET": VER_TARIFARIO, "HEAD": VER_TARIFARIO, "OPTIONS": VER_TARIFARIO,
        "PATCH": EDITAR_TARIFARIO, "PUT": EDITAR_TARIFARIO,
    }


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
        return propuestas_visibles(self.request.user, self.get_empresa()).select_related(
            "cliente", "vendedor", "servicio_principal"
        )

    def create(self, request, *args, **kwargs):
        entrada = NuevaPropuestaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            propuesta = crear_propuesta(vendedor=request.user, empresa=self.get_empresa(), datos=entrada.validated_data)
        except DjangoValidationError as error:
            raise ValidationError({"detail": error.messages[0]})
        return Response(PropuestaSerializer(propuesta).data, status=status.HTTP_201_CREATED)


class ResumenPropuestas(EnEmpresaMixin, generics.GenericAPIView):
    """GET: cantidad y neto de propuestas del mes actual y del anterior (página de Inicio del panel)."""

    permisos_por_metodo = {"GET": "propuestas.view_propuesta"}

    def get(self, request, *args, **kwargs):
        consulta = propuestas_visibles(request.user, self.get_empresa())

        hoy = timezone.localdate()
        inicio_actual = timezone.make_aware(datetime(hoy.year, hoy.month, 1))
        if hoy.month == 1:
            inicio_anterior = timezone.make_aware(datetime(hoy.year - 1, 12, 1))
        else:
            inicio_anterior = timezone.make_aware(datetime(hoy.year, hoy.month - 1, 1))

        def totales(propuestas):
            t = propuestas.aggregate(cantidad=Count("id"), neto=Sum("neto"))
            return {"cantidad": t["cantidad"], "neto": t["neto"] or 0}  # Sum da None si no hay filas

        return Response({
            "mes_actual": totales(consulta.filter(creada_en__gte=inicio_actual)),
            "mes_anterior": totales(consulta.filter(creada_en__gte=inicio_anterior, creada_en__lt=inicio_actual)),
        })


class EnvioEntradaSerializer(serializers.Serializer):
    pdf_base64 = serializers.CharField(required=False, allow_blank=True)


class EnviarPropuesta(EnEmpresaMixin, generics.GenericAPIView):
    """POST: guarda el PDF (si viene) y envía la propuesta por correo al cliente.

    Sin pdf_base64, reenvía el PDF que ya está guardado.
    """

    serializer_class = EnvioEntradaSerializer
    permisos_por_metodo = {"POST": "propuestas.add_propuesta"}

    def post(self, request, *args, **kwargs):
        propuestas = propuestas_visibles(request.user, self.get_empresa())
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