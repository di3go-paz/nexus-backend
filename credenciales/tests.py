from cryptography.fernet import Fernet
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.test import TestCase, override_settings

from clientes.models import Cliente, Empresa, EmpresaCliente
from usuarios.models import Usuario
from usuarios.servicios import otorgar_rol

from . import cifrado, servicios
from .models import AccesoCredencial, Credencial

LLAVE_A = Fernet.generate_key().decode()
LLAVE_B = Fernet.generate_key().decode()


def limpiar_cache():
    cifrado._cifrador.cache_clear()


@override_settings(CREDENCIALES_LLAVES=LLAVE_A)
class CredencialesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa_a = Empresa.objects.create(rut="76.086.428-5", razon_social="Empresa A")
        cls.empresa_b = Empresa.objects.create(rut="77875917-9", razon_social="Empresa B")
        cls.titular = Cliente.objects.create(rut="12.345.678-5", tipo_persona="natural", nombre="Juan Pérez")
        EmpresaCliente.objects.create(empresa=cls.empresa_a, cliente=cls.titular)

        cls.raiz = Usuario.objects.create_superuser("raiz", "raiz@ejemplo.cl", "x")
        cls.analista = Usuario.objects.create_user("ana", password="x")
        cls.ejecutivo = Usuario.objects.create_user("beto", password="x")

        rol_analista = Group.objects.create(name="Analista de prueba")
        rol_analista.permissions.set(Permission.objects.filter(
            codename__in=["change_credencial", "revelar_credencial"]
        ))
        rol_ejecutivo = Group.objects.create(name="Ejecutivo de prueba")
        rol_ejecutivo.permissions.set(Permission.objects.filter(codename="change_credencial"))

        otorgar_rol(admin=cls.raiz, usuario=cls.analista, rol=rol_analista, empresa=cls.empresa_a)
        otorgar_rol(admin=cls.raiz, usuario=cls.ejecutivo, rol=rol_ejecutivo, empresa=cls.empresa_a)

    def setUp(self):
        limpiar_cache()
        self.addCleanup(limpiar_cache)

    def guardar(self, secreto="Clave.Secreta-2026"):
        return servicios.guardar(
            usuario=self.analista, empresa=self.empresa_a, titular=self.titular,
            plataforma=Credencial.Plataforma.SII, secreto=secreto,
        )

    def test_el_secreto_no_se_guarda_en_texto_plano(self):
        credencial = self.guardar()
        credencial.refresh_from_db()
        self.assertNotIn("Clave.Secreta-2026", credencial.secreto_cifrado)

    def test_revelar_devuelve_el_secreto_y_deja_registro(self):
        credencial = self.guardar()
        secreto = servicios.revelar(
            usuario=self.analista, empresa=self.empresa_a, credencial=credencial, motivo="Declaración IVA"
        )
        self.assertEqual(secreto, "Clave.Secreta-2026")
        acceso = AccesoCredencial.objects.get(accion=AccesoCredencial.Accion.REVELAR)
        self.assertEqual(acceso.usuario, self.analista)
        self.assertEqual(acceso.motivo, "Declaración IVA")

    def test_guardar_otra_vez_reemplaza_y_registra(self):
        self.guardar("primera")
        credencial = self.guardar("segunda")
        self.assertEqual(Credencial.objects.count(), 1)
        self.assertEqual(
            servicios.revelar(usuario=self.analista, empresa=self.empresa_a, credencial=credencial, motivo="x"),
            "segunda",
        )
        self.assertEqual(AccesoCredencial.objects.filter(accion=AccesoCredencial.Accion.GUARDAR).count(), 2)

    def test_sin_permiso_de_revelar_no_ve_el_secreto(self):
        credencial = self.guardar()
        with self.assertRaises(PermissionDenied):
            servicios.revelar(usuario=self.ejecutivo, empresa=self.empresa_a, credencial=credencial, motivo="x")
        self.assertFalse(AccesoCredencial.objects.filter(accion=AccesoCredencial.Accion.REVELAR).exists())

    def test_no_se_accede_desde_una_empresa_sin_relacion_con_el_titular(self):
        credencial = self.guardar()
        with self.assertRaises(PermissionDenied):
            servicios.revelar(usuario=self.raiz, empresa=self.empresa_b, credencial=credencial, motivo="x")

    def test_revelar_exige_motivo(self):
        credencial = self.guardar()
        with self.assertRaises(ValidationError):
            servicios.revelar(usuario=self.analista, empresa=self.empresa_a, credencial=credencial, motivo="  ")

    def test_otra_llave_no_puede_descifrar(self):
        credencial = self.guardar()
        with override_settings(CREDENCIALES_LLAVES=LLAVE_B):
            limpiar_cache()
            with self.assertRaises(ImproperlyConfigured):
                cifrado.descifrar(credencial.secreto_cifrado)

    def test_rotar_llaves(self):
        credencial = self.guardar()
        with override_settings(CREDENCIALES_LLAVES=f"{LLAVE_B},{LLAVE_A}"):
            limpiar_cache()
            # Con la llave nueva primero, lo antiguo se sigue leyendo...
            self.assertEqual(cifrado.descifrar(credencial.secreto_cifrado), "Clave.Secreta-2026")
            # ...y se puede volver a cifrar con la nueva.
            nuevo = cifrado.recifrar(credencial.secreto_cifrado)
        with override_settings(CREDENCIALES_LLAVES=LLAVE_B):
            limpiar_cache()
            self.assertEqual(cifrado.descifrar(nuevo), "Clave.Secreta-2026")

    @override_settings(CREDENCIALES_LLAVES="")
    def test_sin_llave_configurada_falla_con_un_mensaje_claro(self):
        limpiar_cache()
        with self.assertRaises(ImproperlyConfigured):
            cifrado.cifrar("algo")
