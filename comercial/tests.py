from datetime import datetime, timedelta

from django.core import mail
from django.core.management import call_command

from django.test import override_settings
from django.utils import timezone

from clientes.models import Cliente, EmpresaCliente
from propuestas.tests import LLAVE, BasePropuestas

from .models import Oportunidad


def contacto(**cambios):
    datos = {"rut": "10.000.013-k", "tipo_persona": "juridica", "nombre": "Comercial Norte SpA",
             "medio": "llamada", "nota": "Interesado en contabilidad mensual."}
    datos.update(cambios)
    return datos


@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class EmbudoTests(BasePropuestas):
    """Oportunidades, bitácora y etapas. Reutiliza los usuarios de las pruebas de propuestas:
    ana y beto (ejecutivos) y jefa (jefatura comercial), en la empresa mcli."""

    def url(self, *partes):
        return "/".join([f"/api/empresas/{self.mcli.pk}/oportunidades", *map(str, partes)]) + "/"

    def registrar(self, **cambios):
        return self.client.post(self.url(), contacto(**cambios), format="json")

    def test_registrar_contacto_crea_cliente_oportunidad_y_bitacora(self):
        self.entrar("ana", "clave-ana-123")
        r = self.registrar()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["etapa"], "contactado")
        self.assertEqual(r.data["ejecutivo"], "ana")
        oportunidad = Oportunidad.objects.get(pk=r.data["id"])
        self.assertEqual(oportunidad.seguimientos.count(), 1)
        self.assertEqual(EmpresaCliente.objects.get(cliente=oportunidad.cliente).estado, "prospecto")

    def test_no_se_duplican_oportunidades_abiertas(self):
        self.entrar("ana", "clave-ana-123")
        self.registrar()
        r = self.registrar(rut="10000013-K")
        self.assertEqual(r.status_code, 400)
        self.assertIn("bitácora", r.data["detail"])

    def test_la_propuesta_marca_cotizado_en_la_oportunidad_existente(self):
        self.entrar("ana", "clave-ana-123")
        id_ = self.registrar().data["id"]
        self.crear()  # misma empresa_rut que el contacto: 10.000.013-k
        self.assertEqual(self.client.get(self.url(id_)).data["etapa"], "cotizado")
        self.assertEqual(Oportunidad.objects.count(), 1)

    def test_cotizar_sin_contacto_previo_abre_la_oportunidad(self):
        self.entrar("ana", "clave-ana-123")
        self.crear()
        oportunidad = Oportunidad.objects.get()
        self.assertEqual(oportunidad.etapa, "cotizado")
        self.assertEqual(oportunidad.propuestas.count(), 1)

    def test_avanzar_respeta_el_orden(self):
        self.entrar("ana", "clave-ana-123")
        id_ = self.registrar().data["id"]
        r = self.client.post(self.url(id_, "avanzar"), {"etapa": "negociado"}, format="json")
        self.assertEqual(r.status_code, 400)  # aún no se cotiza
        self.crear()
        self.assertEqual(self.client.post(self.url(id_, "avanzar"), {"etapa": "cerrado"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url(id_, "avanzar"), {"etapa": "negociado"}, format="json").status_code, 200)
        r = self.client.post(self.url(id_, "avanzar"), {"etapa": "cerrado"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["etapa"], "cerrado")

    def test_al_cerrar_el_cliente_queda_activo_y_se_puede_abrir_otra(self):
        self.entrar("ana", "clave-ana-123")
        id_ = self.registrar().data["id"]
        self.crear()
        self.client.post(self.url(id_, "avanzar"), {"etapa": "negociado"}, format="json")
        self.client.post(self.url(id_, "avanzar"), {"etapa": "cerrado"}, format="json")
        self.assertEqual(EmpresaCliente.objects.get(cliente__rut="10000013-K").estado, "activo")
        # Más adelante el cliente quiere otro servicio: nuevo ciclo de venta
        self.assertEqual(self.registrar(medio="correo").status_code, 201)
        self.assertEqual(Oportunidad.objects.count(), 2)

    def test_agregar_seguimiento(self):
        self.entrar("ana", "clave-ana-123")
        id_ = self.registrar().data["id"]
        r = self.client.post(self.url(id_, "seguimientos"),
                             {"medio": "whatsapp", "nota": "Llamar en enero."}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        ficha = self.client.get(self.url(id_)).data
        self.assertEqual(len(ficha["seguimientos"]), 2)
        self.assertEqual(ficha["seguimientos"][0]["nota"], "Llamar en enero.")  # el más reciente primero

    def test_el_ejecutivo_solo_ve_las_suyas_y_la_jefatura_todas(self):
        self.entrar("ana", "clave-ana-123")
        id_ana = self.registrar().data["id"]
        self.entrar("beto", "clave-beto-123")
        self.registrar(rut="11.111.111-1", nombre="Otra")
        self.assertEqual(self.client.get(self.url()).data["count"], 1)
        self.assertEqual(self.client.get(self.url(id_ana)).status_code, 404)
        self.entrar("jefa", "clave-jefa-123")
        self.assertEqual(self.client.get(self.url()).data["count"], 2)

    def test_filtros_de_la_lista(self):
        self.entrar("ana", "clave-ana-123")
        self.registrar()
        self.registrar(rut="11.111.111-1", nombre="Ferretería Sur")
        self.crear()
        self.assertEqual(self.client.get(self.url() + "?etapa=cotizado").data["count"], 1)
        self.assertEqual(self.client.get(self.url() + "?q=ferre").data["count"], 1)


@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class ForecastTests(BasePropuestas):
    URL = "/api/empresas/{}/forecast/"

    def oportunidad(self, ejecutivo, rut, contactado, *etapas):
        cliente = Cliente.objects.create(rut=rut, tipo_persona="juridica", nombre=rut)
        fechas = {f"{e}_en": contactado for e in etapas}
        return Oportunidad.objects.create(empresa=self.mcli, cliente=cliente, ejecutivo=ejecutivo,
                                          contactado_en=contactado, **fechas)

    def setUp(self):
        super().setUp()
        octubre = timezone.make_aware(datetime(2026, 10, 15))
        noviembre = timezone.make_aware(datetime(2026, 11, 10))
        # ana: 3 contactados en octubre, 2 cotizados, 1 negociado y cerrado
        self.oportunidad(self.ana, "11.111.111-1", octubre, "cotizado", "negociado", "cerrado")
        self.oportunidad(self.ana, "22.222.222-2", octubre, "cotizado")
        self.oportunidad(self.ana, "33.333.333-3", octubre)
        # beto: 1 contactado en octubre y otro en noviembre
        self.oportunidad(self.beto, "44.444.444-4", octubre, "cotizado")
        self.oportunidad(self.beto, "55.555.555-5", noviembre)

    def test_general_y_por_ejecutivo(self):
        self.entrar("jefa", "clave-jefa-123")
        r = self.client.get(self.URL.format(self.mcli.pk))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["general"],
                         {"contactados": 5, "cotizados": 3, "negociados": 1, "cerrados": 1})
        por = {f["ejecutivo"]: f for f in r.data["por_ejecutivo"]}
        self.assertEqual(por["ana"]["cotizados"], 2)
        self.assertEqual(por["beto"]["contactados"], 2)

    def test_filtra_por_mes_de_contacto(self):
        self.entrar("jefa", "clave-jefa-123")
        r = self.client.get(self.URL.format(self.mcli.pk) + "?desde=2026-10-01&hasta=2026-10-31")
        self.assertEqual(r.data["general"]["contactados"], 4)

    def test_el_ejecutivo_solo_se_ve_a_si_mismo(self):
        self.entrar("beto", "clave-beto-123")
        r = self.client.get(self.URL.format(self.mcli.pk))
        self.assertEqual(r.data["general"]["contactados"], 2)
        self.assertEqual([f["ejecutivo"] for f in r.data["por_ejecutivo"]], ["beto"])

    def test_fecha_invalida(self):
        self.entrar("jefa", "clave-jefa-123")
        self.assertEqual(self.client.get(self.URL.format(self.mcli.pk) + "?desde=octubre").status_code, 400)

@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class RecordatoriosYMetasTests(BasePropuestas):
    """Próximo contacto, recordatorios por correo y metas mensuales."""

    def url(self, *partes):
        return "/".join([f"/api/empresas/{self.mcli.pk}/oportunidades", *map(str, partes)]) + "/"

    def url_metas(self, mes=""):
        return f"/api/empresas/{self.mcli.pk}/metas/" + (f"?mes={mes}" if mes else "")

    def nueva(self, **cambios):
        r = self.client.post(self.url(), contacto(**cambios), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def test_agendar_al_registrar_y_al_anotar_en_la_bitacora(self):
        self.entrar("ana", "clave-ana-123")
        o = self.nueva(proximo_contacto="2026-12-01")
        self.assertEqual(o["proximo_contacto"], "2026-12-01")
        r = self.client.post(self.url(o["id"], "seguimientos"),
                             {"medio": "llamada", "nota": "Pidió llamar la otra semana", "proximo_contacto": "2026-12-08"},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client.get(self.url(o["id"])).data["proximo_contacto"], "2026-12-08")

    def test_patch_agenda_y_borra(self):
        self.entrar("ana", "clave-ana-123")
        o = self.nueva()
        r = self.client.patch(self.url(o["id"]), {"proximo_contacto": "2026-12-03"}, format="json")
        self.assertEqual(r.data["proximo_contacto"], "2026-12-03")
        r = self.client.patch(self.url(o["id"]), {"proximo_contacto": None}, format="json")
        self.assertIsNone(r.data["proximo_contacto"])

    def test_filtro_por_contactar_trae_hoy_y_atrasados(self):
        self.entrar("ana", "clave-ana-123")
        hoy = timezone.localdate()
        atrasada = self.nueva(rut="11111111-1", proximo_contacto=str(hoy - timedelta(days=3)))
        de_hoy = self.nueva(rut="22222222-2", proximo_contacto=str(hoy))
        self.nueva(rut="33333333-3", proximo_contacto=str(hoy + timedelta(days=2)))  # todavía no
        self.nueva(rut="44444444-4")  # sin agendar
        ids = [o["id"] for o in self.client.get(self.url() + "?por_contactar=true").data["results"]]
        self.assertEqual(ids, [atrasada["id"], de_hoy["id"]])

    def test_cerrar_borra_el_proximo_contacto(self):
        self.entrar("ana", "clave-ana-123")
        o = Oportunidad.objects.create(
            empresa=self.mcli, cliente=Cliente.objects.create(rut="55555555-5", tipo_persona="natural", nombre="X"),
            ejecutivo=self.ana, cotizado_en=timezone.now(), negociado_en=timezone.now(),
            proximo_contacto=timezone.localdate(),
        )
        r = self.client.post(self.url(o.pk, "avanzar"), {"etapa": "cerrado"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data["proximo_contacto"])

    def test_correo_de_recordatorio_por_ejecutivo(self):
        self.ana.email = "ana@mcli.cl"
        self.ana.save()
        self.entrar("ana", "clave-ana-123")
        hoy = timezone.localdate()
        self.nueva(rut="11111111-1", nombre="Atrasado SpA", proximo_contacto=str(hoy - timedelta(days=1)))
        self.nueva(rut="22222222-2", nombre="Hoy Ltda", proximo_contacto=str(hoy))
        self.nueva(rut="33333333-3", nombre="Mañana SpA", proximo_contacto=str(hoy + timedelta(days=1)))
        call_command("enviar_recordatorios", verbosity=0)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["ana@mcli.cl"])
        self.assertIn("1 atrasado", correo.subject)
        self.assertIn("Hoy Ltda (HOY)", correo.body)
        self.assertIn("Atrasado SpA (atrasado", correo.body)
        self.assertNotIn("Mañana SpA", correo.body)

    def test_jefatura_define_metas_y_ve_el_avance(self):
        self.entrar("jefa", "clave-jefa-123")
        mes = timezone.localdate().strftime("%Y-%m")
        r = self.client.put(self.url_metas(), {"ejecutivo_id": self.ana.pk, "mes": mes, "cierres": 5}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.client.put(self.url_metas(), {"ejecutivo_id": self.ana.pk, "mes": mes, "cierres": 6}, format="json")
        Oportunidad.objects.create(
            empresa=self.mcli, cliente=Cliente.objects.create(rut="55555555-5", tipo_persona="natural", nombre="X"),
            ejecutivo=self.ana, cerrado_en=timezone.now(),
        )
        datos = self.client.get(self.url_metas(mes)).data
        self.assertTrue(datos["puede_editar"])
        ana = next(f for f in datos["ejecutivos"] if f["ejecutivo_id"] == self.ana.pk)
        self.assertEqual((ana["meta"], ana["cerrados"]), (6, 1))
        self.assertIn(self.beto.pk, [f["ejecutivo_id"] for f in datos["ejecutivos"]])  # beto, sin meta aún

    def test_ejecutivo_solo_ve_su_meta_y_no_la_edita(self):
        self.entrar("ana", "clave-ana-123")
        datos = self.client.get(self.url_metas()).data
        self.assertFalse(datos["puede_editar"])
        self.assertEqual([f["ejecutivo_id"] for f in datos["ejecutivos"]], [self.ana.pk])
        r = self.client.put(self.url_metas(), {"ejecutivo_id": self.ana.pk, "mes": "2026-12", "cierres": 50}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_meta_solo_para_ejecutivos_de_la_empresa(self):
        self.entrar("jefa", "clave-jefa-123")
        r = self.client.put(self.url_metas(), {"ejecutivo_id": self.raiz.pk, "mes": "2026-12", "cierres": 3}, format="json")
        self.assertEqual(r.status_code, 400)
