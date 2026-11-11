import json
import tempfile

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


@override_settings(CREDENCIALES_LLAVES=LLAVE, PROPUESTAS_NUMERO_INICIAL=268)
class PropuestasTests(APITestCase):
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
