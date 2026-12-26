"""Revisión de PDF antes de firmar y comprobación de firmas."""
import hashlib
from io import BytesIO
from pathlib import Path

from asn1crypto import x509
from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.settings import KeyUsageConstraints
from pyhanko.sign.validation.status import SignatureCoverageLevel
from pyhanko_certvalidator import ValidationContext

# Huellas SHA-256 fijadas. Las SHA-1 de estos mismos archivos coinciden con las publicadas en
# https://www.dnielectronico.es/PortalDNIe/PRF1_Cons02.action?pag=REF_077
# La 3 (DNI 4.0) coincide con la huella de la Política de Certificación v4.0 y firma las AC DNIE 007 y 008 de la
# lista de confianza española (https://tsl.digital.gob.es/TSL.xml).
RAICES = {
    "ac-raiz-dnie-3.der": "024d93defe703a360c2e89a1244965eb467dd771ead77e467edbb3831efa546f",
    "ac-raiz-dnie-2.der": "c5c380eb9240fb36a16e15f5d6bad0bf611f6d03f0ef24229919e7d2d8126c11",
    "ac-raiz-dnie.der": "f5792110817a86d4fe244ac2a8b10b5b0bf4ce8626661ab984470a87879830f5",
}


class PdfNoValido(Exception):
    """El PDF no se puede firmar o leer; el mensaje es apto para el usuario."""


def raices():
    certificados = []
    for nombre, huella in RAICES.items():
        datos = (Path(__file__).parent / "raices" / nombre).read_bytes()
        if hashlib.sha256(datos).hexdigest() != huella:
            raise RuntimeError(f"La raíz {nombre} ha sido alterada")
        certificados.append(x509.Certificate.load(datos))
    return certificados


def _leer(pdf):
    if b"%PDF-" not in pdf[:1024]:
        raise PdfNoValido("Eso no es un PDF.")
    try:
        lector = PdfFileReader(BytesIO(pdf))
        if lector.encrypted:
            raise PdfNoValido("El PDF tiene contraseña. Guarda una copia sin contraseña y prueba de nuevo.")
        lector.root["/Pages"]
        lector.embedded_signatures
        return lector
    except PdfNoValido:
        raise
    except Exception as e:  # un PDF hostil puede romper el lector de mil maneras
        raise PdfNoValido("El PDF está dañado. Ábrelo, usa Imprimir → Guardar como PDF y prueba con la copia.") from e


def revisar(pdf):
    """Valida el PDF y devuelve avisos sobre contenido que puede cambiar lo que se ve."""
    lector = _leer(pdf)
    try:
        return _avisos(lector)
    except Exception as e:  # estructura hostil: mejor no firmar que firmar a ciegas
        raise PdfNoValido("No puedo revisar este PDF por dentro. Usa Imprimir → Guardar como PDF y prueba con la copia.") from e


def _sub(diccionario, clave):
    return diccionario[clave] if clave in diccionario else {}  # .get() no resuelve referencias


# Moverse por el documento o abrir un enlace no cambia lo que se ve; cualquier otra acción podría.
_INOCUAS = {"/GoTo", "/URI"}


def _accion_rara(objeto):
    for clave in ("/A", "/OpenAction", "/Next"):
        accion = objeto[clave] if clave in objeto else None
        lista = [accion[i] for i in range(len(accion))] if isinstance(accion, generic.ArrayObject) else [accion]
        if any(isinstance(a, generic.DictionaryObject) and "/S" in a and a["/S"] not in _INOCUAS for a in lista):
            return True
    return "/S" in objeto and objeto["/S"] in ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData")


def _avisos(lector):
    """Recorre todo el documento: el código puede colgar de una página, una nota o un campo."""
    avisos, vistos, pendientes = set(), set(), [lector.root]
    while pendientes:
        objeto = pendientes.pop()
        if isinstance(objeto, generic.IndirectObject):
            if objeto.reference in vistos:
                continue
            vistos.add(objeto.reference)
            objeto = objeto.get_object()
        if isinstance(objeto, generic.DictionaryObject):
            if "/JS" in objeto or "/AA" in objeto or "/JavaScript" in objeto or _accion_rara(objeto):
                avisos.add("Lleva código o acciones que pueden cambiar lo que se ve.")
            if "/XFA" in objeto:
                avisos.add("Es un formulario dinámico: puede verse distinto en otro programa.")
            if "/OCProperties" in objeto:
                avisos.add("Tiene capas que pueden estar ocultas.")
            if "/EmbeddedFiles" in objeto or "/EF" in objeto:
                avisos.add("Lleva archivos adjuntos que no se ven en la página.")
            pendientes.extend(objeto.raw_get(k) for k in objeto)
        elif isinstance(objeto, generic.ArrayObject):
            pendientes.extend(objeto.raw_get(i) for i in range(len(objeto)))
    return sorted(avisos)


