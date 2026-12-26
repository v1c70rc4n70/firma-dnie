package app.firmadnie;

import com.tom_roush.pdfbox.cos.COSArray;
import com.tom_roush.pdfbox.cos.COSBase;
import com.tom_roush.pdfbox.cos.COSDictionary;
import com.tom_roush.pdfbox.cos.COSName;
import com.tom_roush.pdfbox.cos.COSObject;
import com.tom_roush.pdfbox.pdmodel.PDDocument;
import com.tom_roush.pdfbox.pdmodel.interactive.digitalsignature.PDSignature;
import com.tom_roush.pdfbox.pdmodel.interactive.digitalsignature.SignatureOptions;

import org.bouncycastle.asn1.ASN1EncodableVector;
import org.bouncycastle.asn1.DERSet;
import org.bouncycastle.asn1.cms.Attribute;
import org.bouncycastle.asn1.cms.AttributeTable;
import org.bouncycastle.asn1.cms.CMSAttributes;
import org.bouncycastle.asn1.ess.ESSCertIDv2;
import org.bouncycastle.asn1.ess.SigningCertificateV2;
import org.bouncycastle.asn1.pkcs.PKCSObjectIdentifiers;
import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.asn1.x500.style.BCStyle;
import org.bouncycastle.asn1.x500.style.IETFUtils;
import org.bouncycastle.asn1.x509.AlgorithmIdentifier;
import org.bouncycastle.cert.X509CertificateHolder;
import org.bouncycastle.cert.jcajce.JcaCertStore;
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter;
import org.bouncycastle.cms.CMSProcessableByteArray;
import org.bouncycastle.cms.CMSSignedData;
import org.bouncycastle.cms.CMSSignedDataGenerator;
import org.bouncycastle.cms.DefaultSignedAttributeTableGenerator;
import org.bouncycastle.cms.SignerInformation;
import org.bouncycastle.cms.jcajce.JcaSignerInfoGeneratorBuilder;
import org.bouncycastle.cms.jcajce.JcaSimpleSignerInfoVerifierBuilder;
import org.bouncycastle.jce.provider.BouncyCastleProvider;
import org.bouncycastle.operator.ContentSigner;
import org.bouncycastle.operator.DefaultSignatureAlgorithmIdentifierFinder;
import org.bouncycastle.operator.bc.BcDigestCalculatorProvider;
import org.bouncycastle.util.Store;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.math.BigInteger;
import java.security.MessageDigest;
import java.security.cert.CertPathBuilder;
import java.security.cert.CertStore;
import java.security.cert.CollectionCertStoreParameters;
import java.security.cert.PKIXBuilderParameters;
import java.security.cert.TrustAnchor;
import java.security.cert.X509CertSelector;
import java.security.cert.X509Certificate;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.Collection;
import java.util.Collections;
import java.util.Deque;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;

/** Revisión, firma PAdES y comprobación de PDF. Equivale a firma_dnie/documento.py. */
final class Documento {
    interface Firmante {
        byte[] firmar(byte[] datos) throws Exception;
    }

    /** Hueco para la firma en el PDF: sobra para RSA de 2048 y dos certificados. */
    private static final int HUECO = 24_000;
    private static final String ETSI = "ETSI.CAdES.detached";
    private static final BouncyCastleProvider BC = new BouncyCastleProvider(); // el «BC» que trae Android está recortado

    private Documento() { }

    private static PDDocument abrir(byte[] pdf) {
        if (!new String(pdf, 0, Math.min(1024, pdf.length), java.nio.charset.StandardCharsets.ISO_8859_1).contains("%PDF-")) {
            throw new ErrorFirma("pdf", "Eso no es un PDF.");
        }
        PDDocument doc;
        try {
            doc = PDDocument.load(pdf);
        } catch (com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException e) {
            throw conContrasena();
        } catch (Exception | StackOverflowError e) { // un PDF hostil puede romper el lector de mil maneras
            throw new ErrorFirma("pdf", "El PDF está dañado. Ábrelo, usa Imprimir → Guardar como PDF y prueba con la copia.");
        }
        if (doc.isEncrypted()) {
            cerrar(doc);
            throw conContrasena();
        }
        return doc;
    }

