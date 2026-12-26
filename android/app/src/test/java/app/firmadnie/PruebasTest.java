package app.firmadnie;

import static org.junit.Assert.*;

import com.tom_roush.pdfbox.cos.COSArray;
import com.tom_roush.pdfbox.cos.COSDictionary;
import com.tom_roush.pdfbox.cos.COSName;
import com.tom_roush.pdfbox.cos.COSString;
import com.tom_roush.pdfbox.pdmodel.PDDocument;
import com.tom_roush.pdfbox.pdmodel.PDPage;
import com.tom_roush.pdfbox.pdmodel.encryption.AccessPermission;
import com.tom_roush.pdfbox.pdmodel.encryption.StandardProtectionPolicy;

import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.asn1.x509.BasicConstraints;
import org.bouncycastle.asn1.x509.Extension;
import org.bouncycastle.asn1.x509.KeyUsage;
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter;
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.BeforeClass;
import org.junit.Test;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.qrcode.QRCodeWriter;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.math.BigInteger;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.security.cert.TrustAnchor;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Date;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

import javax.security.auth.callback.Callback;
import javax.security.auth.callback.PasswordCallback;

import es.gob.jmulticard.callback.CardWithRetriesPasswordCallback;
import es.gob.jmulticard.card.BadPinException;
import es.gob.jmulticard.connection.ApduConnection;

public class PruebasTest {
    private static final File WEB = new File(System.getProperty("web")), SALIDA = new File("build/firmados");
    private static final long DIA = 86_400_000L;
    private static KeyPair claveAc, clave;
    private static X509Certificate ac, cert;

    private static X509Certificate certificado(String cn, KeyPair de, int uso, boolean esAc, long desde, long hasta) throws Exception {
        long ahora = System.currentTimeMillis();
        var b = new JcaX509v3CertificateBuilder(new X500Name("CN=AC DE PRUEBA"), new BigInteger(64, new java.util.Random()),
            new Date(ahora + desde * DIA), new Date(ahora + hasta * DIA), new X500Name("CN=" + cn), de.getPublic());
        b.addExtension(Extension.keyUsage, true, new KeyUsage(uso));
        b.addExtension(Extension.basicConstraints, true, new BasicConstraints(esAc));
        return new JcaX509CertificateConverter().getCertificate(b.build(new JcaContentSignerBuilder("SHA256withRSA").build(claveAc.getPrivate())));
    }

    @BeforeClass
    public static void preparar() throws Exception {
        KeyPairGenerator g = KeyPairGenerator.getInstance("RSA");
        g.initialize(2048);
        claveAc = g.generateKeyPair();
        clave = g.generateKeyPair();
        ac = certificado("AC DE PRUEBA", claveAc, KeyUsage.keyCertSign, true, -9, 9);
        cert = certificado("ESPAÑOLA ESPAÑOLA\\, CARMEN (FIRMA)", clave, KeyUsage.nonRepudiation, false, -1, 1);
        SALIDA.mkdirs();
    }

    @Before
    public void confiar() {
        Documento.raices = Set.of(new TrustAnchor(ac, null));
    }

    @After
    public void olvidar() {
        Documento.raices = Set.of();
    }

    private interface Cambio {
        void hacer(PDDocument d) throws Exception;
    }

    private static byte[] pdf(Cambio cambio) throws Exception {
        try (PDDocument d = new PDDocument()) {
            d.addPage(new PDPage());
            cambio.hacer(d);
            ByteArrayOutputStream s = new ByteArrayOutputStream();
            d.save(s);
            return s.toByteArray();
        }
    }

    private static byte[] conClave(KeyPair k, byte[] datos) throws Exception {
        Signature s = Signature.getInstance("SHA256withRSA");
        s.initSign(k.getPrivate());
        s.update(datos);
        return s.sign();
    }

    private static byte[] firmar(byte[] pdf) throws Exception {
        return Documento.firmar(pdf, List.of(cert, ac), d -> conClave(clave, d));
    }

    private static String codigo(org.junit.function.ThrowingRunnable r) {
        return assertThrows(ErrorFirma.class, r).codigo;
    }

