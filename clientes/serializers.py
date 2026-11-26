from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import Cliente, EmpresaCliente
from .rut import normalizar_rut


class ClienteEnEmpresaSerializer(serializers.ModelSerializer):
    """Un cliente visto desde una empresa: sus datos generales más su relación con ella.

    Los datos generales (RUT, nombre, contacto) son compartidos por todas las
    empresas del grupo; estado, ejecutivo y fecha de alta son de esta empresa.
    """

    cliente_id = serializers.IntegerField(source="cliente.id", read_only=True)
    rut = serializers.CharField(source="cliente.rut", max_length=12)
    tipo_persona = serializers.ChoiceField(source="cliente.tipo_persona", choices=Cliente.TipoPersona.choices)
    nombre = serializers.CharField(source="cliente.nombre", max_length=200)
    telefono = serializers.CharField(source="cliente.telefono", max_length=20, required=False, allow_blank=True)
    correo = serializers.EmailField(source="cliente.correo", required=False, allow_blank=True)
    ejecutivo = serializers.StringRelatedField(read_only=True)
    # Ficha (FIBC)
    nombre_fantasia = serializers.CharField(source="cliente.nombre_fantasia", max_length=200, required=False, allow_blank=True)
    direccion = serializers.CharField(source="cliente.direccion", max_length=200, required=False, allow_blank=True)
    sector = serializers.CharField(source="cliente.sector", max_length=100, required=False, allow_blank=True)
    comuna = serializers.CharField(source="cliente.comuna", max_length=100, required=False, allow_blank=True)
    ciudad = serializers.CharField(source="cliente.ciudad", max_length=100, required=False, allow_blank=True)
    pais = serializers.CharField(source="cliente.pais", max_length=60, required=False, allow_blank=True)
    sitio_web = serializers.CharField(source="cliente.sitio_web", max_length=200, required=False, allow_blank=True)
    descripcion_negocio = serializers.CharField(source="cliente.descripcion_negocio", required=False, allow_blank=True)
    numero_cliente = serializers.CharField(max_length=20, required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = EmpresaCliente
        fields = [
            "cliente_id", "rut", "tipo_persona", "nombre", "telefono", "correo",
            "estado", "ejecutivo", "fecha_alta",
            "numero_cliente", "tipo_cliente", "captado_por", "observaciones",
            "nombre_fantasia", "direccion", "sector", "comuna", "ciudad", "pais", "sitio_web", "descripcion_negocio",
        ]
        read_only_fields = ["fecha_alta"]

    def validate_numero_cliente(self, valor):
        valor = (valor or "").strip() or None  # vacío = sin número (NULL no choca con el índice único)
        if valor:
            repetido = EmpresaCliente.objects.filter(empresa=self.context["empresa"], numero_cliente=valor)
            if self.instance:
                repetido = repetido.exclude(pk=self.instance.pk)
            if repetido.exists():
                raise serializers.ValidationError("Ese N° de cliente ya lo tiene otro cliente.")
        return valor

    def validate_rut(self, valor):
        try:
            return normalizar_rut(valor)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages)

    @transaction.atomic
    def create(self, validated_data):
        datos_cliente = validated_data.pop("cliente")
        empresa = self.context["empresa"]

        # Si el RUT ya existe (por ejemplo, es cliente de otra empresa del grupo),
        # se reutiliza: sus datos generales no se sobrescriben desde aquí.
        cliente, _ = Cliente.objects.get_or_create(rut=datos_cliente["rut"], defaults=datos_cliente)
        if EmpresaCliente.objects.filter(empresa=empresa, cliente=cliente).exists():
            raise serializers.ValidationError({"rut": ["Este RUT ya está registrado en esta empresa."]})

        return EmpresaCliente.objects.create(
            empresa=empresa, cliente=cliente, ejecutivo=self.context["request"].user, **validated_data
        )

    @transaction.atomic
    def update(self, instance, validated_data):
        datos_cliente = validated_data.pop("cliente", {})
        if "rut" in datos_cliente and datos_cliente["rut"] != instance.cliente.rut:
            raise serializers.ValidationError({"rut": ["El RUT de un cliente no se puede cambiar."]})

        for campo, valor in datos_cliente.items():
            setattr(instance.cliente, campo, valor)
        instance.cliente.save()

        for campo, valor in validated_data.items():
            setattr(instance, campo, valor)
        instance.save()
        return instance