    private static ErrorFirma conContrasena() {
        return new ErrorFirma("pdf", "El PDF tiene contraseña. Guarda una copia sin contraseña y prueba de nuevo.");
    }

    private static void cerrar(PDDocument doc) {
        try {
            doc.close();
        } catch (IOException e) {
            // solo libera memoria
        }
    }

    /** Valida el PDF y devuelve avisos sobre contenido que puede cambiar lo que se ve. */
    static JSONObject revisar(byte[] pdf) throws JSONException {
        PDDocument doc = abrir(pdf);
        try {
            JSONObject tecnico = new JSONObject().put("Tamaño", pdf.length + " bytes").put("Versión PDF", String.valueOf(doc.getVersion()))
                .put("Páginas", String.valueOf(doc.getNumberOfPages()));
            var info = doc.getDocumentInformation();
            poner(tecnico, "Título", info.getTitle());
            poner(tecnico, "Autor", info.getAuthor());
            poner(tecnico, "Creado con", info.getCreator());
            poner(tecnico, "Generado por", info.getProducer());
            return new JSONObject().put("huella", huella(pdf)).put("avisos", new JSONArray(avisos(doc.getDocumentCatalog().getCOSObject())))
                .put("tecnico", tecnico).put("firmas", comprobar(pdf));
        } catch (ErrorFirma e) {
            throw e;
        } catch (RuntimeException e) { // estructura hostil: mejor no firmar que firmar a ciegas
            throw new ErrorFirma("pdf", "No puedo revisar este PDF por dentro. Usa Imprimir → Guardar como PDF y prueba con la copia.", e);
        } finally {
            cerrar(doc);
        }
    }

    private static void poner(JSONObject o, String clave, String valor) throws JSONException {
        if (valor != null) o.put(clave, valor.substring(0, Math.min(200, valor.length())));
    }

    // Moverse por el documento o abrir un enlace no cambia lo que se ve; cualquier otra acción podría.
    private static final Set<String> INOCUAS = Set.of("GoTo", "URI");
    private static final Set<String> RARAS = Set.of("JavaScript", "Launch", "SubmitForm", "ImportData");

    private static boolean accionRara(COSDictionary d) {
        for (String clave : List.of("A", "OpenAction", "Next")) {
            COSBase accion = d.getDictionaryObject(COSName.getPDFName(clave));
            List<COSBase> lista = new ArrayList<>();
            if (accion instanceof COSArray) for (int i = 0; i < ((COSArray) accion).size(); i++) lista.add(((COSArray) accion).getObject(i));
            else lista.add(accion);
            for (COSBase a : lista) {
                if (a instanceof COSDictionary && ((COSDictionary) a).containsKey(COSName.S) && !INOCUAS.contains(((COSDictionary) a).getNameAsString(COSName.S))) return true;
            }
        }
        return d.containsKey(COSName.S) && RARAS.contains(String.valueOf(d.getNameAsString(COSName.S)));
    }

    /** Recorre todo el documento: el código puede colgar de una página, una nota o un campo. */
    private static Collection<String> avisos(COSBase raiz) {
        Set<String> avisos = new TreeSet<>();
        Set<COSBase> vistos = Collections.newSetFromMap(new IdentityHashMap<>());
        Deque<COSBase> pendientes = new ArrayDeque<>(List.of(raiz));
        while (!pendientes.isEmpty()) {
            COSBase o = pendientes.pop();
            if (o instanceof COSObject) o = ((COSObject) o).getObject();
            if (o == null || !vistos.add(o)) continue;
            if (o instanceof COSDictionary) { // incluye los flujos
                COSDictionary d = (COSDictionary) o;
                if (tiene(d, "JS") || tiene(d, "AA") || tiene(d, "JavaScript") || accionRara(d)) avisos.add("Lleva código o acciones que pueden cambiar lo que se ve.");
                if (tiene(d, "XFA")) avisos.add("Es un formulario dinámico: puede verse distinto en otro programa.");
                if (tiene(d, "OCProperties")) avisos.add("Tiene capas que pueden estar ocultas.");
                if (tiene(d, "EmbeddedFiles") || tiene(d, "EF")) avisos.add("Lleva archivos adjuntos que no se ven en la página.");
                if (notaOCampo(d)) avisos.add("Lleva notas o campos rellenables que quizá no se vean aquí. Ábrelo antes en tu lector de PDF.");
                for (COSBase v : d.getValues()) if (v != null) pendientes.push(v);
            } else if (o instanceof COSArray) {
                for (COSBase v : (COSArray) o) if (v != null) pendientes.push(v);
            }
        }
        return avisos;
    }