    @Test
    public void firmaDosVecesYSeComprueba() throws Exception {
        byte[] original = pdf(d -> { }), una = firmar(original), dos = firmar(una);
        assertArrayEquals(original, Arrays.copyOf(una, original.length));
        assertArrayEquals(una, Arrays.copyOf(dos, una.length));
        JSONArray f = Documento.comprobar(dos);
        assertEquals(2, f.length());
        for (int i = 0; i < 2; i++) {
            JSONObject o = f.getJSONObject(i);
            assertTrue(o.toString(), o.getBoolean("integra") && o.getBoolean("es_dnie"));
            assertEquals("ESPAÑOLA ESPAÑOLA, CARMEN (FIRMA)", o.getString("nombre"));
            assertEquals("sin_comprobar", o.getString("anulado"));
        }
        assertFalse(f.getJSONObject(0).getBoolean("completo"));
        assertTrue(f.getJSONObject(1).getBoolean("completo"));
        Files.write(new File(SALIDA, "una.pdf").toPath(), una); // los valida comprobar_firmas.py con otra biblioteca
        Files.write(new File(SALIDA, "dos.pdf").toPath(), dos);
    }

    @Test
    public void detectaCambios() throws Exception {
        byte[] f = firmar(pdf(d -> d.getDocumentInformation().setTitle("Pago de 100 euros")));
        byte[] tocado = f.clone();
        int i = new String(f, StandardCharsets.ISO_8859_1).indexOf("100 euros");
        tocado[i] = '9';
        assertFalse(Documento.comprobar(tocado).getJSONObject(0).getBoolean("integra"));
        byte[] pegado = Arrays.copyOf(f, f.length + 1);
        pegado[f.length] = '\n';
        assertFalse(Documento.comprobar(pegado).getJSONObject(0).getBoolean("completo"));
    }

    @Test
    public void soloEsDnieConRaizYUsoCorrectos() throws Exception {
        byte[] f = firmar(pdf(d -> { }));
        Documento.raices = Set.of();
        JSONObject o = Documento.comprobar(f).getJSONObject(0);
        assertTrue(o.getBoolean("integra"));
        assertFalse(o.getBoolean("es_dnie"));
        confiar();
        X509Certificate autenticacion = certificado("OTRO", clave, KeyUsage.digitalSignature, false, -1, 1);
        byte[] g = Documento.firmar(pdf(d -> { }), List.of(autenticacion, ac), d -> conClave(clave, d));
        assertFalse(Documento.comprobar(g).getJSONObject(0).getBoolean("es_dnie"));
    }

    @Test
    public void unaFirmaMalHechaNoSale() throws Exception {
        assertEquals("interno", codigo(() -> Documento.firmar(pdf(d -> { }), List.of(cert, ac), d -> conClave(claveAc, d))));
        assertEquals("pin_malo", codigo(() -> Documento.firmar(pdf(d -> { }), List.of(cert, ac), d -> { throw new BadPinException(2); })));
    }

    @Test
    public void rechazaLoQueNoDebeFirmar() throws Exception {
        assertEquals("pdf", codigo(() -> Documento.revisar("hola".getBytes())));
        assertEquals("pdf", codigo(() -> Documento.revisar(new byte[0])));
        assertEquals("pdf", codigo(() -> Documento.revisar("%PDF-1.7 roto".getBytes())));
        for (String usuario : List.of("", "x")) { // también el que se abre sin preguntar pero tiene restricciones
            byte[] c = pdf(d -> d.protect(new StandardProtectionPolicy("dueño", usuario, new AccessPermission())));
            assertEquals("pdf", codigo(() -> firmar(c)));
        }
        // Certificado con DocMDP P=1: nadie puede añadir nada.
        byte[] cerrado = new String(firmar(pdf(d -> { })), StandardCharsets.ISO_8859_1).getBytes(StandardCharsets.ISO_8859_1);
        try (PDDocument d = PDDocument.load(cerrado)) {
            COSDictionary params = new COSDictionary(), ref = new COSDictionary();
            params.setInt(COSName.P, 1);
            ref.setItem(COSName.getPDFName("TransformMethod"), COSName.getPDFName("DocMDP"));
            ref.setItem(COSName.getPDFName("TransformParams"), params);
            COSArray refs = new COSArray();
            refs.add(ref);
            d.getSignatureDictionaries().get(0).getCOSObject().setItem(COSName.getPDFName("Reference"), refs);
            ByteArrayOutputStream s = new ByteArrayOutputStream();
            d.save(s);
            assertTrue(assertThrows(ErrorFirma.class, () -> firmar(s.toByteArray())).getMessage().contains("no admite otra firma"));
        }
    }

