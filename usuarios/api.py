"""Administración de usuarios y roles desde el panel web.

Todo ocurre dentro de una empresa (la de la URL) y exige el permiso
usuarios.administrar_roles en ella. Un administrador de una sola empresa no
puede tocar los datos de alguien que también trabaja en otras: eso queda para
quien tenga el permiso en todas las empresas (rol global) o sea superusuario.
"""

from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permisos import PermisoEnEmpresa
from clientes.models import Empresa

from .models import AsignacionRol, Usuario
from .servicios import otorgar_rol, revocar_asignacion

ADMINISTRAR = "usuarios.administrar_roles"
PERMISOS = {m: ADMINISTRAR for m in ("GET", "HEAD", "OPTIONS", "POST", "PATCH", "PUT")}


def _mensaje(error):
    return error.messages if hasattr(error, "messages") else [str(error)]


def puede_editar_usuario(admin, usuario, empresa):
    """¿Puede `admin` cambiar los datos, la clave o el estado de `usuario`?"""
    if admin.is_superuser:
        return True
    if usuario.is_superuser or usuario.pk == admin.pk:
        return False
    if admin.has_perm(ADMINISTRAR):  # administrador de todas las empresas
        return True
    # Administrador de una empresa: solo usuarios que trabajan únicamente en ella.
    otras = AsignacionRol.objects.vigentes().filter(usuario=usuario).exclude(empresa=empresa)
    return not otras.exists()


class AsignacionSerializer(serializers.ModelSerializer):
    rol = serializers.CharField(source="rol.name")
    rol_id = serializers.IntegerField(source="rol.id")
    empresa = serializers.SerializerMethodField()
    otorgado_por = serializers.StringRelatedField()
    revocado_por = serializers.StringRelatedField()
    vigente = serializers.BooleanField()

    class Meta:
        model = AsignacionRol
        fields = [
            "id", "rol", "rol_id", "empresa", "vigente",
            "otorgado_por", "otorgado_en", "revocado_por", "revocado_en",
        ]

    def get_empresa(self, obj):
        return str(obj.empresa) if obj.empresa else None  # None = todas las empresas


class UsuarioSerializer(serializers.ModelSerializer):
    """Un usuario visto desde una empresa: sus datos y sus roles vigentes en ella."""

    usuario = serializers.CharField(source="username", read_only=True)
    nombre = serializers.CharField(source="first_name", max_length=150, required=False, allow_blank=True)
    apellido = serializers.CharField(source="last_name", max_length=150, required=False, allow_blank=True)
    correo = serializers.EmailField(source="email", required=False, allow_blank=True)
    activo = serializers.BooleanField(source="is_active", required=False)
    es_superusuario = serializers.BooleanField(source="is_superuser", read_only=True)
    ultimo_ingreso = serializers.DateTimeField(source="last_login", read_only=True)
    bloqueado_hasta = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    editable = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id", "usuario", "nombre", "apellido", "correo", "activo",
            "es_superusuario", "ultimo_ingreso", "bloqueado_hasta", "roles", "editable",
        ]

    def get_bloqueado_hasta(self, obj):
        return obj.bloqueado_hasta if obj.bloqueado else None

    def get_roles(self, obj):
        # Viene precargado con las asignaciones vigentes de esta empresa y las globales.
        return AsignacionSerializer(obj.roles_en_empresa, many=True).data

    def get_editable(self, obj):
        return puede_editar_usuario(self.context["request"].user, obj, self.context["empresa"])


class DetalleUsuarioSerializer(UsuarioSerializer):
    historial = serializers.SerializerMethodField()

    class Meta(UsuarioSerializer.Meta):
        fields = UsuarioSerializer.Meta.fields + ["historial"]

    def get_historial(self, obj):
        consulta = (
            AsignacionRol.objects.filter(usuario=obj)
            .para_empresa(self.context["empresa"])
            .select_related("rol", "empresa", "otorgado_por", "revocado_por")
        )
        return AsignacionSerializer(consulta, many=True).data


class NuevoUsuarioSerializer(serializers.Serializer):
    usuario = serializers.RegexField(
        r"^[\w.@+-]+$", max_length=150,
        error_messages={"invalid": "Usa solo letras, números y los signos . @ + - _"},
    )
    nombre = serializers.CharField(max_length=150)
    apellido = serializers.CharField(max_length=150, required=False, allow_blank=True)
    correo = serializers.EmailField(required=False, allow_blank=True)
    clave = serializers.CharField(write_only=True, trim_whitespace=False)
    rol_id = serializers.IntegerField()

    def validate_usuario(self, valor):
        if Usuario.objects.filter(username__iexact=valor).exists():
            raise serializers.ValidationError("Ya existe un usuario con ese nombre.")
        return valor

    def validate_rol_id(self, valor):
        if not Group.objects.filter(pk=valor).exists():
            raise serializers.ValidationError("Ese rol no existe.")
        return valor

    def validate(self, datos):
        provisorio = Usuario(username=datos["usuario"], first_name=datos["nombre"], email=datos.get("correo", ""))
        try:
            validate_password(datos["clave"], provisorio)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"clave": error.messages})
        return datos


class EnEmpresaUsuariosMixin:
    permission_classes = [IsAuthenticated, PermisoEnEmpresa]
    permisos_por_metodo = PERMISOS

    def get_empresa(self):
        if not hasattr(self, "_empresa"):
            self._empresa = get_object_or_404(Empresa, pk=self.kwargs["empresa_id"], activa=True)
        return self._empresa

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "empresa": self.get_empresa()}

    def usuarios(self):
        vigentes = (
            AsignacionRol.objects.vigentes()
            .para_empresa(self.get_empresa())
            .select_related("rol", "empresa", "otorgado_por", "revocado_por")
        )
        return Usuario.objects.prefetch_related(
            Prefetch("asignaciones", queryset=vigentes, to_attr="roles_en_empresa")
        ).order_by("first_name", "last_name", "username")


