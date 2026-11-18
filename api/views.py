from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from clientes.models import Empresa
from usuarios.models import AsignacionRol


class IniciarSesion(TokenObtainPairView):
    """Entrega los tokens. Limitado a 10 intentos por minuto para frenar el adivinar contraseñas."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class Yo(APIView):
    """Datos del usuario y las empresas donde puede trabajar, con sus permisos en cada una."""

    def get(self, request):
        usuario = request.user
        activas = Empresa.objects.filter(activa=True)

        if usuario.is_superuser:
            empresas = activas
        else:
            asignaciones = AsignacionRol.objects.vigentes().filter(usuario=usuario)
            if asignaciones.globales().exists():
                empresas = activas
            else:
                empresas = activas.filter(asignaciones__in=asignaciones).distinct()

        return Response({
            "id": usuario.pk,
            "usuario": usuario.username,
            "nombre": usuario.get_full_name(),
            "correo": usuario.email,
            "es_superusuario": usuario.is_superuser,
            # Permisos de roles globales: para lo que no depende de una empresa, como el tarifario.
            "permisos_globales": ["*"] if usuario.is_superuser else sorted(usuario.get_all_permissions()),
            "empresas": [
                {
                    "id": empresa.pk,
                    "nombre": str(empresa),
                    "rut": empresa.rut,
                    "permisos": ["*"] if usuario.is_superuser else sorted(usuario.get_all_permissions(empresa)),
                }
                for empresa in empresas
            ],
        })
