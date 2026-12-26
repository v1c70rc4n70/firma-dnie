package app.firmadnie;

import java.security.cert.X509Certificate;
import java.security.interfaces.RSAPublicKey;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.logging.Level;
import java.util.logging.Logger;

import javax.security.auth.callback.Callback;
import javax.security.auth.callback.CallbackHandler;
import javax.security.auth.callback.PasswordCallback;
import javax.security.auth.callback.UnsupportedCallbackException;

import es.gob.jmulticard.callback.CardWithRetriesPasswordCallback;
import es.gob.jmulticard.callback.CustomTextInputCallback;
import es.gob.jmulticard.card.AuthenticationModeLockedException;
import es.gob.jmulticard.card.BadPinException;
import es.gob.jmulticard.card.InvalidCardException;
import es.gob.jmulticard.card.dnie.BurnedDnieCardException;
import es.gob.jmulticard.card.dnie.Dnie;
import es.gob.jmulticard.card.dnie.DnieFactory;
import es.gob.jmulticard.card.dnie.DnieNfc;
import es.gob.jmulticard.card.icao.InvalidCanOrMrzException;
import es.gob.jmulticard.connection.ApduConnection;
import es.gob.jmulticard.connection.CardNotPresentException;
import es.gob.jmulticard.crypto.BcCryptoHelper;

/** Acceso al DNIe por NFC o lector USB con jMulticard. El PIN y el CAN nunca se guardan ni se registran. */
final class Tarjeta {
    private static final String CERT_FIRMA = "CertFirmaDigital", CERT_AC = "CertCAIntermediaDGP";
    static final String BLOQUEADO = "El PIN está bloqueado. Se desbloquea con tu huella en las máquinas del DNIe de las comisarías.";

    // Las trazas de jMulticard llevan respuestas de la tarjeta. Sin esta referencia, el ajuste se perdería.
    private static final Logger REGISTRO = Logger.getLogger("es.gob.jmulticard");

    static {
        REGISTRO.setLevel(Level.OFF);
    }

    private Tarjeta() { }

    /**
     * Entrega el PIN una sola vez. jMulticard se reintenta solo si pierde el canal, y cada verificación gasta un intento:
     * a los 3 fallos el DNIe se bloquea.
     */
    static final class PinUnico implements CallbackHandler {
        private final String can;
        private final boolean aceptaUltimo;
        private char[] pin;

        PinUnico(String can, String pin, boolean aceptaUltimo) {
            this.can = can;
            this.pin = pin.toCharArray();
            this.aceptaUltimo = aceptaUltimo;
        }

        @Override
        public void handle(Callback[] peticiones) throws UnsupportedCallbackException {
            for (Callback c : peticiones) {
                if (c instanceof CustomTextInputCallback) {
                    ((CustomTextInputCallback) c).setText(can);
                } else if (c instanceof PasswordCallback) {
                    if (pin == null) {
                        throw new ErrorFirma("tarjeta_fuera", "Se ha perdido el contacto con el DNI. No lo muevas y repite: no he vuelto a enviar el PIN.");
                    }
                    int quedan = c instanceof CardWithRetriesPasswordCallback ? ((CardWithRetriesPasswordCallback) c).getRetriesLeft() : -1;
                    if (quedan < 1 || quedan > 3) { // jMulticard no comprueba que la respuesta sea un contador
                        throw new ErrorFirma("tarjeta", "No he podido leer cuántos intentos de PIN quedan. No he gastado ninguno: recoloca el DNI y repite.");
                    }
                    if (quedan == 1 && !aceptaUltimo) {
                        throw new ErrorFirma("ultimo_intento", "Te queda UN intento de PIN. Si fallas, el DNI se bloquea. No he gastado ningún intento.");
                    }
                    ((PasswordCallback) c).setPassword(pin);
                    olvidar();
                } else {
                    throw new UnsupportedCallbackException(c);
                }
            }
        }

        void olvidar() {
            if (pin != null) java.util.Arrays.fill(pin, '\0');
            pin = null;
        }
    }

    private interface Tarea<T> {
        T hacer(Dnie dnie) throws Exception;
    }

    private static <T> T con(ApduConnection conexion, boolean nfc, PinUnico pin, Tarea<T> tarea) {
        try {
            // DnieFactory.getDnieNfc espera un ATR completo, pero en Android solo llegan los bytes históricos: se va directo.
            Dnie dnie = nfc ? new DnieNfc(conexion, null, new BcCryptoHelper(), pin)
                : DnieFactory.getDnie(conexion, null, new BcCryptoHelper(), pin, false);
            return tarea.hacer(dnie);
        } catch (Exception e) {
            throw traducir(e);
        } finally {
            pin.olvidar();
            try { // jMulticard deja el CAN en una variable estática
                var can = DnieNfc.class.getDeclaredField("paceInitValue");
                can.setAccessible(true);
                can.set(null, null);
            } catch (ReflectiveOperationException e) {
                throw new AssertionError(e); // jMulticard va fijado: solo puede pasar al actualizarlo
            }
            try {
                conexion.close();
            } catch (Exception e) {
                // la tarjeta ya no está
            }
        }
    }

