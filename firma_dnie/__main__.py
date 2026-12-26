"""Panel local: python -m firma_dnie"""
import errno
import hashlib
import hmac
import json
import secrets
import socket
import socketserver
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import biometria, catalogo, datos, documento, qr, tarjeta

MAX_PDF = 50 * 1024 * 1024
INACTIVO = 600  # segundos sin noticias del panel antes de cerrarse
WEB = Path(__file__).parent / "web"
ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/pdf_imagen.js": ("pdf_imagen.js", "text/javascript; charset=utf-8"),
    "/estilo.css": ("estilo.css", "text/css; charset=utf-8"),
}
CABECERAS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
        "frame-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # en Windows dejaría que otro programa se quedara con el puerto

    def __init__(self, puerto=0):
        super().__init__(("127.0.0.1", puerto), Panel)
        self.token = secrets.token_urlsafe(32)
        self.codigo = secrets.token_urlsafe(32)  # de un solo uso: viaja en la dirección, que se ve en `ps`
        self.canjeado = False
        self._canje = threading.Lock()
        # «localhost» y no la IP: WebAuthn no admite direcciones IP.
        self.anfitrion = f"localhost:{self.server_port}"
        self._reservar_ipv6()
        self.retos = biometria.Retos(f"http://{self.anfitrion}")
        self.pdf = None  # solo el último documento, y solo en memoria
        self.ultima = time.monotonic()

    def server_bind(self):
        """Sin la consulta DNS que añade HTTPServer: en Mac puede retrasar el arranque medio minuto."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]

    def _reservar_ipv6(self):
        """El navegador prueba antes ::1: se ocupa el mismo puerto para que otro programa no pueda suplantarnos ahí."""
        self._ipv6 = None
        try:
            self._ipv6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self._ipv6.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self._ipv6.bind(("::1", self.server_port))
        except OSError as e:
            if e.errno not in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL):  # sin IPv6 en el equipo no hay nada que ocupar
                self.server_close()
                raise

    def server_close(self):
        super().server_close()
        if self._ipv6:
            self._ipv6.close()

    def canjear(self, codigo):
        """Cambia el código de la dirección por el token de sesión, una sola vez."""
        with self._canje:
            if not hmac.compare_digest(codigo.encode(), self.codigo.encode()):
                return None
            if self.canjeado:
                # Alguien más tenía el enlace: no se sabe quién llegó antes, así que se corta la sesión de ambos.
                self.token, self.pdf = secrets.token_urlsafe(32), None
                return None
            self.canjeado = True
            return self.token

    def service_actions(self):
        # Se abre desde un icono, sin terminal: al cerrar la pestaña no debe quedarse vivo.
        if time.monotonic() - self.ultima > INACTIVO:
            sys.exit(0)


class Panel(BaseHTTPRequestHandler):
    timeout = 30
    server_version, sys_version = "firma-dnie", ""

    def log_message(self, *_):
        pass  # sin registros: ni PIN, ni nombres de archivo

    def do_GET(self):
        if self.headers.get("Host") != self.server.anfitrion:
            return self._json(403, {"mensaje": "Origen no permitido"})
        if self.path in ESTATICOS:
            nombre, tipo = ESTATICOS[self.path]
            return self._enviar(200, tipo, (WEB / nombre).read_bytes())
        if not self._autorizado():
            return self._json(403, {"mensaje": "Sesión no válida. Vuelve a abrir el programa."})
        if self.path == "/api/estado":
            return self._json(200, tarjeta.estado())
        ruta = urlsplit(self.path)
        if ruta.path == "/api/organismos":
            consulta = parse_qs(ruta.query).get("buscar", [""])[0]
            return self._json(200, {
                "organismos": catalogo.buscar(consulta),
                "comunidades": catalogo.COMUNIDADES,
            })
        if self.path in ("/api/tecnico", "/api/biometria"):
            try:
                if self.path == "/api/biometria":
                    activa = biometria.credencial()
                    return self._json(200, {"id": activa and activa["id"]})
                return self._json(200, {"bloques": tarjeta.tecnico()})
            except tarjeta.ErrorFirma as e:
                return self._json(409, {"codigo": e.codigo, "mensaje": str(e)})
        if self.path == "/api/documento" and self.server.pdf:
            return self._enviar(200, "application/pdf", self.server.pdf)
        self._json(404, {"mensaje": "No existe"})

    def do_POST(self):
        # Host para el DNS rebinding, Origin y token para otras webs abiertas en el navegador.
        propio = (
            self.headers.get("Host") == self.server.anfitrion
            and self.headers.get("Origin") == f"http://{self.server.anfitrion}"
        )
        if propio and self.path == "/api/entrar":
            self.close_connection = True
            if token := self.server.canjear(self.headers.get("X-Token", "")):
                return self._json(200, {"token": token})
            return self._json(403, {"mensaje": "Este enlace ya se ha usado. Por seguridad se ha cerrado la sesión: abre el programa de nuevo."})
        if not propio or not self._autorizado():
            self.close_connection = True
            return self._json(403, {"mensaje": "Sesión no válida. Vuelve a abrir el programa."})
        accion = {
            "/api/documento": self._documento,
            "/api/firmar": self._firmar,
            "/api/pin": self._cambiar_pin,
            "/api/qr": self._qr,
            "/api/datos": self._datos,
            "/api/biometria/reto": self._reto,
            "/api/biometria/activar": self._activar,
            "/api/biometria/desactivar": self._desactivar,
            "/api/comprobar": lambda c: self._json(200, {"firmas": documento.comprobar(c)}),
            "/api/comprobar-anulacion": lambda c: self._json(200, {"firmas": documento.comprobar(c, en_linea=True)}),
        }.get(self.path)
        if not accion:
            return self._json(404, {"mensaje": "No existe"})
        try:
            largo = int(self.headers.get("Content-Length", ""))
        except ValueError:
            largo = -1
        if not 0 < largo <= MAX_PDF:
            self.close_connection = True
            return self._json(413, {"mensaje": "El archivo está vacío o pasa de 50 MB."})
        cuerpo = self.rfile.read(largo)
        if len(cuerpo) != largo:
            return self._json(400, {"mensaje": "El archivo ha llegado incompleto."})
        try:
            accion(cuerpo)
        except tarjeta.ErrorFirma as e:
            self._json(409, {"codigo": e.codigo, "mensaje": str(e)})
        except documento.PdfNoValido as e:
            self._json(422, {"codigo": "pdf", "mensaje": str(e)})
        except Exception as e:
            # Solo el tipo: el mensaje o la traza podrían arrastrar datos del usuario.
            self._json(500, {"codigo": "interno", "mensaje": f"Algo ha fallado ({type(e).__name__}). Vuelve a intentarlo."})

    def _qr(self, cuerpo):
        try:
            self._json(200, {"codigos": qr.leer(cuerpo)})
        except ValueError:
            self._json(400, {"mensaje": "No he podido leer esa imagen."})

    def _documento(self, pdf):
        avisos = documento.revisar(pdf)
        firmas = documento.comprobar(pdf)
        self.server.pdf = pdf
        self._json(200, {"huella": hashlib.sha256(pdf).hexdigest(), "avisos": avisos, "firmas": firmas,
                         "tecnico": documento.tecnico_documento(pdf)})

    def _firmar(self, cuerpo):
        huella, id_tarjeta, pin, prueba, ultimo = self._campos(cuerpo, "huella", "tarjeta", "pin", "biometria")
        pdf = self.server.pdf
        # Se firma exactamente lo que se enseñó: si el documento cambió, no se firma.
        if not pdf or huella != hashlib.sha256(pdf).hexdigest():
            raise tarjeta.ErrorFirma("otro_documento", "El documento ha cambiado. Vuelve a elegirlo.")
        biometria.exigir(self.server.retos, prueba, f"firmar {huella}")
        self._enviar(200, "application/pdf", tarjeta.firmar(pdf, id_tarjeta, pin, ultimo))

    def _cambiar_pin(self, cuerpo):
        id_tarjeta, pin, nuevo, prueba, ultimo = self._campos(cuerpo, "tarjeta", "pin", "nuevo", "biometria")
        biometria.exigir(self.server.retos, prueba, "pin")
        tarjeta.cambiar_pin(id_tarjeta, pin, nuevo, ultimo)
        self._json(200, {"mensaje": "PIN cambiado. Usa el nuevo en todos tus dispositivos."})

    def _datos(self, cuerpo):
        texto, _ = self._campos(cuerpo, "texto")
        self._json(200, {"fichas": datos.buscar(texto)})

    def _reto(self, cuerpo):
        para, _ = self._campos(cuerpo, "para")
        if not isinstance(para, str) or not para.isascii():
            raise tarjeta.ErrorFirma("peticion", "Petición mal formada.")
        self._json(200, {"reto": self.server.retos.crear(para)})

    def _activar(self, cuerpo):
        ident, clave, prueba, _ = self._campos(cuerpo, "id", "clave", "biometria")
        biometria.activar(self.server.retos, ident, clave, prueba)
        self._json(200, {"mensaje": "Protección activada."})

    def _desactivar(self, cuerpo):
        prueba, _ = self._campos(cuerpo, "biometria")
        biometria.desactivar(self.server.retos, prueba)
        self._json(200, {"mensaje": "Protección desactivada."})

    @staticmethod
    def _campos(cuerpo, *nombres):
        try:
            datos = json.loads(cuerpo)
            return *(datos[n] for n in nombres), datos.get("ultimo_intento") is True
        except (ValueError, KeyError, TypeError, AttributeError):
            raise tarjeta.ErrorFirma("peticion", "Petición mal formada.") from None

    def _autorizado(self):
        if not hmac.compare_digest(self.headers.get("X-Token", "").encode(), self.server.token.encode()):
            return False
        self.server.ultima = time.monotonic()
        return True

    def _json(self, codigo, datos):
        self._enviar(codigo, "application/json", json.dumps(datos).encode())

    def _enviar(self, codigo, tipo, cuerpo):
        self.send_response(codigo)
        for nombre, valor in CABECERAS.items():
            self.send_header(nombre, valor)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


def main():
    documento.raices()  # si alguien ha tocado las raíces, no arranca
    for intento in range(5):
        try:
            servidor = Servidor()
            break
        except OSError:  # el puerto elegido estaba ocupado en ::1
            if intento == 4:
                raise
    url = f"http://{servidor.anfitrion}/#{servidor.codigo}"
    print("Firma DNIe abierta en tu navegador. Pulsa Ctrl+C para cerrar.\nSi no se abre:", url, flush=True)
    webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
