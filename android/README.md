# Firma DNIe para Android

La misma interfaz que en el ordenador (`firma_dnie/web`, sin copiarla), con la parte nativa en Java: `Tarjeta` habla con el DNI, `Documento` revisa, firma y comprueba, `Panel` hace de servidor sin red y `app/src/main/web/movil.js` une las dos.

**Sin permiso de Internet:** la app no puede enviar nada. Compruébalo con `aapt2 dump permissions`.

## Crear y probar

Hace falta JDK 17 o posterior, Python 3 y el SDK de Android (plataforma 36).

```sh
git submodule update --init
cd android
./gradlew :app:testDebugUnitTest :app:assembleDebug
../.entorno/bin/python comprobar_firmas.py   # valida con pyHanko los PDF que firman las pruebas
```

El APK queda en `app/build/outputs/apk/debug/`. Es solo para pruebas: para repartirlo hay que crear la versión `release` y firmarla con una clave propia que no se pierda ni se suba al repositorio.

Al cambiar una dependencia: `./gradlew --write-verification-metadata sha256 :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease` y revisar las huellas nuevas.

## Licencias

El código de esta carpeta es MIT, como el resto. El APK incluye además:

- [jMulticard](https://github.com/ctt-gob-es/jmulticard) 2.1, del Gobierno de España (LGPL 2.1+ o EUPL 1.1+), como submódulo fijado y sin su copia de BouncyCastle. `jmulticard/build.gradle.kts` corrige una línea al compilar. Puedes cambiarla por otra versión y recompilar.
- [PdfBox-Android](https://github.com/TomRoush/PdfBox-Android) y [ZXing](https://github.com/zxing/zxing) (Apache 2.0), y [BouncyCastle](https://www.bouncycastle.org/) (MIT).
