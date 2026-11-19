import json
import tempfile
from datetime import timedelta
from django.utils import timezone
from cryptography.fernet import Fernet
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from clientes.models import Cliente, Empresa, EmpresaCliente
from credenciales import cifrado
from credenciales.models import AccesoCredencial, Credencial
from usuarios.models import Usuario
from usuarios.servicios import otorgar_rol

from .models import Propuesta, Servicio

LLAVE = Fernet.generate_key().decode()


def datos_propuesta(**cambios):
    datos = {
        "contacto_nombre": "Carolina Fuentes",
        "contacto_rut": "12.345.678-5",
        "contacto_telefono": "+56 9 1234 5678",
        "contacto_correo": "carolina@ejemplo.cl",
        "empresa_razon_social": "Comercial Norte SpA",
        "empresa_rut": "10.000.013-k",
        "clave_sii": "clave-sii-123",
        "clave_unica": "clave-unica-456",
        "autoriza_uso_credenciales": True,
        "secciones": [
            {"codigo": 18, "lineas": [{"texto": "Considera regularizar hasta septiembre 2026", "monto": 890000}],
             "nota": "No considera multas del SII."},
            {"codigo": 11, "lineas": [
                {"texto": "Valor mensual hasta diciembre 2026", "monto": 0},
                {"texto": "Valor mensual enero a diciembre 2027", "monto": 60000},
            ]},
        ],
        "nota_general": "Propondremos rebajar el valor de $865.000 a $250.000.",
    }
    datos.update(cambios)
    return datos


class BasePropuestas(APITestCase):
    """Datos y utilidades comunes a las pruebas de propuestas."""

    @classmethod
    def setUpTestData(cls):
        call_command("sembrar_roles", verbosity=0)
        cls.mcli = Empresa.objects.create(rut="76.086.428-5", razon_social="Mi Contabilidad en Línea SpA")
        cls.raiz = Usuario.objects.create_superuser("raiz", "raiz@ejemplo.cl", "x")
        cls.ana = Usuario.objects.create_user("ana", password="clave-ana-123")
        cls.beto = Usuario.objects.create_user("beto", password="clave-beto-123")
        for u in (cls.ana, cls.beto):
            otorgar_rol(admin=cls.raiz, usuario=u, rol=Group.objects.get(name="Ejecutivo comercial"), empresa=cls.mcli)
        cls.jefa = Usuario.objects.create_user("jefa", password="clave-jefa-123")
        otorgar_rol(admin=cls.raiz, usuario=cls.jefa, rol=Group.objects.get(name="Jefatura comercial"), empresa=cls.mcli)
        Servicio.objects.create(codigo=11, nombre="Contabilidad mensual Plan 2", precio_neto=80000, es_plan_mensual=True)
        Servicio.objects.create(codigo=12, nombre="Contabilidad mensual Plan 3", precio_neto=120000, es_plan_mensual=True)
        Servicio.objects.create(codigo=18, nombre="Regularización Tributaria IVA, Declaración de Renta y DDJJ", precio_neto=500000)
        Servicio.objects.create(codigo=30, nombre="Servicio retirado", precio_neto=1000, activo=False)

    def setUp(self):
        cache.clear()
        cifrado._cifrador.cache_clear()

    def entrar(self, usuario, clave):
        token = self.client.post("/api/auth/token/", {"username": usuario, "password": clave}).data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def crear(self, **cambios):
        return self.client.post(f"/api/empresas/{self.mcli.pk}/propuestas/", datos_propuesta(**cambios), format="json")