    /** El visor de Android no dibuja todas las anotaciones: se avisa de las que no son enlaces ni firmas. */
    private static boolean notaOCampo(COSDictionary d) {
        String tipo = tiene(d, "Rect") ? d.getNameAsString(COSName.SUBTYPE) : null;
        return tipo != null && !Set.of("Link", "Popup").contains(tipo) && !(tipo.equals("Widget") && "Sig".equals(d.getNameAsString(COSName.FT)));
    }

    private static boolean tiene(COSDictionary d, String clave) {
        return d.containsKey(COSName.getPDFName(clave));
    }

    /** Añade una firma PAdES y no la devuelve sin comprobarla. `cadena`: el certificado del firmante, primero. */
    static byte[] firmar(byte[] pdf, List<X509Certificate> cadena, Firmante firmante) throws Exception {
        int previas;
        ByteArrayOutputStream salida = new ByteArrayOutputStream(pdf.length + 2 * HUECO + 4096);
        PDDocument doc = abrir(pdf);
        try (SignatureOptions opciones = new SignatureOptions()) {
            previas = doc.getSignatureDictionaries().size();
            if (cerradoPorFirma(doc)) {
                throw new ErrorFirma("pdf", "Este PDF no admite otra firma: está cerrado por quien lo firmó antes.");
            }
            PDSignature firma = new PDSignature();
            firma.setFilter(PDSignature.FILTER_ADOBE_PPKLITE);
            firma.setSubFilter(COSName.getPDFName(ETSI));
            firma.setSignDate(Calendar.getInstance());
            opciones.setPreferredSignatureSize(HUECO);
            Exception[] fallo = new Exception[1];
            doc.addSignature(firma, contenido -> {
                try {
                    return cms(leerTodo(contenido), cadena, firmante);
                } catch (Exception e) { // PdfBox solo deja pasar IOException: se guarda la causa verdadera
                    fallo[0] = e;
                    throw new IOException(e);
                }
            }, opciones);
            try {
                doc.saveIncremental(salida);
            } catch (IOException e) {
                throw fallo[0] != null ? fallo[0] : e;
            }
        } finally {
            cerrar(doc);
        }
        byte[] firmado = salida.toByteArray();
        if (firmado.length <= pdf.length || !Arrays.equals(Arrays.copyOf(firmado, pdf.length), pdf)) {
            throw new ErrorFirma("interno", "El resultado no conserva el documento original. No lo uses.");
        }
        JSONArray firmas = comprobar(firmado);
        JSONObject ultima = firmas.optJSONObject(firmas.length() - 1);
        if (firmas.length() != previas + 1 || !ultima.getBoolean("integra") || !ultima.getBoolean("completo")) {
            throw new ErrorFirma("interno", "La firma no ha pasado la comprobación final. No uses ese archivo.");
        }
        return firmado;
    }

    /** Una certificación con DocMDP P=1 prohíbe cualquier cambio, también otra firma. */
    private static boolean cerradoPorFirma(PDDocument doc) throws IOException {
        for (PDSignature s : doc.getSignatureDictionaries()) {
            COSBase refs = s.getCOSObject().getDictionaryObject(COSName.getPDFName("Reference"));
            if (!(refs instanceof COSArray)) continue;
            for (int i = 0; i < ((COSArray) refs).size(); i++) {
                COSBase ref = ((COSArray) refs).getObject(i);
                if (!(ref instanceof COSDictionary) || !"DocMDP".equals(((COSDictionary) ref).getNameAsString(COSName.getPDFName("TransformMethod")))) continue;
                COSBase p = ((COSDictionary) ref).getDictionaryObject(COSName.getPDFName("TransformParams"));
                if (p instanceof COSDictionary && ((COSDictionary) p).getInt(COSName.P, 2) == 1) return true;
            }
        }
        return false;
    }

