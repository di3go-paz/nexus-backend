from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from clientes.rut import normalizar_rut

from .models import Propuesta, Servicio


def _rut(valor):
    try:
        return normalizar_rut(valor)
    except DjangoValidationError as error:
        raise serializers.ValidationError(error.messages)


class ServicioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Servicio
        fields = ["codigo", "nombre", "descripcion", "categoria", "precio_neto", "precio_texto", "es_plan_mensual"]


class TarifarioSerializer(serializers.ModelSerializer):
    """Para mantener el tarifario desde el panel. Incluye los inactivos."""

    class Meta:
        model = Servicio
        fields = [
            "codigo", "nombre", "descripcion", "categoria", "precio_neto", "precio_texto",
            "es_plan_mensual", "activo", "actualizado_en",
        ]
        read_only_fields = ["actualizado_en"]

    def validate_codigo(self, valor):
        # El código forma parte del número de las propuestas ya enviadas (ej. 268-11):
        # cambiarlo alteraría esos números.
        if self.instance is not None and valor != self.instance.codigo:
            raise serializers.ValidationError("El código no se puede cambiar.")
        return valor

    def validate(self, datos):
        precio_neto = datos.get("precio_neto", getattr(self.instance, "precio_neto", None))
        precio_texto = datos.get("precio_texto", getattr(self.instance, "precio_texto", ""))
        if precio_neto is None and not (precio_texto or "").strip():
            raise serializers.ValidationError("Indica un precio neto o un precio en texto.")
        return datos


class LineaSerializer(serializers.Serializer):
    texto = serializers.CharField(max_length=300)
    monto = serializers.IntegerField(min_value=0, allow_null=True)
    montoTexto = serializers.CharField(max_length=100, allow_null=True, allow_blank=True, required=False)


class SeccionSerializer(serializers.Serializer):
    codigo = serializers.IntegerField()
    lineas = LineaSerializer(many=True)
    nota = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")


class NuevaPropuestaSerializer(serializers.Serializer):
    """Lo que envía la app al generar una propuesta."""

    contacto_nombre = serializers.CharField(max_length=200)
    contacto_rut = serializers.CharField(max_length=12)
    contacto_telefono = serializers.CharField(max_length=20)
    contacto_correo = serializers.EmailField()
    empresa_razon_social = serializers.CharField(max_length=200)
    empresa_rut = serializers.CharField(max_length=12)
    clave_sii = serializers.CharField(max_length=200, required=False, allow_blank=True, write_only=True)
    clave_unica = serializers.CharField(max_length=200, required=False, allow_blank=True, write_only=True)
    autoriza_uso_credenciales = serializers.BooleanField()
    secciones = SeccionSerializer(many=True)
    nota_general = serializers.CharField(max_length=1000, allow_blank=True, required=False, default="")

    def validate_contacto_rut(self, valor):
        return _rut(valor)

    def validate_empresa_rut(self, valor):
        return _rut(valor)


class PropuestaSerializer(serializers.ModelSerializer):
    numero_propuesta = serializers.CharField(read_only=True)
    cliente_nombre = serializers.CharField(source="cliente.nombre", read_only=True)
    cliente_rut = serializers.CharField(source="cliente.rut", read_only=True)
    vendedor = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = Propuesta
        fields = [
            "id", "numero", "numero_propuesta", "cliente_nombre", "cliente_rut",
            "contacto_nombre", "contacto_correo", "contacto_telefono",
            "neto", "vendedor", "creada_en", "contenido",
        ]