@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class PropuestasTests(BasePropuestas):
    def test_tarifario_solo_muestra_servicios_activos(self):
        self.entrar("ana", "clave-ana-123")
        codigos = [s["codigo"] for s in self.client.get("/api/servicios/").data]
        self.assertEqual(codigos, [11, 12, 18])

    def test_crear_propuesta_completa(self):
        self.entrar("ana", "clave-ana-123")
        r = self.crear()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["numero"], 268)
        self.assertEqual(r.data["numero_propuesta"], "268-11")  # el plan es el servicio principal
        self.assertEqual(r.data["neto"], 950000)
        self.assertEqual(r.data["contenido"]["secciones"][0]["titulo"],
                         "Regularización Tributaria IVA, Declaración de Renta y DDJJ")
        self.assertNotIn("clave_sii", r.data)

    def test_el_cliente_queda_registrado_como_prospecto_del_vendedor(self):
        self.entrar("ana", "clave-ana-123")
        self.crear()
        cliente = Cliente.objects.get(rut="10000013-K")
        relacion = EmpresaCliente.objects.get(empresa=self.mcli, cliente=cliente)
        self.assertEqual(relacion.estado, "prospecto")
        self.assertEqual(relacion.ejecutivo, self.ana)

    def test_las_claves_quedan_cifradas_y_el_vendedor_no_puede_verlas(self):
        self.entrar("ana", "clave-ana-123")
        self.crear()
        sii = Credencial.objects.get(plataforma="sii")
        self.assertNotIn("clave-sii-123", sii.secreto_cifrado)
        self.assertEqual(cifrado.descifrar(sii.secreto_cifrado), "clave-sii-123")
        self.assertTrue(AccesoCredencial.objects.filter(usuario=self.ana, motivo__contains="268-11").exists())
        self.assertFalse(self.ana.has_perm("credenciales.revelar_credencial", self.mcli))

    def test_numeros_correlativos_sin_repetir_entre_vendedores(self):
        self.entrar("ana", "clave-ana-123")
        self.crear()
        self.entrar("beto", "clave-beto-123")
        r = self.crear(empresa_rut="11.111.111-1", empresa_razon_social="Otra")
        self.assertEqual(r.data["numero"], 269)

    def test_el_vendedor_ve_solo_sus_propuestas_y_la_jefatura_todas(self):
        self.entrar("ana", "clave-ana-123")
        self.crear()
        self.entrar("beto", "clave-beto-123")
        self.crear(empresa_rut="11.111.111-1", empresa_razon_social="Otra")
        url = f"/api/empresas/{self.mcli.pk}/propuestas/"
        self.assertEqual(self.client.get(url).data["count"], 1)
        self.entrar("jefa", "clave-jefa-123")
        self.assertEqual(self.client.get(url).data["count"], 2)

    def test_solo_un_plan_mensual(self):
        self.entrar("ana", "clave-ana-123")
        secciones = [{"codigo": 11, "lineas": [{"texto": "a", "monto": 1}]},
                     {"codigo": 12, "lineas": [{"texto": "b", "monto": 2}]}]
        r = self.crear(secciones=secciones)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Propuesta.objects.count(), 0)

    def test_servicio_inactivo_o_inexistente(self):
        self.entrar("ana", "clave-ana-123")
        for codigo in (30, 999):
            r = self.crear(secciones=[{"codigo": codigo, "lineas": [{"texto": "x", "monto": 1}]}])
            self.assertEqual(r.status_code, 400)

    def test_claves_sin_autorizacion_no_se_guardan(self):
        self.entrar("ana", "clave-ana-123")
        r = self.crear(autoriza_uso_credenciales=False)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Propuesta.objects.count(), 0)  # se deshace todo
        self.assertEqual(Credencial.objects.count(), 0)

    def test_rut_invalido(self):
        self.entrar("ana", "clave-ana-123")
        r = self.crear(empresa_rut="12345678-9")
        self.assertEqual(r.status_code, 400)
        self.assertIn("empresa_rut", r.data)

    def test_monto_negativo(self):
        self.entrar("ana", "clave-ana-123")
        r = self.crear(secciones=[{"codigo": 18, "lineas": [{"texto": "x", "monto": -5}]}])
        self.assertEqual(r.status_code, 400)


