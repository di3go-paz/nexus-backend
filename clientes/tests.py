from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.forms import modelform_factory
from django.test import TestCase

from .models import Cliente, Empresa, EmpresaCliente
from .rut import normalizar_rut


class NormalizarRutTests(TestCase):
    def test_ruts_validos_quedan_normalizados(self):
        casos = {
            "12.345.678-5": "12345678-5",
            "11111111-1": "11111111-1",
            "10000013-k": "10000013-K",
            "10.000.004-0": "10000004-0",
            " 12 345 678 5 ": "12345678-5",
        }
        for entrada, esperado in casos.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(normalizar_rut(entrada), esperado)

    def test_ruts_invalidos_se_rechazan(self):
        for entrada in ["77875917-10", "12345678-9", "abc", "", "5"]:
            with self.subTest(entrada=entrada):
                with self.assertRaises(ValidationError):
                    normalizar_rut(entrada)


class RelacionEmpresaClienteTests(TestCase):
    def setUp(self):
        self.mcli = Empresa.objects.create(rut="76.086.428-5", razon_social="Empresa A")
        self.otra = Empresa.objects.create(rut="77875917-9", razon_social="Empresa B")
        self.cliente = Cliente.objects.create(
            rut="12.345.678-5", tipo_persona=Cliente.TipoPersona.NATURAL, nombre="Juan Pérez"
        )

    def test_rut_se_guarda_normalizado(self):
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.rut, "12345678-5")

    def test_mismo_rut_con_otro_formato_es_duplicado(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cliente.objects.create(
                    rut="12345678-5", tipo_persona=Cliente.TipoPersona.NATURAL, nombre="Duplicado"
                )

    def test_un_cliente_puede_estar_en_varias_empresas(self):
        EmpresaCliente.objects.create(empresa=self.mcli, cliente=self.cliente)
        EmpresaCliente.objects.create(
            empresa=self.otra, cliente=self.cliente, estado=EmpresaCliente.Estado.ACTIVO
        )
        self.assertEqual(self.cliente.empresas.count(), 2)
        self.assertEqual(self.mcli.clientes.count(), 1)

    def test_no_se_repite_la_relacion_con_la_misma_empresa(self):
        EmpresaCliente.objects.create(empresa=self.mcli, cliente=self.cliente)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EmpresaCliente.objects.create(empresa=self.mcli, cliente=self.cliente)

    def test_no_se_puede_borrar_un_cliente_con_relaciones(self):
        EmpresaCliente.objects.create(empresa=self.mcli, cliente=self.cliente)
        with self.assertRaises(ProtectedError):
            self.cliente.delete()


class FormularioClienteTests(TestCase):
    """Simula lo que hace el admin: validar con un formulario antes de guardar."""

    def test_formulario_detecta_duplicado_con_otro_formato(self):
        Cliente.objects.create(rut="12345678-5", tipo_persona="natural", nombre="Juan")
        Formulario = modelform_factory(Cliente, fields=["rut", "tipo_persona", "nombre"])
        form = Formulario(data={"rut": "12.345.678-5", "tipo_persona": "natural", "nombre": "Otro"})
        self.assertFalse(form.is_valid())
        self.assertIn("rut", form.errors)

    def test_formulario_rechaza_rut_invalido_con_un_solo_mensaje(self):
        Formulario = modelform_factory(Cliente, fields=["rut", "tipo_persona", "nombre"])
        form = Formulario(data={"rut": "12345678-9", "tipo_persona": "natural", "nombre": "X"})
        self.assertFalse(form.is_valid())
        self.assertEqual(len(form.errors["rut"]), 1)