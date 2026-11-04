from django.core.exceptions import ValidationError


def normalizar_rut(rut: str) -> str:

    limpio = str(rut).replace(".", "").replace("-", "").replace(" ", "").upper()
    if len(limpio) < 2 or not limpio[:-1].isdigit():
        raise ValidationError(f"«{rut}» no tiene formato de RUT.")

    cuerpo, dv = limpio[:-1], limpio[-1]
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = factor + 1 if factor < 7 else 2

    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else "K" if resto == 10 else str(resto)
    if dv != esperado:
        raise ValidationError(f"El RUT «{rut}» no es válido: el dígito verificador debería ser {esperado}.")

    return f"{int(cuerpo)}-{dv}"


def validar_rut(valor: str) -> None:
    normalizar_rut(valor)