class ImportarTarifarioTests(APITestCase):
    def test_importa_y_actualiza(self):
        servicios = [
            {"codigo": 10, "nombre": "Plan 1", "categoria": "CONTABILIDAD", "precio_neto": 60000, "precio_texto": None},
            {"codigo": 40, "nombre": "Constitución", "categoria": "LEGAL", "precio_neto": None, "precio_texto": "UF 3"},
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(servicios, f)
        call_command("importar_tarifario", f.name, verbosity=0)
        call_command("importar_tarifario", f.name, verbosity=0)
        self.assertEqual(Servicio.objects.count(), 2)
        self.assertTrue(Servicio.objects.get(codigo=10).es_plan_mensual)
        self.assertEqual(Servicio.objects.get(codigo=40).precio_texto, "UF 3")


import base64
import shutil
from unittest import mock

from django.core import mail

from .models import EnvioPropuesta

PDF_PRUEBA = base64.b64encode(b"%PDF-1.4\n%prueba\n").decode()
MEDIA_PRUEBA = tempfile.mkdtemp()


@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=9001, MEDIA_ROOT=MEDIA_PRUEBA)
class EnvioPorCorreoTests(BasePropuestas):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBA, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.ana.email = "ana@mcli.cl"
        self.ana.first_name = "Ana"
        self.ana.save()

    def enviar(self, propuesta_id, pdf=PDF_PRUEBA):
        datos = {"pdf_base64": pdf} if pdf is not None else {}
        return self.client.post(f"/api/empresas/{self.mcli.pk}/propuestas/{propuesta_id}/enviar/", datos, format="json")

    def test_envia_con_pdf_adjunto_y_copia_al_vendedor(self):
        self.entrar("ana", "clave-ana-123")
        propuesta_id = self.crear().data["id"]
        r = self.enviar(propuesta_id)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["estado"], "enviado")
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["carolina@ejemplo.cl"])
        self.assertEqual(correo.cc, ["ana@mcli.cl"])
        self.assertEqual(correo.reply_to, ["ana@mcli.cl"])
        self.assertIn("9001-11", correo.subject)
        self.assertEqual(correo.attachments[0][0], "Propuesta_9001-11.pdf")
        self.assertTrue(Propuesta.objects.get(pk=propuesta_id).pdf)

    def test_reenviar_usa_el_pdf_guardado(self):
        self.entrar("ana", "clave-ana-123")
        propuesta_id = self.crear().data["id"]
        self.enviar(propuesta_id)
        r = self.enviar(propuesta_id, pdf=None)
        self.assertEqual(r.data["estado"], "enviado")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(EnvioPropuesta.objects.filter(propuesta_id=propuesta_id).count(), 2)

    def test_archivo_que_no_es_pdf(self):
        self.entrar("ana", "clave-ana-123")
        propuesta_id = self.crear().data["id"]
        r = self.enviar(propuesta_id, pdf=base64.b64encode(b"MZ ejecutable").decode())
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_error_del_servidor_de_correo_queda_registrado(self):
        self.entrar("ana", "clave-ana-123")
        propuesta_id = self.crear().data["id"]
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("Conexión rechazada")):
            r = self.enviar(propuesta_id)
        self.assertEqual(r.data["estado"], "error")
        envio = EnvioPropuesta.objects.get()
        self.assertIn("Conexión rechazada", envio.error)

    def test_otro_vendedor_no_puede_enviar_una_propuesta_ajena(self):
        self.entrar("ana", "clave-ana-123")
        propuesta_id = self.crear().data["id"]
        self.entrar("beto", "clave-beto-123")
        self.assertEqual(self.enviar(propuesta_id).status_code, 404)


