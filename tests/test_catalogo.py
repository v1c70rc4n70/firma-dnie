from firma_dnie import catalogo
from firma_dnie.qr import analizar


def test_catalogo_incluye_identidad_y_todas_las_ccaa():
    ambitos = {ficha["ambito"] for ficha in catalogo.ORGANISMOS}
    for comunidad in (
        "Andalucía", "Aragón", "Principado de Asturias", "Canarias", "Cantabria",
        "Castilla-La Mancha", "Castilla y León", "Cataluña", "Comunidad Valenciana",
        "Extremadura", "Galicia", "Illes Balears", "La Rioja", "Comunidad de Madrid",
        "Región de Murcia", "Comunidad Foral de Navarra", "País Vasco",
    ):
        assert comunidad in ambitos
    nombres = {ficha["nombre"] for ficha in catalogo.ORGANISMOS}
    assert {"Cl@ve", "FNMT-RCM", "Agencia Tributaria", "Seguridad Social"} <= nombres


def test_busqueda_local_no_red_y_filtra():
    assert {f["nombre"] for f in catalogo.buscar("clave")} == {"Cl@ve"}
    assert {f["ambito"] for f in catalogo.buscar("galicia")} == {"Galicia"}
    assert {f["ambito"] for f in catalogo.buscar("cataluna")} == {"Cataluña"}
    assert catalogo.buscar("x" * 81) == []
    assert catalogo.buscar(None) == []


def test_enlaces_del_catalogo_son_https_oficiales():
    for ficha in catalogo.ORGANISMOS:
        assert ficha["enlace"].startswith("https://")
        assert analizar(ficha["enlace"])["oficial"], ficha["enlace"]


def test_mapa_tiene_17_comunidades_y_ciudades_autonomas():
    assert len(catalogo.COMUNIDADES) == 19
    assert {f["nombre"] for f in catalogo.COMUNIDADES} >= {"Andalucía", "Canarias", "Ceuta", "Melilla"}
    assert len({f["posicion"] for f in catalogo.COMUNIDADES}) == 19
    assert all(analizar(f["enlace"])["oficial"] for f in catalogo.COMUNIDADES)
    for ciudad in ("Ceuta", "Melilla"):
        assert any(f["categoria"] == "Salud" for f in catalogo.buscar(ciudad))
