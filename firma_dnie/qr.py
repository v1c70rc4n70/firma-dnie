"""Lee códigos QR y dice si llevan a una web oficial. Nunca abre ni consulta el enlace."""
import struct
from urllib.parse import urlsplit

import zxingcpp

from .catalogo import OFICIALES


def analizar(texto):
    """{texto, dominio, oficial}. Oficial = https, sin usuario ni puerto raros, y dominio de la lista."""
    dato = {"texto": texto[:2000], "dominio": None, "oficial": False}
    # Los navegadores ignoran espacios y tratan «\\» como «/»: con eso se puede fingir otro dominio.
    if any(c.isspace() or c == "\\" or not c.isprintable() for c in texto):
        return dato
    try:
        url = urlsplit(texto)
        puerto, dominio = url.port, url.hostname
    except ValueError:
        return dato
    if url.scheme not in ("http", "https") or not dominio:
        return dato
    dato["dominio"] = dominio
    dato["oficial"] = (
        url.scheme == "https" and "@" not in url.netloc and puerto in (None, 443) and dominio.isascii()
        and any(dominio == o or dominio.endswith("." + o) for o in OFICIALES)
    )
    return dato


def leer(cuerpo):
    """`cuerpo`: ancho y alto (uint16 big-endian) y los píxeles en gris, un byte cada uno."""
    if len(cuerpo) < 5:
        raise ValueError("imagen vacía")
    ancho, alto = struct.unpack(">HH", cuerpo[:4])
    if not ancho or not alto or ancho * alto != len(cuerpo) - 4:
        raise ValueError("tamaño de imagen incorrecto")
    imagen = memoryview(cuerpo)[4:].cast("B", (alto, ancho))
    return [analizar(c.text) for c in zxingcpp.read_barcodes(imagen, formats=zxingcpp.BarcodeFormat.QRCode)]
