package app.firmadnie;

/** Error con un mensaje apto para enseñar al usuario. No comprobada: así atraviesa jMulticard sin que la reinterprete. */
final class ErrorFirma extends RuntimeException {
    final String codigo;

    ErrorFirma(String codigo, String mensaje) {
        this(codigo, mensaje, null);
    }

    ErrorFirma(String codigo, String mensaje, Throwable causa) {
        super(mensaje, causa);
        this.codigo = codigo;
    }
}
