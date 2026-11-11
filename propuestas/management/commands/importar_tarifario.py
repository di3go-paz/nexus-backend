import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from propuestas.models import Servicio


class Command(BaseCommand):
    help = "Carga o actualiza el tarifario desde un JSON (lista de servicios). Se puede ejecutar varias veces."

    def add_arguments(self, parser):
        parser.add_argument("archivo", help="Ruta del JSON exportado desde la app")
        parser.add_argument(
            "--planes", default="10,11,12",
            help="Códigos de los planes de contabilidad mensual, separados por coma (por defecto 10,11,12)",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            with open(options["archivo"], encoding="utf-8") as f:
                servicios = json.load(f)
        except (OSError, ValueError) as error:
            raise CommandError(f"No se pudo leer el archivo: {error}")

        planes = {int(c) for c in options["planes"].split(",") if c.strip()}
        creados = actualizados = 0
        for s in servicios:
            _, creado = Servicio.objects.update_or_create(
                codigo=s["codigo"],
                defaults={
                    "nombre": s["nombre"],
                    "descripcion": s.get("descripcion") or "",
                    "categoria": s.get("categoria") or "",
                    "precio_neto": s.get("precio_neto"),
                    "precio_texto": s.get("precio_texto") or "",
                    "es_plan_mensual": s["codigo"] in planes,
                },
            )
            creados += creado
            actualizados += not creado
        if options["verbosity"] > 0:
            self.stdout.write(self.style.SUCCESS(f"Tarifario: {creados} servicios creados, {actualizados} actualizados."))
