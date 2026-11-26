from datetime import datetime, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from clientes.api import EnEmpresaMixin

from . import servicios
from .models import MetaMensual
from .serializers import (
    AvanzarSerializer, MetaEntradaSerializer, NuevoContactoSerializer, OportunidadDetalleSerializer,
    OportunidadSerializer, ProximoContactoSerializer, SeguimientoSerializer,
)

VER = "comercial.view_oportunidad"


def _error(error):
    return ValidationError({"detail": error.messages[0]})


class OportunidadesMixin(EnEmpresaMixin):
    def get_queryset(self):
        return (
            servicios.oportunidades_visibles(self.request.user, self.get_empresa())
            .select_related("cliente", "ejecutivo")
            .annotate(ultimo_contacto=Max("seguimientos__fecha"))
            .order_by("-contactado_en")
        )

    def get_oportunidad(self):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["oportunidad_id"])


class OportunidadesLista(OportunidadesMixin, generics.ListCreateAPIView):
    """GET: oportunidades (filtros ?q=, ?etapa=, ?abiertas=true, ?ejecutivo=id, ?por_contactar=true).
    POST: registrar un contacto.

    ?por_contactar=true deja las abiertas con próximo contacto hoy o atrasado, de la más antigua a la más nueva.
    """

    serializer_class = OportunidadSerializer
    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "POST": "comercial.add_oportunidad"}

    def get_queryset(self):
        consulta = super().get_queryset()
        p = self.request.query_params
        texto = p.get("q", "").strip()
        if texto:
            sin_formato = texto.replace(".", "")
            consulta = consulta.filter(Q(cliente__nombre__icontains=texto) | Q(cliente__rut__icontains=sin_formato))
        if p.get("abiertas") == "true":
            consulta = consulta.filter(cerrado_en__isnull=True)
        filtros_etapa = {
            "contactado": Q(cotizado_en__isnull=True),
            "cotizado": Q(cotizado_en__isnull=False, negociado_en__isnull=True),
            "negociado": Q(negociado_en__isnull=False, cerrado_en__isnull=True),
            "cerrado": Q(cerrado_en__isnull=False),
        }
        if p.get("etapa") in filtros_etapa:
            consulta = consulta.filter(filtros_etapa[p["etapa"]])
        if p.get("ejecutivo", "").isdigit():
            consulta = consulta.filter(ejecutivo_id=int(p["ejecutivo"]))
        if p.get("por_contactar") == "true":
            consulta = consulta.filter(
                cerrado_en__isnull=True, proximo_contacto__lte=timezone.localdate()
            ).order_by("proximo_contacto", "contactado_en")
        return consulta

    def create(self, request, *args, **kwargs):
        entrada = NuevoContactoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        datos_cliente = {k: d[k] for k in ("rut", "tipo_persona", "nombre", "telefono", "correo")}
        try:
            oportunidad = servicios.registrar_contacto(
                usuario=request.user, empresa=self.get_empresa(), datos_cliente=datos_cliente,
                medio=d["medio"], nota=d["nota"], fecha=d.get("fecha"),
                proximo_contacto=d.get("proximo_contacto"),
            )
        except DjangoValidationError as error:
            raise _error(error)
        oportunidad = self.get_queryset().get(pk=oportunidad.pk)
        return Response(OportunidadSerializer(oportunidad).data, status=status.HTTP_201_CREATED)


class OportunidadDetalle(OportunidadesMixin, generics.RetrieveAPIView):
    """GET: ficha de la oportunidad (cliente, etapas, bitácora y propuestas).
    PATCH {"proximo_contacto": "AAAA-MM-DD" | null}: agenda o borra el próximo contacto."""

    serializer_class = OportunidadDetalleSerializer
    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "PATCH": "comercial.change_oportunidad"}

    def get_object(self):
        return self.get_oportunidad()

    def patch(self, request, *args, **kwargs):
        entrada = ProximoContactoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        oportunidad = self.get_oportunidad()
        if oportunidad.cerrado_en:
            raise ValidationError({"detail": "La oportunidad está cerrada."})
        oportunidad.proximo_contacto = entrada.validated_data["proximo_contacto"]
        oportunidad.save(update_fields=["proximo_contacto"])
        return Response(OportunidadDetalleSerializer(self.get_oportunidad()).data)


class AvanzarOportunidad(OportunidadesMixin, generics.GenericAPIView):
    """POST {"etapa": "negociado" | "cerrado"}"""

    serializer_class = AvanzarSerializer
    permisos_por_metodo = {"POST": "comercial.change_oportunidad"}

    def post(self, request, *args, **kwargs):
        entrada = AvanzarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            servicios.avanzar(oportunidad=self.get_oportunidad(), etapa=entrada.validated_data["etapa"])
        except DjangoValidationError as error:
            raise _error(error)
        return Response(OportunidadDetalleSerializer(self.get_oportunidad()).data)


class SeguimientosLista(OportunidadesMixin, generics.CreateAPIView):
    """POST: agregar un contacto a la bitácora de la oportunidad."""

    serializer_class = SeguimientoSerializer
    permisos_por_metodo = {"POST": "comercial.add_seguimiento"}

    def perform_create(self, serializer):
        oportunidad = self.get_oportunidad()
        if "proximo_contacto" in serializer.validated_data:
            proximo = serializer.validated_data.pop("proximo_contacto")
            if oportunidad.cerrado_en is None:
                oportunidad.proximo_contacto = proximo
                oportunidad.save(update_fields=["proximo_contacto"])
        serializer.save(oportunidad=oportunidad, usuario=self.request.user)


def _fecha(texto, nombre):
    try:
        return datetime.strptime(texto, "%Y-%m-%d")
    except ValueError:
        raise ValidationError({nombre: ["Usa el formato AAAA-MM-DD."]})


