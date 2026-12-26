import base64
import hashlib
import json
import sys

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from conftest import PIN, hacer_pdf
from firma_dnie import biometria, documento
from firma_dnie.tarjeta import ErrorFirma
from test_panel import ajustes, panel, pedir  # noqa: F401

ORIGEN = "http://localhost:1"


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Sensor:
    """Hace de Windows Hello."""

    def __init__(self, clave=None):
        self.privada = clave or ec.generate_private_key(ec.SECP256R1())
        self.clave = b64(self.privada.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))

    def firmar(self, reto, origen=ORIGEN, tipo="webauthn.get", marcas=5, sitio=b"localhost"):
        cliente = json.dumps({"type": tipo, "challenge": reto, "origin": origen}).encode()
        aut = hashlib.sha256(sitio).digest() + bytes([marcas]) + bytes(4)
        datos = aut + hashlib.sha256(cliente).digest()
        alg = (padding.PKCS1v15(), hashes.SHA256()) if isinstance(self.privada, rsa.RSAPrivateKey) else (ec.ECDSA(hashes.SHA256()),)
        return {"cliente": b64(cliente), "autenticador": b64(aut), "firma": b64(self.privada.sign(datos, *alg))}


@pytest.fixture
def retos():
    return biometria.Retos(ORIGEN)


def activar(retos, sensor):
    biometria.activar(retos, "id", sensor.clave, sensor.firmar(retos.crear("activar"), retos.origen))


@pytest.mark.parametrize("clave", [None, rsa.generate_private_key(public_exponent=65537, key_size=2048)])
def test_activar_usar_y_desactivar(retos, clave):
    s = Sensor(clave)
    biometria.exigir(retos, None, "firmar x")  # desactivada: no pide nada
    activar(retos, s)
    biometria.exigir(retos, s.firmar(retos.crear("firmar x")), "firmar x")
    with pytest.raises(ErrorFirma):
        biometria.exigir(retos, None, "firmar x")
    with pytest.raises(ErrorFirma):
        biometria.desactivar(retos, None)
    with pytest.raises(ErrorFirma):  # no se puede cambiar por otro sensor sin quitar antes el primero
        activar(retos, Sensor())
    biometria.desactivar(retos, s.firmar(retos.crear("desactivar")))
    assert biometria.credencial() is None


@pytest.mark.parametrize("cambio", [
    {"origen": "http://localhost:2"}, {"origen": "https://malo.example"}, {"tipo": "webauthn.create"},
    {"marcas": 1}, {"marcas": 4}, {"marcas": 0}, {"sitio": b"malo.example"},
])
def test_pruebas_falsas(retos, cambio):
    s = Sensor()
    activar(retos, s)
    with pytest.raises(ErrorFirma):
        biometria.exigir(retos, s.firmar(retos.crear("x"), **cambio), "x")


def test_un_solo_uso_otro_documento_otro_sensor_y_caducidad(retos, monkeypatch):
    s = Sensor()
    activar(retos, s)
    prueba = s.firmar(retos.crear("firmar a"))
    biometria.exigir(retos, prueba, "firmar a")
    for mala, para in ((prueba, "firmar a"), (s.firmar(retos.crear("firmar a")), "firmar b"), (Sensor().firmar(retos.crear("firmar a")), "firmar a"),
                       ({}, "firmar a"), ("x", "firmar a"), ({"cliente": 1}, "firmar a")):
        with pytest.raises(ErrorFirma):
            biometria.exigir(retos, mala, para)
    vieja = s.firmar(retos.crear("firmar a"))
    monkeypatch.setattr(biometria, "CADUCA", -1)
    with pytest.raises(ErrorFirma):
        biometria.exigir(retos, vieja, "firmar a")


def test_archivo_roto_bloquea_en_vez_de_desactivar(retos):
    activar(retos, Sensor())
    archivo = biometria._archivo()
    if sys.platform != "win32":
        assert archivo.stat().st_mode & 0o077 == 0
    for roto in ("", "{}", '{"id": "x", "clave": "AAAA"}'):
        archivo.write_text(roto)
        with pytest.raises(ErrorFirma):
            biometria.exigir(retos, None, "x")


def test_el_panel_no_firma_sin_huella(panel, dni):  # noqa: F811
    s, pdf = Sensor(), hacer_pdf()
    activar(panel.retos, s)
    huella = json.loads(pedir(panel, "POST", "/api/documento", pdf)[2])["huella"]

    def firmar(prueba):
        return pedir(panel, "POST", "/api/firmar", json.dumps({"huella": huella, "tarjeta": dni, "pin": PIN, "biometria": prueba}))
    codigo, _, r = firmar(None)
    assert codigo == 409 and json.loads(r)["codigo"] == "biometria"
    r = pedir(panel, "POST", "/api/pin", json.dumps({"tarjeta": dni, "pin": PIN, "nuevo": "Nuevo#918273", "biometria": None}))
    assert json.loads(r[2])["codigo"] == "biometria"
    reto = json.loads(pedir(panel, "POST", "/api/biometria/reto", json.dumps({"para": f"firmar {huella}"}))[2])["reto"]
    codigo, _, firmado = firmar(s.firmar(reto, panel.retos.origen))
    assert codigo == 200 and documento.comprobar(firmado)[0]["es_dnie"]