    private static byte[] leerTodo(java.io.InputStream e) throws IOException {
        ByteArrayOutputStream s = new ByteArrayOutputStream();
        byte[] b = new byte[65536];
        for (int n; (n = e.read(b)) > 0; ) s.write(b, 0, n);
        return s.toByteArray();
    }

    private static byte[] cms(byte[] contenido, List<X509Certificate> cadena, Firmante firmante) throws Exception {
        AlgorithmIdentifier algoritmo = new DefaultSignatureAlgorithmIdentifierFinder().find("SHA256withRSA");
        ContentSigner chip = new ContentSigner() {
            private final ByteArrayOutputStream datos = new ByteArrayOutputStream();
            @Override public AlgorithmIdentifier getAlgorithmIdentifier() { return algoritmo; }
            @Override public OutputStream getOutputStream() { return datos; }
            @Override public byte[] getSignature() {
                try {
                    return firmante.firmar(datos.toByteArray());
                } catch (Exception e) {
                    throw Tarjeta.traducir(e);
                }
            }
        };
        // PAdES exige ligar el certificado a la firma y prohíbe la fecha dentro del CMS (va en /M).
        ASN1EncodableVector extra = new ASN1EncodableVector();
        extra.add(new Attribute(PKCSObjectIdentifiers.id_aa_signingCertificateV2, new DERSet(
            new SigningCertificateV2(new ESSCertIDv2(MessageDigest.getInstance("SHA-256").digest(cadena.get(0).getEncoded()))))));
        var base = new DefaultSignedAttributeTableGenerator(new AttributeTable(extra));
        CMSSignedDataGenerator g = new CMSSignedDataGenerator();
        g.addSignerInfoGenerator(new JcaSignerInfoGeneratorBuilder(new BcDigestCalculatorProvider())
            .setSignedAttributeGenerator(p -> base.getAttributes(p).remove(CMSAttributes.signingTime))
            .build(chip, cadena.get(0)));
        g.addCertificates(new JcaCertStore(cadena));
        return g.generate(new CMSProcessableByteArray(contenido), false).getEncoded();
    }

    static volatile Set<TrustAnchor> raices = Set.of();

    /** Un resumen por firma, de la más antigua a la más nueva. La anulación no se consulta: la app no tiene Internet. */
    static JSONArray comprobar(byte[] pdf) throws JSONException {
        PDDocument doc = abrir(pdf);
        try {
            List<PDSignature> firmas = new ArrayList<>(doc.getSignatureDictionaries());
            firmas.sort((a, b) -> Long.compare(fin(a.getByteRange()), fin(b.getByteRange())));
            JSONArray salida = new JSONArray();
            for (PDSignature f : firmas) salida.put(comprobar(pdf, f));
            return salida;
        } catch (IOException e) {
            throw new ErrorFirma("pdf", "No puedo leer las firmas de este PDF.", e);
        } finally {
            cerrar(doc);
        }
    }

    private static long fin(int[] rango) {
        return rango != null && rango.length == 4 ? (long) rango[2] + rango[3] : 0;
    }

