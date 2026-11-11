from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase

from clientes.models import Empresa

from .models import AsignacionRol, Usuario
from .servicios import otorgar_rol, revocar_asignacion


class RolesPorEmpresaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sembrar_roles", verbosity=0)
        cls.empresa_a = Empresa.objects.create(rut="76.086.428-5", razon_social="Empresa A")
        cls.empresa_b = Empresa.objects.create(rut="77875917-9", razon_social="Empresa B")
        cls.ejecutivo = Group.objects.get(name="Ejecutivo comercial")
        cls.analista = Group.objects.get(name="Analista contable")
        cls.rol_admin = Group.objects.get(name="Administrador")

        cls.raiz = Usuario.objects.create_superuser("raiz", "raiz@ejemplo.cl", "x")
        cls.ana = Usuario.objects.create_user("ana", password="x")
        cls.beto = Usuario.objects.create_user("beto", password="x")

    def usuario_fresco(self, usuario):
        # Django guarda en caché los permisos del objeto usuario;
        # en cada petición real el usuario se carga de nuevo.
        return Usuario.objects.get(pk=usuario.pk)

    def test_rol_en_una_empresa_no_aplica_en_otra(self):
        otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)
        ana = self.usuario_fresco(self.ana)
        self.assertTrue(ana.has_perm("clientes.add_cliente", self.empresa_a))
        self.assertFalse(ana.has_perm("clientes.add_cliente", self.empresa_b))
        self.assertFalse(ana.has_perm("clientes.add_cliente"))

    def test_rol_global_aplica_en_todas(self):
        otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.analista, empresa=None)
        ana = self.usuario_fresco(self.ana)
        self.assertTrue(ana.has_perm("clientes.view_cliente", self.empresa_a))
        self.assertTrue(ana.has_perm("clientes.view_cliente", self.empresa_b))
        self.assertTrue(ana.has_perm("clientes.view_cliente"))

    def test_revocar_quita_el_permiso_y_conserva_el_historial(self):
        asignacion = otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)
        revocar_asignacion(admin=self.raiz, asignacion=asignacion)
        ana = self.usuario_fresco(self.ana)
        self.assertFalse(ana.has_perm("clientes.add_cliente", self.empresa_a))
        self.assertEqual(AsignacionRol.objects.filter(usuario=self.ana).count(), 1)
        asignacion.refresh_from_db()
        self.assertEqual(asignacion.revocado_por, self.raiz)

    def test_otorgar_dos_veces_no_duplica(self):
        primera = otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)
        segunda = otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)
        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(AsignacionRol.objects.vigentes().count(), 1)

    def test_usuario_desactivado_no_tiene_permisos(self):
        otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.analista, empresa=None)
        self.ana.is_active = False
        self.ana.save()
        ana = self.usuario_fresco(self.ana)
        self.assertFalse(ana.has_perm("clientes.view_cliente", self.empresa_a))

    def test_sin_permiso_no_se_puede_otorgar(self):
        with self.assertRaises(PermissionDenied):
            otorgar_rol(admin=self.beto, usuario=self.ana, rol=self.rol_admin, empresa=None)

    def test_administrador_de_una_empresa_solo_otorga_en_esa(self):
        otorgar_rol(admin=self.raiz, usuario=self.beto, rol=self.rol_admin, empresa=self.empresa_a)
        beto = self.usuario_fresco(self.beto)
        otorgar_rol(admin=beto, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)
        with self.assertRaises(PermissionDenied):
            otorgar_rol(admin=beto, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_b)
        with self.assertRaises(PermissionDenied):
            otorgar_rol(admin=beto, usuario=self.ana, rol=self.ejecutivo, empresa=None)

    def test_no_se_otorgan_roles_a_usuario_desactivado(self):
        self.ana.is_active = False
        self.ana.save()
        with self.assertRaises(ValidationError):
            otorgar_rol(admin=self.raiz, usuario=self.ana, rol=self.ejecutivo, empresa=self.empresa_a)

    def test_sembrar_roles_es_idempotente(self):
        call_command("sembrar_roles", verbosity=0)
        self.assertEqual(Group.objects.count(), 4)
        self.assertEqual(Group.objects.get(name="Analista contable").permissions.count(), 8)


class AdminAsignacionTests(TestCase):
    def test_superusuario_otorga_y_revoca_desde_el_admin(self):
        call_command("sembrar_roles", verbosity=0)
        raiz = Usuario.objects.create_superuser("raiz", "raiz@ejemplo.cl", "x")
        ana = Usuario.objects.create_user("ana", password="x")
        rol = Group.objects.get(name="Analista contable")
        self.client.force_login(raiz)

        url = "/admin/usuarios/asignacionrol/add/"
        datos = {"usuario": ana.pk, "rol": rol.pk, "empresa": ""}
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)  # repetir no duplica
        self.assertEqual(AsignacionRol.objects.vigentes().count(), 1)

        asignacion = AsignacionRol.objects.get()
        self.client.post(
            "/admin/usuarios/asignacionrol/",
            {"action": "revocar", "_selected_action": [asignacion.pk]},
        )
        asignacion.refresh_from_db()
        self.assertFalse(asignacion.vigente)
