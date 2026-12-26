import base64
import json
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from pyhanko.pdf_utils.reader import PdfFileReader

import firma_dnie

# El paquete que se prueba, que en Windows es el instalado y no el de esta carpeta.
PDF_JS = Path(firma_dnie.__file__).parent / "web" / "pdf_imagen.js"
NODE = shutil.which("node")


def crear_pdf(paginas):
    if not NODE:
        pytest.skip("Node.js no está instalado; se omite la prueba del generador web.")
    script = r"""
const fs = require("fs");
require(process.argv[1]);
const paginas = JSON.parse(process.argv[2]).map(p => ({
  ancho: p.ancho, alto: p.alto, bytes: Uint8Array.from(Buffer.from(p.jpeg, "base64"))
}));
const pdf = globalThis.FirmaPDF.crearDesdeJpegs(paginas);
process.stdout.write(Buffer.from(pdf).toString("base64"));
"""
    datos = [
        {"ancho": pagina["ancho"], "alto": pagina["alto"],
         "jpeg": base64.b64encode(pagina["bytes"]).decode("ascii")}
        for pagina in paginas
    ]
    resultado = subprocess.run(
        [NODE, "-e", script, str(PDF_JS), json.dumps(datos)],
        check=True, capture_output=True, text=True, timeout=20,
    )
    return base64.b64decode(resultado.stdout)


def jpeg_minimo():
    # El lector PDF inspecciona el contenedor; la prueba no necesita decodificar píxeles.
    return b"\xff\xd8\xff\xd9"


def test_crea_pdf_de_una_o_varias_fotos():
    una = crear_pdf([{"ancho": 800, "alto": 1200, "bytes": jpeg_minimo()}])
    lector = PdfFileReader(BytesIO(una))
    assert lector.root["/Pages"]["/Count"] == 1
    assert len(lector.embedded_signatures) == 0
    assert b"/Filter /DCTDecode" in una

    varias = crear_pdf([
        {"ancho": 800, "alto": 1200, "bytes": jpeg_minimo()},
        {"ancho": 1200, "alto": 800, "bytes": jpeg_minimo()},
    ])
    assert PdfFileReader(BytesIO(varias)).root["/Pages"]["/Count"] == 2


@pytest.mark.parametrize("paginas", [
    [],
    [{"ancho": 0, "alto": 100, "bytes": jpeg_minimo()}],
    [{"ancho": 1801, "alto": 100, "bytes": jpeg_minimo()}],
    [{"ancho": 100, "alto": 100, "bytes": b"not-a-jpeg"}],
])
def test_rechaza_entradas_invalidas(paginas):
    if not NODE:
        pytest.skip("Node.js no está instalado; se omite la prueba del generador web.")
    script = r"""
require(process.argv[1]);
const paginas = JSON.parse(process.argv[2]).map(p => ({
  ancho: p.ancho, alto: p.alto, bytes: Uint8Array.from(Buffer.from(p.jpeg, "base64"))
}));
try { globalThis.FirmaPDF.crearDesdeJpegs(paginas); process.exit(2); }
catch { process.exit(0); }
"""
    datos = [
        {"ancho": pagina["ancho"], "alto": pagina["alto"],
         "jpeg": base64.b64encode(pagina["bytes"]).decode("ascii")}
        for pagina in paginas
    ]
    subprocess.run(
        [NODE, "-e", script, str(PDF_JS), json.dumps(datos)],
        check=True, capture_output=True, text=True, timeout=20,
    )
