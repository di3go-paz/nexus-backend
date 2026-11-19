from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView

from clientes import api as clientes_api
from propuestas import api as propuestas_api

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
]
