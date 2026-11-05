from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView

from clientes import api as clientes_api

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
]
