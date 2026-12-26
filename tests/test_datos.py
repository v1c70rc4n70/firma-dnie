import pytest

from firma_dnie import datos
from firma_dnie.tarjeta import ErrorFirma


def test_interpretar_solo_enlaza_al_catalogo():
    r = datos.interpretar({"result": {"items": [
        {"_about": "http://datos.gob.es/catalogo/a-b", "title": [{"_value": "Cadastre", "_lang": "ca"}, {"_value": "Catastro", "_lang": "es"}],
         "description": "<p>Fincas</p>", "distribution": [{"format": {"value": "text/csv"}}, {"format": {"value": "application/json"}}, {"format": "raro"}]},
        {"_about": "https://malo.com/catalogo/x", "title": "Trampa"}, {"_about": "https://datos.gob.es.malo.com/catalogo/x"},
        {"_about": "https://datos.gob.es/catalogo/c", "title": {"_value": "Uno", "_lang": "es"}, "distribution": {"format": {"value": "application/xml"}}},
    ]}})
    assert r == [
        {"titulo": "Catastro", "resumen": "Fincas", "enlace": "https://datos.gob.es/catalogo/a-b", "formatos": ["csv", "json"]},
        {"titulo": "Uno", "resumen": "", "enlace": "https://datos.gob.es/catalogo/c", "formatos": ["xml"]},
    ]


@pytest.mark.parametrize("texto", ["", "ab", "x" * 81, None, "a\nbcd", "12345678Z", "12.345.678-Z", "600 11 22 33"])
def test_no_envia_textos_malos_ni_datos_personales(texto, monkeypatch):
    monkeypatch.setattr(datos.urllib.request, "urlopen", lambda *a, **k: pytest.fail("no debía conectarse"))
    with pytest.raises(ErrorFirma):
        datos.buscar(texto)


def test_catalogo_caido(monkeypatch):
    def caido(*a, **k):
        raise OSError
    monkeypatch.setattr(datos.urllib.request, "urlopen", caido)
    with pytest.raises(ErrorFirma, match="no responde"):
        datos.buscar("catastro")