    @Test
    public void avisaDeContenidoQuePuedeCambiar() throws Exception {
        assertEquals(0, Documento.revisar(pdf(d -> { })).getJSONArray("avisos").length());
        byte[] malo = pdf(d -> {
            COSDictionary js = new COSDictionary(), nota = new COSDictionary(), nombres = new COSDictionary();
            js.setItem(COSName.S, COSName.getPDFName("JavaScript"));
            js.setItem(COSName.getPDFName("JS"), new COSString("app.alert(1)"));
            nota.setItem(COSName.SUBTYPE, COSName.getPDFName("FreeText"));
            nota.setItem(COSName.getPDFName("Rect"), new COSArray());
            nota.setItem(COSName.A, js);
            COSArray notas = new COSArray();
            notas.add(nota);
            d.getPage(0).getCOSObject().setItem(COSName.ANNOTS, notas);
            nombres.setItem(COSName.getPDFName("EmbeddedFiles"), new COSDictionary());
            d.getDocumentCatalog().getCOSObject().setItem(COSName.getPDFName("Names"), nombres);
            d.getDocumentCatalog().getCOSObject().setItem(COSName.getPDFName("OCProperties"), new COSDictionary());
        });
        assertEquals(4, Documento.revisar(malo).getJSONArray("avisos").length());
    }

    private static CardWithRetriesPasswordCallback pregunta(int quedan) {
        var c = new CardWithRetriesPasswordCallback("PIN", false);
        c.setRetriesLeft(quedan);
        return c;
    }

    @Test
    public void elPinSoloSeEntregaUnaVez() throws Exception {
        var pin = new Tarjeta.PinUnico("123456", "clave-1234", false);
        PasswordCallback c = pregunta(3);
        pin.handle(new Callback[] {c});
        assertEquals("clave-1234", new String(c.getPassword()));
        assertEquals("tarjeta_fuera", codigo(() -> pin.handle(new Callback[] {pregunta(3)})));
    }

    @Test
    public void elUltimoIntentoPidePermiso() throws Exception {
        PasswordCallback c = pregunta(1);
        assertEquals("ultimo_intento", codigo(() -> new Tarjeta.PinUnico("", "clave-1234", false).handle(new Callback[] {c})));
        assertNull(c.getPassword());
        for (int raro : new int[] {-61, 0, 64}) { // contador ilegible: no se arriesga el PIN
            assertEquals("tarjeta", codigo(() -> new Tarjeta.PinUnico("", "clave-1234", true).handle(new Callback[] {pregunta(raro)})));
        }
        new Tarjeta.PinUnico("", "clave-1234", true).handle(new Callback[] {c});
        assertNotNull(c.getPassword());
    }

    @Test
    public void certificadoAntesDePedirElPin() throws Exception {
        Date hoy = new Date();
        Tarjeta.comprobarCertificado(cert, hoy);
        assertEquals("sin_certificado", codigo(() -> Tarjeta.comprobarCertificado(null, hoy)));
        assertEquals("sin_certificado", codigo(() -> Tarjeta.comprobarCertificado(certificado("X", clave, KeyUsage.digitalSignature, false, -1, 1), hoy)));
        assertEquals("caducado", codigo(() -> Tarjeta.comprobarCertificado(certificado("X", clave, KeyUsage.nonRepudiation, false, -3, -2), hoy)));
        KeyPairGenerator ec = KeyPairGenerator.getInstance("EC");
        ec.initialize(256);
        assertEquals("clave_no_admitida", codigo(() -> Tarjeta.comprobarCertificado(certificado("X", ec.generateKeyPair(), KeyUsage.nonRepudiation, false, -1, 1), hoy)));
    }

    @Test
    public void unaTarjetaRotaDaUnMensajeClaro() {
        var pin = new Tarjeta.PinUnico("123456", "clave-1234", false);
        assertEquals("tarjeta", codigo(() -> Tarjeta.firmar(null, true, pin, new byte[0])));
        assertEquals("tarjeta_fuera", codigo(() -> pin.handle(new Callback[] {pregunta(3)}))); // el PIN ya se ha borrado
    }

    @Test
    public void pinNuevoDebil() {
        for (String malo : List.of("corto", "111111111111", "abcdefghijkl", "contraseña-larga", "12345678901234567")) assertNotNull(malo, Tarjeta.pinDebil(malo));
        assertNull(Tarjeta.pinDebil("Gato-verde-77"));
    }

    /** Teléfono sin tarjeta: comprueba que nada llega al DNI si algo no cuadra. */
    private static final class SinTarjeta implements Panel.Telefono {
        int conexiones;
        boolean ilegible;
        @Override public JSONObject estado() throws org.json.JSONException { return new JSONObject().put("codigo", "listo").put("tarjetas", new JSONArray().put(new JSONObject().put("id", "nfc"))); }
        @Override public ApduConnection conectar(String t) { conexiones++; throw new ErrorFirma("cancelado", "no"); }
        @Override public void leyendo() { }
        @Override public void terminado() { }
        @Override public JSONArray tecnico() { return new JSONArray(); }
        @Override public int mostrar(byte[] pdf) throws Exception { if (ilegible) throw new java.io.IOException(); return 1; }
    }

