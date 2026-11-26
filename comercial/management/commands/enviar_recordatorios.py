"""Correo diario a cada ejecutivo con los clientes que tiene que contactar hoy o que se le atrasaron.

Se programa en el cron del hosting, de lunes a viernes temprano:
    15 8 * * 1-5  cd ~/nexus_app && ~/virtualenv/nexus_app/3.13/bin/python manage.py enviar_recordatorios
"""

from collections import defaultdict

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from clientes.models import Empresa
from comercial.servicios import por_contactar


def _fecha(d):
    return d.strftime("%d-%m-%Y")


class Command(BaseCommand):
    help = "Envía a cada ejecutivo el listado de clientes por contactar (hoy y atrasados)."

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Muestra los correos sin enviarlos.")

    def handle(self, *args, simular=False, **options):
        hoy = timezone.localdate()
        panel = getattr(settings, "PANEL_URL", "").rstrip("/")
        enviados = 0

        for empresa in Empresa.objects.filter(activa=True):
            por_ejecutivo = defaultdict(list)
            for oportunidad in por_contactar(empresa, hoy).filter(ejecutivo__is_active=True):
                por_ejecutivo[oportunidad.ejecutivo].append(oportunidad)

            for ejecutivo, oportunidades in por_ejecutivo.items():
                if not ejecutivo.email:
                    self.stderr.write(f"{ejecutivo.username} no tiene correo: se omite.")
                    continue
                atrasadas = [o for o in oportunidades if o.proximo_contacto < hoy]
                lineas = [f"Hola {ejecutivo.first_name or ejecutivo.username},", ""]
                lineas.append(f"Tienes {len(oportunidades)} cliente(s) por contactar en {empresa}:")
                lineas.append("")
                for o in oportunidades:
                    cuando = "HOY" if o.proximo_contacto == hoy else f"atrasado desde el {_fecha(o.proximo_contacto)}"
                    telefono = f" · {o.cliente.telefono}" if o.cliente.telefono else ""
                    lineas.append(f"- {o.cliente.nombre} ({cuando}){telefono}")
                    if panel:
                        lineas.append(f"  {panel}/oportunidades/{o.pk}")
                lineas += ["", "Al registrar el contacto en la bitácora puedes agendar el siguiente.", "",
                           "Este es un aviso automático de Nexus."]
                asunto = f"Clientes por contactar hoy ({len(oportunidades)})"
                if atrasadas:
                    asunto += f" · {len(atrasadas)} atrasado(s)"

                if simular:
                    self.stdout.write(f"--- Para: {ejecutivo.email}\nAsunto: {asunto}\n" + "\n".join(lineas))
                else:
                    send_mail(asunto, "\n".join(lineas), None, [ejecutivo.email])
                enviados += 1

        if options["verbosity"] > 0:
            accion = "simulados" if simular else "enviados"
            self.stdout.write(self.style.SUCCESS(f"{enviados} recordatorio(s) {accion}."))
