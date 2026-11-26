from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView
from comercial import api as comercial_api
from clientes import api as clientes_api
from clientes import ficha
from propuestas import api as propuestas_api
from usuarios import api as usuarios_api

from . import views

urlpatterns = [
    path("auth/token/", views.IniciarSesion.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/logout/", TokenBlacklistView.as_view(), name="logout"),
    path("yo/", views.Yo.as_view(), name="yo"),
    path("empresas/<int:empresa_id>/clientes/", clientes_api.ClientesLista.as_view(), name="clientes"),
    path(
        "empresas/<int:empresa_id>/clientes/<int:cliente_id>/",
        clientes_api.ClienteDetalle.as_view(),
        name="cliente",
    ),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/ficha/", ficha.Ficha.as_view(), name="ficha"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/notas/", ficha.NotasLista.as_view(), name="notas_cliente"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/giros/", ficha.GirosLista.as_view(), name="giros_cliente"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/giros/<int:item_id>/", ficha.GiroDetalle.as_view(), name="giros_cliente_detalle"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/contactos/", ficha.ContactosLista.as_view(), name="contactos_cliente"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/contactos/<int:item_id>/", ficha.ContactoDetalle.as_view(), name="contactos_cliente_detalle"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/socios/", ficha.SociosLista.as_view(), name="socios_cliente"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/socios/<int:item_id>/", ficha.SocioDetalle.as_view(), name="socios_cliente_detalle"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/ventas/", ficha.VentasLista.as_view(), name="ventas_cliente"),
    path("empresas/<int:empresa_id>/clientes/<int:cliente_id>/ventas/<int:item_id>/", ficha.VentaDetalle.as_view(), name="ventas_cliente_detalle"),
    path("servicios/", propuestas_api.ServiciosLista.as_view(), name="servicios"),
    path("tarifario/", propuestas_api.TarifarioLista.as_view(), name="tarifario"),
    path("tarifario/<int:codigo>/", propuestas_api.TarifarioDetalle.as_view(), name="tarifario_detalle"),
    path("empresas/<int:empresa_id>/propuestas/", propuestas_api.PropuestasLista.as_view(), name="propuestas"),
    path("empresas/<int:empresa_id>/propuestas/resumen/", propuestas_api.ResumenPropuestas.as_view(), name="resumen_propuestas"),
    path(
        "empresas/<int:empresa_id>/propuestas/<int:propuesta_id>/enviar/",
        propuestas_api.EnviarPropuesta.as_view(),
        name="enviar_propuesta",
    ),
    path("empresas/<int:empresa_id>/oportunidades/", comercial_api.OportunidadesLista.as_view(), name="oportunidades"),
    path("empresas/<int:empresa_id>/oportunidades/<int:oportunidad_id>/", comercial_api.OportunidadDetalle.as_view(), name="oportunidad"),
    path("empresas/<int:empresa_id>/oportunidades/<int:oportunidad_id>/avanzar/", comercial_api.AvanzarOportunidad.as_view(), name="avanzar_oportunidad"),
    path("empresas/<int:empresa_id>/oportunidades/<int:oportunidad_id>/seguimientos/", comercial_api.SeguimientosLista.as_view(), name="seguimientos"),
    path("empresas/<int:empresa_id>/forecast/", comercial_api.Forecast.as_view(), name="forecast"),
    path("empresas/<int:empresa_id>/metas/", comercial_api.Metas.as_view(), name="metas"),
    path("roles/", usuarios_api.RolesLista.as_view(), name="roles"),
    path("empresas/<int:empresa_id>/usuarios/", usuarios_api.UsuariosLista.as_view(), name="usuarios"),
    path("empresas/<int:empresa_id>/usuarios/<int:usuario_id>/", usuarios_api.UsuarioDetalle.as_view(), name="usuario"),
    path("empresas/<int:empresa_id>/usuarios/<int:usuario_id>/clave/", usuarios_api.CambiarClave.as_view(), name="usuario_clave"),
    path("empresas/<int:empresa_id>/usuarios/<int:usuario_id>/desbloquear/", usuarios_api.Desbloquear.as_view(), name="usuario_desbloquear"),
    path("empresas/<int:empresa_id>/usuarios/<int:usuario_id>/roles/", usuarios_api.OtorgarRol.as_view(), name="usuario_roles"),
    path("empresas/<int:empresa_id>/asignaciones/<int:asignacion_id>/revocar/", usuarios_api.RevocarRol.as_view(), name="revocar_rol"),
]
