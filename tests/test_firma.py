import http.server
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pkcs11 import TokenFlag
from pyhanko.pdf_utils import generic

from conftest import PIN, asn1, emitir, grabar, hacer_pdf
from firma_dnie import documento, tarjeta


def codigo(funcion, *args, **kw):
    with pytest.raises(tarjeta.ErrorFirma) as e:
        funcion(*args, **kw)
    return e.value.codigo


def test_raices_reales_intactas():
    assert [r.subject.native["common_name"] for r in documento.raices()] == ["AC RAIZ DNIE 3", "AC RAIZ DNIE 2", "AC RAIZ DNIE"]


def test_raiz_alterada_no_se_acepta(monkeypatch):
    monkeypatch.setitem(documento.RAICES, "ac-raiz-dnie.der", "0" * 64)
    with pytest.raises(RuntimeError):
        documento.raices()


def test_firma_con_el_certificado_de_firma(dni, pdf):
    firmado = tarjeta.firmar(pdf, dni, PIN)
    assert firmado.startswith(pdf)
    [f] = documento.comprobar(firmado)
    assert f["nombre"].endswith("(FIRMA)")
    assert (f["integra"], f["es_dnie"], f["completo"], f["anulado"]) == (True, True, True, "sin_comprobar")


def test_datos_tecnicos(dni, pdf):
    firmado = tarjeta.firmar(pdf, dni, PIN)
    t = documento.comprobar(firmado)[0]["tecnico"]
    assert t["Clave"] == "RSA 2048 bits" and t["Usos"] == "non_repudiation" and t["Cobertura"] == "ENTIRE_FILE"
    assert documento.tecnico_documento(firmado)["Páginas"] == "1"
    titulos = [b["titulo"] for b in tarjeta.tecnico()]
    assert titulos[0] == "Controlador" and any("(FIRMA)" in x for x in titulos)
    assert PIN not in str(tarjeta.tecnico())


def test_segunda_firma_conserva_la_primera(dni, pdf):
    dos = documento.comprobar(tarjeta.firmar(tarjeta.firmar(pdf, dni, PIN), dni, PIN))
    assert len(dos) == 2 and all(f["integra"] and f["es_dnie"] for f in dos)
    assert [f["completo"] for f in dos] == [False, True]


def test_documento_manipulado(dni, pdf):
    firmado = tarjeta.firmar(pdf, dni, PIN)
    trampa = firmado.replace(b"Contrato", b"Contrata", 1)
    assert trampa != firmado
    [f] = documento.comprobar(trampa)
    assert not f["integra"] and not f["es_dnie"]


def test_ca_impostora_no_pasa_por_dnie(dni, pdf, monkeypatch):
    firmado = tarjeta.firmar(pdf, dni, PIN)
    monkeypatch.undo()  # vuelven las raíces reales de la Policía
    [f] = documento.comprobar(firmado)
    assert f["integra"] and not f["es_dnie"]


def test_pin_malo_y_formato(dni, pdf):
    assert codigo(tarjeta.firmar, pdf, dni, "Mal00000") == "pin_malo"
    assert codigo(tarjeta.firmar, pdf, dni, "") == "pin_formato"
    assert codigo(tarjeta.firmar, pdf, dni, None) == "pin_formato"
    tarjeta.firmar(pdf, dni, PIN)


@pytest.mark.parametrize("bandera,acepta,esperado", [
    (TokenFlag.USER_PIN_LOCKED, True, "pin_bloqueado"),
    (TokenFlag.USER_PIN_FINAL_TRY, False, "ultimo_intento"),
])
def test_no_gasta_intentos_de_pin(monkeypatch, pdf, bandera, acepta, esperado):
    def no_abrir(**_):
        raise AssertionError("ha enviado el PIN a la tarjeta")
    falso = SimpleNamespace(flags=bandera, serial=b"x", slot=SimpleNamespace(slot_id=1), open=no_abrir)
    monkeypatch.setattr(tarjeta, "_tokens", lambda: [falso])
    assert codigo(tarjeta.firmar, pdf, tarjeta._id(falso), PIN, acepta) == esperado
    assert codigo(tarjeta.cambiar_pin, tarjeta._id(falso), PIN, "Nuevo#918273", acepta) == esperado


