from datetime import timedelta

from django.utils import timezone
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APITestCase

from clientes.models import Cliente, Empresa, EmpresaCliente
from usuarios.models import AsignacionRol, Usuario
from usuarios.servicios import otorgar_rol


class BaseAPITest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sembrar_roles", verbosity=0)
        cls.empresa_a = Empresa.objects.create(rut="76.086.428-5", razon_social="Empresa A")
        cls.empresa_b = Empresa.objects.create(rut="77875917-9", razon_social="Empresa B")
        cls.raiz = Usuario.objects.create_superuser("raiz", "raiz@ejemplo.cl", "clave-raiz-123")
        cls.ejecutivo = Usuario.objects.create_user("ana", password="clave-ana-123", first_name="Ana")
        cls.analista = Usuario.objects.create_user("beto", password="clave-beto-123")
        otorgar_rol(admin=cls.raiz, usuario=cls.ejecutivo,
                    rol=Group.objects.get(name="Ejecutivo comercial"), empresa=cls.empresa_a)
        otorgar_rol(admin=cls.raiz, usuario=cls.analista,
                    rol=Group.objects.get(name="Analista contable"), empresa=cls.empresa_a)

        cls.juan = Cliente.objects.create(rut="12.345.678-5", tipo_persona="natural", nombre="Juan Pérez")
        EmpresaCliente.objects.create(empresa=cls.empresa_a, cliente=cls.juan)
        cls.maria = Cliente.objects.create(rut="11111111-1", tipo_persona="natural", nombre="María Soto")
        EmpresaCliente.objects.create(empresa=cls.empresa_b, cliente=cls.maria)

    def setUp(self):
        cache.clear()  # el límite de intentos de login se guarda en caché

    def login(self, usuario, clave):
        respuesta = self.client.post("/api/auth/token/", {"username": usuario, "password": clave})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {respuesta.data['access']}")
        return respuesta.data

    def url_clientes(self, empresa, cliente=None):
        base = f"/api/empresas/{empresa.pk}/clientes/"
        return f"{base}{cliente.pk}/" if cliente else base


class AutenticacionTests(BaseAPITest):
    def test_sin_token_no_hay_acceso(self):
        self.assertEqual(self.client.get("/api/yo/").status_code, 401)

    def test_clave_incorrecta(self):
        r = self.client.post("/api/auth/token/", {"username": "ana", "password": "mala"})
        self.assertEqual(r.status_code, 401)

    def test_yo_muestra_solo_las_empresas_del_usuario(self):
        self.login("ana", "clave-ana-123")
        datos = self.client.get("/api/yo/").data
        self.assertEqual(datos["usuario"], "ana")
        self.assertEqual([e["id"] for e in datos["empresas"]], [self.empresa_a.pk])
        self.assertIn("clientes.add_cliente", datos["empresas"][0]["permisos"])

    def test_usuario_desactivado_pierde_el_acceso_con_su_token(self):
        self.login("ana", "clave-ana-123")
        self.ejecutivo.is_active = False
        self.ejecutivo.save()
        self.assertEqual(self.client.get("/api/yo/").status_code, 401)
        self.ejecutivo.is_active = True
        self.ejecutivo.save()

    def test_logout_invalida_el_token_de_renovacion(self):
        tokens = self.login("ana", "clave-ana-123")
        self.assertEqual(self.client.post("/api/auth/logout/", {"refresh": tokens["refresh"]}).status_code, 200)
        r = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]})
        self.assertEqual(r.status_code, 401)

    def test_limite_de_intentos_de_login(self):
        for _ in range(10):
            self.client.post("/api/auth/token/", {"username": "ana", "password": "mala"})
        r = self.client.post("/api/auth/token/", {"username": "ana", "password": "clave-ana-123"})
        self.assertEqual(r.status_code, 429)


