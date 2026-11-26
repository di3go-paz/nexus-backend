from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from api.permisos import PermisoEnEmpresa

from .models import Empresa, EmpresaCliente
from .serializers import ClienteEnEmpresaSerializer

VER = "clientes.view_cliente"


class EnEmpresaMixin:
    """Toma la empresa de la URL y la pasa a los permisos y al serializador."""

    permission_classes = [IsAuthenticated, PermisoEnEmpresa]

    def get_empresa(self):
        if not hasattr(self, "_empresa"):
            self._empresa = get_object_or_404(Empresa, pk=self.kwargs["empresa_id"], activa=True)
        return self._empresa

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "empresa": self.get_empresa()}

    def get_queryset(self):
        return (
            EmpresaCliente.objects.filter(empresa=self.get_empresa())
            .select_related("cliente", "ejecutivo")
            .order_by("cliente__nombre")
        )


class ClientesLista(EnEmpresaMixin, generics.ListCreateAPIView):
    """GET: clientes de la empresa (filtros ?q= y ?estado=). POST: registrar un cliente en la empresa."""

    serializer_class = ClienteEnEmpresaSerializer
    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "POST": "clientes.add_cliente"}

    def get_queryset(self):
        consulta = super().get_queryset()
        texto = self.request.query_params.get("q", "").strip()
        if texto:
            sin_formato = texto.replace(".", "")
            consulta = consulta.filter(
                Q(cliente__nombre__icontains=texto) | Q(cliente__rut__icontains=sin_formato)
                | Q(cliente__nombre_fantasia__icontains=texto) | Q(numero_cliente=texto)
            )
        estado = self.request.query_params.get("estado")
        if estado:
            consulta = consulta.filter(estado=estado)
        return consulta


class ClienteDetalle(EnEmpresaMixin, generics.RetrieveUpdateAPIView):
    """GET: un cliente en la empresa. PATCH: modificar sus datos o su estado."""

    serializer_class = ClienteEnEmpresaSerializer
    permisos_por_metodo = {
        "GET": VER, "HEAD": VER, "OPTIONS": VER,
        "PATCH": "clientes.change_cliente", "PUT": "clientes.change_cliente",
    }
    lookup_field = "cliente_id"
    lookup_url_kwarg = "cliente_id"

    def perform_update(self, serializer):
        cambia_estado = "estado" in serializer.validated_data
        if cambia_estado and not self.request.user.has_perm("clientes.change_empresacliente", self.get_empresa()):
            raise PermissionDenied("No tienes permiso para cambiar el estado de un cliente.")
        serializer.save()
