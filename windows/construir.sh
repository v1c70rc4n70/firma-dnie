#!/bin/sh
# Crea windows/salida/FirmaDNIe-Instalador.exe desde Linux. Necesita: uv, nsis, curl y unzip.
#   windows/construir.sh 0.1.0
set -eu
VERSION=$1
cd "$(dirname "$0")"
rm -rf salida; mkdir -p salida/python salida/app

# Python oficial «embebido», fijado por huella
PY=3.13.14
curl -fsSL --proto '=https' -o salida/py.zip "https://www.python.org/ftp/python/$PY/python-$PY-embed-amd64.zip"
echo "90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907  salida/py.zip" | sha256sum -c -
unzip -q salida/py.zip -d salida/python
# Solo estas rutas: ni variables de entorno ni otros Python del equipo influyen en lo que se carga
printf 'python313.zip\r\n.\r\nLib\\site-packages\r\n..\\app\r\n' > salida/python/python313._pth

uv pip install --quiet --target salida/python/Lib/site-packages --python-platform x86_64-pc-windows-msvc \
  --python-version 3.13 --only-binary :all: --require-hashes -r ../requirements.txt
cp -r ../firma_dnie salida/app/; cp ../LICENSE icono.ico salida/app/
find salida -name __pycache__ -type d -prune -exec rm -rf {} +

makensis -V2 -INPUTCHARSET UTF8 -DVERSION="$VERSION" instalador.nsi
(cd salida && sha256sum FirmaDNIe-Instalador.exe | tee FirmaDNIe-Instalador.exe.sha256)
