"""Buscador del catálogo oficial de datos públicos (datos.gob.es). Solo se conecta cuando el usuario busca."""
import json
import re
import urllib.parse
import urllib.request

from .tarjeta import ErrorFirma

CATALOGO = "https://datos.gob.es/"
MAXIMO = 5_000_000


def _texto(valor):
    """El catálogo da textos sueltos o listas por idioma: se prefiere el español."""
    if isinstance(valor, dict):
        valor = [valor]
    if isinstance(valor, list):
        valor = next((v for v in valor if isinstance(v, dict) and v.get("_lang") == "es"), valor[0] if valor else "")
        valor = valor.get("_value", "") if isinstance(valor, dict) else valor
    return re.sub(r"<[^>]*>", " ", valor).strip() if isinstance(valor, str) else ""


def _formatos(distribuciones):
    if isinstance(distribuciones, dict):
        distribuciones = [distribuciones]
    valores = {str((d.get("format") or {}).get("value", "")) for d in distribuciones or [] if isinstance(d, dict) and isinstance(d.get("format"), dict)}
    return sorted(v.rsplit("/", 1)[-1][:30] for v in valores if v)[:8]


def interpretar(respuesta):
    fichas = []
    for d in respuesta["result"]["items"]:
        enlace = str(d.get("_about", "")).replace("http://datos.gob.es/", CATALOGO)
        if enlace.startswith(CATALOGO + "catalogo/"):
            fichas.append({"titulo": _texto(d.get("title"))[:200], "resumen": _texto(d.get("description"))[:240],
                           "enlace": enlace, "formatos": _formatos(d.get("distribution"))})
    return fichas


def buscar(texto):
    if not isinstance(texto, str) or not 3 <= len(texto := texto.strip()) <= 80 or not texto.isprintable():
        raise ErrorFirma("busqueda", "Escribe entre 3 y 80 letras.")
    if re.search(r"\d{7}", texto.replace(" ", "").replace(".", "").replace("-", "")):
        raise ErrorFirma("busqueda", "No escribas números de DNI ni de teléfono: aquí solo hay datos públicos.")
    ruta = "apidata/catalog/dataset/title/" + urllib.parse.quote(texto, safe="") + ".json?_pageSize=20&_sort=-modified"
    try:
        with urllib.request.urlopen(urllib.request.Request(CATALOGO + ruta, headers={"User-Agent": "firma-dnie"}), timeout=15) as r:
            cuerpo = r.read(MAXIMO + 1)
        if len(cuerpo) > MAXIMO:
            raise ValueError("respuesta demasiado grande")
        return interpretar(json.loads(cuerpo))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise ErrorFirma("busqueda", "El catálogo oficial no responde ahora. Prueba más tarde.") from e
