#!/bin/sh
# Instala Firma DNIe en Linux (Ubuntu 24.04+, Debian 13, Fedora, openSUSE y derivadas) y en Mac con chip de Apple.
#   ./instalar.sh                    todo
#   ./instalar.sh --sin-controlador  solo el programa y su icono (no usa sudo)
set -eu
cd "$(dirname "$0")"
AQUI=$(pwd)
FNMT=https://www.sede.fnmt.gob.es/documents/d/sede
SISTEMA=$(uname -s)

# Baja un controlador oficial, versión 2.0.6. Si la FNMT cambia el archivo, la huella no cuadra y no se instala.
bajar() {
  TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT; chmod 755 "$TMP"
  curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 --proto '=https' -o "$TMP/$2" "$FNMT/$1"
  if command -v sha256sum >/dev/null; then HUELLA=$(sha256sum "$TMP/$2"); else HUELLA=$(shasum -a 256 "$TMP/$2"); fi
  [ "${HUELLA%% *}" = "$3" ] || { echo "El controlador descargado no es el esperado. No se instala." >&2; exit 1; }
}

if [ "$SISTEMA" = Darwin ]; then
  [ "$(uname -m)" = arm64 ] || { echo "Solo vale para Mac con chip de Apple (M1 o posterior)." >&2; exit 1; }
fi

if [ "${1:-}" != "--sin-controlador" ]; then
  if [ "$SISTEMA" = Darwin ]; then
    if [ ! -e /Library/Libpkcs11-fnmtdnie/lib/libpkcs11-fnmtdnie.so ]; then
      bajar libpkcs11-fnmtdnie-2-0-6.pkg dnie.pkg 0dc6433d73b21e1df90e1005e0a8767047211de2c257ebe5ae2ea06b2cc90958
      sudo installer -pkg "$TMP/dnie.pkg" -target /
    fi
  else
    [ "$(uname -m)" = x86_64 ] || { echo "La FNMT solo publica el controlador de Linux para PC de 64 bits (x86_64)." >&2; exit 1; }
    if command -v apt-get >/dev/null; then
      sudo apt-get update
      sudo apt-get install -y pcscd libccid pinentry-gnome3 python3-venv curl
      if [ ! -e /usr/lib/libpkcs11-fnmtdnie.so ]; then
        bajar libpkcs11-fnmtdnie_2-0-6_amd64.deb dnie.deb 8a55b31b0bc87421305aaf2e5011fed10d151fc086e67a3bcc509ca1b70ea8c7
        sudo apt-get install -y "$TMP/dnie.deb"
      fi
    else
      # El .rpm de la FNMT no va firmado: lo que lo autentica es la huella de arriba
      if command -v dnf >/dev/null; then
        sudo dnf install -y pcsc-lite pcsc-lite-ccid pinentry-gnome3 curl python3.14 # Fedora 45 trae 3.15
        RPM="dnf install -y --nogpgcheck"
      elif command -v zypper >/dev/null; then
        sudo zypper --non-interactive install pcsc-lite pcsc-ccid pinentry-gnome3 curl
        RPM="zypper --non-interactive install --allow-unsigned-rpm"
      else
        echo "No conozco este Linux. Instala el controlador de la FNMT a mano y repite con --sin-controlador." >&2; exit 1
      fi
      if [ ! -e /usr/lib64/libpkcs11-fnmtdnie.so ] && [ ! -e /usr/lib/libpkcs11-fnmtdnie.so ]; then
        bajar libpkcs11-fnmtdnie-2-0-6-1-x86_64.rpm dnie.rpm be9b61db864bd3fcdda1c357c2724e4a1779121ab61abf691387d812bad2abf4
        # shellcheck disable=SC2086 # son varias palabras a propósito
        sudo $RPM "$TMP/dnie.rpm"
      fi
      sudo systemctl enable --now pcscd.socket
    fi
  fi
fi

# Las dependencias fijadas en requirements.txt existen para Python 3.12, 3.13 y 3.14
PYTHON=
for p in python3 python3.14 python3.13 python3.12; do
  if "$p" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info < (3, 15))' 2>/dev/null; then PYTHON=$p; break; fi
done
[ -n "$PYTHON" ] || { echo "Hace falta Python 3.12, 3.13 o 3.14. En Mac se instala desde https://www.python.org/downloads/" >&2; exit 1; }
"$PYTHON" -m venv --clear .entorno
.entorno/bin/pip install --quiet --require-hashes --only-binary :all: -r requirements.txt

if [ "$SISTEMA" = Darwin ]; then
  APP="$HOME/Applications/Firma DNIe.app"
  mkdir -p "$APP/Contents/MacOS"
  cat > "$APP/Contents/Info.plist" <<FIN
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Firma DNIe</string>
<key>CFBundleIdentifier</key><string>app.firmadnie</string>
<key>CFBundleExecutable</key><string>firma-dnie</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
FIN
  printf '#!/bin/sh\ncd "%s" && exec .entorno/bin/python -m firma_dnie\n' "$AQUI" > "$APP/Contents/MacOS/firma-dnie"
  chmod 755 "$APP/Contents/MacOS/firma-dnie"
  echo "Listo. Abre «Firma DNIe» desde Launchpad o la carpeta Aplicaciones de tu usuario."
  exit 0
fi

escribir_icono() {
  cat > "$1" <<FIN
[Desktop Entry]
Type=Application
Name=Firma DNIe
Comment=Firma PDF con tu DNI electrónico
Exec="$AQUI/.entorno/bin/python" -m firma_dnie
Path=$AQUI
Icon=$AQUI/firma_dnie/web/icono.svg
Terminal=false
Categories=Office;
FIN
  chmod 755 "$1"
}
mkdir -p "$HOME/.local/share/applications"
escribir_icono "$HOME/.local/share/applications/firma-dnie.desktop"
ESCRITORIO=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
if [ -d "$ESCRITORIO" ]; then
  escribir_icono "$ESCRITORIO/Firma DNIe.desktop"
  gio set "$ESCRITORIO/Firma DNIe.desktop" metadata::trusted true 2>/dev/null || true
fi
echo "Listo. Abre «Firma DNIe» desde el escritorio o el menú."
