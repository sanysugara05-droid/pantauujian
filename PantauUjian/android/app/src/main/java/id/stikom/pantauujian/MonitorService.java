package id.stikom.pantauujian;

import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Mencatat layar menyala, layar mati, dan kunci dibuka selama ujian. Isi HP tidak pernah dibaca. */
public class MonitorService extends Service {
    static final String PREFS = "pantau";

    // Semua variabel di bawah hanya diubah di thread "kerja".
    private ScheduledExecutorService kerja;
    private SharedPreferences p;
    private PowerManager.WakeLock bangun;
    private WifiManager.WifiLock wifi;
    private String tokenMuat = "";  // token ujian yang sedang dipantau
    private boolean siap;           // true setelah layar pertama kali dimatikan
    private JSONObject aktif;       // layar sedang menyala
    private long aktifSejak;        // elapsedRealtime saat layar menyala
    private JSONArray riwayat = new JSONArray();  // belum diterima server
    // waktu tunda: dari layar menyala sampai server menjawab
    private final Set<String> terukur = new HashSet<>();
    private JSONObject tunda = new JSONObject();

    private final BroadcastReceiver penerima = new BroadcastReceiver() {
        @Override
        public void onReceive(Context c, Intent i) {
            final String aksi = i.getAction();
            final long saat = SystemClock.elapsedRealtime();
            final boolean terkunci = getSystemService(KeyguardManager.class).isKeyguardLocked();
            kerja.execute(() -> {
                try {
                    muatStatus();
                    if (Intent.ACTION_SCREEN_ON.equals(aksi)) menyala(saat, !terkunci);
                    else if (Intent.ACTION_SCREEN_OFF.equals(aksi)) mati(saat);
                    else if (Intent.ACTION_USER_PRESENT.equals(aksi)) dibuka(saat);
                    simpan();
                } catch (JSONException e) {
                    status("Galat: " + e.getMessage());
                }
                lapor();
            });
        }
    };

    /** Bila token berubah (ujian baru), mulai dari keadaan bersih. Bila sama, lanjutkan dari yang tersimpan. */
    private void muatStatus() {
        String t = p.getString("token", "");
        if (t.equals(tokenMuat)) return;
        tokenMuat = t;
        aktif = null;
        terukur.clear();
        tunda = new JSONObject();
        siap = false;
        riwayat = new JSONArray();
        if (t.equals(p.getString("token_status", ""))) {   // layanan hidup ulang untuk ujian yang sama
            siap = p.getBoolean("siap", false);
            try {
                riwayat = new JSONArray(p.getString("riwayat", "[]"));
            } catch (JSONException e) {
                riwayat = new JSONArray();
            }
        }
        // bila layanan hidup ulang saat HP sedang dipakai, catat mulai sekarang
        if (siap && getSystemService(PowerManager.class).isInteractive()) {
            try {
                menyala(SystemClock.elapsedRealtime(), !getSystemService(KeyguardManager.class).isKeyguardLocked());
            } catch (JSONException e) {
                status("Galat: " + e.getMessage());
            }
        }
    }

    private void menyala(long saat, boolean sudahTerbuka) throws JSONException {
        if (!siap || aktif != null) return;
        aktifSejak = saat;
        aktif = new JSONObject()
                .put("id", UUID.randomUUID().toString())
                .put("mulai", System.currentTimeMillis() - (SystemClock.elapsedRealtime() - saat))
                .put("sejak", saat)
                .put("dibuka", sudahTerbuka);
    }

    private void dibuka(long saat) throws JSONException {
        if (!siap) return;
        if (aktif == null) menyala(saat, true);
        aktif.put("dibuka", true);
    }

    private void mati(long saat) throws JSONException {
        if (!siap) {               // pemantauan mulai dari sini
            siap = true;
            return;
        }
        if (aktif == null) return;
        riwayat.put(isi(aktif, saat));
        aktif = null;
    }

    /** Lengkapi catatan yang sedang berjalan dengan durasinya (ms). */
    private JSONObject isi(JSONObject w, long sampai) throws JSONException {
        if (w == aktif) w.put("ms", sampai - aktifSejak);
        return w;
    }

