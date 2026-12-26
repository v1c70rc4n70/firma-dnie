"""Valida con pyHanko (la biblioteca de la versión de ordenador) los PDF firmados por las pruebas de Android."""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from firma_dnie import documento  # noqa: E402

logging.disable()  # se queja, con razón, de que la autoridad es de prueba
CARPETA = Path(__file__).parent / "app/build/firmados"
for nombre, cuantas in (("una.pdf", 1), ("dos.pdf", 2)):
    firmas = documento.comprobar((CARPETA / nombre).read_bytes())
    assert len(firmas) == cuantas, firmas
    assert all(f["integra"] for f in firmas) and firmas[-1]["completo"], firmas
    assert not any(f["es_dnie"] for f in firmas), "un certificado de prueba no puede pasar por DNIe"
    assert firmas[0]["nombre"].startswith("ESPAÑOLA"), firmas
print("pyHanko acepta las firmas de Android")