CONTEOS = {
    "contactados": Count("id"),
    "cotizados": Count("cotizado_en"),   # Count de un campo cuenta solo los no nulos
    "negociados": Count("negociado_en"),
    "cerrados": Count("cerrado_en"),
}


class Forecast(OportunidadesMixin, generics.GenericAPIView):
    """GET ?desde=AAAA-MM-DD&hasta=AAAA-MM-DD (por fecha de contacto, ambas incluidas).

    Cuenta cuántas oportunidades contactadas en el período llegaron a cada etapa,
    en total y por ejecutivo. Las tasas y la meta se calculan en el panel.
    El ejecutivo sin ver_todas_oportunidades solo se ve a sí mismo.
    """

    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER}

    def get(self, request, *args, **kwargs):
        consulta = servicios.oportunidades_visibles(request.user, self.get_empresa())
        # Rangos calculados en Python (no __date): ver la nota en ResumenPropuestas.
        if request.query_params.get("desde"):
            desde = timezone.make_aware(_fecha(request.query_params["desde"], "desde"))
            consulta = consulta.filter(contactado_en__gte=desde)
        if request.query_params.get("hasta"):
            hasta = timezone.make_aware(_fecha(request.query_params["hasta"], "hasta") + timedelta(days=1))
            consulta = consulta.filter(contactado_en__lt=hasta)

        por_ejecutivo = (
            consulta.values("ejecutivo_id", "ejecutivo__username", "ejecutivo__first_name", "ejecutivo__last_name")
            .annotate(**CONTEOS)
            .order_by("ejecutivo__first_name", "ejecutivo__username")
        )
        return Response({
            "general": consulta.aggregate(**CONTEOS),
            "por_ejecutivo": [
                {
                    "ejecutivo_id": fila["ejecutivo_id"],
                    "ejecutivo": f'{fila["ejecutivo__first_name"]} {fila["ejecutivo__last_name"]}'.strip()
                                 or fila["ejecutivo__username"],
                    **{clave: fila[clave] for clave in CONTEOS},
                }
                for fila in por_ejecutivo
            ],
        })

def _mes(texto):
    try:
        return datetime.strptime(texto, "%Y-%m").date()
    except ValueError:
        raise ValidationError({"mes": ["Usa el formato AAAA-MM."]})


def _nombre(usuario):
    return usuario.get_full_name() or usuario.username


class Metas(EnEmpresaMixin, generics.GenericAPIView):
    """GET ?mes=AAAA-MM: meta y avance de cada ejecutivo en el mes (el ejecutivo sin
    ver_todas_oportunidades solo se ve a sí mismo).
    PUT {ejecutivo_id, mes, cierres}: define la meta (exige comercial.definir_metas).

    El avance son las oportunidades del ejecutivo cerradas dentro del mes.
    """

    permisos_por_metodo = {"GET": VER, "HEAD": VER, "OPTIONS": VER, "PUT": "comercial.definir_metas"}

    def get(self, request, *args, **kwargs):
        empresa = self.get_empresa()
        mes = _mes(request.query_params.get("mes") or timezone.localdate().strftime("%Y-%m"))
        siguiente = (mes.replace(day=28) + timedelta(days=4)).replace(day=1)
        inicio = timezone.make_aware(datetime.combine(mes, datetime.min.time()))
        fin = timezone.make_aware(datetime.combine(siguiente, datetime.min.time()))

        ejecutivos = list(servicios.ejecutivos_de(empresa))
        metas = {m.ejecutivo_id: m.cierres for m in MetaMensual.objects.filter(empresa=empresa, mes=mes)}
        # También quien tiene meta o cierres ese mes aunque hoy ya no tenga el rol
        visibles = servicios.oportunidades_visibles(request.user, empresa)
        cerradas = dict(
            visibles.filter(cerrado_en__gte=inicio, cerrado_en__lt=fin)
            .order_by().values_list("ejecutivo").annotate(n=Count("id"))
        )
        contactadas = dict(
            visibles.filter(contactado_en__gte=inicio, contactado_en__lt=fin)
            .order_by().values_list("ejecutivo").annotate(n=Count("id"))
        )
        ids = {u.pk for u in ejecutivos} | set(metas) | set(cerradas)
        if not request.user.has_perm("comercial.ver_todas_oportunidades", empresa):
            ids &= {request.user.pk}
        from usuarios.models import Usuario
        filas = [
            {
                "ejecutivo_id": u.pk,
                "ejecutivo": _nombre(u),
                "meta": metas.get(u.pk),
                "cerrados": cerradas.get(u.pk, 0),
                "contactados": contactadas.get(u.pk, 0),
            }
            for u in Usuario.objects.filter(pk__in=ids).order_by("first_name", "username")
        ]
        return Response({
            "mes": mes.strftime("%Y-%m"),
            "puede_editar": request.user.has_perm("comercial.definir_metas", empresa),
            "ejecutivos": filas,
        })

    def put(self, request, *args, **kwargs):
        empresa = self.get_empresa()
        entrada = MetaEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        mes = _mes(d["mes"])
        if not servicios.ejecutivos_de(empresa).filter(pk=d["ejecutivo_id"]).exists():
            raise ValidationError({"ejecutivo_id": ["Ese usuario no es ejecutivo de esta empresa."]})
        meta, _ = MetaMensual.objects.update_or_create(
            empresa=empresa, ejecutivo_id=d["ejecutivo_id"], mes=mes,
            defaults={"cierres": d["cierres"], "definida_por": request.user},
        )
        return Response({"ejecutivo_id": meta.ejecutivo_id, "mes": d["mes"], "meta": meta.cierres})
