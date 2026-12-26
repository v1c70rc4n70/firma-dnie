import re
import struct
from pathlib import Path

import pytest
import zxingcpp

from firma_dnie import qr

WEB = Path(qr.__file__).parent / "web"


def imagen(texto):
    m = memoryview(zxingcpp.create_barcode(texto, zxingcpp.BarcodeFormat.QRCode).to_image(scale=4))
    alto, ancho = m.shape[:2]
    return struct.pack(">HH", ancho, alto) + m.tobytes()


def test_lee_qr():
    [q] = qr.leer(imagen("https://sede.agenciatributaria.gob.es/cotejo?csv=ABC"))
    assert q["oficial"] and q["dominio"] == "sede.agenciatributaria.gob.es"
    assert qr.leer(struct.pack(">HH", 50, 50) + b"\xff" * 2500) == []


@pytest.mark.parametrize("mala", [b"", b"\0\1\0\1", struct.pack(">HH", 9, 9) + b"x", struct.pack(">HH", 0, 0) + b"x"])
def test_imagen_mala(mala):
    with pytest.raises(ValueError):
        qr.leer(mala)


@pytest.mark.parametrize("trampa", [
    "http://sede.dgt.gob.es/", "https://dgt-gob.es/", "https://sede.dgt.gob.es.multas.com/", "https://sede.dgt.gob.es@malo.com/",
    "https://malo.com/sede.dgt.gob.es", "https://migob.es/", "https://sede.dgt.gob.es:8443/", "https://sede.dgt.gób.es/",
    "https://malo.com\\.gob.es/", "https://malo.com\t.gob.es/", "javascript:alert(1)//.gob.es", "//sede.dgt.gob.es/", "https://[::1", "hola", "",
])
def test_enlaces_trampa_no_son_oficiales(trampa):
    assert not qr.analizar(trampa)["oficial"]


def test_todos_los_enlaces_del_panel_son_oficiales():
    enlaces = re.findall(r'<a href="([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8"))
    assert len(enlaces) > 30
    assert [e for e in enlaces if not qr.analizar(e)["oficial"]] == []
