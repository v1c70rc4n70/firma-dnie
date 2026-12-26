"""Segundo candado: huella o cara del equipo (WebAuthn) además del PIN, nunca en su lugar.

La huella no sale del sensor. Aquí solo se guarda una clave pública, y cada firma exige que el
sensor firme un reto de un solo uso ligado a ese documento.
"""
import base64
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from .tarjeta import ErrorFirma

CADUCA = 120  # segundos para poner el dedo


def _archivo():
    if sys.platform == "win32":
        base = Path(os.environ["APPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "firma-dnie" / "biometria.json"


def _b64(texto):
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def credencial():
    """{id, clave} si está activada, None si no. Si el archivo está roto se bloquea: nunca se da por desactivada."""
    try:
        texto = _archivo().read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as e:
        raise _rota() from e
    try:
        datos = json.loads(texto)
        _clave(datos["clave"])
        return {"id": str(datos["id"]), "clave": datos["clave"]}
    except (ValueError, KeyError, TypeError) as e:
        raise _rota() from e


def _rota():
    return ErrorFirma("biometria_rota", f"No puedo leer la protección con huella. Si no la recuperas, borra {_archivo()} y actívala de nuevo.")


def _clave(texto):
    clave = serialization.load_der_public_key(_b64(texto))
    if isinstance(clave, ec.EllipticCurvePublicKey) or isinstance(clave, rsa.RSAPublicKey) and clave.key_size >= 2048:
        return clave
    raise ValueError("tipo de clave no admitido")


class Retos:
    """Un reto vivo cada vez, de un solo uso y válido solo para el propósito con que se pidió."""

    def __init__(self, origen):
        self.origen, self._vivo = origen, None

    def crear(self, para):
        reto = secrets.token_bytes(32)
        self._vivo = (reto, para, time.monotonic())
        return base64.urlsafe_b64encode(reto).rstrip(b"=").decode()

    def comprobar(self, prueba, clave, para):
        vivo, self._vivo = self._vivo, None
        try:
            reto, para_que, cuando = vivo
            cliente, autenticador, firma = (_b64(prueba[c]) for c in ("cliente", "autenticador", "firma"))
            datos = json.loads(cliente)
            valido = (
                secrets.compare_digest(para_que, para)
                and time.monotonic() - cuando <= CADUCA
                and datos["type"] == "webauthn.get"
                and secrets.compare_digest(_b64(datos["challenge"]), reto)
                and datos["origin"] == self.origen
                and datos.get("crossOrigin") is not True
                and autenticador[:32] == hashlib.sha256(b"localhost").digest()
                and autenticador[32] & 0b101 == 0b101  # persona presente y verificada (huella, cara o PIN del equipo)
            )
            if not valido:
                raise ValueError
            publica, firmado = _clave(clave), autenticador + hashlib.sha256(cliente).digest()
            if isinstance(publica, rsa.RSAPublicKey):
                publica.verify(firma, firmado, padding.PKCS1v15(), hashes.SHA256())
            else:
                publica.verify(firma, firmado, ec.ECDSA(hashes.SHA256()))
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, InvalidSignature) as e:
            raise ErrorFirma("biometria", "No he podido confirmar tu huella o cara. No se ha hecho nada; repítelo.") from e


def exigir(retos, prueba, para):
    """No hace nada si la protección está desactivada."""
    if activa := credencial():
        retos.comprobar(prueba, activa["clave"], para)


def activar(retos, ident, clave, prueba):
    if credencial():
        raise ErrorFirma("biometria", "La protección ya está activada.")
    if not (isinstance(ident, str) and 0 < len(ident) <= 2000 and isinstance(clave, str)):
        raise ErrorFirma("peticion", "Petición mal formada.")
    retos.comprobar(prueba, clave, "activar")  # solo se guarda una clave que ya ha funcionado
    archivo = _archivo()
    archivo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporal = archivo.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)
    with open(os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({"id": ident, "clave": clave}, f)
    os.replace(temporal, archivo)


def desactivar(retos, prueba):
    exigir(retos, prueba, "desactivar")
    _archivo().unlink(missing_ok=True)
