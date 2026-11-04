from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@lru_cache(maxsize=1)
def _cifrador(llaves: str) -> MultiFernet:
    lista = [llave.strip() for llave in llaves.split(",") if llave.strip()]
    if not lista:
        raise ImproperlyConfigured(
            "Falta CREDENCIALES_LLAVES. Genera una llave con: "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    try:
        return MultiFernet([Fernet(llave) for llave in lista])
    except ValueError as error:
        raise ImproperlyConfigured(f"CREDENCIALES_LLAVES contiene una llave inválida: {error}")


def cifrador() -> MultiFernet:
    # La primera llave de la lista cifra; todas sirven para descifrar.
    return _cifrador(settings.CREDENCIALES_LLAVES)


def cifrar(texto: str) -> str:
    return cifrador().encrypt(texto.encode("utf-8")).decode("ascii")


def descifrar(token: str) -> str:
    try:
        return cifrador().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        raise ImproperlyConfigured(
            "No se pudo descifrar una credencial: la llave no coincide con la que se usó para cifrarla."
        )


def recifrar(token: str) -> str:
    """Vuelve a cifrar con la llave principal (para rotar llaves)."""
    return cifrador().rotate(token.encode("ascii")).decode("ascii")
