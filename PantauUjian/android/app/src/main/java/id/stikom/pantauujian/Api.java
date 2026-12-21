package id.stikom.pantauujian;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/** Kirim JSON ke server PantauUjian. Panggil dari thread latar. */
final class Api {
    static final class Galat extends IOException {
        final int status;
        Galat(int status, String pesan) { super(pesan); this.status = status; }
    }

    static JSONObject get(String url) throws IOException, JSONException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(4000);
            c.setReadTimeout(4000);
            int status = c.getResponseCode();
            if (status >= 400) throw new Galat(status, "Galat " + status);
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            try (InputStream in = c.getInputStream()) {
                byte[] buf = new byte[4096];
                for (int n; (n = in.read(buf)) > 0; ) b.write(buf, 0, n);
            }
            return new JSONObject(b.toString("UTF-8"));
        } finally {
            c.disconnect();
        }
    }

    static JSONObject post(String url, JSONObject data) throws IOException, JSONException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(4000);
            c.setReadTimeout(4000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            try (OutputStream o = c.getOutputStream()) {
                o.write(data.toString().getBytes(StandardCharsets.UTF_8));
            }
            int status = c.getResponseCode();
            InputStream in = status < 400 ? c.getInputStream() : c.getErrorStream();
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            if (in != null) {
                byte[] buf = new byte[4096];
                for (int n; (n = in.read(buf)) > 0; ) b.write(buf, 0, n);
                in.close();
            }
            JSONObject hasil = new JSONObject(b.toString("UTF-8"));
            if (status >= 400) throw new Galat(status, hasil.optString("galat", "Galat " + status));
            return hasil;
        } finally {
            c.disconnect();
        }
    }
}
