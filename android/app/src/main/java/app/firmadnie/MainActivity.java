package app.firmadnie;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.PendingIntent;
import android.content.ActivityNotFoundException;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.pdf.PdfRenderer;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;
import android.net.Uri;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.nfc.tech.IsoDep;
import android.os.Build;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;

import com.tom_roush.pdfbox.android.PDFBoxResourceLoader;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.cert.CertificateFactory;
import java.security.cert.TrustAnchor;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import es.gob.jmulticard.android.nfc.AndroidNfcConnection;
import es.gob.jmulticard.connection.ApduConnection;
import es.inteco.labs.android.usb.AndroidCCIDConnection;

public final class MainActivity extends Activity implements Panel.Telefono {
    // Dominio reservado por Android para contenido local: nada de esto sale a la red.
    private static final String ANFITRION = "appassets.androidplatform.net", ORIGEN = "https://" + ANFITRION;
    private static final String PERMISO_USB = "app.firmadnie.USB";
    private static final int ELEGIR = 1, GUARDAR = 2, CAMARA_WEB = 3, CAMARA_FOTO = 4;
    private static final int ESPERA = 60; // segundos para acercar el DNI
    private static final Map<String, String> TIPOS = Map.of("html", "text/html", "js", "text/javascript", "css", "text/css", "json", "application/json");
    private static final Map<String, String> CABECERAS = Map.of(
        "Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
            + "frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        "X-Content-Type-Options", "nosniff", "Referrer-Policy", "no-referrer", "Cache-Control", "no-store");
    private static final Object CANCELADO = new Object();

    private final ExecutorService hilos = Executors.newCachedThreadPool();
    private final Map<String, ByteArrayOutputStream> envios = new ConcurrentHashMap<>();
    private final Map<String, Panel.Respuesta> respuestas = new ConcurrentHashMap<>();
    private final BlockingQueue<Object> avisos = new ArrayBlockingQueue<>(1); // Tag, permiso USB o CANCELADO
    private WebView web;
    private Panel panel;
    private NfcAdapter nfc;
    private UsbManager usb;
    private PdfRenderer visor;
    private ValueCallback<Uri[]> eligiendo;
    private WebChromeClient.FileChooserParams queElegir;
    private PermissionRequest camaraWeb;
    private Uri foto;
    private byte[] porGuardar;

    private final BroadcastReceiver permisoUsb = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            avisos.offer(i.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false) ? PERMISO_USB : CANCELADO);
        }
    };

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"}) // solo carga las páginas de la propia app
    @Override
    protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        if (!BuildConfig.DEBUG) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE); // ni capturas ni miniatura con el PIN
        PDFBoxResourceLoader.init(getApplicationContext());
        nfc = NfcAdapter.getDefaultAdapter(this);
        usb = (UsbManager) getSystemService(USB_SERVICE);
        borrarFotos();
        ContextCompat.registerReceiver(this, permisoUsb, new IntentFilter(PERMISO_USB), ContextCompat.RECEIVER_NOT_EXPORTED);
        try {
            Documento.raices = raices();
            JSONArray lista = new JSONObject(new String(leer(getAssets().open("datos.json")), StandardCharsets.UTF_8)).getJSONArray("oficiales");
            List<String> oficiales = new ArrayList<>();
            for (int i = 0; i < lista.length(); i++) oficiales.add(lista.getString(i));
            panel = new Panel(this, oficiales);
        } catch (Exception e) {
            throw new IllegalStateException(e); // si alguien ha tocado las raíces, no arranca
        }
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setBackgroundColor(Color.TRANSPARENT);
        web.setWebViewClient(new Cliente());
        web.setWebChromeClient(new Ventanas());
        web.addJavascriptInterface(new Puente(), "Puente");
        FrameLayout marco = new FrameLayout(this); // el margen se pone fuera: WebView no aparta su contenido
        marco.setOnApplyWindowInsetsListener(MainActivity::margenes);
        marco.addView(web);
        setContentView(marco);
        web.loadUrl(ORIGEN + "/");
    }

    private static WindowInsets margenes(View v, WindowInsets i) {
        if (Build.VERSION.SDK_INT >= 30) {
            var m = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(m.left, m.top, m.right, m.bottom);
            return WindowInsets.CONSUMED;
        }
        return v.onApplyWindowInsets(i);
    }

    /** Las raíces de la Policía, fijadas por huella (las mismas que RAICES en documento.py). */
    private Set<TrustAnchor> raices() throws Exception {
        Map<String, String> huellas = Map.of(
            "ac-raiz-dnie-3.der", "024d93defe703a360c2e89a1244965eb467dd771ead77e467edbb3831efa546f",
            "ac-raiz-dnie-2.der", "c5c380eb9240fb36a16e15f5d6bad0bf611f6d03f0ef24229919e7d2d8126c11",
            "ac-raiz-dnie.der", "f5792110817a86d4fe244ac2a8b10b5b0bf4ce8626661ab984470a87879830f5");
        Set<TrustAnchor> r = new HashSet<>();
        for (var e : huellas.entrySet()) {
            byte[] der = leer(getAssets().open("raices/" + e.getKey()));
            if (!Documento.huella(der).equals(e.getValue())) throw new SecurityException("La raíz " + e.getKey() + " ha sido alterada");
            r.add(new TrustAnchor((X509Certificate) CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(der)), null));
        }
        return r;
    }

    private static byte[] leer(InputStream entrada) throws IOException {
        try (entrada) {
            ByteArrayOutputStream s = new ByteArrayOutputStream();
            byte[] b = new byte[65536];
            for (int n; (n = entrada.read(b)) > 0; ) s.write(b, 0, n);
            return s.toByteArray();
        }
    }

    /** Todo lo que pide la página se sirve desde aquí; cualquier otra dirección recibe un 404. */
    private final class Cliente extends WebViewClient {
        @Override
        public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest p) {
            Uri u = p.getUrl();
            if (!"https".equals(u.getScheme()) || !ANFITRION.equals(u.getHost())) return "blob".equals(u.getScheme()) || "data".equals(u.getScheme()) ? null : nada();
            String ruta = u.getPath() == null ? "/" : u.getPath();
            try {
                if (ruta.startsWith("/movil/r/")) {
                    Panel.Respuesta r = respuestas.remove(ruta.substring(9));
                    return r == null ? nada() : new WebResourceResponse(r.tipo(), null, r.codigo(), r.codigo() == 200 ? "OK" : "Error", CABECERAS, new ByteArrayInputStream(r.cuerpo()));
                }
                if (ruta.startsWith("/movil/pagina/")) {
                    return new WebResourceResponse("image/jpeg", null, 200, "OK", CABECERAS, new ByteArrayInputStream(pagina(Integer.parseInt(ruta.substring(14)))));
                }
                String archivo = ruta.equals("/") ? "index.html" : ruta.substring(1);
                String tipo = TIPOS.get(archivo.substring(archivo.lastIndexOf('.') + 1));
                if (tipo == null) return nada();
                return new WebResourceResponse(tipo, "utf-8", 200, "OK", CABECERAS, getAssets().open(archivo));
            } catch (Exception e) {
                return nada();
            }
        }

        private WebResourceResponse nada() {
            return new WebResourceResponse("text/plain", "utf-8", 404, "No existe", CABECERAS, new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest p) {
            if ("https".equals(p.getUrl().getScheme()) && !ANFITRION.equals(p.getUrl().getHost()) && p.hasGesture()) {
                abrir(new Intent(Intent.ACTION_VIEW, p.getUrl()).addCategory(Intent.CATEGORY_BROWSABLE));
            }
            return true;
        }
    }

    private void abrir(Intent i) {
        try {
            startActivity(i);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, "No hay ninguna app para abrirlo.", Toast.LENGTH_LONG).show();
        }
    }

    private final class Ventanas extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
            if (eligiendo != null) eligiendo.onReceiveValue(null);
            eligiendo = cb;
            queElegir = p;
            if (p.isCaptureEnabled() && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[] {Manifest.permission.CAMERA}, CAMARA_FOTO);
            } else {
                elegir();
            }
            return true;
        }

        @Override
        public void onPermissionRequest(PermissionRequest p) {
            boolean video = List.of(p.getResources()).contains(PermissionRequest.RESOURCE_VIDEO_CAPTURE);
            if (!video || !ANFITRION.equals(p.getOrigin().getHost())) {
                p.deny();
            } else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                p.grant(new String[] {PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            } else {
                camaraWeb = p;
                requestPermissions(new String[] {Manifest.permission.CAMERA}, CAMARA_WEB);
            }
        }
    }

    private void elegir() {
        boolean imagen = queElegir.getAcceptTypes().length > 0 && queElegir.getAcceptTypes()[0].startsWith("image/");
        Intent i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType(imagen ? "image/*" : "application/pdf")
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, queElegir.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
        foto = null;
        if (queElegir.isCaptureEnabled() && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            borrarFotos();
            File carpeta = new File(getCacheDir(), "fotos");
            if (carpeta.isDirectory() || carpeta.mkdirs()) {
                foto = FileProvider.getUriForFile(this, getPackageName() + ".fotos", new File(carpeta, System.nanoTime() + ".jpg"));
                i = Intent.createChooser(i, "Añadir fotos").putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[] {
                    new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, foto)
                        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION)});
            }
        }
        try {
            startActivityForResult(i, ELEGIR);
        } catch (ActivityNotFoundException e) {
            elegido(null);
        }
    }

    private void elegido(Uri[] uris) {
        if (eligiendo != null) eligiendo.onReceiveValue(uris);
        eligiendo = null;
    }

    /** Las fotos de documentos no se quedan en el móvil: se borran antes de la siguiente y al abrir o cerrar la app. */
    private void borrarFotos() {
        File[] viejas = new File(getCacheDir(), "fotos").listFiles();
        if (viejas != null) for (File f : viejas) f.delete();
    }

    @Override
    public void onRequestPermissionsResult(int que, String[] permisos, int[] r) {
        boolean si = r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED;
        if (que == CAMARA_FOTO) {
            elegir();
        } else if (que == CAMARA_WEB && camaraWeb != null) {
            if (si) camaraWeb.grant(new String[] {PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            else camaraWeb.deny();
            camaraWeb = null;
        }
    }

    @Override
    protected void onActivityResult(int que, int r, Intent datos) {
        if (que == ELEGIR) {
            Uri[] uris = null;
            if (r == RESULT_OK) {
                if (datos != null && datos.getClipData() != null) {
                    uris = new Uri[datos.getClipData().getItemCount()];
                    for (int i = 0; i < uris.length; i++) uris[i] = datos.getClipData().getItemAt(i).getUri();
                } else if (datos != null && datos.getData() != null) {
                    uris = new Uri[] {datos.getData()};
                } else if (foto != null) {
                    uris = new Uri[] {foto};
                }
            }
            elegido(uris);
        } else if (que == GUARDAR) {
            byte[] pdf = porGuardar;
            porGuardar = null;
            if (r != RESULT_OK || datos == null || datos.getData() == null) return;
            hilos.execute(() -> {
                String mensaje = "PDF guardado.";
                try (OutputStream s = getContentResolver().openOutputStream(datos.getData(), "wt")) {
                    s.write(pdf); // sin pdf si Android ha reiniciado la app mientras se elegía la carpeta
                } catch (Exception e) {
                    mensaje = "NO se ha guardado: ese archivo está vacío. Repite la firma y prueba en otra carpeta.";
                }
                String m = mensaje;
                runOnUiThread(() -> Toast.makeText(this, m, Toast.LENGTH_LONG).show());
            });
        }
    }

    /** Lo único que la página puede pedir a la app. Los datos llegan por trozos para no crear textos enormes. */
    private final class Puente {
        @JavascriptInterface
        public void trozo(String id, String base64) {
            byte[] b = Base64.decode(base64, Base64.NO_WRAP);
            ByteArrayOutputStream envio = envios.computeIfAbsent(id, k -> new ByteArrayOutputStream());
            if (envio.size() <= Panel.MAX_PDF) envio.write(b, 0, b.length); // pasado el límite, Panel lo rechaza
        }

        @JavascriptInterface
        public void pedir(String id, String ruta) {
            byte[] cuerpo = recibido(id);
            hilos.execute(() -> {
                respuestas.put(id, panel.atender(ruta, cuerpo));
                decir("listo", id);
            });
        }

        @JavascriptInterface
        public void guardar(String id, String nombre) {
            byte[] pdf = recibido(id);
            runOnUiThread(() -> {
                porGuardar = pdf;
                try {
                    startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                        .setType("application/pdf").putExtra(Intent.EXTRA_TITLE, nombre), GUARDAR);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "Este móvil no tiene gestor de archivos.", Toast.LENGTH_LONG).show();
                }
            });
        }

        @JavascriptInterface
        public void cancelar() {
            avisos.offer(CANCELADO);
        }

        private byte[] recibido(String id) {
            ByteArrayOutputStream b = envios.remove(id);
            return b == null ? new byte[0] : b.toByteArray();
        }
    }

    private void decir(String que, String dato) {
        runOnUiThread(() -> web.evaluateJavascript("movil." + que + "(" + JSONObject.quote(dato) + ")", null));
    }

    /* Panel.Telefono */

    private Map<String, UsbDevice> lectores() {
        Map<String, UsbDevice> r = new HashMap<>();
        if (usb == null) return r;
        for (UsbDevice d : usb.getDeviceList().values()) { // mismo criterio que AndroidCCIDConnection
            if (d.getDeviceClass() == 0 && d.getInterfaceCount() > 0 && d.getInterface(0).getInterfaceClass() == 0x0B) r.put("usb" + d.getDeviceName(), d);
        }
        return r;
    }

    @Override
    public JSONObject estado() throws JSONException {
        JSONArray tarjetas = new JSONArray();
        for (var l : lectores().entrySet()) {
            String nombre = l.getValue().getProductName();
            tarjetas.put(new JSONObject().put("id", l.getKey()).put("nombre", "DNI en el lector").put("lector", nombre == null ? "USB" : nombre).put("nfc", false));
        }
        boolean conLector = tarjetas.length() > 0, conNfc = nfc != null && nfc.isEnabled();
        if (conNfc) tarjetas.put(new JSONObject().put("id", "nfc").put("nombre", "DNI por contacto").put("lector", "NFC del móvil").put("nfc", true));
        String mensaje = conLector ? "Lector conectado. Mete el DNI con el chip por delante."
            : conNfc ? "Listo. Te diré cuándo acercar el DNI."
            : nfc != null ? "El NFC está apagado. Actívalo en Ajustes o conecta un lector USB."
            : "Este dispositivo no tiene NFC. Conecta un lector de DNI por USB.";
        return new JSONObject().put("codigo", tarjetas.length() > 0 ? "listo" : "sin_lector").put("mensaje", mensaje).put("tarjetas", tarjetas);
    }

    @Override
    public ApduConnection conectar(String tarjeta) throws Exception {
        avisos.clear();
        if (!tarjeta.equals("nfc")) {
            UsbDevice d = lectores().get(tarjeta);
            if (d == null) throw new ErrorFirma("sin_lector", "El lector ya no está conectado.");
            if (!usb.hasPermission(d)) {
                Intent i = new Intent(PERMISO_USB).setPackage(getPackageName());
                usb.requestPermission(d, PendingIntent.getBroadcast(this, 0, i, Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0));
                if (avisos.poll(ESPERA, TimeUnit.SECONDS) != PERMISO_USB) throw new ErrorFirma("cancelado", "Sin permiso para usar el lector no puedo seguir. No se ha hecho nada.");
            }
            return new AndroidCCIDConnection(usb, d);
        }
        if (nfc == null || !nfc.isEnabled()) throw new ErrorFirma("sin_lector", "Activa el NFC en Ajustes.");
        nfc.enableReaderMode(this, avisos::offer, NfcAdapter.FLAG_READER_NFC_A | NfcAdapter.FLAG_READER_NFC_B | NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK, null);
        decir("aviso", "acerca");
        Object t = avisos.poll(ESPERA, TimeUnit.SECONDS);
        if (t == null) throw new ErrorFirma("sin_tarjeta", "No he visto ningún DNI. No se ha hecho nada.");
        if (t == CANCELADO) throw new ErrorFirma("cancelado", "Operación cancelada. No se ha hecho nada.");
        if (!(t instanceof Tag) || IsoDep.get((Tag) t) == null) throw new ErrorFirma("tarjeta_rara", "Eso no es un DNI electrónico con contacto inalámbrico (3.0 o 4.0).");
        return new AndroidNfcConnection((Tag) t);
    }

    @Override
    public void leyendo() {
        decir("aviso", "leyendo");
    }

    @Override
    public void terminado() {
        decir("aviso", "");
        if (nfc != null) runOnUiThread(() -> { if (!isDestroyed()) nfc.disableReaderMode(this); });
    }

    @Override
    public JSONArray tecnico() throws JSONException {
        JSONArray b = new JSONArray().put(new JSONObject().put("titulo", "Este dispositivo").put("datos", new JSONObject()
            .put("Modelo", Build.MANUFACTURER + " " + Build.MODEL).put("Android", Build.VERSION.RELEASE).put("Firma DNIe", BuildConfig.VERSION_NAME)
            .put("NFC", nfc == null ? "no tiene" : nfc.isEnabled() ? "encendido" : "apagado")));
        for (UsbDevice d : lectores().values()) {
            b.put(new JSONObject().put("titulo", "Lector USB").put("datos", new JSONObject()
                .put("Nombre", String.valueOf(d.getProductName())).put("Fabricante", String.valueOf(d.getManufacturerName()))
                .put("Identificador", String.format("%04x:%04x", d.getVendorId(), d.getProductId()))));
        }
        return b;
    }

    @Override
    public synchronized int mostrar(byte[] pdf) throws Exception {
        if (visor != null) visor.close();
        visor = null;
        File f = File.createTempFile("ver", null, getCacheDir());
        try {
            try (OutputStream s = new FileOutputStream(f)) {
                s.write(pdf);
            }
            visor = new PdfRenderer(ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY));
        } finally {
            f.delete(); // sigue abierto para el visor, pero ya no está en el disco para nadie más
        }
        return visor.getPageCount();
    }

    private synchronized byte[] pagina(int n) {
        try (PdfRenderer.Page p = visor.openPage(n)) {
            int ancho = 1240, alto = Math.max(1, Math.min(4 * ancho, Math.round((float) ancho * p.getHeight() / p.getWidth())));
            Bitmap b = Bitmap.createBitmap(ancho, alto, Bitmap.Config.ARGB_8888);
            b.eraseColor(Color.WHITE);
            p.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
            ByteArrayOutputStream s = new ByteArrayOutputStream();
            b.compress(Bitmap.CompressFormat.JPEG, 88, s);
            b.recycle();
            return s.toByteArray();
        }
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.movil ? movil.atras() : false", r -> {
            if (!"true".equals(r)) moveTaskToBack(true); // cerrar de golpe perdería un documento firmado sin guardar
        });
    }

    @Override
    protected void onDestroy() {
        avisos.offer(CANCELADO);
        unregisterReceiver(permisoUsb);
        hilos.shutdown();
        borrarFotos();
        web.destroy();
        super.onDestroy();
    }
}
