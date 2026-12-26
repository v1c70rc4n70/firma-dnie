"""DNIe simulado con SoftHSM2: una CA falsa y dos certificados, como la tarjeta real."""
import os
import subprocess
import tempfile
import types
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest
from asn1crypto import x509 as asn1x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

SOFTHSM = next((r for r in (
    os.environ.get("SOFTHSM2_LIB"),
    "/usr/lib/softhsm/libsofthsm2.so",
    "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
    "/usr/lib64/softhsm/libsofthsm2.so",
    "/opt/homebrew/lib/softhsm/libsofthsm2.so",
) if r and Path(r).exists()), None)
UTIL = os.environ.get("SOFTHSM2_UTIL", "softhsm2-util")
UTIL_LIB = os.environ.get("SOFTHSM2_UTIL_LIB", SOFTHSM)  # en Windows la utilidad es de 32 bits
if not SOFTHSM:
    pytest.exit("Falta SoftHSM2: sudo apt install softhsm2 (en Mac: brew install softhsm)", returncode=2)
PIN = "Abc12345!xyz"

# El módulo PKCS#11 lee la configuración una sola vez por proceso.
_dir = Path(tempfile.mkdtemp(prefix="firma-dnie-"))
(_dir / "tokens").mkdir()
(_dir / "softhsm2.conf").write_text(f"directories.tokendir = {_dir}/tokens\nobjectstore.backend = file\nlog.level = ERROR\n", encoding="utf-8")
os.environ["SOFTHSM2_CONF"] = str(_dir / "softhsm2.conf")
os.environ["FIRMA_DNIE_PKCS11"] = SOFTHSM

import pkcs11  # noqa: E402
from pkcs11 import Attribute  # noqa: E402
from pkcs11.util.ec import decode_ec_private_key  # noqa: E402
from pkcs11.util.rsa import decode_rsa_private_key  # noqa: E402
from pkcs11.util.x509 import decode_x509_certificate  # noqa: E402

from firma_dnie import documento, tarjeta  # noqa: E402

_AHORA = datetime.now(timezone.utc)


def emitir(nombre, emisor=None, ca=False, no_repudio=False, crl=None, caducado=False, curva=None):
    clave = ec.generate_private_key(curva) if curva else rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sujeto = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nombre)])
    cert_emisor, clave_emisor = emisor or (None, clave)
    uso = dict(digital_signature=not ca and not no_repudio, content_commitment=no_repudio, key_encipherment=False,
               data_encipherment=False, key_agreement=False, key_cert_sign=ca, crl_sign=ca, encipher_only=False, decipher_only=False)
    c = (
        x509.CertificateBuilder().subject_name(sujeto).issuer_name(cert_emisor.subject if emisor else sujeto)
        .public_key(clave.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(_AHORA - timedelta(days=30))
        .not_valid_after(_AHORA + timedelta(days=-1 if caducado else 365))
        .add_extension(x509.BasicConstraints(ca, None), True).add_extension(x509.KeyUsage(**uso), True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(clave.public_key()), False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(clave_emisor.public_key()), False)
    )
    if crl:
        c = c.add_extension(x509.CRLDistributionPoints([x509.DistributionPoint([x509.UniformResourceIdentifier(crl)], None, None, None)]), False)
    return c.sign(clave_emisor, hashes.SHA256()), clave


def der(cert):
    return cert.public_bytes(serialization.Encoding.DER)


def asn1(cert):
    return asn1x509.Certificate.load(der(cert))


def grabar(nombre, objetos, sin_clave=()):
    """Crea una tarjeta con [(id, cert, clave)] y las CA en `sin_clave`."""
    subprocess.run([UTIL, "--module", UTIL_LIB, "--init-token", "--free", "--label", nombre, "--pin", PIN, "--so-pin", "12345678"],
                   check=True, capture_output=True)
    lib = pkcs11.lib(SOFTHSM)
    lib.reinitialize()
    with lib.get_token(token_label=nombre).open(user_pin=PIN, rw=True) as s:
        for ident, cert, clave in objetos:
            pk = clave.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
            decodificar = decode_rsa_private_key if isinstance(clave, rsa.RSAPrivateKey) else decode_ec_private_key
            s.create_object({**decodificar(pk), Attribute.ID: ident, Attribute.TOKEN: True})
            s.create_object({**decode_x509_certificate(der(cert)), Attribute.ID: ident, Attribute.TOKEN: True})
        for n, ca in enumerate(sin_clave):
            s.create_object({**decode_x509_certificate(der(ca)), Attribute.ID: bytes([200 + n]), Attribute.TOKEN: True})


@pytest.fixture(scope="session")
def pki():
    raiz = emitir("AC RAIZ DE PRUEBA", ca=True)
    inter = emitir("AC DNIE DE PRUEBA", raiz, ca=True)
    firma = emitir("ESPAÑOLA ESPAÑOLA, CARMEN (FIRMA)", inter, no_repudio=True)
    acceso = emitir("ESPAÑOLA ESPAÑOLA, CARMEN (AUTENTICACIÓN)", inter)
    grabar("DNI PRUEBA", [(b"\x01", *acceso), (b"\x02", *firma)], [inter[0]])
    return types.SimpleNamespace(raiz=raiz, inter=inter, firma=firma, acceso=acceso)


@pytest.fixture
def confiar(pki, monkeypatch):
    monkeypatch.setattr(documento, "raices", lambda: [asn1(pki.raiz[0])])


@pytest.fixture
def dni(pki, confiar):
    return next(t["id"] for t in tarjeta.estado()["tarjetas"] if t["nombre"] == "DNI PRUEBA")


def hacer_pdf(texto="Contrato de prueba", extra=None):
    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.writer import PageObject, PdfFileWriter

    w = PdfFileWriter()
    fuente = generic.DictionaryObject({generic.pdf_name("/Type"): generic.pdf_name("/Font"),
        generic.pdf_name("/Subtype"): generic.pdf_name("/Type1"), generic.pdf_name("/BaseFont"): generic.pdf_name("/Helvetica")})
    recursos = generic.DictionaryObject({generic.pdf_name("/Font"): generic.DictionaryObject({generic.pdf_name("/F1"): w.add_object(fuente)})})
    flujo = generic.StreamObject(stream_data=f"BT /F1 26 Tf 70 740 Td ({texto}) Tj ET".encode("latin-1"))
    w.insert_page(PageObject(contents=w.add_object(flujo), media_box=generic.ArrayObject(map(generic.NumberObject, (0, 0, 595, 842))), resources=recursos))
    if extra:
        extra(w)
    salida = BytesIO()
    w.write(salida)
    return salida.getvalue()


@pytest.fixture
def pdf():
    return hacer_pdf()
