package app.firmadnie;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.locks.ReentrantLock;

import es.gob.jmulticard.connection.ApduConnection;

/** Las mismas rutas que firma_dnie/__main__.py, sin servidor: las llama movil.js por el puente. */
final class Panel {
    static final int MAX_PDF = 50 * 1024 * 1024;

    record Respuesta(int codigo, String tipo, byte[] cuerpo) { }

    /** Lo que solo sabe hacer el teléfono. */
    interface Telefono {
        JSONObject estado() throws JSONException;
        /** Espera al DNI y devuelve la conexión, ya con permiso. */
        ApduConnection conectar(String tarjeta) throws Exception;
        void leyendo();
        void terminado();
        JSONArray tecnico() throws JSONException;
        /** Número de páginas; falla si el visor no puede enseñar el documento. */
        int mostrar(byte[] pdf) throws Exception;
    }

    private final Telefono telefono;
    private final List<String> oficiales;
    private final ReentrantLock cerrojo = new ReentrantLock(); // la tarjeta es única: una operación cada vez
    private volatile byte[] pdf; // solo el último documento, y solo en memoria
    private volatile boolean ultimoIntento;

    Panel(Telefono telefono, List<String> oficiales) {
        this.telefono = telefono;
        this.oficiales = oficiales;
    }

    Respuesta atender(String ruta, byte[] cuerpo) {
        try {
            if (cuerpo.length > MAX_PDF) return error(413, "pdf", "El archivo pasa de 50 MB.");
            return switch (ruta) {
                case "/api/estado" -> json(estado());
                case "/api/documento" -> json(documento(cuerpo));
                case "/api/firmar" -> new Respuesta(200, "application/pdf", firmar(campos(cuerpo)));
                case "/api/pin" -> json(cambiarPin(campos(cuerpo)));
                case "/api/comprobar" -> json(new JSONObject().put("firmas", Documento.comprobar(cuerpo)));
                case "/api/qr" -> json(new JSONObject().put("codigos", Qr.leer(cuerpo, oficiales)));
                case "/api/tecnico" -> json(new JSONObject().put("bloques", telefono.tecnico()));
                default -> error(404, "ruta", "No existe");
            };
        } catch (ErrorFirma e) {
            ultimoIntento |= e.codigo.equals("ultimo_intento");
            return error(409, e.codigo, e.getMessage());
        } catch (JSONException e) {
            return error(409, "peticion", "Petición mal formada.");
        } catch (Exception | StackOverflowError | OutOfMemoryError e) {
            // Solo el tipo: el mensaje o la traza podrían arrastrar datos del usuario.
            return error(500, "interno", "Algo ha fallado (" + e.getClass().getSimpleName() + "). Vuelve a intentarlo.");
        }
    }

    private JSONObject estado() throws JSONException {
        if (cerrojo.isLocked()) {
            return new JSONObject().put("codigo", "ocupado").put("mensaje", "El DNI está trabajando. No lo muevas.").put("tarjetas", new JSONArray());
        }
        JSONObject e = telefono.estado();
        JSONArray tarjetas = e.getJSONArray("tarjetas");
        for (int i = 0; i < tarjetas.length(); i++) {
            tarjetas.getJSONObject(i).put("pin_externo", false).put("bloqueada", false).put("pin_bajo", false).put("ultimo_intento", ultimoIntento);
        }
        return e;
    }

    private JSONObject documento(byte[] nuevo) throws Exception {
        pdf = null;
        JSONObject r = Documento.revisar(nuevo);
        try {
            r.put("paginas", telefono.mostrar(nuevo));
        } catch (Exception e) { // lo que no se puede leer no se firma
            throw new ErrorFirma("pdf", "No puedo enseñarte este PDF. Usa Imprimir → Guardar como PDF y prueba con la copia.", e);
        }
        pdf = nuevo;
        return r;
    }

    private byte[] firmar(JSONObject d) throws Exception {
        byte[] actual = pdf;
        // Se firma exactamente lo que se enseñó: si el documento cambió, no se firma.
        if (actual == null || !Documento.huella(actual).equals(d.getString("huella"))) {
            throw new ErrorFirma("otro_documento", "El documento ha cambiado. Vuelve a elegirlo.");
        }
        return conTarjeta(d, (c, nfc, pin) -> Tarjeta.firmar(c, nfc, pin, actual));
    }

    private JSONObject cambiarPin(JSONObject d) throws Exception {
        String actual = d.getString("pin"), nuevo = d.getString("nuevo"), motivo = Tarjeta.pinDebil(nuevo);
        if (motivo == null && nuevo.equals(actual)) motivo = "El PIN nuevo es igual que el actual.";
        if (motivo != null) throw new ErrorFirma("pin_debil", motivo);
        conTarjeta(d, (c, nfc, pin) -> {
            Tarjeta.cambiarPin(c, nfc, pin, actual, nuevo);
            return null;
        });
        return new JSONObject().put("mensaje", "PIN cambiado. Usa el nuevo en todos tus dispositivos.");
    }

    private interface Operacion {
        byte[] hacer(ApduConnection conexion, boolean nfc, Tarjeta.PinUnico pin);
    }

    private byte[] conTarjeta(JSONObject d, Operacion operacion) throws Exception {
        String tarjeta = d.getString("tarjeta"), pin = d.getString("pin"), can = d.optString("can");
        boolean nfc = tarjeta.equals("nfc");
        Tarjeta.comprobarFormato(pin);
        if (nfc) Tarjeta.comprobarCan(can);
        if (!cerrojo.tryLock()) throw new ErrorFirma("ocupado", "El DNI está ocupado. Espera un momento y repite.");
        try {
            ApduConnection conexion = telefono.conectar(tarjeta);
            telefono.leyendo();
            byte[] r = operacion.hacer(conexion, nfc, new Tarjeta.PinUnico(can, pin, d.optBoolean("ultimo_intento")));
            ultimoIntento = false;
            return r;
        } finally {
            telefono.terminado();
            cerrojo.unlock();
        }
    }

    private static JSONObject campos(byte[] cuerpo) throws JSONException {
        return new JSONObject(new String(cuerpo, StandardCharsets.UTF_8));
    }

    private static Respuesta json(JSONObject o) {
        return new Respuesta(200, "application/json", o.toString().getBytes(StandardCharsets.UTF_8));
    }

    private static Respuesta error(int estado, String codigo, String mensaje) {
        try {
            return new Respuesta(estado, "application/json", new JSONObject().put("codigo", codigo).put("mensaje", mensaje).toString().getBytes(StandardCharsets.UTF_8));
        } catch (JSONException e) {
            throw new AssertionError(e);
        }
    }
}