    private static JSONObject comprobar(byte[] pdf, PDSignature firma) throws JSONException {
        JSONObject tecnico = new JSONObject();
        JSONObject dato = new JSONObject().put("nombre", "Desconocido").put("emisor", "Desconocido").put("fecha", JSONObject.NULL)
            .put("tecnico", tecnico).put("integra", false).put("es_dnie", false).put("completo", false).put("anulado", "sin_comprobar");
        try {
            if (firma.getSignDate() != null) dato.put("fecha", firma.getSignDate().toInstant().toString());
            int[] r = firma.getByteRange();
            byte[] cms = contenidoFirma(pdf, r);
            CMSSignedData datos = new CMSSignedData(new CMSProcessableByteArray(cubierto(pdf, r)), cms);
            if (datos.getSignerInfos().size() != 1) return dato;
            SignerInformation si = datos.getSignerInfos().iterator().next();
            Store<X509CertificateHolder> almacen = datos.getCertificates();
            @SuppressWarnings("unchecked") Collection<X509CertificateHolder> suyos = almacen.getMatches(si.getSID());
            X509Certificate cert = convertir(suyos.iterator().next());
            dato.put("nombre", comun(cert.getSubjectX500Principal().getEncoded())).put("emisor", comun(cert.getIssuerX500Principal().getEncoded()));
            tecnico.put("Titular", cert.getSubjectX500Principal().getName()).put("Emisor", cert.getIssuerX500Principal().getName())
                .put("Número de serie", cert.getSerialNumber().toString(16).toUpperCase(java.util.Locale.ROOT))
                .put("Válido desde", cert.getNotBefore().toInstant().toString()).put("Válido hasta", cert.getNotAfter().toInstant().toString())
                .put("Huella SHA-256", huella(cert.getEncoded())).put("Formato", "/" + firma.getSubFilter()).put("Bytes firmados", Arrays.toString(r));
            boolean integra = si.verify(new JcaSimpleSignerInfoVerifierBuilder().setProvider(BC).build(cert.getPublicKey()));
            dato.put("integra", integra).put("completo", fin(r) == pdf.length);
            // «No repudio» es el uso del certificado de firma; el de autenticación no lo tiene.
            boolean[] uso = cert.getKeyUsage();
            dato.put("es_dnie", integra && uso != null && uso[1] && encadena(cert, almacen));
        } catch (Exception e) {
            dato.put("integra", false); // firma malformada: se muestra como no válida, nunca como buena
        }
        return dato;
    }

    /** El CMS tal como está en el hueco que deja ByteRange: si no es exactamente ese hueco, la firma no cubre lo que dice. */
    private static byte[] contenidoFirma(byte[] pdf, int[] r) {
        if (r == null || r.length != 4 || r[0] != 0 || r[1] <= 0 || r[2] <= r[1] + 2 || r[3] < 0 || fin(r) > pdf.length
            || pdf[r[1]] != '<' || pdf[r[2] - 1] != '>') throw new IllegalArgumentException("ByteRange");
        int n = r[2] - r[1] - 2;
        byte[] cms = new byte[n / 2];
        for (int i = 0; i < cms.length; i++) {
            int a = Character.digit(pdf[r[1] + 1 + 2 * i], 16), b = Character.digit(pdf[r[1] + 2 + 2 * i], 16);
            if (a < 0 || b < 0) throw new IllegalArgumentException("Contents");
            cms[i] = (byte) (a << 4 | b);
        }
        try (var asn1 = new org.bouncycastle.asn1.ASN1InputStream(cms)) { // detrás hay relleno de ceros
            return asn1.readObject().getEncoded();
        } catch (IOException e) {
            throw new IllegalArgumentException(e);
        }
    }

    private static byte[] cubierto(byte[] pdf, int[] r) {
        byte[] b = Arrays.copyOf(pdf, r[1] + r[3]);
        System.arraycopy(pdf, r[2], b, r[1], r[3]);
        return b;
    }

    private static boolean encadena(X509Certificate cert, Store<X509CertificateHolder> almacen) {
        if (raices.isEmpty()) return false;
        try {
            Set<X509Certificate> otros = new HashSet<>();
            for (X509CertificateHolder h : almacen.getMatches(null)) otros.add(convertir(h));
            X509CertSelector objetivo = new X509CertSelector();
            objetivo.setCertificate(cert);
            PKIXBuilderParameters p = new PKIXBuilderParameters(raices, objetivo);
            p.setRevocationEnabled(false);
            p.addCertStore(CertStore.getInstance("Collection", new CollectionCertStoreParameters(otros)));
            CertPathBuilder.getInstance("PKIX", BC).build(p);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private static X509Certificate convertir(X509CertificateHolder h) throws Exception {
        return new JcaX509CertificateConverter().setProvider(BC).getCertificate(h);
    }

    private static String comun(byte[] nombre) {
        var rdn = X500Name.getInstance(nombre).getRDNs(BCStyle.CN);
        return rdn.length == 0 ? "Desconocido" : IETFUtils.valueToString(rdn[0].getFirst().getValue()).replace("\\", "");
    }

    static String huella(byte[] datos) {
        try {
            return String.format("%064x", new BigInteger(1, MessageDigest.getInstance("SHA-256").digest(datos)));
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new AssertionError(e);
        }
    }
}