class TarifarioTests(BasePropuestas):
    """Mantención del tarifario desde el panel web."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.rafael = Usuario.objects.create_user("rafael", password="clave-rafael-123")
        # Rol global (empresa=None): el tarifario es uno solo para todas las empresas.
        otorgar_rol(admin=cls.raiz, usuario=cls.rafael, rol=Group.objects.get(name="Administrador"))
        cls.admin_local = Usuario.objects.create_user("local", password="clave-local-123")
        otorgar_rol(admin=cls.raiz, usuario=cls.admin_local, rol=Group.objects.get(name="Administrador"), empresa=cls.mcli)

    def test_lista_incluye_inactivos_y_filtra(self):
        self.entrar("rafael", "clave-rafael-123")
        r = self.client.get("/api/tarifario/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([s["codigo"] for s in r.data], [11, 12, 18, 30])
        self.assertEqual([s["codigo"] for s in self.client.get("/api/tarifario/?q=plan").data], [11, 12])
        self.assertEqual([s["codigo"] for s in self.client.get("/api/tarifario/?q=18").data], [18])
        self.assertEqual([s["codigo"] for s in self.client.get("/api/tarifario/?activo=false").data], [30])

    def test_editar_precio(self):
        self.entrar("rafael", "clave-rafael-123")
        r = self.client.patch("/api/tarifario/11/", {"precio_neto": 85000}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Servicio.objects.get(codigo=11).precio_neto, 85000)

    def test_desactivar_lo_saca_de_la_app(self):
        self.entrar("rafael", "clave-rafael-123")
        self.client.patch("/api/tarifario/12/", {"activo": False}, format="json")
        codigos = [s["codigo"] for s in self.client.get("/api/servicios/").data]
        self.assertNotIn(12, codigos)

    def test_el_codigo_no_se_puede_cambiar(self):
        self.entrar("rafael", "clave-rafael-123")
        r = self.client.patch("/api/tarifario/11/", {"codigo": 99}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Servicio.objects.filter(codigo=11).exists())

    def test_crear_exige_algun_precio(self):
        self.entrar("rafael", "clave-rafael-123")
        r = self.client.post("/api/tarifario/", {"codigo": 40, "nombre": "Asesoría"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/tarifario/", {"codigo": 40, "nombre": "Asesoría", "precio_texto": "UF 3"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)

    def test_no_se_puede_dejar_sin_precio(self):
        self.entrar("rafael", "clave-rafael-123")
        r = self.client.patch("/api/tarifario/11/", {"precio_neto": None}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_no_se_puede_borrar(self):
        self.entrar("rafael", "clave-rafael-123")
        # Ningún permiso habilita DELETE: se rechaza antes de llegar a la vista.
        self.assertEqual(self.client.delete("/api/tarifario/11/").status_code, 403)
        self.assertTrue(Servicio.objects.filter(codigo=11).exists())

    def test_vendedor_no_tiene_acceso(self):
        self.entrar("ana", "clave-ana-123")
        self.assertEqual(self.client.get("/api/tarifario/").status_code, 403)
        self.assertEqual(self.client.patch("/api/tarifario/11/", {"precio_neto": 1}, format="json").status_code, 403)

    def test_administrador_de_una_sola_empresa_no_edita_el_tarifario(self):
        self.entrar("local", "clave-local-123")
        self.assertEqual(self.client.patch("/api/tarifario/11/", {"precio_neto": 1}, format="json").status_code, 403)

    def test_yo_informa_los_permisos_globales(self):
        self.entrar("rafael", "clave-rafael-123")
        self.assertIn("propuestas.change_servicio", self.client.get("/api/yo/").data["permisos_globales"])
        self.entrar("ana", "clave-ana-123")
        self.assertEqual(self.client.get("/api/yo/").data["permisos_globales"], [])

@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class ResumenTests(BasePropuestas):
    """Totales del mes actual y del anterior, para la página de Inicio del panel."""

    URL = "/api/empresas/{}/propuestas/resumen/"

    def crear_en(self, fecha, **cambios):
        """Crea una propuesta y le cambia la fecha (creada_en se llena sola al crear)."""
        r = self.crear(**cambios)
        Propuesta.objects.filter(pk=r.data["id"]).update(creada_en=fecha)

    def setUp(self):
        super().setUp()
        ahora = timezone.localtime()
        inicio_mes = ahora.replace(day=1, hour=12, minute=0, second=0, microsecond=0)
        self.este_mes = inicio_mes
        self.mes_anterior = inicio_mes - timedelta(days=5)
        self.hace_dos_meses = inicio_mes - timedelta(days=40)

    def test_totales_por_mes(self):
        self.entrar("ana", "clave-ana-123")
        self.crear_en(self.este_mes)                                                        # 950.000
        self.crear_en(self.este_mes, empresa_rut="11.111.111-1", empresa_razon_social="B")  # 950.000
        self.crear_en(self.mes_anterior, empresa_rut="22.222.222-2", empresa_razon_social="C")
        self.crear_en(self.hace_dos_meses, empresa_rut="33.333.333-3", empresa_razon_social="D")

        datos = self.client.get(self.URL.format(self.mcli.pk)).data
        self.assertEqual(datos["mes_actual"], {"cantidad": 2, "neto": 1900000})
        self.assertEqual(datos["mes_anterior"], {"cantidad": 1, "neto": 950000})

    def test_sin_propuestas_entrega_ceros(self):
        self.entrar("ana", "clave-ana-123")
        datos = self.client.get(self.URL.format(self.mcli.pk)).data
        self.assertEqual(datos["mes_actual"], {"cantidad": 0, "neto": 0})
        self.assertEqual(datos["mes_anterior"], {"cantidad": 0, "neto": 0})

    def test_el_vendedor_solo_suma_las_suyas_y_la_jefatura_todas(self):
        self.entrar("ana", "clave-ana-123")
        self.crear_en(self.este_mes)
        self.entrar("beto", "clave-beto-123")
        self.crear_en(self.este_mes, empresa_rut="11.111.111-1", empresa_razon_social="B")

        self.assertEqual(self.client.get(self.URL.format(self.mcli.pk)).data["mes_actual"]["cantidad"], 1)
        self.entrar("jefa", "clave-jefa-123")
        self.assertEqual(self.client.get(self.URL.format(self.mcli.pk)).data["mes_actual"]["cantidad"], 2)

    def test_sin_sesion_no_hay_acceso(self):
        self.assertEqual(self.client.get(self.URL.format(self.mcli.pk)).status_code, 401)
