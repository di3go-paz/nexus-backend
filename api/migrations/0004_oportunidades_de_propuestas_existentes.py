"""Las propuestas creadas antes del embudo comercial quedan ligadas a una oportunidad.

Por cliente y empresa se crea una oportunidad en etapa Cotizado, con fecha de
contacto y de cotización igual a la de su primera propuesta.
"""
from django.db import migrations


def crear_oportunidades(apps, schema_editor):
    Propuesta = apps.get_model("propuestas", "Propuesta")
    Oportunidad = apps.get_model("comercial", "Oportunidad")

    pendientes = Propuesta.objects.filter(oportunidad__isnull=True).order_by("creada_en")
    por_cliente = {}
    for propuesta in pendientes:
        clave = (propuesta.empresa_id, propuesta.cliente_id)
        if clave not in por_cliente:
            por_cliente[clave] = Oportunidad.objects.create(
                empresa_id=propuesta.empresa_id,
                cliente_id=propuesta.cliente_id,
                ejecutivo_id=propuesta.vendedor_id,
                contactado_en=propuesta.creada_en,
                cotizado_en=propuesta.creada_en,
            )
        propuesta.oportunidad = por_cliente[clave]
        propuesta.save(update_fields=["oportunidad"])


class Migration(migrations.Migration):
    dependencies = [
        ("propuestas", "0003_propuesta_oportunidad"),
        ("comercial", "0001_initial"),
    ]

    operations = [migrations.RunPython(crear_oportunidades, migrations.RunPython.noop)]