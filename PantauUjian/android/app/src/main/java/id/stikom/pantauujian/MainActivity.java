package id.stikom.pantauujian;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.util.regex.Pattern;
import org.json.JSONObject;

/**
 * Aplikasi hibrida: kerangka native (izin, pemindai QR, layanan pemantau) + antarmuka web
 * yang disajikan server di alamat /m. Layanan pemantau tetap sepenuhnya native.
 */
public class MainActivity extends Activity {
    /** Isi alamat server tetap di sini bila nanti memakai hosting (mis. "https://ujian.contoh.ac.id"). */
    static final String SERVER_BAWAAN = "";
    private static final String HALAMAN_SETUP = "file:///android_asset/mulai.html";
    private static final Pattern POLA_SERVER = Pattern.compile("^https?://[A-Za-z0-9.\\-]+(:\\d{1,5})?$");
    private static final Pattern POLA_KODE = Pattern.compile("^[A-Za-z0-9]{0,8}$");
    private static final int MINTA_IZIN = 7;

    private SharedPreferences p;
    private WebView web;
    private String server = "";
    private final Handler utama = new Handler(Looper.getMainLooper());
    /** Bila halaman server tidak selesai dimuat dalam 12 detik, tampilkan halaman galat (bukan layar putih). */
    private final Runnable pengawas = () -> {
        web.stopLoading();
        tampilkanGalat();
    };

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        p = getSharedPreferences(MonitorService.PREFS, MODE_PRIVATE);
        // simpan jejak crash supaya bisa dibaca pada pembukaan berikutnya
        final Thread.UncaughtExceptionHandler lama = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try {
                StringWriter sw = new StringWriter();
                e.printStackTrace(new PrintWriter(sw));
                String teks = sw.toString();
                p.edit().putString("crash", teks.length() > 3500 ? teks.substring(0, 3500) : teks).commit();
            } catch (Throwable x) {
                // abaikan
            }
            if (lama != null) lama.uncaughtException(t, e);
        });
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(true);
        WebView.setWebContentsDebuggingEnabled(true);   // prototipe: boleh diperiksa lewat chrome://inspect
        web.addJavascriptInterface(new Jembatan(), "Android");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView v, String url, Bitmap ikon) {
                utama.removeCallbacks(pengawas);
                if (url.startsWith("http")) utama.postDelayed(pengawas, 12000);
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                utama.removeCallbacks(pengawas);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return !bolehMuat(r.getUrl());
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame() && !r.getUrl().toString().startsWith("file:")) tampilkanGalat();
            }

            @Override
            public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
                if (r.isForMainFrame() && e.getStatusCode() >= 400 && !r.getUrl().toString().startsWith("file:")) tampilkanGalat();
            }
        });

        server = p.getString("server_app", SERVER_BAWAAN);
        if (p.contains("crash")) {
            web.loadUrl(HALAMAN_SETUP + "?crash=1");
        } else if (!tanganiTautan(getIntent())) {
            muat("");
        }
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        setIntent(i);
        tanganiTautan(i);
    }

    private boolean bolehMuat(Uri u) {
        String s = u.toString();
        return s.startsWith("file:///android_asset/") || (!server.isEmpty() && s.startsWith(server + "/"));
    }

    /** Tautan pantauujian://gabung?server=...&kode=... (dari halaman /gabung di server). */
    private boolean tanganiTautan(Intent i) {
        Uri u = i == null ? null : i.getData();
        if (u == null || !"pantauujian".equals(u.getScheme())) return false;
        String s = u.getQueryParameter("server");
        String k = u.getQueryParameter("kode");
        if (s == null || !POLA_SERVER.matcher(s).matches()) return false;
        pasangServer(s, k == null ? "" : k);
        return true;
    }

    /** Server diperiksa dulu lewat /api/info; hanya bila menjawab alamatnya disimpan dan dimuat. */
    private void pasangServer(String alamat, final String kode) {
        String u = alamat;
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        final String url = u;
        if (!POLA_SERVER.matcher(url).matches() || !POLA_KODE.matcher(kode).matches()) {
            web.loadUrl(HALAMAN_SETUP + "?galat=1&server=" + Uri.encode(url));
            return;
        }
        new Thread(() -> {
            boolean ok;
            try {
                Api.get(url + "/api/info");
                ok = true;
            } catch (Exception e) {
                ok = false;
            }
            final boolean hasil = ok;
            runOnUiThread(() -> {
                if (hasil) {
                    server = url;
                    p.edit().putString("server_app", server).apply();
                    muat(kode);
                } else {
                    web.loadUrl(HALAMAN_SETUP + "?galat=1&server=" + Uri.encode(url));
                }
            });
        }).start();
    }

    private void muat(String kode) {
        if (server.isEmpty()) web.loadUrl(HALAMAN_SETUP);
        else web.loadUrl(server + "/m" + (kode.isEmpty() ? "" : "?kode=" + kode));
    }

    private void tampilkanGalat() {
        web.loadUrl(HALAMAN_SETUP + "?galat=1&server=" + Uri.encode(server));
    }

    private void js(final String kode) {
        web.post(() -> web.evaluateJavascript(kode, null));
    }

    @Override
    protected void onActivityResult(int req, int hasil, Intent data) {
        IntentResult r = IntentIntegrator.parseActivityResult(req, hasil, data);
        if (r != null) {
            String teks = r.getContents() == null ? "" : r.getContents();
            js("window.hasilQR&&window.hasilQR(" + JSONObject.quote(teks) + ")");
            return;
        }
        super.onActivityResult(req, hasil, data);
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("(window.tombolKembali&&window.tombolKembali())===true", v -> {
            if (!"true".equals(v)) moveTaskToBack(true);   // layanan pemantau tetap berjalan
        });
    }

    @Override
    protected void onDestroy() {
        web.removeJavascriptInterface("Android");
        web.destroy();
        super.onDestroy();
    }

    /** Fungsi yang bisa dipanggil dari JavaScript sebagai window.Android.*. Jalan di thread latar. */
    private final class Jembatan {
        @JavascriptInterface
        public String izin() {
            try {
                boolean notif = Build.VERSION.SDK_INT < 33
                        || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
                boolean baterai = getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName());
                boolean kamera = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
                return new JSONObject().put("notif", notif).put("baterai", baterai).put("kamera", kamera).toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void mintaIzin(final String jenis) {
            runOnUiThread(() -> {
                if ("notif".equals(jenis) && Build.VERSION.SDK_INT >= 33) {
                    requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, MINTA_IZIN);
                } else if ("kamera".equals(jenis)) {
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, MINTA_IZIN);
                } else if ("baterai".equals(jenis)) {
                    Intent i = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                            Uri.parse("package:" + getPackageName()));
                    try {
                        startActivity(i);
                    } catch (Exception e) {
                        startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
                    }
                }
            });
        }

        @JavascriptInterface
        public void pindaiQR() {
            runOnUiThread(() -> {
                try {
                    IntentIntegrator ii = new IntentIntegrator(MainActivity.this);
                    ii.setPrompt("Arahkan kamera ke kode QR");
                    ii.setBeepEnabled(false);
                    ii.setOrientationLocked(false);
                    ii.initiateScan();
                } catch (Exception e) {
                    js("window.galatNative&&window.galatNative(" + JSONObject.quote("Pemindai gagal dibuka: " + e) + ")");
                }
            });
        }

        @JavascriptInterface
        public void mulaiPantau(String alamat, String token) {
            p.edit().putString("server", alamat).putString("token", token)
                    .putBoolean("jalan", true).putString("status", "Menyiapkan pemantauan…").apply();
            Intent i = new Intent(MainActivity.this, MonitorService.class);
            startForegroundService(i);
        }

        @JavascriptInterface
        public void berhenti() {
            p.edit().putBoolean("jalan", false).apply();
            stopService(new Intent(MainActivity.this, MonitorService.class));
        }

        @JavascriptInterface
        public String status() {
            try {
                return new JSONObject().put("jalan", p.getBoolean("jalan", false))
                        .put("siap", p.getBoolean("siap", false))
                        .put("status", p.getString("status", "")).toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public String info() {
            try {
                return new JSONObject().put("perangkat", Build.MANUFACTURER + " " + Build.MODEL)
                        .put("android", Build.VERSION.RELEASE).put("versi", "2.1.1").toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void setServer(final String url, final String kode) {
            runOnUiThread(() -> pasangServer(url == null ? "" : url.trim(), kode == null ? "" : kode.trim()));
        }

        @JavascriptInterface
        public void gantiServer() {
            runOnUiThread(() -> {
                server = "";
                p.edit().remove("server_app").apply();
                web.loadUrl(HALAMAN_SETUP);
            });
        }

        @JavascriptInterface
        public String galatTerakhir() {
            return p.getString("crash", "");
        }

        @JavascriptInterface
        public void hapusGalat() {
            p.edit().remove("crash").apply();
        }

        @JavascriptInterface
        public void muatUlang() {
            runOnUiThread(() -> muat(""));
        }
    }
}
