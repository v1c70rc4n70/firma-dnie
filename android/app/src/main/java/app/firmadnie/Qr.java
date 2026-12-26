package app.firmadnie;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.NotFoundException;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.Result;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.multi.qrcode.QRCodeMultiReader;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.net.URI;
import java.net.URISyntaxException;
import java.nio.ByteBuffer;
import java.util.List;
import java.util.Map;

/** Equivale a firma_dnie/qr.py. */
final class Qr {
    private Qr() { }

    /** `cuerpo`: ancho y alto (uint16 big-endian) y los píxeles en gris, un byte cada uno. */
    static JSONArray leer(byte[] cuerpo, List<String> oficiales) throws JSONException {
        int ancho = 0, alto = 0;
        if (cuerpo.length >= 5) {
            ByteBuffer b = ByteBuffer.wrap(cuerpo);
            ancho = b.getShort() & 0xffff;
            alto = b.getShort() & 0xffff;
        }
        if (ancho == 0 || alto == 0 || (long) ancho * alto != cuerpo.length - 4) {
            throw new ErrorFirma("qr", "No he podido leer esa imagen.");
        }
        byte[] gris = java.util.Arrays.copyOfRange(cuerpo, 4, cuerpo.length);
        JSONArray salida = new JSONArray();
        try {
            var imagen = new BinaryBitmap(new HybridBinarizer(new PlanarYUVLuminanceSource(gris, ancho, alto, 0, 0, ancho, alto, false)));
            for (Result r : new QRCodeMultiReader().decodeMultiple(imagen,
                    Map.of(DecodeHintType.TRY_HARDER, true, DecodeHintType.POSSIBLE_FORMATS, List.of(BarcodeFormat.QR_CODE)))) {
                salida.put(analizar(r.getText(), oficiales));
            }
        } catch (NotFoundException e) {
            // sin códigos: lista vacía
        }
        return salida;
    }

    /** Oficial = https, sin usuario ni puerto raros, y dominio de la lista. */
    static JSONObject analizar(String texto, List<String> oficiales) throws JSONException {
        JSONObject dato = new JSONObject().put("texto", texto.substring(0, Math.min(2000, texto.length())))
            .put("dominio", JSONObject.NULL).put("oficial", false);
        // Los navegadores ignoran espacios y tratan «\» como «/»: con eso se puede fingir otro dominio.
        if (texto.chars().anyMatch(c -> Character.isWhitespace(c) || Character.isSpaceChar(c) || Character.isISOControl(c) || c == '\\')) {
            return dato;
        }
        URI url;
        try {
            url = new URI(texto);
        } catch (URISyntaxException e) {
            return dato;
        }
        String dominio = url.getHost(), esquema = url.getScheme();
        if (dominio == null || esquema == null || !(esquema.equalsIgnoreCase("https") || esquema.equalsIgnoreCase("http"))) {
            return dato;
        }
        String d = dominio.toLowerCase(java.util.Locale.ROOT);
        return dato.put("dominio", d).put("oficial", esquema.equalsIgnoreCase("https") && url.getRawUserInfo() == null
            && (url.getPort() == -1 || url.getPort() == 443) && oficiales.stream().anyMatch(o -> d.equals(o) || d.endsWith("." + o)));
    }
}