def test_lector_que_pide_el_pin(monkeypatch, pdf):
    import pkcs11
    recibido = []

    def abrir(user_pin):
        recibido.append(user_pin)
        raise pkcs11.exceptions.FunctionCancelled()
    falso = SimpleNamespace(flags=TokenFlag.PROTECTED_AUTHENTICATION_PATH, serial=b"x", slot=SimpleNamespace(slot_id=1), open=abrir)
    monkeypatch.setattr(tarjeta, "_tokens", lambda: [falso])
    assert codigo(tarjeta.firmar, pdf, tarjeta._id(falso), "") == "cancelado"
    assert recibido == [pkcs11.PROTECTED_AUTH]


def test_windows_sin_lector(monkeypatch):
    import pkcs11

    def apagado(ruta):
        raise pkcs11.exceptions.GeneralError()
    monkeypatch.setattr(pkcs11, "lib", apagado)
    assert tarjeta.estado()["codigo"] == "sin_lector"


def test_cambiar_pin(dni, pdf):
    nuevo = "Nuevo#918273"
    tarjeta.cambiar_pin(dni, PIN, nuevo)
    try:
        assert codigo(tarjeta.firmar, pdf, dni, PIN) == "pin_malo"
        tarjeta.firmar(pdf, dni, nuevo)
        assert codigo(tarjeta.cambiar_pin, dni, "Mal00000", "Otro#5567890") == "pin_malo"
    finally:
        tarjeta.cambiar_pin(dni, nuevo, PIN)


@pytest.mark.parametrize("pin", ["corto1", "Once#caract", "11111111", "12345678", "87654321", "abababab", "x" * 17, "contraseña1", None])
def test_pin_nuevo_debil(pin):
    assert tarjeta.pin_debil(pin)


def test_dni_4_con_curva_eliptica(pdf, monkeypatch):
    raiz = emitir("AC RAIZ ECC", ca=True, curva=ec.SECP384R1())
    inter = emitir("AC ECC", raiz, ca=True, curva=ec.SECP384R1())
    grabar("DNI CUATRO", [(b"\x02", *emitir("CUATRO (FIRMA)", inter, no_repudio=True, curva=ec.SECP256R1()))], [inter[0]])
    monkeypatch.setattr(documento, "raices", lambda: [asn1(raiz[0])])
    ident = next(t["id"] for t in tarjeta.estado()["tarjetas"] if t["nombre"] == "DNI CUATRO")
    [f] = documento.comprobar(tarjeta.firmar(pdf, ident, PIN))
    assert f["es_dnie"] and f["tecnico"]["Clave"] == "EC 256 bits"


def test_dos_tarjetas_firma_la_elegida(pki, confiar, pdf):
    otra = emitir("OTRO TITULAR (FIRMA)", pki.inter, no_repudio=True)
    grabar("SEGUNDA", [(b"\x02", *otra)], [pki.inter[0]])
    ids = {t["nombre"]: t["id"] for t in tarjeta.estado()["tarjetas"]}
    assert documento.comprobar(tarjeta.firmar(pdf, ids["SEGUNDA"], PIN))[0]["nombre"].startswith("OTRO")
    assert documento.comprobar(tarjeta.firmar(pdf, ids["DNI PRUEBA"], PIN))[0]["nombre"].startswith("ESPAÑOLA")
    assert codigo(tarjeta.firmar, pdf, "999-00", PIN) == "otra_tarjeta"


def test_eleccion_de_certificado(pki):
    buena, acceso, ca = ((asn1(c[0]), b"") for c in (pki.firma, pki.acceso, pki.inter))
    vieja = (asn1(emitir("VIEJA", pki.inter, no_repudio=True, caducado=True)[0]), b"")
    assert tarjeta.elegir_certificado([ca, acceso, vieja, buena]) == buena
    assert codigo(tarjeta.elegir_certificado, [acceso, ca]) == "sin_certificado"
    assert codigo(tarjeta.elegir_certificado, [vieja]) == "caducado"
    assert codigo(tarjeta.elegir_certificado, [buena, buena]) == "varios_certificados"


@pytest.mark.parametrize("basura", [b"hola", b"%PDF-1.7\nroto", b"%PDF-1.7" + b"\0" * 500])
def test_pdf_roto(basura):
    with pytest.raises(documento.PdfNoValido):
        documento.revisar(basura)


