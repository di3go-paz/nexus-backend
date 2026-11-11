from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from clientes.api import EnEmpresaMixin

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