    static byte[] firmar(ApduConnection conexion, boolean nfc, PinUnico pin, byte[] pdf) {
        return con(conexion, nfc, pin, dnie -> {
            X509Certificate cert = dnie.getCertificate(CERT_FIRMA);
            comprobarCertificado(cert, new Date());
            List<X509Certificate> cadena = new ArrayList<>(List.of(cert));
            if (dnie.getCertificate(CERT_AC) != null) cadena.add(dnie.getCertificate(CERT_AC));
            return Documento.firmar(pdf, cadena, datos -> dnie.sign(datos, "SHA256withRSA", dnie.getPrivateKey(CERT_FIRMA)));
        });
    }

    static void cambiarPin(ApduConnection conexion, boolean nfc, PinUnico pin, String actual, String nuevo) {
        con(conexion, nfc, pin, dnie -> dnie.changePIN(actual, nuevo));
    }

    /** El certificado de FIRMA (no repudio), nunca el de autenticación, y antes de gastar un intento de PIN. */
    static void comprobarCertificado(X509Certificate cert, Date ahora) {
        if (cert == null || cert.getKeyUsage() == null || !cert.getKeyUsage()[1]) {
            throw new ErrorFirma("sin_certificado", "Esta tarjeta no tiene certificado de firma.");
        }
        if (ahora.before(cert.getNotBefore()) || ahora.after(cert.getNotAfter())) {
            throw new ErrorFirma("caducado", "Los certificados de tu DNI están caducados. Se renuevan gratis en las máquinas de las comisarías.");
        }
        if (!(cert.getPublicKey() instanceof RSAPublicKey)) {
            throw sinCurva(null);
        }
    }

    private static ErrorFirma sinCurva(Throwable causa) {
        return new ErrorFirma("clave_no_admitida", "Tu DNI usa un tipo de clave que el móvil todavía no admite. Firma desde el ordenador.", causa);
    }

    static void comprobarFormato(String pin) {
        if (!pin.matches("[ -~]{4,16}")) {
            throw new ErrorFirma("pin_formato", "Revisa el PIN: no tiene un formato válido. No he gastado ningún intento.");
        }
    }

    static void comprobarCan(String can) {
        if (!can.matches("[0-9]{6}")) {
            throw new ErrorFirma("can", "El CAN son los 6 números que hay en la parte delantera del DNI, abajo a la derecha.");
        }
    }

    /** Motivo por el que un PIN nuevo no vale, o null. Mismas reglas que pin_debil en tarjeta.py. */
    static String pinDebil(String pin) {
        if (!pin.matches("[ -~]{12,16}")) return "El PIN nuevo debe tener entre 12 y 16 letras, números o símbolos, sin acentos ni ñ.";
        if (pin.chars().distinct().count() < 4) return "Ese PIN repite demasiado los mismos caracteres.";
        int salto = pin.charAt(1) - pin.charAt(0);
        for (int i = 1; i < pin.length(); i++) if (pin.charAt(i) - pin.charAt(i - 1) != salto) return null;
        return "Ese PIN es una secuencia fácil de adivinar.";
    }

    /** jMulticard envuelve las causas: se busca la primera que signifique algo para el usuario. */
    static RuntimeException traducir(Exception e) {
        for (Throwable t = e; t != null; t = t.getCause()) {
            if (t instanceof ErrorFirma) return (ErrorFirma) t;
            if (t instanceof BadPinException) return new ErrorFirma("pin_malo", "PIN incorrecto. A los 3 fallos seguidos el DNI se bloquea.", e);
            if (t instanceof AuthenticationModeLockedException) return new ErrorFirma("pin_bloqueado", BLOQUEADO, e);
            if (t instanceof InvalidCanOrMrzException) return new ErrorFirma("can", "El CAN no es correcto. Son los 6 números de la parte delantera del DNI, abajo a la derecha.", e);
            if (t instanceof CardNotPresentException) return new ErrorFirma("sin_tarjeta", "Mete el DNI en el lector, con el chip por delante.", e);
            if (t instanceof InvalidCardException || t instanceof BurnedDnieCardException) return new ErrorFirma("tarjeta_rara", "No reconozco la tarjeta. ¿Seguro que es un DNI electrónico?", e);
            if (t instanceof ClassCastException) return sinCurva(e);
        }
        return new ErrorFirma("tarjeta", "El DNI no ha completado la operación. Colócalo bien, no lo muevas y repite.", e);
    }
}