    /** Salinan catatan dengan "lalu" = berapa ms sejak layar menyala, supaya server tidak bergantung pada jam HP. */
    private JSONObject denganLalu(JSONObject w, long sekarang) throws JSONException {
        JSONObject c = new JSONObject(w.toString());
        long sejak = w.optLong("sejak", -1);
        if (sejak >= 0 && sejak <= sekarang) c.put("lalu", sekarang - sejak);
        return c;
    }

    private void simpan() {
        p.edit().putBoolean("siap", siap).putString("riwayat", riwayat.toString())
                .putString("token_status", tokenMuat).apply();
    }

    private void status(String s) {
        p.edit().putString("status", s).apply();
    }

    private void lapor() {
        if (!p.getBoolean("jalan", false)) return;
        try {
            muatStatus();
            long sekarang = SystemClock.elapsedRealtime();
            JSONArray kirim = new JSONArray();
            for (int i = 0; i < riwayat.length(); i++) kirim.put(denganLalu(riwayat.getJSONObject(i), sekarang));
            JSONObject d = new JSONObject()
                    .put("token", tokenMuat)
                    .put("siap", siap)
                    .put("aktif", aktif == null ? JSONObject.NULL : denganLalu(isi(aktif, sekarang), sekarang))
                    .put("riwayat", kirim)
                    .put("tunda", tunda);
            JSONArray dikirim = new JSONArray(riwayat.toString());
            if (aktif != null) dikirim.put(aktif);
            JSONObject r = Api.post(p.getString("server", "") + "/api/lapor", d);
            if (r.optBoolean("selesai")) {
                berhenti("Ujian selesai. HP boleh digunakan.");
                return;
            }
            tunda = new JSONObject();
            for (int i = 0; i < dikirim.length(); i++) {
                JSONObject w = dikirim.getJSONObject(i);
                if (terukur.add(w.getString("id")))
                    tunda.put(w.getString("id"), SystemClock.elapsedRealtime() - w.getLong("sejak"));
            }
            Set<String> diterima = new HashSet<>();
            JSONArray a = r.getJSONArray("diterima");
            for (int i = 0; i < a.length(); i++) diterima.add(a.getString(i));
            JSONArray sisa = new JSONArray();
            for (int i = 0; i < riwayat.length(); i++) {
                JSONObject w = riwayat.getJSONObject(i);
                if (!diterima.contains(w.getString("id"))) sisa.put(w);
            }
            riwayat = sisa;
            simpan();
            status(siap ? "Pemantauan aktif. Jangan membuka HP."
                    : "Sekarang matikan layar (tombol power) lalu letakkan HP.");
        } catch (Api.Galat e) {
            if (e.status == 401) berhenti(e.getMessage());
            else status(e.getMessage());
        } catch (Exception e) {
            status("Koneksi ke server terputus, mencoba lagi…");
        }
    }

    private void berhenti(String pesan) {
        p.edit().putBoolean("jalan", false).putString("status", pesan).apply();
        stopSelf();
    }

    @Override
    public void onCreate() {
        super.onCreate();
        p = getSharedPreferences(PREFS, MODE_PRIVATE);
        kerja = Executors.newSingleThreadScheduledExecutor();

        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel("ujian", "Ujian berlangsung", NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(this, "ujian")
                .setSmallIcon(R.drawable.ic_stat)
                .setContentTitle("Ujian berlangsung")
                .setContentText("Penggunaan HP sedang dipantau")
                .setOngoing(true)
                .setContentIntent(PendingIntent.getActivity(this, 0,
                        new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE))
                .build();
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(1, n);

        // CPU harus tetap bekerja saat layar mati agar laporan berkala tidak berhenti
        bangun = getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pantauujian:sesi");
        bangun.acquire(4 * 60 * 60 * 1000L);
        wifi = ((WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE))
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "pantauujian:wifi");
        wifi.acquire();

        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_SCREEN_ON);
        f.addAction(Intent.ACTION_SCREEN_OFF);
        f.addAction(Intent.ACTION_USER_PRESENT);
        registerReceiver(penerima, f);

        kerja.scheduleWithFixedDelay(this::lapor, 0, 2, TimeUnit.SECONDS);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!p.getBoolean("jalan", false)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        kerja.execute(this::muatStatus);   // ujian baru bisa dimulai tanpa membuat ulang layanan
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        unregisterReceiver(penerima);
        kerja.shutdownNow();
        if (bangun.isHeld()) bangun.release();
        if (wifi.isHeld()) wifi.release();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
