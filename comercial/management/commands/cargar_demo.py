"""Carga datos ficticios para probar el panel en local.

    python manage.py cargar_demo

Crea vendedores, clientes, oportunidades en todas las etapas (últimos 6 meses),
bitácora, próximos contactos (atrasados, de hoy y futuros), propuestas y metas.
Solo funciona con DEBUG=True: nunca en el hosting.
"""

import random
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clientes.models import Cliente, Contacto, Empresa, EmpresaCliente, Giro, Socio, VentaAnual
from comercial.models import MetaMensual, Oportunidad, Seguimiento
from propuestas.models import Propuesta, PropuestaServicio, Servicio
from usuarios.models import AsignacionRol, Usuario

CLAVE = "demo-nexus-2026"

EQUIPO = [
    # usuario, nombre, apellido, rol
    ("mvaldes", "Marcela", "Valdés", "Jefatura comercial"),
    ("jvega", "Javiera", "Vega", "Ejecutivo comercial"),
    ("rsoto", "Rodrigo", "Soto", "Ejecutivo comercial"),
    ("cmunoz", "Camila", "Muñoz", "Ejecutivo comercial"),
    ("pcortes", "Pedro", "Cortés", "Analista contable"),
]

RUBROS = ["Transportes", "Comercial", "Constructora", "Inversiones", "Servicios", "Agrícola", "Inmobiliaria",
          "Distribuidora", "Minera", "Ferretería", "Panadería", "Turismo", "Consultora", "Importadora"]
LUGARES = ["Elqui", "Los Andes", "Coquimbo", "Pacífico", "del Norte", "La Serena", "Limarí", "Atacama",
           "Andacollo", "Vicuña", "Tongoy", "Ovalle", "Choapa", "Las Compañías"]
SOCIEDAD = ["SpA", "Ltda.", "SpA", "E.I.R.L.", "S.A."]
PERSONAS = ["Juan Pérez", "María González", "Luis Rojas", "Carolina Díaz", "Andrés Fuentes", "Paula Araya",
            "Felipe Castillo", "Daniela Morales", "Jorge Tapia", "Valentina Contreras"]

NOTAS = [
    "Llamada inicial: lleva la contabilidad con un contador independiente y quiere cambiar.",
    "Pidió la propuesta por correo, la revisa con su socio.",
    "Consultó por remuneraciones: tiene 6 trabajadores.",
    "No contestó, se deja mensaje por WhatsApp.",
    "Reunión en su oficina: interesado en plan mensual con facturación.",
    "Dice que el precio está alto; se ofrece revisar el plan.",
    "Pide volver a llamar después del cierre de mes.",
    "Envió los datos de la empresa para la propuesta.",
]


def rut_con_dv(numero):
    suma, factor = 0, 2
    for d in reversed(str(numero)):
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1
    dv = 11 - suma % 11
    return f"{numero}-{'0' if dv == 11 else 'K' if dv == 10 else dv}"


