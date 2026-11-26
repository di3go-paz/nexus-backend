from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from clientes.models import Cliente
from clientes.rut import normalizar_rut

from .models import MetaMensual, Oportunidad, Seguimiento


class SeguimientoSerializer(serializers.ModelSerializer):
    usuario = serializers.StringRelatedField(read_only=True)
    medio_texto = serializers.CharField(source="get_medio_display", read_only=True)
    # Opcional: al anotar el contacto se agenda el siguiente (null lo borra).
    proximo_contacto = serializers.DateField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = Seguimiento
        fields = ["id", "fecha", "medio", "medio_texto", "nota", "usuario", "proximo_contacto"]
        read_only_fields = ["id"]
        extra_kwargs = {"fecha": {"required": False}}


class OportunidadSerializer(serializers.ModelSerializer):
    """Para la lista: datos del cliente, etapa y fecha del último contacto."""

    cliente_id = serializers.IntegerField(source="cliente.id", read_only=True)
    cliente_nombre = serializers.CharField(source="cliente.nombre", read_only=True)
    cliente_rut = serializers.CharField(source="cliente.rut", read_only=True)
    ejecutivo_id = serializers.IntegerField(source="ejecutivo.id", read_only=True)
    ejecutivo = serializers.StringRelatedField(read_only=True)
    etapa = serializers.CharField(read_only=True)
    etapa_texto = serializers.CharField(source="get_etapa_display", read_only=True)
    ultimo_contacto = serializers.DateTimeField(read_only=True)  # viene anotado en la consulta

    class Meta:
        model = Oportunidad
        fields = [
            "id", "cliente_id", "cliente_nombre", "cliente_rut", "ejecutivo_id", "ejecutivo",
            "etapa", "etapa_texto", "contactado_en", "cotizado_en", "negociado_en", "cerrado_en",
            "ultimo_contacto", "proximo_contacto",
        ]


class PropuestaBreveSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    numero_propuesta = serializers.CharField()
    neto = serializers.IntegerField()
    creada_en = serializers.DateTimeField()


class OportunidadDetalleSerializer(OportunidadSerializer):
    """Ficha: además de la lista, el contacto del cliente, la bitácora y las propuestas."""

    cliente_telefono = serializers.CharField(source="cliente.telefono", read_only=True)
    cliente_correo = serializers.CharField(source="cliente.correo", read_only=True)
    seguimientos = SeguimientoSerializer(many=True, read_only=True)
    propuestas = PropuestaBreveSerializer(many=True, read_only=True)

    class Meta(OportunidadSerializer.Meta):
        fields = OportunidadSerializer.Meta.fields + [
            "cliente_telefono", "cliente_correo", "seguimientos", "propuestas",
        ]


class NuevoContactoSerializer(serializers.Serializer):
    """Registrar el primer contacto con un posible cliente."""

    rut = serializers.CharField(max_length=12)
    tipo_persona = serializers.ChoiceField(choices=Cliente.TipoPersona.choices)
    nombre = serializers.CharField(max_length=200)
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    correo = serializers.EmailField(required=False, allow_blank=True, default="")
    medio = serializers.ChoiceField(choices=Seguimiento.Medio.choices)
    nota = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    fecha = serializers.DateTimeField(required=False)
    proximo_contacto = serializers.DateField(required=False, allow_null=True)

    def validate_rut(self, valor):
        try:
            return normalizar_rut(valor)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages)


class AvanzarSerializer(serializers.Serializer):
    etapa = serializers.ChoiceField(choices=[Oportunidad.Etapa.NEGOCIADO, Oportunidad.Etapa.CERRADO])


class ProximoContactoSerializer(serializers.Serializer):
    proximo_contacto = serializers.DateField(allow_null=True)


class MetaEntradaSerializer(serializers.Serializer):
    ejecutivo_id = serializers.IntegerField()
    mes = serializers.RegexField(r"^\d{4}-\d{2}$", error_messages={"invalid": "Usa el formato AAAA-MM."})
    cierres = serializers.IntegerField(min_value=0, max_value=1000)