class ClientesAPITests(BaseAPITest):
    def test_lista_solo_los_clientes_de_la_empresa(self):
        self.login("ana", "clave-ana-123")
        r = self.client.get(self.url_clientes(self.empresa_a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c["nombre"] for c in r.data["results"]], ["Juan Pérez"])

    def test_sin_rol_en_la_empresa_no_ve_sus_clientes(self):
        self.login("ana", "clave-ana-123")
        self.assertEqual(self.client.get(self.url_clientes(self.empresa_b)).status_code, 403)

    def test_busqueda_por_rut_con_puntos(self):
        self.login("ana", "clave-ana-123")
        r = self.client.get(self.url_clientes(self.empresa_a), {"q": "12.345"})
        self.assertEqual(len(r.data["results"]), 1)

    def test_crear_cliente_nuevo(self):
        self.login("ana", "clave-ana-123")
        r = self.client.post(self.url_clientes(self.empresa_a), {
            "rut": "10.000.013-k", "tipo_persona": "juridica", "nombre": "Comercial Norte SpA",
        })
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["rut"], "10000013-K")
        self.assertEqual(r.data["estado"], "prospecto")
        self.assertEqual(r.data["ejecutivo"], "Ana (ana)")

    def test_crear_con_rut_de_otra_empresa_reutiliza_el_cliente(self):
        self.login("ana", "clave-ana-123")
        r = self.client.post(self.url_clientes(self.empresa_a), {
            "rut": "11.111.111-1", "tipo_persona": "natural", "nombre": "Otro nombre",
        })
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["cliente_id"], self.maria.pk)
        self.assertEqual(r.data["nombre"], "María Soto")  # no se sobrescriben sus datos
        self.assertEqual(Cliente.objects.filter(rut="11111111-1").count(), 1)

    def test_no_se_duplica_en_la_misma_empresa(self):
        self.login("ana", "clave-ana-123")
        r = self.client.post(self.url_clientes(self.empresa_a), {
            "rut": "12345678-5", "tipo_persona": "natural", "nombre": "Juan",
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn("rut", r.data)

    def test_rut_invalido(self):
        self.login("ana", "clave-ana-123")
        r = self.client.post(self.url_clientes(self.empresa_a), {
            "rut": "12345678-9", "tipo_persona": "natural", "nombre": "X",
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn("dígito verificador", str(r.data["rut"]))

    def test_analista_no_puede_crear(self):
        self.login("beto", "clave-beto-123")
        r = self.client.post(self.url_clientes(self.empresa_a), {
            "rut": "10000004-0", "tipo_persona": "natural", "nombre": "X",
        })
        self.assertEqual(r.status_code, 403)

    def test_editar_datos_del_cliente(self):
        self.login("ana", "clave-ana-123")
        r = self.client.patch(self.url_clientes(self.empresa_a, self.juan), {"telefono": "+56 9 1234 5678"})
        self.assertEqual(r.status_code, 200, r.data)
        self.juan.refresh_from_db()
        self.assertEqual(self.juan.telefono, "+56 9 1234 5678")

    def test_el_rut_no_se_puede_cambiar(self):
        self.login("ana", "clave-ana-123")
        r = self.client.patch(self.url_clientes(self.empresa_a, self.juan), {"rut": "11111111-1"})
        self.assertEqual(r.status_code, 400)

    def test_cambiar_estado_requiere_permiso(self):
        self.login("ana", "clave-ana-123")  # el ejecutivo no tiene change_empresacliente
        r = self.client.patch(self.url_clientes(self.empresa_a, self.juan), {"estado": "activo"})
        self.assertEqual(r.status_code, 403)

    def test_no_se_accede_a_un_cliente_de_otra_empresa_por_su_id(self):
        self.login("raiz", "clave-raiz-123")
        r = self.client.get(self.url_clientes(self.empresa_a, self.maria))
        self.assertEqual(r.status_code, 404)


class UsuariosAPITests(BaseAPITest):
    """Administración de usuarios y roles desde el panel."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.rol_admin = Group.objects.get(name="Administrador")
        cls.rol_ejecutivo = Group.objects.get(name="Ejecutivo comercial")
        cls.jefa = Usuario.objects.create_user("carla", password="clave-carla-123")
        otorgar_rol(admin=cls.raiz, usuario=cls.jefa, rol=cls.rol_admin, empresa=cls.empresa_a)
        # Dani trabaja en A y en B: Carla (admin solo de A) no puede editar sus datos.
        cls.dani = Usuario.objects.create_user("dani", password="clave-dani-123")
        otorgar_rol(admin=cls.raiz, usuario=cls.dani, rol=cls.rol_ejecutivo, empresa=cls.empresa_a)
        otorgar_rol(admin=cls.raiz, usuario=cls.dani, rol=cls.rol_ejecutivo, empresa=cls.empresa_b)

    def url(self, resto=""):
        return f"/api/empresas/{self.empresa_a.pk}/usuarios/{resto}"

    def test_ejecutivo_no_administra_usuarios(self):
        self.login("ana", "clave-ana-123")
        self.assertEqual(self.client.get(self.url()).status_code, 403)

    def test_admin_lista_solo_usuarios_con_rol_en_la_empresa(self):
        self.login("carla", "clave-carla-123")
        nombres = [u["usuario"] for u in self.client.get(self.url()).data["results"]]
        self.assertEqual(sorted(nombres), ["ana", "beto", "carla", "dani"])
        roles_dani = next(u for u in self.client.get(self.url()).data["results"] if u["usuario"] == "dani")["roles"]
        self.assertEqual(len(roles_dani), 1)  # solo el de esta empresa

    def test_admin_de_otra_empresa_no_entra(self):
        self.login("carla", "clave-carla-123")
        r = self.client.get(f"/api/empresas/{self.empresa_b.pk}/usuarios/")
        self.assertEqual(r.status_code, 403)

    def test_crear_usuario_con_rol(self):
        self.login("carla", "clave-carla-123")
        r = self.client.post(self.url(), {
            "usuario": "eva", "nombre": "Eva", "apellido": "Rojas", "correo": "eva@mcli.cl",
            "clave": "una-clave-larga-2026", "rol_id": self.rol_ejecutivo.pk,
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["roles"][0]["rol"], "Ejecutivo comercial")
        self.login("eva", "una-clave-larga-2026")

    def test_crear_usuario_rechaza_clave_debil_y_nombre_repetido(self):
        self.login("carla", "clave-carla-123")
        r = self.client.post(self.url(), {"usuario": "ANA", "nombre": "X", "clave": "123",
                                          "rol_id": self.rol_ejecutivo.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("usuario", r.data)
        self.assertEqual(Usuario.objects.filter(username__iexact="ana").count(), 1)

    def test_desactivar_usuario_de_la_empresa(self):
        self.login("carla", "clave-carla-123")
        r = self.client.patch(self.url(f"{self.ejecutivo.pk}/"), {"activo": False}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.ejecutivo.refresh_from_db()
        self.assertFalse(self.ejecutivo.is_active)

    def test_admin_de_una_empresa_no_edita_a_quien_trabaja_en_otras(self):
        self.login("carla", "clave-carla-123")
        r = self.client.patch(self.url(f"{self.dani.pk}/"), {"activo": False}, format="json")
        self.assertEqual(r.status_code, 403)
        r = self.client.post(self.url(f"{self.dani.pk}/clave/"), {"clave": "otra-clave-larga-2026"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_no_puede_desactivarse_a_si_mismo(self):
        self.login("carla", "clave-carla-123")
        r = self.client.patch(self.url(f"{self.jefa.pk}/"), {"activo": False}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_cambiar_clave(self):
        self.login("carla", "clave-carla-123")
        r = self.client.post(self.url(f"{self.ejecutivo.pk}/clave/"), {"clave": "nueva-clave-ana-2026"}, format="json")
        self.assertEqual(r.status_code, 204)
        self.client.credentials()
        self.login("ana", "nueva-clave-ana-2026")

    def test_otorgar_y_revocar_rol(self):
        self.login("carla", "clave-carla-123")
        r = self.client.post(self.url(f"{self.analista.pk}/roles/"), {"rol_id": self.rol_ejecutivo.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        r = self.client.post(f"/api/empresas/{self.empresa_a.pk}/asignaciones/{r.data['id']}/revocar/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(r.data["vigente"])
        historial = self.client.get(self.url(f"{self.analista.pk}/")).data["historial"]
        self.assertEqual(len(historial), 2)  # el de analista (vigente) y el revocado

    def test_admin_de_empresa_no_otorga_roles_globales(self):
        self.login("carla", "clave-carla-123")
        r = self.client.post(self.url(f"{self.analista.pk}/roles/"),
                             {"rol_id": self.rol_admin.pk, "global": True}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_no_revoca_sus_propios_roles(self):
        self.login("carla", "clave-carla-123")
        propia = AsignacionRol.objects.get(usuario=self.jefa)
        r = self.client.post(f"/api/empresas/{self.empresa_a.pk}/asignaciones/{propia.pk}/revocar/")
        self.assertEqual(r.status_code, 403)

    def test_no_revoca_asignaciones_de_otra_empresa(self):
        self.login("carla", "clave-carla-123")
        ajena = AsignacionRol.objects.get(usuario=self.dani, empresa=self.empresa_b)
        r = self.client.post(f"/api/empresas/{self.empresa_a.pk}/asignaciones/{ajena.pk}/revocar/")
        self.assertEqual(r.status_code, 404)

    def test_superusuario_edita_a_cualquiera(self):
        self.login("raiz", "clave-raiz-123")
        r = self.client.patch(self.url(f"{self.dani.pk}/"), {"nombre": "Daniela"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["nombre"], "Daniela")


class FichaClienteTests(BaseAPITest):
    """Ficha completa: datos FIBC, giros, contactos, socios, ventas y bitácora."""

    def url(self, resto="", cliente=None, empresa=None):
        cliente = cliente or self.juan
        empresa = empresa or self.empresa_a
        return f"/api/empresas/{empresa.pk}/clientes/{cliente.pk}/{resto}"

    def test_datos_fibc_y_numero_de_cliente(self):
        self.login("ana", "clave-ana-123")
        r = self.client.patch(self.url(), {"numero_cliente": "2/100", "comuna": "Copiapó",
                                           "nombre_fantasia": "AtacamaRiskZero"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["numero_cliente"], r.data["comuna"]), ("2/100", "Copiapó"))
        lista = self.client.get(f"/api/empresas/{self.empresa_a.pk}/clientes/?q=2/100").data["results"]
        self.assertEqual([c["cliente_id"] for c in lista], [self.juan.pk])

    def test_numero_de_cliente_no_se_repite_en_la_empresa(self):
        otro = Cliente.objects.create(rut="22222222-2", tipo_persona="natural", nombre="Otro")
        EmpresaCliente.objects.create(empresa=self.empresa_a, cliente=otro, numero_cliente="7")
        self.login("ana", "clave-ana-123")
        r = self.client.patch(self.url(), {"numero_cliente": "7"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(self.url(), {"numero_cliente": ""}, format="json")  # vacío no choca
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data["numero_cliente"])

    def test_giros_con_un_solo_principal(self):
        self.login("ana", "clave-ana-123")
        a = self.client.post(self.url("giros/"), {"codigo_sii": "620200", "descripcion": "Consultoría informática",
                                                  "principal": True}, format="json")
        self.assertEqual(a.status_code, 201, a.data)
        self.client.post(self.url("giros/"), {"codigo_sii": "631100", "descripcion": "Procesamiento de datos",
                                              "principal": True}, format="json")
        giros = self.client.get(self.url("giros/")).data
        self.assertEqual([g["principal"] for g in giros], [True, False])
        self.assertEqual(giros[0]["codigo_sii"], "631100")
        r = self.client.post(self.url("giros/"), {"codigo_sii": "abc", "descripcion": "x"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_contactos_socios_y_ventas(self):
        self.login("ana", "clave-ana-123")
        r = self.client.post(self.url("contactos/"), {"tipo": "representante", "nombre": "Claudia Villalobos",
                                                      "rut": "12.444.740-2", "fecha_nacimiento": "1973-10-25"},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["rut"], "12444740-2")
        r = self.client.post(self.url("contactos/"), {"tipo": "comercial", "nombre": "X", "rut": "12.444.740-3"},
                             format="json")
        self.assertEqual(r.status_code, 400)  # dígito verificador malo
        r = self.client.post(self.url("socios/"), {"nombre": "Luis Ramírez", "porcentaje": "150"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url("socios/"), {"nombre": "Luis Ramírez", "porcentaje": "50", "rol": "gestor"},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client.post(self.url("ventas/"), {"anio": 2025, "monto_miles": 85000},
                                          format="json").status_code, 201)
        r = self.client.post(self.url("ventas/"), {"anio": 2025, "monto_miles": 1}, format="json")
        self.assertEqual(r.status_code, 400)
        ficha = self.client.get(self.url("ficha/")).data
        self.assertEqual((len(ficha["contactos"]), len(ficha["socios"]), len(ficha["ventas"])), (1, 1, 1))
        self.assertTrue(ficha["puede_editar"])
        self.assertNotIn("credenciales", ficha)  # el ejecutivo no ve qué claves hay

    def test_editar_y_borrar_un_contacto(self):
        self.login("ana", "clave-ana-123")
        c = self.client.post(self.url("contactos/"), {"tipo": "finanzas", "nombre": "Ana"}, format="json").data
        r = self.client.patch(self.url(f"contactos/{c['id']}/"), {"cargo": "Contadora"}, format="json")
        self.assertEqual(r.data["cargo"], "Contadora")
        self.assertEqual(self.client.delete(self.url(f"contactos/{c['id']}/")).status_code, 204)

    def test_analista_ve_la_ficha_anota_y_ve_las_claves_guardadas(self):
        self.login("beto", "clave-beto-123")
        self.assertEqual(self.client.get(self.url("ficha/")).status_code, 200)
        r = self.client.post(self.url("notas/"), {"texto": "Revisé la carpeta tributaria."}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("credenciales", self.client.get(self.url("ficha/")).data)  # el analista sí

    def test_cliente_de_otra_empresa_no_se_ve(self):
        self.login("ana", "clave-ana-123")
        self.assertEqual(self.client.get(self.url("ficha/", cliente=self.maria)).status_code, 404)
        self.assertEqual(self.client.post(self.url("giros/", cliente=self.maria),
                                          {"descripcion": "x"}, format="json").status_code, 404)

    def test_ejecutivo_sin_permiso_de_otra_empresa(self):
        self.login("ana", "clave-ana-123")
        r = self.client.get(self.url("ficha/", cliente=self.maria, empresa=self.empresa_b))
        self.assertEqual(r.status_code, 403)


class BloqueoPorIntentosTests(BaseAPITest):
    def intentar(self, clave, usuario="ana"):
        return self.client.post("/api/auth/token/", {"username": usuario, "password": clave})

    def test_cinco_fallos_bloquean_aunque_despues_la_clave_sea_correcta(self):
        for _ in range(5):
            self.assertEqual(self.intentar("mala").status_code, 401)
        cache.clear()  # que no salte el límite por minuto: aquí se prueba el bloqueo
        r = self.intentar("clave-ana-123")
        self.assertEqual(r.status_code, 401)
        self.assertIn("bloquea", r.data["detail"])
        self.ejecutivo.refresh_from_db()
        self.assertTrue(self.ejecutivo.bloqueado)

    def test_el_bloqueo_vence(self):
        Usuario.objects.filter(pk=self.ejecutivo.pk).update(
            bloqueado_hasta=timezone.now() - timedelta(minutes=1)
        )
        self.assertEqual(self.intentar("clave-ana-123").status_code, 200)

    def test_un_ingreso_correcto_reinicia_el_conteo(self):
        for _ in range(4):
            self.intentar("mala")
        self.assertEqual(self.intentar("clave-ana-123").status_code, 200)
        self.ejecutivo.refresh_from_db()
        self.assertEqual(self.ejecutivo.intentos_fallidos, 0)

    def test_usuario_inexistente_responde_igual(self):
        r = self.intentar("mala", usuario="no-existe")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.data["detail"], self.intentar("mala").data["detail"])

    def test_admin_ve_el_bloqueo_y_desbloquea(self):
        Usuario.objects.filter(pk=self.ejecutivo.pk).update(bloqueado_hasta=timezone.now() + timedelta(minutes=10))
        self.login("raiz", "clave-raiz-123")
        url = f"/api/empresas/{self.empresa_a.pk}/usuarios/{self.ejecutivo.pk}/"
        self.assertIsNotNone(self.client.get(url).data["bloqueado_hasta"])
        self.assertEqual(self.client.post(url + "desbloquear/").status_code, 204)
        self.assertIsNone(self.client.get(url).data["bloqueado_hasta"])
        self.client.credentials()
        self.login("ana", "clave-ana-123")