class Command(BaseCommand):
    help = "Carga datos ficticios (solo en local, con DEBUG=True)."

    def add_arguments(self, parser):
        parser.add_argument("--clientes", type=int, default=60, help="Cuántos posibles clientes crear (60).")

    @transaction.atomic
    def handle(self, *args, clientes=60, **options):
        if not settings.DEBUG:
            raise CommandError("Solo se puede usar con DJANGO_DEBUG=True (en tu Mac), nunca en el hosting.")

        azar = random.Random(2026)  # siempre los mismos datos
        ahora = timezone.now()
        hoy = timezone.localdate()

        if not Servicio.objects.exists():
            call_command("importar_tarifario", "propuestas/datos/tarifario.json", verbosity=0)
        planes = list(Servicio.objects.filter(activo=True, es_plan_mensual=True, precio_neto__isnull=False))
        extras = list(Servicio.objects.filter(activo=True, es_plan_mensual=False, precio_neto__isnull=False))
        if not planes:
            raise CommandError("El tarifario no tiene planes mensuales con precio.")

        empresa = Empresa.objects.filter(activa=True).first() or Empresa.objects.create(
            rut="76.086.428-5", razon_social="Mi Contabilidad en Línea SpA", nombre_fantasia="Mi Contabilidad en Línea",
        )
        if Oportunidad.objects.filter(empresa=empresa, ejecutivo__username="jvega").exists():
            n = self.completar_fichas(empresa, azar)
            self.stdout.write(f"Los datos de prueba ya estaban cargados. Fichas completadas ahora: {n}.")
            return

        # --- Equipo
        raiz = Usuario.objects.filter(is_superuser=True).first()
        usuarios = {}
        for usuario, nombre, apellido, rol in EQUIPO:
            u, creado = Usuario.objects.get_or_create(
                username=usuario,
                defaults={"first_name": nombre, "last_name": apellido, "email": f"{usuario}@ejemplo.cl"},
            )
            if creado:
                u.set_password(CLAVE)
                u.save()
            grupo = Group.objects.get(name=rol)
            if not AsignacionRol.objects.vigentes().filter(usuario=u, rol=grupo, empresa=empresa).exists():
                AsignacionRol.objects.create(usuario=u, rol=grupo, empresa=empresa, otorgado_por=raiz or u)
            usuarios[usuario] = u
        vendedores = [usuarios["jvega"], usuarios["rsoto"], usuarios["cmunoz"]]

        # --- Clientes y oportunidades en los últimos 6 meses
        numero = max(
            Propuesta.objects.filter(empresa=empresa).order_by("-numero").values_list("numero", flat=True).first() or 0,
            getattr(settings, "PROPUESTAS_NUMERO_INICIAL", 1) - 1,
        )
        nombres_usados = set()
        conteo = {"oportunidades": 0, "propuestas": 0, "cerradas": 0}
        por_cotizar = []  # las propuestas se numeran después, en orden de fecha

        for i in range(clientes):
            while True:
                nombre = f"{azar.choice(RUBROS)} {azar.choice(LUGARES)} {azar.choice(SOCIEDAD)}"
                if nombre not in nombres_usados:
                    nombres_usados.add(nombre)
                    break
            rut = rut_con_dv(76_500_000 + i * 7919)
            cliente, _ = Cliente.objects.get_or_create(rut=rut, defaults={
                "tipo_persona": "juridica", "nombre": nombre,
                "telefono": f"+56 9 {azar.randint(5000, 9999)} {azar.randint(1000, 9999)}",
                "correo": f"contacto{i + 1}@ejemplo.cl",
            })
            vendedor = vendedores[i % len(vendedores)]
            relacion, _ = EmpresaCliente.objects.get_or_create(
                empresa=empresa, cliente=cliente, defaults={"ejecutivo": vendedor},
            )

            # Fecha de contacto: más contactos en los meses recientes
            dias_atras = int(azar.triangular(0, 180, 60))
            contactado = timezone.make_aware(datetime.combine(
                hoy - timedelta(days=dias_atras), time(azar.randint(9, 18), azar.choice([0, 15, 30, 45]))
            ))
            o = Oportunidad(empresa=empresa, cliente=cliente, ejecutivo=vendedor, contactado_en=contactado)

            # Avance por el embudo, sin fechas en el futuro
            def despues(desde, minimo, maximo):
                fecha = desde + timedelta(days=azar.randint(minimo, maximo), hours=azar.randint(0, 5))
                return fecha if fecha < ahora else None

            if azar.random() < 0.65:
                o.cotizado_en = despues(contactado, 1, 7)
            if o.cotizado_en and azar.random() < 0.7:
                o.negociado_en = despues(o.cotizado_en, 2, 12)
            if o.negociado_en and azar.random() < 0.65:
                o.cerrado_en = despues(o.negociado_en, 2, 15)

            if not o.cerrado_en:
                # Algunos atrasados, algunos para hoy, varios a futuro, algunos sin agendar
                o.proximo_contacto = azar.choice([
                    hoy - timedelta(days=azar.randint(1, 6)), hoy, hoy,
                    hoy + timedelta(days=azar.randint(1, 14)), hoy + timedelta(days=azar.randint(1, 14)), None,
                ])
            o.save()
            conteo["oportunidades"] += 1

            # Bitácora
            fechas = [contactado] + [f for f in (o.cotizado_en, o.negociado_en, o.cerrado_en) if f]
            for fecha in fechas:
                Seguimiento.objects.create(
                    oportunidad=o, fecha=fecha, medio=azar.choice(["llamada", "correo", "reunion", "whatsapp"]),
                    nota=azar.choice(NOTAS), usuario=vendedor,
                )

            if o.cotizado_en:
                por_cotizar.append((o, cliente, vendedor, i))

            if o.cerrado_en:
                relacion.estado = EmpresaCliente.Estado.ACTIVO
                relacion.save(update_fields=["estado"])
                conteo["cerradas"] += 1

        # --- Propuestas, numeradas en orden cronológico como en la realidad
        for o, cliente, vendedor, i in sorted(por_cotizar, key=lambda t: t[0].cotizado_en):
            numero += 1
            plan = azar.choice(planes)
            secciones = [{
                "codigo": plan.codigo, "titulo": plan.nombre, "nota": "",
                "lineas": [{"texto": "Valor mensual", "monto": plan.precio_neto}],
            }]
            elegidos = [plan]
            if extras and azar.random() < 0.4:
                extra = azar.choice(extras)
                elegidos.append(extra)
                secciones.append({
                    "codigo": extra.codigo, "titulo": extra.nombre, "nota": "",
                    "lineas": [{"texto": "Pago único", "monto": extra.precio_neto}],
                })
            p = Propuesta.objects.create(
                empresa=empresa, cliente=cliente, vendedor=vendedor, numero=numero,
                servicio_principal=plan, oportunidad=o,
                contacto_nombre=azar.choice(PERSONAS), contacto_rut=rut_con_dv(12_000_000 + i * 31),
                contacto_telefono=cliente.telefono, contacto_correo=cliente.correo,
                contenido={"secciones": secciones, "nota_general": ""},
                neto=sum(s.precio_neto for s in elegidos),
            )
            Propuesta.objects.filter(pk=p.pk).update(creada_en=o.cotizado_en)  # auto_now_add la pisa
            for s in elegidos:
                PropuestaServicio.objects.create(propuesta=p, servicio=s, monto_neto=s.precio_neto)
            conteo["propuestas"] += 1

        # --- Metas: este mes y los 2 anteriores
        mes = hoy.replace(day=1)
        for _ in range(3):
            for v in vendedores:
                MetaMensual.objects.update_or_create(
                    empresa=empresa, ejecutivo=v, mes=mes,
                    defaults={"cierres": azar.randint(2, 5), "definida_por": usuarios["mvaldes"]},
                )
            mes = (mes - timedelta(days=1)).replace(day=1)

        self.completar_fichas(empresa, azar)
        self.stdout.write(self.style.SUCCESS(
            f"Listo en «{empresa}»: {conteo['oportunidades']} oportunidades, {conteo['propuestas']} propuestas, "
            f"{conteo['cerradas']} cerradas, metas de 3 meses."
        ))
        self.stdout.write(
            f"Usuarios (clave: {CLAVE}): mvaldes (jefatura), jvega, rsoto, cmunoz (vendedores), pcortes (analista)."
        )

    def completar_fichas(self, empresa, azar):
        """Datos de ficha FIBC para los clientes de prueba que aún no tienen giros."""
        giros = [("620200", "Actividades de consultoría informática"), ("692000", "Actividades de contabilidad"),
                 ("493200", "Transporte de carga por carretera"), ("410010", "Construcción de edificios"),
                 ("471100", "Venta al por menor en comercios no especializados"), ("011110", "Cultivo de trigo"),
                 ("681011", "Alquiler de bienes inmuebles amoblados")]
        comunas = ["La Serena", "Coquimbo", "Ovalle", "Vicuña", "Copiapó", "Andacollo"]
        completadas = 0
        relaciones = (EmpresaCliente.objects.filter(empresa=empresa, ejecutivo__username__in=["jvega", "rsoto", "cmunoz"])
                      .select_related("cliente").order_by("cliente__rut"))
        for n, rel in enumerate(relaciones, start=1):
            c = rel.cliente
            if c.giros.exists():
                continue
            comuna = azar.choice(comunas)
            c.direccion = f"{azar.choice(['Av. del Mar', 'Balmaceda', 'Prat', 'Cordovez', 'Los Carrera'])} {azar.randint(100, 3999)}"
            c.comuna, c.ciudad, c.pais = comuna, comuna, "Chile"
            c.nombre_fantasia = c.nombre.split(" ")[0] + " " + c.nombre.split(" ")[1]
            c.descripcion_negocio = "Empresa familiar de la región, con ventas principalmente a otras empresas."
            c.save()
            if rel.estado == EmpresaCliente.Estado.ACTIVO and not rel.numero_cliente:
                rel.numero_cliente = str(n)
                rel.captado_por = rel.ejecutivo.get_full_name() if rel.ejecutivo else ""
                rel.save(update_fields=["numero_cliente", "captado_por"])
            for j, (codigo, texto) in enumerate(azar.sample(giros, azar.randint(1, 3))):
                Giro.objects.create(cliente=c, codigo_sii=codigo, descripcion=texto, principal=j == 0)
            representante = azar.choice(PERSONAS)
            Contacto.objects.create(cliente=c, tipo="representante", nombre=representante, cargo="Representante legal",
                                    rut=rut_con_dv(9_000_000 + n * 97), celular=c.telefono, correo=c.correo)
            if azar.random() < 0.5:
                Contacto.objects.create(cliente=c, tipo="finanzas", nombre=azar.choice(PERSONAS), cargo="Contador(a)",
                                        correo=f"finanzas{n}@ejemplo.cl")
            socio2 = azar.choice([p for p in PERSONAS if p != representante])
            Socio.objects.create(cliente=c, rut=rut_con_dv(9_000_000 + n * 97), nombre=representante,
                                 porcentaje=60, rol="gestor")
            Socio.objects.create(cliente=c, rut=rut_con_dv(10_000_000 + n * 89), nombre=socio2,
                                 porcentaje=40, rol="propietario")
            base = azar.randint(40, 900) * 1000
            for k, anio in enumerate(range(hoy_anio := timezone.localdate().year - 3, hoy_anio + 3)):
                VentaAnual.objects.create(cliente=c, anio=anio, monto_miles=int(base * (1 + 0.08 * k)))
            completadas += 1
        return completadas
