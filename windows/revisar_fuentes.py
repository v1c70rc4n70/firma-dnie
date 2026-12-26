"""Revisión semanal: enlaces oficiales del panel y huellas de los instaladores oficiales. Sale con 1 si algo cambió."""
import hashlib
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path

RAIZ = Path(__file__).parent.parent


def abrir(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (firma-dnie, revision semanal)"}), timeout=40)


def enlace(url):
    try:
        with abrir(url) as r:
            return url, "bien", r.status
    except urllib.error.HTTPError as e:
        # Muchas webs oficiales rechazan robots (403, 5xx): solo 404 y 410 significan que la página ya no existe.
        return url, "roto" if e.code in (404, 410) else "sin confirmar", e.code
    except (OSError, ValueError) as e:
        return url, "sin confirmar", type(e).__name__


def descarga(url, control):
    if control.startswith("firmante:"):  # se comprueba su firma al instalar: aquí basta con que siga ahí
        return enlace(url)
    try:
        for _ in range(3):  # urllib no avisa si la descarga se corta: hay que mirar el tamaño
            h, leido = hashlib.sha256(), 0
            with abrir(url) as r:
                while trozo := r.read(1 << 20):
                    h.update(trozo)
                    leido += len(trozo)
                if leido == int(r.headers.get("Content-Length", leido)):
                    break
        else:
            return url, "sin confirmar", f"descarga cortada a los {leido} bytes"
    except urllib.error.HTTPError as e:
        return url, "roto" if e.code in (404, 410) else "sin confirmar", e.code
    except OSError as e:
        return url, "sin confirmar", type(e).__name__
    return (url, "bien", "huella igual") if h.hexdigest() == control.lower() else (url, "cambiado", f"{leido} bytes, {h.hexdigest()}")


if __name__ == "__main__":
    html = (RAIZ / "firma_dnie/web/index.html").read_text(encoding="utf-8")
    nsi = (RAIZ / "windows/instalador.nsi").read_text(encoding="utf-8")
    enlaces = sorted({unescape(u) for u in re.findall(r'<a href="(https://[^"]+)"', html)})
    descargas = re.findall(r'!insertmacro OFICIAL \S+ "[^"]+" "(https://[^"]+)" "([0-9A-F]{64}|firmante:[0-9A-F]{64})"', nsi)
    sh = (RAIZ / "instalar.sh").read_text(encoding="utf-8")
    base = re.search(r"^FNMT=(https://\S+)$", sh, re.M)[1]
    descargas += [(f"{base}/{ruta}", huella) for ruta, huella in re.findall(r"^\s*bajar (\S+) \S+ ([0-9a-f]{64})$", sh, re.M)]
    assert len(enlaces) > 30 and len(descargas) == 6
    with ThreadPoolExecutor(12) as grupo:
        tareas = [grupo.submit(enlace, u) for u in enlaces] + [grupo.submit(descarga, *d) for d in descargas]
        todo = [t.result() for t in tareas]
    for estado in ("roto", "cambiado", "sin confirmar", "bien"):
        filas = [f"- {url} ({detalle})" for url, e, detalle in todo if e == estado]
        if filas:
            print(f"### {estado}: {len(filas)}\n" + "\n".join(filas) + "\n")
    sys.exit(any(e in ("roto", "cambiado") for _, e, _ in todo))
