"""Acceso al DNIe por PKCS#11 y firma PAdES. El PIN nunca se guarda ni se registra."""
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pkcs11
from asn1crypto import x509
from pkcs11 import Attribute, Mechanism, ObjectClass, TokenFlag
from pkcs11 import exceptions as p11err
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.misc import PdfError
from pyhanko.sign import signers
from pyhanko.sign.fields import SigSeedSubFilter
from pyhanko.sign.general import SigningError
from pyhanko.sign.pkcs11 import PKCS11Signer

from . import documento

MODULOS = (
    "/usr/lib/libpkcs11-fnmtdnie.so",
    "/usr/lib64/libpkcs11-fnmtdnie.so",
    # La FNMT cambió el nombre en la versión 3
    *(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", dll) for dll in ("DNIe_P11_x64.dll", "FNMT_P11_x64.dll")),
    "/Library/Libpkcs11-fnmtdnie/lib/libpkcs11-fnmtdnie.so",
)
# El módulo PKCS#11 y la tarjeta son únicos: una operación cada vez.
_cerrojo = threading.Lock()


class ErrorFirma(Exception):
    """Error con un mensaje apto para enseñar al usuario."""

    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo = codigo


def _modulo():
    ruta = os.environ.get("FIRMA_DNIE_PKCS11") or next((m for m in MODULOS if Path(m).exists()), None)
    if not ruta:
        raise ErrorFirma("sin_modulo", "Falta el controlador oficial del DNIe. Vuelve a ejecutar el instalador de Firma DNIe.")
    try:
        return pkcs11.lib(ruta)
    except p11err.GeneralError as e:
        # Windows apaga su servicio de tarjetas si no hay lector, y entonces el controlador no llega ni a arrancar.
        raise ErrorFirma("sin_lector", "No veo ningún lector. Conéctalo por USB. Si ya lo está, reinicia el ordenador.") from e
    except (p11err.PKCS11Error, RuntimeError, OSError) as e:
        raise ErrorFirma("modulo_roto", "El controlador del DNIe no arranca. Vuelve a ejecutar el instalador de Firma DNIe.") from e


def _tokens():
    lib = _modulo()
    try:
        if not lib.get_slots():
            raise ErrorFirma("sin_lector", "No veo ningún lector. Conéctalo por USB.")
        tokens = [s.get_token() for s in lib.get_slots(token_present=True)]
    except p11err.TokenNotRecognised as e:
        raise ErrorFirma("tarjeta_rara", "No reconozco la tarjeta. Comprueba que el chip entra primero.") from e
    except p11err.TokenNotPresent as e:
        raise ErrorFirma("sin_tarjeta", "Mete el DNI en el lector, con el chip por delante.") from e
    except p11err.PKCS11Error as e:
        raise ErrorFirma("sin_lector", "No puedo hablar con el lector. Desconéctalo y vuelve a conectarlo.") from e
    tokens = [t for t in tokens if t.flags & TokenFlag.TOKEN_INITIALIZED]
    if not tokens:
        raise ErrorFirma("sin_tarjeta", "Mete el DNI en el lector, con el chip por delante.")
    return tokens


def _id(token):
    # Lector + número de serie: si se cambia la tarjeta a mitad, el identificador deja de valer.
    return f"{token.slot.slot_id}-{bytes(token.serial).hex()}"


def _pin_externo(token):
    """El PIN se teclea en el propio lector o en la ventana del controlador, no en el panel."""
    return bool(token.flags & TokenFlag.PROTECTED_AUTHENTICATION_PATH)


def _token(tarjeta, acepta_ultimo_intento):
    """La tarjeta que el usuario eligió, comprobando antes que su PIN admite intentos."""
    token = next((t for t in _tokens() if _id(t) == tarjeta), None)
    if token is None:
        raise ErrorFirma("otra_tarjeta", "La tarjeta elegida ya no está en el lector. Vuelve a elegirla.")
    if token.flags & TokenFlag.USER_PIN_LOCKED:
        raise ErrorFirma("pin_bloqueado", MENSAJE_BLOQUEADO)
    if token.flags & TokenFlag.USER_PIN_FINAL_TRY and not acepta_ultimo_intento:
        raise ErrorFirma("ultimo_intento", "Te queda UN intento de PIN. Si fallas, el DNI se bloquea.")
    return token


def estado():
    if not _cerrojo.acquire(blocking=False):
        return {"codigo": "ocupado", "mensaje": "El DNI está trabajando. No lo saques.", "tarjetas": []}
    try:
        tarjetas = [
            {
                "id": _id(t),
                "nombre": t.label.strip() or "DNI electrónico",
                "lector": t.slot.slot_description.strip(),
                "pin_externo": _pin_externo(t),
                "bloqueada": bool(t.flags & TokenFlag.USER_PIN_LOCKED),
                "pin_bajo": bool(t.flags & TokenFlag.USER_PIN_COUNT_LOW),
                "ultimo_intento": bool(t.flags & TokenFlag.USER_PIN_FINAL_TRY),
            }
            for t in _tokens()
        ]
        return {"codigo": "listo", "mensaje": "DNI detectado. Ya puedes firmar.", "tarjetas": tarjetas}
    except ErrorFirma as e:
        return {"codigo": e.codigo, "mensaje": str(e), "tarjetas": []}
    except p11err.PKCS11Error:
        return {"codigo": "sin_tarjeta", "mensaje": "No consigo leer la tarjeta. Sácala y vuelve a meterla.", "tarjetas": []}
    finally:
        _cerrojo.release()


def tecnico():
    """Todo lo que la tarjeta cuenta sin PIN."""
    with _operacion():
        lib = _modulo()
        salida = [{"titulo": "Controlador", "datos": {
            "Versión": ".".join(map(str, lib.library_version)), "PKCS#11": ".".join(map(str, lib.cryptoki_version))}}]
        for t in _tokens():
            salida.append({"titulo": f"Tarjeta: {t.label.strip()}", "datos": {
                "Lector": t.slot.slot_description.strip(),
                "Fabricante del lector": _texto(t.slot.manufacturer_id),
                "Fabricante de la tarjeta": _texto(t.manufacturer_id),
                "Modelo": _texto(t.model),
                "Número de serie": bytes(t.serial).decode("ascii", "replace").strip(),
                "Hardware / firmware": f"{'.'.join(map(str, t.hardware_version))} / {'.'.join(map(str, t.firmware_version))}",
                "Estado": ", ".join(f.name for f in TokenFlag if f & t.flags),
                "Algoritmos": ", ".join(sorted(getattr(m, "name", str(m)) for m in t.slot.get_mechanisms())),
            }})
            with t.open() as sesion:
                for cert, _ in _certificados(sesion):
                    nombre = cert.subject.native.get("common_name", "?")
                    salida.append({"titulo": f"Certificado: {nombre}", "datos": documento.tecnico_certificado(cert)})
        return salida


def _texto(valor):
    return valor.decode("utf-8", "replace").strip() if isinstance(valor, bytes) else str(valor).strip()


@contextmanager
def _operacion():
    """Una operación cada vez, con los errores de la tarjeta en palabras normales."""
    if not _cerrojo.acquire(blocking=False):
        raise ErrorFirma("ocupado", "El DNI está ocupado. Espera un momento y repite.")
    try:
        yield
    except p11err.PinIncorrect as e:
        raise ErrorFirma("pin_malo", "PIN incorrecto. A los 3 fallos seguidos el DNI se bloquea.") from e
    except (p11err.PinLenRange, p11err.PinInvalid) as e:
        raise ErrorFirma("pin_formato", "La tarjeta no acepta ese PIN.") from e
    except p11err.PinLocked as e:
        raise ErrorFirma("pin_bloqueado", MENSAJE_BLOQUEADO) from e
    except (p11err.FunctionCancelled, p11err.FunctionRejected) as e:
        raise ErrorFirma("cancelado", "Operación cancelada. No se ha cambiado ni firmado nada.") from e
    except (p11err.DeviceRemoved, p11err.TokenNotPresent, p11err.SessionHandleInvalid) as e:
        raise ErrorFirma("tarjeta_fuera", "El DNI se ha soltado del lector. Vuelve a meterlo y repite.") from e
    except p11err.PKCS11Error as e:
        raise ErrorFirma("tarjeta", f"El DNI no ha completado la operación ({type(e).__name__}).") from e
    finally:
        _cerrojo.release()


MENSAJE_BLOQUEADO = (
    "El PIN está bloqueado. Se desbloquea con tu huella en las máquinas del DNIe de las comisarías."
)


def _certificados(sesion):
    return [
        (x509.Certificate.load(o[Attribute.VALUE]), o[Attribute.ID])
        for o in sesion.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE})
    ]


