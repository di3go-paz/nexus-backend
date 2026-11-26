"""Ficha completa del cliente (FIBC): giros, contactos, socios, ventas, bitácora e historial.

Todo cuelga de /api/empresas/<empresa>/clientes/<cliente>/ y exige que el cliente
pertenezca a esa empresa. Ver exige clientes.view_cliente; modificar, clientes.change_cliente.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.response import Response

from .api import EnEmpresaMixin
from .models import Contacto, EmpresaCliente, Giro, NotaCliente, Socio, VentaAnual
from .rut import normalizar_rut
from .serializers import ClienteEnEmpresaSerializer

VER = "clientes.view_cliente"
EDITAR = "clientes.change_cliente"
PERMISOS = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "POST": EDITAR, "PATCH": EDITAR, "PUT": EDITAR, "DELETE": EDITAR}


def _rut_opcional(valor):
    if not valor:
        return ""
    try:
        return normalizar_rut(valor)
    except DjangoValidationError as error:
        raise serializers.ValidationError(error.messages)


class GiroSerializer(serializers.ModelSerializer):
    class Meta:
        model = Giro
        fields = ["id", "codigo_sii", "descripcion", "principal"]

    def validate_codigo_sii(self, valor):
        if valor and not valor.isdigit():
            raise serializers.ValidationError("El código SII son solo números (ej: 620200).")
        return valor


class ContactoSerializer(serializers.ModelSerializer):
    tipo_texto = serializers.CharField(source="get_tipo_display", read_only=True)

    class Meta:
        model = Contacto
        fields = ["id", "tipo", "tipo_texto", "nombre", "rut", "cargo", "telefono", "celular",
                  "correo", "correo_personal", "fecha_nacimiento"]

    def validate_rut(self, valor):
        return _rut_opcional(valor)


class SocioSerializer(serializers.ModelSerializer):
    rol_texto = serializers.CharField(source="get_rol_display", read_only=True)

    class Meta:
        model = Socio
        fields = ["id", "rut", "nombre", "porcentaje", "rol", "rol_texto", "observacion"]

    def validate_rut(self, valor):
        return _rut_opcional(valor)

    def validate_porcentaje(self, valor):
        if valor is not None and not (Decimal(0) <= valor <= Decimal(100)):
            raise serializers.ValidationError("Debe estar entre 0 y 100.")
        return valor


class VentaAnualSerializer(serializers.ModelSerializer):
    class Meta:
        model = VentaAnual
        fields = ["id", "anio", "monto_miles"]
        validators = []  # el año repetido se valida abajo, con un mensaje claro

    def validate_anio(self, valor):
        if not 1990 <= valor <= 2100:
            raise serializers.ValidationError("Año inválido.")
        cliente = self.context["cliente"]
        repetido = VentaAnual.objects.filter(cliente=cliente, anio=valor)
        if self.instance:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise serializers.ValidationError("Ya hay ventas registradas para ese año.")
        return valor


class NotaSerializer(serializers.ModelSerializer):
    usuario = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = NotaCliente
        fields = ["id", "fecha", "texto", "usuario"]
        extra_kwargs = {"fecha": {"required": False}}


class DelClienteMixin(EnEmpresaMixin):
    """Recursos de un cliente de la empresa de la URL."""

    permisos_por_metodo = PERMISOS
    pagination_class = None
    modelo = None

    def get_relacion(self):
        if not hasattr(self, "_relacion"):
            self._relacion = get_object_or_404(
                EmpresaCliente.objects.select_related("cliente"),
                empresa=self.get_empresa(), cliente_id=self.kwargs["cliente_id"],
            )
        return self._relacion

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "cliente": self.get_relacion().cliente}

    def get_queryset(self):
        return self.modelo.objects.filter(cliente=self.get_relacion().cliente)

    def perform_create(self, serializer):
        self._guardar(serializer, cliente=self.get_relacion().cliente)

    def perform_update(self, serializer):
        self._guardar(serializer)

    @transaction.atomic
    def _guardar(self, serializer, **extra):
        objeto = serializer.save(**extra)
        if isinstance(objeto, Giro) and objeto.principal:
            Giro.objects.filter(cliente=objeto.cliente).exclude(pk=objeto.pk).update(principal=False)


def recurso(modelo, serializer):
    """Crea el par de vistas (lista+crear, detalle+editar+borrar) para un tipo de dato de la ficha."""
    lista = type(f"{modelo.__name__}Lista", (DelClienteMixin, generics.ListCreateAPIView),
                 {"modelo": modelo, "serializer_class": serializer})
    detalle = type(f"{modelo.__name__}Detalle", (DelClienteMixin, generics.RetrieveUpdateDestroyAPIView),
                   {"modelo": modelo, "serializer_class": serializer, "lookup_url_kwarg": "item_id"})
    return lista, detalle


GirosLista, GiroDetalle = recurso(Giro, GiroSerializer)
ContactosLista, ContactoDetalle = recurso(Contacto, ContactoSerializer)
SociosLista, SocioDetalle = recurso(Socio, SocioSerializer)
VentasLista, VentaDetalle = recurso(VentaAnual, VentaAnualSerializer)


class NotasLista(DelClienteMixin, generics.ListCreateAPIView):
    """Bitácora del cliente en la empresa. Las notas no se editan ni se borran."""

    serializer_class = NotaSerializer
    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "POST": VER}  # quien ve al cliente puede anotar

    def get_queryset(self):
        return NotaCliente.objects.filter(
            empresa=self.get_empresa(), cliente=self.get_relacion().cliente
        ).select_related("usuario")

    def perform_create(self, serializer):
        serializer.save(empresa=self.get_empresa(), cliente=self.get_relacion().cliente, usuario=self.request.user)


class Ficha(DelClienteMixin, generics.GenericAPIView):
    """Todo el cliente en una sola llamada, para la pantalla de ficha."""

    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER}

    def get(self, request, *args, **kwargs):
        from comercial.servicios import oportunidades_visibles
        from propuestas.api import propuestas_visibles

        relacion = self.get_relacion()
        cliente, empresa = relacion.cliente, self.get_empresa()
        contexto = self.get_serializer_context()
        datos = {
            "cliente": ClienteEnEmpresaSerializer(relacion, context=contexto).data,
            "giros": GiroSerializer(cliente.giros.all(), many=True).data,
            "contactos": ContactoSerializer(cliente.contactos.all(), many=True).data,
            "socios": SocioSerializer(cliente.socios.all(), many=True).data,
            "ventas": VentaAnualSerializer(cliente.ventas.all(), many=True, context=contexto).data,
            "notas": NotaSerializer(
                NotaCliente.objects.filter(empresa=empresa, cliente=cliente).select_related("usuario")[:50], many=True
            ).data,
            "oportunidades": [
                {"id": o.pk, "etapa": o.etapa, "etapa_texto": o.get_etapa_display(), "ejecutivo": str(o.ejecutivo),
                 "contactado_en": o.contactado_en, "cerrado_en": o.cerrado_en}
                for o in oportunidades_visibles(request.user, empresa).filter(cliente=cliente).select_related("ejecutivo")
            ],
            "propuestas": [
                {"id": p.pk, "numero_propuesta": p.numero_propuesta, "neto": p.neto,
                 "creada_en": p.creada_en, "vendedor": str(p.vendedor)}
                for p in propuestas_visibles(request.user, empresa).filter(cliente=cliente)
                .select_related("vendedor", "servicio_principal").order_by("-creada_en")
            ],
            "puede_editar": request.user.has_perm(EDITAR, empresa),
        }
        # Solo qué plataformas tienen clave guardada (nunca el usuario ni la clave), y solo a quien puede verlas
        if request.user.has_perm("credenciales.view_credencial", empresa):
            datos["credenciales"] = [
                {"plataforma": c.plataforma, "plataforma_texto": c.get_plataforma_display(),
                 "actualizado_en": c.actualizado_en}
                for c in cliente.credenciales.all()
            ]
        return Response(datos)