def test_avisa_de_codigo_y_capas(pdf):
    assert documento.revisar(pdf) == []

    def extra(w):
        w.root["/OpenAction"] = generic.DictionaryObject({generic.pdf_name("/S"): generic.pdf_name("/JavaScript"), generic.pdf_name("/JS"): generic.pdf_string("1")})
        w.root["/OCProperties"] = generic.DictionaryObject()
    assert len(documento.revisar(hacer_pdf(extra=extra))) == 2


def test_avisa_de_codigo_en_campos_y_paginas():
    n = generic.pdf_name

    def en_nota(w):
        js = w.add_object(generic.DictionaryObject({n("/S"): n("/JavaScript"), n("/JS"): generic.pdf_string("1")}))
        cadena = generic.DictionaryObject({n("/S"): n("/GoTo"), n("/Next"): generic.ArrayObject([js])})
        nota = w.add_object(generic.DictionaryObject({n("/Subtype"): n("/Widget"), n("/A"): cadena}))
        w.root["/Pages"]["/Kids"][0]["/Annots"] = generic.ArrayObject([nota])

    def en_pagina(w):
        w.root["/Pages"]["/Kids"][0]["/AA"] = generic.DictionaryObject()

    def enviar(w):
        w.root["/OpenAction"] = generic.DictionaryObject({n("/S"): n("/SubmitForm")})

    def ocultar(w):
        w.root["/OpenAction"] = generic.DictionaryObject({n("/S"): n("/Hide")})

    def enlace(w):
        w.root["/OpenAction"] = generic.DictionaryObject({n("/S"): n("/GoTo")})

    def ocultar_en_lista(w):
        oculta = w.add_object(generic.DictionaryObject({n("/S"): n("/Hide")}))
        w.root["/OpenAction"] = generic.DictionaryObject({n("/S"): n("/GoTo"), n("/Next"): generic.ArrayObject([oculta])})

    def grupo_normal(w):  # /S también se usa para cosas que no son acciones
        w.root["/Pages"]["/Kids"][0]["/Group"] = generic.DictionaryObject({n("/S"): n("/Transparency")})
    assert documento.revisar(hacer_pdf(extra=enlace)) == documento.revisar(hacer_pdf(extra=grupo_normal)) == []
    for extra in (en_nota, en_pagina, enviar, ocultar, ocultar_en_lista):
        assert len(documento.revisar(hacer_pdf(extra=extra))) == 1, extra.__name__


def test_anulacion(pki, confiar, pdf):
    """Una lista de anulados servida en local: DNI bueno, DNI anulado y servidor caído."""
    listas = {}

    class Policia(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path in listas else 404)
            self.end_headers()
            self.wfile.write(listas.get(self.path, b""))

        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Policia)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    ahora = datetime.now(timezone.utc)

    def lista(emisor, *anulados):
        b = x509.CertificateRevocationListBuilder().issuer_name(emisor[0].subject).last_update(ahora - timedelta(hours=1)).next_update(ahora + timedelta(days=1))
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(emisor[1].public_key()), False).add_extension(x509.CRLNumber(1), False)
        for c in anulados:
            b = b.add_revoked_certificate(x509.RevokedCertificateBuilder().serial_number(c.serial_number).revocation_date(ahora - timedelta(hours=2)).build())
        return b.sign(emisor[1], hashes.SHA256()).public_bytes(serialization.Encoding.DER)

    inter = emitir("AC CON LISTA", pki.raiz, ca=True, crl=base + "/raiz.crl")
    titular = emitir("CON LISTA (FIRMA)", inter, no_repudio=True, crl=base + "/dni.crl")
    grabar("CON LISTA", [(b"\x02", *titular)], [inter[0]])
    ident = next(t["id"] for t in tarjeta.estado()["tarjetas"] if t["nombre"] == "CON LISTA")
    firmado = tarjeta.firmar(pdf, ident, PIN)

    def anulado():
        return documento.comprobar(firmado, en_linea=True)[0]["anulado"]
    assert anulado() == "sin_respuesta"
    listas["/raiz.crl"], listas["/dni.crl"] = lista(pki.raiz), lista(inter)
    assert anulado() == "no"
    listas["/dni.crl"] = lista(inter, titular[0])
    assert anulado() == "si"
    srv.shutdown()