def elegir_certificado(certificados, ahora=None):
    """El certificado de FIRMA (no repudio), nunca el de autenticación."""
    ahora = ahora or datetime.now(timezone.utc)
    firma = [
        (c, i) for c, i in certificados
        if not c.ca and c.key_usage_value and "non_repudiation" in c.key_usage_value.native
    ]
    if not firma:
        raise ErrorFirma("sin_certificado", "Esta tarjeta no tiene certificado de firma.")
    vigentes = [(c, i) for c, i in firma if c.not_valid_before <= ahora <= c.not_valid_after]
    if not vigentes:
        raise ErrorFirma(
            "caducado",
            "Los certificados de tu DNI están caducados. Se renuevan gratis en las máquinas de las comisarías.",
        )
    if len(vigentes) > 1:
        raise ErrorFirma("varios_certificados", "La tarjeta tiene varios certificados de firma y no sé cuál usar.")
    return vigentes[0]


def _comprobar_formato(pin):
    if not (isinstance(pin, str) and 4 <= len(pin) <= 16 and pin.isascii() and pin.isprintable()):
        raise ErrorFirma("pin_formato", "Revisa el PIN: no tiene un formato válido. No he gastado ningún intento.")


def firmar(pdf, tarjeta, pin, acepta_ultimo_intento=False):
    """Firma los bytes `pdf` y devuelve el PDF firmado, ya comprobado."""
    documento.revisar(pdf)
    with _operacion():
        token = _token(tarjeta, acepta_ultimo_intento)
        if _pin_externo(token):
            pin = pkcs11.PROTECTED_AUTH
        else:
            _comprobar_formato(pin)
        # Un solo intento de PIN por petición: a los 3 fallos el DNIe se bloquea.
        with token.open(user_pin=pin) as sesion:
            certificados = _certificados(sesion)
            cert, cert_id = elegir_certificado(certificados)
            clave = sesion.get_key(object_class=ObjectClass.PRIVATE_KEY, id=cert_id)
            # Los DNI 4.0 firman con curva elíptica; los anteriores, con RSA.
            directo = Mechanism.ECDSA_SHA256 if cert.public_key.algorithm == "ec" else Mechanism.SHA256_RSA_PKCS
            firmante = PKCS11Signer(
                sesion,
                signing_cert=cert,
                key_id=cert_id,
                ca_chain=[c for c, _ in certificados if c.ca],
                use_raw_mechanism=directo not in token.slot.get_mechanisms(),
                base_sign_kwargs={"pin": pin} if _pide_pin_por_firma(clave) else None,
            )
            meta = signers.PdfSignatureMetadata(
                field_name=documento.campo_libre(pdf),
                md_algorithm="sha256",
                subfilter=SigSeedSubFilter.PADES,
                signer_key_usage={"non_repudiation"},
            )
            try:
                firmado = signers.sign_pdf(IncrementalPdfFileWriter(BytesIO(pdf)), meta, signer=firmante).getvalue()
            except (SigningError, PdfError) as e:
                raise ErrorFirma("pdf", "Este PDF no admite otra firma: puede estar cerrado por quien lo firmó antes.") from e
    if not firmado.startswith(pdf):
        raise ErrorFirma("interno", "El resultado no conserva el documento original. No lo uses.")
    firmas = documento.comprobar(firmado)
    if len(firmas) != len(documento.comprobar(pdf)) + 1 or not (firmas[-1]["integra"] and firmas[-1]["completo"]):
        raise ErrorFirma("interno", "La firma no ha pasado la comprobación final. No uses ese archivo.")
    return firmado


