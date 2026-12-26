# Firma DNIe

Firma PDF con tu DNI electrónico, con un lector USB barato o apoyándolo en el móvil. Sin subir nada a Internet y sin pelearte con el navegador.

![Panel con un documento listo para firmar](docs/panel.png)

> Proyecto independiente. **No es una aplicación oficial** de la Policía ni de la FNMT. Usa el controlador oficial de la FNMT para hablar con la tarjeta y, en Android, la biblioteca oficial jMulticard.

> **Estado: beta.** Probado con una tarjeta simulada. Falta confirmarlo con un DNIe físico en todos los sistemas: no lo uses aún para nada con plazo.

## Instalar

### Windows 10 y 11 (64 bits)

1. Descarga **FirmaDNIe-Instalador.exe** de la página de [Releases](https://github.com/v1c70rc4n70/firma-dnie/releases). No lo bajes de ningún otro sitio.
2. Ábrelo. Windows puede avisar de «editor desconocido», porque el instalador aún no lleva firma comercial: pulsa **Más información → Ejecutar de todas formas** solo si lo has bajado de esa página.
3. Elige qué programas oficiales instalar: controlador del DNIe, AutoFirma y Configurador de la FNMT. Los descarga de la web de cada organismo y solo los abre si son los auténticos.

Vale para cualquier edición de Windows 10 y 11 de 64 bits. No para Windows 7 u 8, que ya no reciben arreglos de seguridad, ni para equipos de 32 bits o con procesador ARM, porque faltan componentes para ellos.

Para comprobar que el archivo salió de este repositorio: `gh attestation verify FirmaDNIe-Instalador.exe -R v1c70rc4n70/firma-dnie`

### Linux y Mac

Ubuntu 24.04 o posterior, Debian 13, Fedora, openSUSE y derivadas, en PC de 64 bits. En Mac, solo con chip de Apple (M1 o posterior) y Python 3.12, 3.13 o 3.14 de [python.org](https://www.python.org/downloads/); el controlador de la FNMT pide macOS 26.

```sh
git clone https://github.com/v1c70rc4n70/firma-dnie
cd firma-dnie
./instalar.sh
```

Instala el controlador oficial (comprobando su huella), el programa y un icono: en el escritorio en Linux, en la carpeta Aplicaciones de tu usuario en Mac.

### Android (móvil y tableta)

Android 8 o posterior. Lee el DNI de dos maneras:

- **Por NFC**, sin lector: DNI 3.0 o 4.0 (expedidos desde 2015). Pide el CAN, los 6 números de la parte delantera del DNI, y el PIN.
- **Con un lector USB de contacto** y un adaptador USB-C (OTG).

No necesita controladores y **no tiene permiso de Internet**, así que no puede enviar tu documento a ningún sitio. A cambio, no puede consultar si un DNI está anulado ni buscar en datos.gob.es. Todavía no está en ninguna tienda ni en Releases: cómo crearla, en [android/README.md](android/README.md).

### iPhone y iPad

No hay versión. Haría falta una cuenta de pago de Apple y una biblioteca libre que lea el DNIe por NFC en iOS, y no he encontrado ninguna.

Cl@ve en Android sirve para identificarse en las sedes que admiten ese método; no es un certificado electrónico ni firma PDF. Esta aplicación no inicia ni recibe sesiones de Cl@ve. La autenticación se completa en el flujo oficial de la sede y en la app oficial Cl@ve.

| Plataforma | Estado (en ninguna se ha probado aún un DNIe físico) |
|---|---|
| Windows 10/11, PC x64 | Instalador y pruebas automáticas con DNI simulado. |
| Windows en ARM | No: el controlador x64 de la FNMT no se deja instalar y no hay componentes para ARM. |
| Ubuntu 24.04+, Debian 13, PC x86_64 | Instalador y pruebas automáticas con DNI simulado. |
| Fedora y openSUSE, PC x86_64 | Instalador; se comprueba que el controlador oficial carga. |
| Mac con chip de Apple | Instalador nuevo, con pruebas automáticas. |
| Mac con Intel, Linux en ARM | No: faltan componentes o controlador oficial. |
| Android 8+, móvil y tableta | App nueva: firma probada con claves simuladas y validada con otra biblioteca. Lectura por NFC y USB sin probar. |
| iPhone y iPad | No hay versión. |

## Qué hace

- **Firmar:** eliges el PDF, lo lees, escribes el PIN y guardas la copia firmada (PAdES, el formato europeo). Las firmas anteriores se conservan.
- **Foto a PDF:** añade hasta 20 fotos, recibe avisos locales sencillos de iluminación/detalle y crea un PDF A4; puedes pasarlo directamente al flujo de firma. Las fotos no salen de tu equipo. No reconoce el texto ni comprueba el contenido: revisa cada página antes de firmar.
- **Comprobar:** dice quién firmó un PDF, si se ha tocado después y, si quieres, si el DNI está anulado.
- **Claves:** pasos para DNIe, Cl@ve y FNMT, con instrucciones seguras para usarlas en otro dispositivo. La app no exporta claves privadas: el DNIe requiere la tarjeta física y Cl@ve/FNMT se gestionan desde sus canales y gestores oficiales.
- **Segundo candado (ordenador):** opcional, además del PIN del DNI, con Windows Hello, Touch ID o una llave USB. Según el equipo, se confirma con huella, cara o el PIN del equipo.
- **Seguridad:** cambia el PIN dentro del chip, así que vale en todos tus equipos. Si tu tarjeta no lo permite desde casa, te lo dice.
- **Códigos QR:** lee con la cámara o una foto el QR de un documento y dice si lleva a una web oficial antes de abrirla.
- **Trámites:** mapa esquemático de las 17 comunidades autónomas y Ceuta y Melilla, con enlaces a portales autonómicos y servicios públicos nacionales. Los trámites, consultas y pagos se completan en la sede oficial; la aplicación no guarda saldo, tarjetas, documentos de identidad ni datos de esos trámites.
- **Buscador:** filtra organismos y consulta el catálogo oficial de datos abiertos, [datos.gob.es](https://datos.gob.es/). Solo se conecta al catálogo cuando pulsas su botón.
- **Pantallas táctiles:** interfaz adaptable, con accesos rápidos, movimiento reducido si el dispositivo lo solicita e historial temporal de enlaces oficiales visitados en la sesión. No recibe alertas push ni consulta datos personales de miDGT o de las sedes.
- **API local:** rutas para estado del lector, catálogo, revisión y firma de PDF y lectura QR. Solo para la aplicación local; no es una API pública de la Administración.
- **Actividad:** ficha técnica de tarjeta, certificados, documento y firmas, y actividad de la sesión sin guardarla en disco.
- **Varios lectores:** si hay más de una tarjeta, eliges cuál usar.

## Qué lector comprar

Uno USB **de contacto** cuya ficha diga «DNIe 4.0». Los hay por menos de 15 €. Algunos modelos baratos solo leen los DNI antiguos.

## Seguridad

| Riesgo | Qué se hace |
|---|---|
| Robo de la clave | La clave privada no sale del chip. Firma la tarjeta, no el ordenador. |
| Bloquear el DNI | Cada petición gasta un intento como mucho. Avisa si hubo fallos y exige confirmar el último intento. |
| Fuga del PIN | No se guarda, no se registra y se borra del panel tras cada uso. |
| Que te cambien el documento | Se firman exactamente los bytes que se muestran, comprobados por SHA-256. |
| PDF con truco | Revisa todo el PDF y avisa de código, capas ocultas, adjuntos y formularios dinámicos. |
| Certificado equivocado | Solo usa el de firma, nunca el de autenticación, y solo si está vigente. |
| Identidad falsa | Solo da por DNIe lo que encadena con las raíces de la Policía, incluidas y fijadas por huella. |
| Que otra persona use tu DNI y tu PIN en tu equipo | Con el candado activado, cada firma exige huella, cara o el PIN del equipo, ligada a ese documento y de un solo uso (WebAuthn). La huella no sale del sensor. |
| Webs que ataquen el panel | Solo escucha en `127.0.0.1`, con enlace de un solo uso, token por sesión, control de `Host` y `Origin`, y CSP estricta. |
| QR que lleva a una web falsa | Solo ofrece abrir enlaces `https` a dominios de administraciones de una lista cerrada. |
| Dependencias alteradas | Versiones y huellas fijadas en `requirements.txt` y `android/gradle/verification-metadata.xml`. |

**Lo que no puede evitar:** un ordenador infectado puede capturar el PIN y mostrarte algo distinto de lo que firmas. El candado de huella protege este programa, no el chip: quien controle tu sesión puede quitarlo o usar otro programa. La fecha de la firma es la del equipo, no un sello de tiempo. La consulta de anulación solo se hace si la marcas; entonces se conecta a los servidores que indica el certificado. El buscador envía a datos.gob.es solo el texto que escribes.

¿Has encontrado un fallo de seguridad? Avisa en privado desde la pestaña **Security** del repositorio. Nunca envíes tu PIN ni documentos reales.

## Desarrollo

Las pruebas usan [SoftHSM2](https://github.com/softhsm/SoftHSMv2) como DNI simulado, con una autoridad falsa:

```sh
sudo apt install softhsm2
uv run pytest
```

El instalador de Windows se crea desde Linux con `windows/construir.sh 0.1.0`. Al publicar una etiqueta `v*`, GitHub lo construye, lo prueba en Windows y lo sube a Releases.

Cada lunes, GitHub revisa los enlaces oficiales y las descargas, y abre un aviso en Issues si algo ha cambiado. No se actualiza solo: una lista de webs de confianza no debe cambiar sin que alguien la mire.

## Licencia

[MIT](LICENSE). El controlador de la FNMT no forma parte de este repositorio y tiene su propia licencia.