    private static String pedir(Panel p, String ruta, JSONObject d) throws Exception {
        return new JSONObject(new String(p.atender(ruta, d.toString().getBytes(StandardCharsets.UTF_8)).cuerpo(), StandardCharsets.UTF_8)).optString("codigo");
    }

    @Test
    public void soloFirmaLoQueSeEnseno() throws Exception {
        SinTarjeta t = new SinTarjeta();
        Panel p = new Panel(t, List.of());
        byte[] doc = pdf(d -> { });
        JSONObject d = new JSONObject().put("tarjeta", "nfc").put("pin", "clave-1234").put("can", "123456").put("huella", Documento.huella(doc));
        assertEquals("otro_documento", pedir(p, "/api/firmar", d));
        assertEquals(200, p.atender("/api/documento", doc).codigo());
        assertEquals("otro_documento", pedir(p, "/api/firmar", new JSONObject(d.toString()).put("huella", "x")));
        assertEquals("can", pedir(p, "/api/firmar", new JSONObject(d.toString()).put("can", "12")));
        assertEquals("pin_formato", pedir(p, "/api/firmar", new JSONObject(d.toString()).put("pin", "ñ")));
        assertEquals("pin_debil", pedir(p, "/api/pin", new JSONObject(d.toString()).put("nuevo", "corto")));
        assertEquals(0, t.conexiones);
        assertEquals("cancelado", pedir(p, "/api/firmar", d));
        assertEquals("listo", pedir(p, "/api/estado", new JSONObject())); // el cerrojo se ha soltado
        t.ilegible = true;
        assertEquals(409, p.atender("/api/documento", doc).codigo());
        assertEquals("otro_documento", pedir(p, "/api/firmar", d));
        assertEquals(1, t.conexiones);
        assertEquals(404, p.atender("/otra", new byte[0]).codigo());
    }

    private static String leer(String archivo) throws Exception {
        return new String(Files.readAllBytes(new File(WEB, archivo).toPath()), StandardCharsets.UTF_8);
    }

    private static List<String> oficiales() throws Exception {
        var o = new JSONObject(leer("datos.json")).getJSONArray("oficiales");
        List<String> r = new java.util.ArrayList<>();
        for (int i = 0; i < o.length(); i++) r.add(o.getString(i));
        return r;
    }

    @Test
    public void enlacesTrampaNoSonOficiales() throws Exception {
        List<String> o = oficiales();
        for (String t : List.of("http://sede.dgt.gob.es/", "https://dgt-gob.es/", "https://sede.dgt.gob.es.multas.com/", "https://sede.dgt.gob.es@malo.com/",
                "https://malo.com/sede.dgt.gob.es", "https://migob.es/", "https://sede.dgt.gob.es:8443/", "https://sede.dgt.gób.es/",
                "https://malo.com\\.gob.es/", "https://malo.com\t.gob.es/", "javascript:alert(1)//.gob.es", "//sede.dgt.gob.es/", "https://[::1", "hola", "")) {
            assertFalse(t, Qr.analizar(t, o).getBoolean("oficial"));
        }
        var enlaces = Pattern.compile("<a href=\"([^\"]+)\"").matcher(leer("index.html"));
        int n = 0;
        for (; enlaces.find(); n++) assertTrue(enlaces.group(1), Qr.analizar(enlaces.group(1), o).getBoolean("oficial"));
        assertTrue(n > 30);
    }

    @Test
    public void leeQr() throws Exception {
        String url = "https://sede.agenciatributaria.gob.es/cotejo?csv=ABC";
        var m = new QRCodeWriter().encode(url, BarcodeFormat.QR_CODE, 300, 300);
        ByteBuffer b = ByteBuffer.allocate(4 + 90_000).putShort((short) 300).putShort((short) 300);
        for (int y = 0; y < 300; y++) for (int x = 0; x < 300; x++) b.put((byte) (m.get(x, y) ? 0 : 255));
        JSONObject q = Qr.leer(b.array(), oficiales()).getJSONObject(0);
        assertEquals(url, q.getString("texto"));
        assertTrue(q.getBoolean("oficial"));
        byte[] blanco = new byte[4 + 2500];
        Arrays.fill(blanco, (byte) 255);
        ByteBuffer.wrap(blanco).putShort((short) 50).putShort((short) 50);
        assertEquals(0, Qr.leer(blanco, List.of()).length());
        for (byte[] mala : List.of(new byte[0], new byte[] {0, 1, 0, 1}, new byte[] {0, 9, 0, 9, 1}, new byte[] {0, 0, 0, 0, 1})) {
            assertEquals("qr", codigo(() -> Qr.leer(mala, List.of())));
        }
    }
}