def pin_debil(pin):
    """Motivo por el que un PIN nuevo no vale, o None."""
    if not (isinstance(pin, str) and 12 <= len(pin) <= 16 and pin.isascii() and pin.isprintable()):
        return "El PIN nuevo debe tener entre 12 y 16 letras, números o símbolos, sin acentos ni ñ."
    if len(set(pin)) < 4:
        return "Ese PIN repite demasiado los mismos caracteres."
    if len({ord(b) - ord(a) for a, b in zip(pin, pin[1:])}) == 1:
        return "Ese PIN es una secuencia fácil de adivinar."
    return None


def cambiar_pin(tarjeta, actual, nuevo, acepta_ultimo_intento=False):
    """Cambia el PIN dentro del chip: sirve al momento en cualquier dispositivo."""
    _comprobar_formato(actual)
    if motivo := pin_debil(nuevo):
        raise ErrorFirma("pin_debil", motivo)
    if nuevo == actual:
        raise ErrorFirma("pin_debil", "El PIN nuevo es igual que el actual.")
    with _operacion():
        token = _token(tarjeta, acepta_ultimo_intento)
        with token.open(rw=True) as sesion:
            try:
                sesion.set_pin(actual, nuevo)
            except (p11err.FunctionNotSupported, p11err.TokenWriteProtected) as e:
                raise ErrorFirma(
                    "pin_no_admitido",
                    "Tu tarjeta no deja cambiar el PIN desde aquí. Hazlo en las máquinas del DNIe de las comisarías.",
                ) from e


def _pide_pin_por_firma(clave):
    try:
        return bool(clave[Attribute.ALWAYS_AUTHENTICATE])
    except p11err.PKCS11Error:
        return False