def campo_libre(pdf):
    campos = _sub(_sub(_leer(pdf).root, "/AcroForm"), "/Fields")
    usados = {str(c.get_object().get("/T", "")) for c in campos}
    n = 1
    while f"FirmaDNIe{n}" in usados:
        n += 1
    return f"FirmaDNIe{n}"


def _contexto(en_linea=False):
    return ValidationContext(
        trust_roots=raices(),
        allow_fetching=en_linea,
        revocation_mode="hard-fail" if en_linea else "soft-fail",
    )


# "No repudio" es el uso del certificado de firma; el de autenticación no lo tiene.
_USO_FIRMA = KeyUsageConstraints(key_usage={"non_repudiation"})


def comprobar(pdf, en_linea=False):
    """Un resumen por firma. `en_linea` consulta además si el DNI está anulado."""
    resultado = []
    for firma in _leer(pdf).embedded_signatures:
        cert = firma.signer_cert
        dato = {
            "nombre": cert.subject.native.get("common_name", "Desconocido") if cert else "Desconocido",
            "emisor": cert.issuer.native.get("common_name", "Desconocido") if cert else "Desconocido",
            "fecha": firma.self_reported_timestamp.isoformat() if firma.self_reported_timestamp else None,
            "tecnico": _tecnico_firma(firma),
            "integra": False, "es_dnie": False, "completo": False, "anulado": "sin_comprobar",
        }
        resultado.append(dato)
        try:
            estado = validate_pdf_signature(firma, _contexto(), key_usage_settings=_USO_FIRMA)
        except Exception:  # firma malformada: se muestra como no válida, nunca como buena
            continue
        dato["integra"] = bool(estado.intact and estado.valid and estado.docmdp_ok and estado.seed_value_ok)
        dato["tecnico"]["Cobertura"] = estado.coverage.name
        dato["tecnico"]["Cambios posteriores"] = estado.modification_level.name if estado.modification_level is not None else "NONE"
        dato["completo"] = estado.coverage == SignatureCoverageLevel.ENTIRE_FILE
        dato["es_dnie"] = bool(dato["integra"] and estado.trusted)
        # Solo se sigue una URL si el certificado ya encadena con la Policía: un PDF ajeno no elige a dónde conectamos.
        if en_linea and dato["es_dnie"]:
            dato["anulado"] = _consultar_anulacion(firma)
    return resultado


def tecnico_certificado(cert):
    clave = cert.public_key
    return {
        "Titular": cert.subject.human_friendly,
        "Emisor": cert.issuer.human_friendly,
        "Número de serie": f"{cert.serial_number:X}",
        "Válido desde": cert.not_valid_before.isoformat(),
        "Válido hasta": cert.not_valid_after.isoformat(),
        "Clave": f"{clave.algorithm.upper()} {clave.bit_size} bits",
        "Usos": ", ".join(sorted(cert.key_usage_value.native)) if cert.key_usage_value else "sin definir",
        "Firmado por la autoridad con": cert["signature_algorithm"]["algorithm"].native,
        "Huella SHA-256": cert.sha256.hex(),
        "Servidores OCSP": ", ".join(cert.ocsp_urls) or "ninguno",
    }


def _tecnico_firma(firma):
    try:
        info = firma.signer_info
        return {
            **tecnico_certificado(firma.signer_cert),
            "Campo": firma.field_name,
            "Formato": str(firma.sig_object["/SubFilter"]),
            "Resumen": info["digest_algorithm"]["algorithm"].native,
            "Algoritmo de firma": info["signature_algorithm"]["algorithm"].native,
            "Bytes firmados": str([int(n) for n in firma.byte_range]),
            "Certificados incluidos": ", ".join(c.subject.native.get("common_name", "?") for c in firma.other_embedded_certs) or "solo el del firmante",
        }
    except Exception:  # datos informativos de un archivo ajeno: no deben impedir el veredicto
        return {"Aviso": "La firma está mal formada y no se puede detallar."}


def tecnico_documento(pdf):
    """Datos informativos; lo que falte o esté roto se omite."""
    lector = _leer(pdf)
    datos = {"Tamaño": f"{len(pdf)} bytes", "Versión PDF": ".".join(map(str, lector.input_version)),
             "Páginas": str(_sub(_sub(lector.root, "/Pages"), "/Count") or "?"), "Revisiones": str(lector.xrefs.total_revisions)}
    info = _sub(lector.trailer, "/Info")
    for clave, nombre in (("/Title", "Título"), ("/Author", "Autor"), ("/Creator", "Creado con"), ("/Producer", "Generado por"),
                          ("/CreationDate", "Creación"), ("/ModDate", "Modificación")):
        if clave in info:
            datos[nombre] = str(info[clave])[:200]
    return datos


def _consultar_anulacion(firma):
    try:
        estado = validate_pdf_signature(firma, _contexto(en_linea=True), key_usage_settings=_USO_FIRMA, skip_diff=True)
    except Exception:
        return "sin_respuesta"
    if estado.revoked:
        return "si"
    return "no" if estado.trusted else "sin_respuesta"
