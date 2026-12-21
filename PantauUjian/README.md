# PantauUjian v2 (prototipe)

Mendeteksi penggunaan ponsel saat ujian tatap muka (kertas). HP mahasiswa hanya mencatat **kapan layar menyala,
kapan layar mati, dan kapan kunci dibuka**. Isi HP dan kamera tidak pernah dibaca.

- `server/` : server + dashboard dosen (Python, tanpa pustaka tambahan) + halaman mahasiswa `/m`
- `android/` : aplikasi mahasiswa (Java). Aplikasi hibrida: kerangka native + antarmuka web dari server
- `tes/uji_server.py` : 46 pengujian otomatis untuk logika server

## 1. Jalankan server di laptop
1. Pasang Python 3.9 atau lebih baru. Di Windows, centang **Add Python to PATH**.
2. Buka terminal di folder `server`, jalankan: `python server.py`
3. Terminal menampilkan alamat dashboard dan **Kode daftar dosen** (6 karakter). Catat keduanya.
4. Buka http://localhost:8000. Pilih **Daftar dosen**, isi data, dan masukkan kode tadi. Sekali daftar, seterusnya cukup **Masuk**.
5. Jika Windows Firewall bertanya, izinkan Python pada jaringan **Private**.

Laptop dan HP harus berada di **satu jaringan** (hotspot HP lain atau router sendiri). Wi-Fi kampus sering memblokir
koneksi antarperangkat. Kode daftar dosen tersimpan di `pantau.db`; bisa ditetapkan sendiri lewat variabel `KODE_DOSEN`.

## 2. Pasang aplikasi (Android Studio)
Jika sebelumnya sudah memasang v1: ekstrak paket ini ke **folder baru** (mis. `C:\PantauUjian2`), jalankan server dari folder itu
(data lama tidak ikut, itu normal), lalu di Android Studio **Open** folder `android` yang baru. Setelah Gradle sync, tekan **Run**.
`applicationId` sama, jadi aplikasi lama diperbarui di tempat.
1. **Open** folder `android` (bukan `PantauUjian`). Tunggu *Gradle sync* selesai. Pustaka pemindai QR (ZXing) diunduh otomatis, perlu internet.
2. HP: aktifkan Opsi pengembang -> **Debugging USB**, colok, pilih perangkat, **Run**.
3. Untuk HP lain: **Build -> Build APK(s)**, kirim `app/build/outputs/apk/debug/app-debug.apk`.

## 3. Alur pemakaian
**Sekali per HP:** buka aplikasi, tekan **Pindai QR server**, arahkan ke QR di dashboard (menu **Hubungkan aplikasi**).
Setelah itu alamat server diingat; tidak perlu mengetik lagi.

**Dosen:** Masuk, **Buat ujian**, isi mata kuliah, kelas, jenis ujian, waktu mulai (sekarang atau terjadwal), durasi, dan batas layar menyala.
Tampilkan QR ujian di layar. Mahasiswa bisa bergabung mulai 30 menit sebelum jadwal. Saat waktu habis, semua mahasiswa otomatis
berstatus **selesai** dan ujian masuk **Riwayat** (bisa dibuka lagi, termasuk data kejadiannya).

**Mahasiswa:** **Buat akun** (nama, NIM, kata sandi) lalu **Masuk**. Tekan **Pindai QR ujian**. Matikan layar HP; pemantauan mulai
setelah layar pertama kali mati. Riwayat ujian (mata kuliah, kelas, status, jumlah pelanggaran) tampil di beranda.

## 3b. Jika aplikasi bermasalah
- **Layar putih atau "Server tidak terjangkau":** buka `http://ALAMAT-LAPTOP:8000/m` di **Chrome HP**. Bila tidak terbuka, masalahnya jaringan
  (Wi-Fi berbeda, firewall, atau alamat salah), bukan aplikasi. Alamat yang benar tampil di terminal server.
- **Mengatur ulang aplikasi:** Setelan HP, Aplikasi, PantauUjian, Penyimpanan, **Hapus data**. Alamat server tersimpan terhapus.
- **Aplikasi berhenti sendiri:** buka lagi. Layar "Aplikasi sempat berhenti" menampilkan pesan galatnya; foto layar itu untuk pengembang.
- **Redmi/Xiaomi menolak pasang via USB:** Opsi pengembang, aktifkan **Instal via USB** (perlu Akun Mi dan SIM), atau kirim `app-debug.apk` ke HP.

## 4. Aturan deteksi
- Kunci dibuka = pelanggaran. Layar menyala lebih lama dari batas (bawaan 5 detik) = pelanggaran.
- Layar menyala singkat 3 kali dalam 5 menit = peringatan.
- Tidak ada laporan 15 detik = terputus (data tetap disimpan di HP lalu dikirim ulang saat tersambung).
- Waktu kejadian dihitung server dari durasi yang dikirim HP, sehingga jam HP yang salah tidak memengaruhi hasil.

## 5. Mengumpulkan data penelitian
1. Jalankan skenario; pengamat mencatat jam dan apa yang sebenarnya terjadi.
2. Di dashboard, buka detail mahasiswa dan tandai tiap kejadian **Wajar** atau **Pelanggaran sebenarnya**.
3. Panel **Evaluasi pengamat** menghitung precision, recall, F1, dan alarm palsu (dengan selang kepercayaan 95%) untuk batas 0/3/5/7/10 detik.
4. Unduh CSV untuk arsip atau analisis lanjut: `python evaluasi.py kejadian_XXXXX.csv`
   (**anonimkan nama dan NIM** sebelum diunggah ke GitHub).

## 6. Pengaturan HP saat pengujian
- Kunci layar PIN/pola dengan waktu kunci **segera**; matikan buka kunci dengan wajah.
- Xiaomi, Oppo, Vivo, Realme: izinkan **mulai otomatis** dan baterai **tanpa batasan**.
- Untuk skenario notifikasi: matikan Jangan Ganggu dan aktifkan "nyalakan layar saat ada notifikasi".
- Catat pengaturan ini untuk setiap HP di naskah.

## 7. Menjalankan tes otomatis
`python tes/uji_server.py` (harus menampilkan `46 lolos, 0 gagal`).

## Keterbatasan (tulis juga di naskah)
- HP kedua atau HP tanpa aplikasi tidak terdeteksi. Hanya Android 8 ke atas.
- HTTP di jaringan lokal tidak terenkripsi (kata sandi dan token bisa disadap di jaringan terbuka). Untuk hosting gunakan HTTPS
  dan isi `SERVER_BAWAAN` di `MainActivity.java`.
- Aplikasi dihentikan paksa atau internet dimatikan hanya tampak sebagai "terputus".
- Akun mahasiswa tidak diverifikasi terhadap data kampus; pengawas perlu mencocokkan dengan daftar hadir.
- Gunakan data peserta hanya dengan persetujuan, dan hapus `server/pantau.db` setelah penelitian.

`server/qrcode.js`: qrcode-generator oleh Kazuhiko Arase (MIT). Pemindai QR: zxing-android-embedded (Apache 2.0).
