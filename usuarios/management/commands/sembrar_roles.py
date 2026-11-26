from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction

# Propuesta inicial. La matriz definitiva la valida Rafael.
ROLES = {
    "Administrador": [
        "usuarios.administrar_roles",
        "clientes.view_empresa", "clientes.add_empresa", "clientes.change_empresa",
        "clientes.view_cliente", "clientes.add_cliente", "clientes.change_cliente",
        "clientes.view_empresacliente", "clientes.add_empresacliente", "clientes.change_empresacliente",
        "credenciales.view_credencial", "credenciales.view_accesocredencial",
        "propuestas.view_propuesta", "propuestas.ver_todas_propuestas",
        "propuestas.view_servicio", "propuestas.add_servicio", "propuestas.change_servicio",
        "comercial.view_oportunidad", "comercial.add_oportunidad", "comercial.change_oportunidad",
        "comercial.ver_todas_oportunidades", "comercial.view_seguimiento", "comercial.add_seguimiento",
        "comercial.definir_metas",
    ],
    "Jefatura comercial": [
        "clientes.view_cliente", "clientes.add_cliente", "clientes.change_cliente",
        "clientes.view_empresacliente", "clientes.add_empresacliente", "clientes.change_empresacliente",
        "propuestas.add_propuesta", "propuestas.view_propuesta", "propuestas.ver_todas_propuestas",
        "comercial.view_oportunidad", "comercial.add_oportunidad", "comercial.change_oportunidad",
        "comercial.ver_todas_oportunidades", "comercial.view_seguimiento", "comercial.add_seguimiento",
        "comercial.definir_metas",
    ],
    "Ejecutivo comercial": [
        "clientes.view_cliente", "clientes.add_cliente", "clientes.change_cliente",
        "clientes.view_empresacliente", "clientes.add_empresacliente",
        "propuestas.add_propuesta", "propuestas.view_propuesta",
        "comercial.view_oportunidad", "comercial.add_oportunidad", "comercial.change_oportunidad",
        "comercial.view_seguimiento", "comercial.add_seguimiento",
    ],
    "Analista contable": [
        "clientes.view_cliente", "clientes.change_cliente",
        "clientes.view_empresacliente",
        "credenciales.view_credencial", "credenciales.change_credencial",
        "credenciales.revelar_credencial",
        "propuestas.view_propuesta", "propuestas.ver_todas_propuestas",
    ],
}


class Command(BaseCommand):
    help = "Crea o actualiza los roles iniciales y sus permisos. Se puede ejecutar varias veces."

    @transaction.atomic
    def handle(self, *args, **options):
        for nombre, codigos in ROLES.items():
            rol, creado = Group.objects.get_or_create(name=nombre)
            permisos = []
            for codigo in codigos:
                app, codename = codigo.split(".")
                try:
                    permisos.append(
                        Permission.objects.get(content_type__app_label=app, codename=codename)
                    )
                except Permission.DoesNotExist:
                    raise SystemExit(f"No existe el permiso {codigo}. ¿Corriste migrate?")
            rol.permissions.set(permisos)
            accion = "creado" if creado else "actualizado"
            if options["verbosity"] > 0:
                self.stdout.write(self.style.SUCCESS(f"Rol «{nombre}» {accion} con {len(permisos)} permisos."))