class UsuariosLista(EnEmpresaUsuariosMixin, generics.ListAPIView):
    """GET: usuarios con algún rol en la empresa (?todos=1 incluye a los que no tienen;
    ?q= busca; ?activos=false muestra los desactivados). POST: crear un usuario con un rol."""

    serializer_class = UsuarioSerializer

    def get_queryset(self):
        consulta = self.usuarios()
        p = self.request.query_params
        if p.get("todos") != "1":
            con_rol = AsignacionRol.objects.vigentes().para_empresa(self.get_empresa()).values("usuario")
            consulta = consulta.filter(pk__in=con_rol)
        activos = p.get("activos", "true")
        if activos in ("true", "false"):
            consulta = consulta.filter(is_active=activos == "true")
        texto = p.get("q", "").strip()
        if texto:
            consulta = consulta.filter(
                Q(username__icontains=texto) | Q(first_name__icontains=texto)
                | Q(last_name__icontains=texto) | Q(email__icontains=texto)
            )
        return consulta

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        entrada = NuevoUsuarioSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        usuario = Usuario.objects.create_user(
            username=d["usuario"], password=d["clave"], first_name=d["nombre"],
            last_name=d.get("apellido", ""), email=d.get("correo", ""),
        )
        try:
            otorgar_rol(admin=request.user, usuario=usuario,
                        rol=Group.objects.get(pk=d["rol_id"]), empresa=self.get_empresa())
        except DjangoPermissionDenied as error:
            raise PermissionDenied(str(error))
        creado = self.usuarios().get(pk=usuario.pk)
        return Response(DetalleUsuarioSerializer(creado, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)


class UsuarioDetalle(EnEmpresaUsuariosMixin, generics.RetrieveUpdateAPIView):
    """GET: datos, roles vigentes e historial en la empresa. PATCH: nombre, apellido, correo, activo."""

    serializer_class = DetalleUsuarioSerializer
    lookup_url_kwarg = "usuario_id"

    def get_queryset(self):
        return self.usuarios()

    def perform_update(self, serializer):
        usuario = serializer.instance
        if not puede_editar_usuario(self.request.user, usuario, self.get_empresa()):
            raise PermissionDenied("No puedes modificar a este usuario: también trabaja en otras empresas, "
                                   "es superusuario o eres tú mismo.")
        serializer.save()


class CambiarClave(EnEmpresaUsuariosMixin, APIView):
    """POST {clave}: el administrador le asigna una clave nueva al usuario."""

    def post(self, request, empresa_id, usuario_id):
        usuario = get_object_or_404(Usuario, pk=usuario_id)
        if not puede_editar_usuario(request.user, usuario, self.get_empresa()):
            raise PermissionDenied("No puedes cambiar la clave de este usuario.")
        clave = request.data.get("clave") or ""
        try:
            validate_password(clave, usuario)
        except DjangoValidationError as error:
            raise ValidationError({"clave": error.messages})
        usuario.set_password(clave)
        usuario.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class Desbloquear(EnEmpresaUsuariosMixin, APIView):
    """POST: quita el bloqueo por intentos fallidos antes de que venza."""

    def post(self, request, empresa_id, usuario_id):
        from .bloqueo import desbloquear
        usuario = get_object_or_404(Usuario, pk=usuario_id)
        if not puede_editar_usuario(request.user, usuario, self.get_empresa()):
            raise PermissionDenied("No puedes desbloquear a este usuario.")
        desbloquear(usuario)
        return Response(status=status.HTTP_204_NO_CONTENT)


class OtorgarRol(EnEmpresaUsuariosMixin, APIView):
    """POST {rol_id, global}: otorga un rol en esta empresa, o en todas si global=true."""

    def post(self, request, empresa_id, usuario_id):
        usuario = get_object_or_404(Usuario, pk=usuario_id)
        rol = get_object_or_404(Group, pk=request.data.get("rol_id"))
        empresa = None if request.data.get("global") in (True, "true", "1") else self.get_empresa()
        try:
            asignacion = otorgar_rol(admin=request.user, usuario=usuario, rol=rol, empresa=empresa)
        except DjangoPermissionDenied as error:
            raise PermissionDenied(str(error))
        except DjangoValidationError as error:
            raise ValidationError({"detail": _mensaje(error)})
        return Response(AsignacionSerializer(asignacion).data, status=status.HTTP_201_CREATED)


class RevocarRol(EnEmpresaUsuariosMixin, APIView):
    """POST: revoca una asignación vigente de esta empresa (o global). Queda en el historial."""

    def post(self, request, empresa_id, asignacion_id):
        asignacion = get_object_or_404(
            AsignacionRol.objects.para_empresa(self.get_empresa()), pk=asignacion_id
        )
        if asignacion.usuario_id == request.user.pk and not request.user.is_superuser:
            raise PermissionDenied("No puedes revocar tus propios roles.")
        try:
            revocar_asignacion(admin=request.user, asignacion=asignacion)
        except DjangoPermissionDenied as error:
            raise PermissionDenied(str(error))
        except DjangoValidationError as error:
            raise ValidationError({"detail": _mensaje(error)})
        return Response(AsignacionSerializer(asignacion).data)


class RolesLista(APIView):
    """Roles disponibles, para los selectores del panel."""

    def get(self, request):
        return Response([{"id": g.pk, "nombre": g.name} for g in Group.objects.order_by("name")])
