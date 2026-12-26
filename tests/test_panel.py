import hashlib
import http.client
import json
import threading

import pytest

from conftest import PIN, hacer_pdf
from firma_dnie import documento
from firma_dnie.__main__ import MAX_PDF, Servidor


@pytest.fixture
def panel():
    s = Servidor()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture(autouse=True)
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))


def pedir(s, metodo, ruta, cuerpo=None, **cambios):
    cab = {"Host": s.anfitrion, "Origin": f"http://{s.anfitrion}", "X-Token": s.token} | {k.replace("_", "-"): v for k, v in cambios.items()}
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=20)
    c.request(metodo, ruta, cuerpo, {k: v for k, v in cab.items() if v is not None})
    r = c.getresponse()
    return r.status, r.headers, r.read()


def test_recorrido_completo(panel, dni):
    pdf = hacer_pdf()
    codigo, _, r = pedir(panel, "POST", "/api/documento", pdf)
    huella = json.loads(r)["huella"]
    assert codigo == 200 and huella == hashlib.sha256(pdf).hexdigest()
    assert pedir(panel, "GET", "/api/documento")[2] == pdf
    codigo, cab, firmado = pedir(panel, "POST", "/api/firmar", json.dumps({"huella": huella, "tarjeta": dni, "pin": PIN, "biometria": None}))
    assert (codigo, cab["Content-Type"]) == (200, "application/pdf")
    assert documento.comprobar(firmado)[0]["es_dnie"]


def test_no_firma_otro_documento(panel, dni):
    pedir(panel, "POST", "/api/documento", hacer_pdf("El que se ve"))
    otra = hashlib.sha256(hacer_pdf("Otro")).hexdigest()
    codigo, _, r = pedir(panel, "POST", "/api/firmar", json.dumps({"huella": otra, "tarjeta": dni, "pin": PIN, "biometria": None}))
    assert codigo == 409 and json.loads(r)["codigo"] == "otro_documento"


@pytest.mark.parametrize("cambio", [
    {"Host": "malo.example"}, {"Origin": "https://malo.example"}, {"Origin": None}, {"Origin": "null"}, {"X_Token": "x"}, {"X_Token": None}, {"X_Token": "ñ".encode()},
])
def test_rechaza_otras_webs(panel, cambio):
    assert pedir(panel, "POST", "/api/documento", b"%PDF-", **cambio)[0] == 403
    assert panel.pdf is None


def test_codigo_de_un_solo_uso(panel):
    codigo = panel.codigo
    assert codigo != panel.token
    assert pedir(panel, "GET", "/api/estado", X_Token=codigo)[0] == 403
    assert pedir(panel, "POST", "/api/entrar", "", X_Token=codigo, Origin="https://malo.example")[0] == 403
    assert pedir(panel, "POST", "/api/entrar", "", X_Token="otro")[0] == 403
    r = pedir(panel, "POST", "/api/entrar", "", X_Token=codigo)
    assert json.loads(r[2])["token"] == panel.token
    viejo = panel.token
    assert pedir(panel, "POST", "/api/entrar", "", X_Token=codigo)[0] == 403
    assert pedir(panel, "GET", "/api/estado", X_Token=viejo)[0] == 403  # enlace robado: se corta la sesión


def test_lecturas_protegidas(panel):
    assert pedir(panel, "GET", "/api/estado", X_Token=None)[0] == 403
    assert pedir(panel, "GET", "/", Host="malo.example")[0] == 403
    assert pedir(panel, "GET", "/../tarjeta.py")[0] == 404


def test_catalogo_organismos_y_mapa(panel):
    codigo, _, cuerpo = pedir(panel, "GET", "/api/organismos?buscar=Galicia")
    datos = json.loads(cuerpo)
    assert codigo == 200
    assert len(datos["comunidades"]) == 19
    assert {x["ambito"] for x in datos["organismos"]} == {"Galicia"}
    assert any(x["categoria"] == "Gobierno autonómico" for x in datos["organismos"])
    assert pedir(panel, "GET", "/api/organismos", X_Token=None)[0] == 403


def test_cabeceras_y_token_fuera_de_la_pagina(panel):
    codigo, cab, html = pedir(panel, "GET", "/", X_Token=None)
    assert codigo == 200 and panel.token.encode() not in html
    assert "default-src 'none'" in cab["Content-Security-Policy"] and "frame-ancestors 'none'" in cab["Content-Security-Policy"]
    assert "img-src 'self' data: blob:" in cab["Content-Security-Policy"]


def test_script_pdf_foto_se_sirve_como_recurso_local(panel):
    codigo, cab, cuerpo = pedir(panel, "GET", "/pdf_imagen.js", X_Token=None)
    assert codigo == 200
    assert cab["Content-Type"] == "text/javascript; charset=utf-8"
    assert b"crearDesdeJpegs" in cuerpo


def test_se_cierra_al_quedarse_solo():
    s = Servidor()
    s.ultima -= 601
    with pytest.raises(SystemExit):
        s.serve_forever()
    s.server_close()


def test_limites_y_basura(panel):
    assert pedir(panel, "POST", "/api/documento", b"", Content_Length=str(MAX_PDF + 1))[0] == 413
    assert pedir(panel, "POST", "/api/documento", b"no soy un pdf")[0] == 422
    for malo in (b"{", b"[]", b'"x"', b"{}"):
        assert pedir(panel, "POST", "/api/firmar", malo)[0] == 409


def test_el_pin_no_aparece_en_ninguna_salida(panel, dni, capfd):
    pin = "SecretoX9"
    pedir(panel, "POST", "/api/documento", hacer_pdf())
    huella = hashlib.sha256(panel.pdf).hexdigest()
    r = pedir(panel, "POST", "/api/firmar", json.dumps({"huella": huella, "tarjeta": dni, "pin": pin, "biometria": None}))
    assert json.loads(r[2])["codigo"] == "pin_malo" and pin.encode() not in r[2]
    salida = capfd.readouterr()
    assert pin not in salida.out + salida.err


@pytest.mark.parametrize("numero, arranca", [("EADDRINUSE", False), ("EACCES", False), ("EPERM", False), ("EADDRNOTAVAIL", True), ("EAFNOSUPPORT", True)])
def test_no_arranca_si_no_puede_reservar_ipv6(monkeypatch, numero, arranca):
    import errno
    import socket
    from firma_dnie.__main__ import Servidor

    class Enchufe(socket.socket):
        def bind(self, direccion):
            if self.family == socket.AF_INET6:
                raise OSError(getattr(errno, numero), "simulado")
            super().bind(direccion)
    monkeypatch.setattr(socket, "socket", Enchufe)
    if arranca:
        Servidor().server_close()
    else:
        with pytest.raises(OSError):
            Servidor()
