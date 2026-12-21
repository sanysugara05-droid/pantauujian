# PantauUjian – kode dan data pengujian pendahuluan

Naskah: *Rancang Bangun Sistem Pemantauan Penggunaan Ponsel Saat Ujian Berbasis Android dengan Analisis Batas Durasi Layar Menyala* (PORSENITEK 2026).

- `PantauUjian/` : server (Python), dashboard web, dan proyek Android. Cara menjalankan ada di `PantauUjian/README.md`.
- `data/hasil_simulasi_2026-12-21.csv` : jumlah kejadian yang ditandai pelanggaran pada tiap aturan (Tabel 2 naskah), dibaca dari panel "Simulasi batas durasi" dashboard.
- `data/kejadian_diketahui_2026-12-21.csv` : 5 dari 7 kejadian yang durasinya terbaca di garis waktu dashboard. Dua kejadian lain (durasi 3–5 detik) tidak terlihat pada tangkapan layar, sehingga tidak dicantumkan.
- `data/tangkapan_layar/` : tangkapan layar sesi uji.

Catatan: satu peserta (penulis), satu ponsel (vivo V2149, Android 11), satu sesi 5 menit, batas 5 detik. Label pengamat belum diisi, jadi precision dan recall belum dihitung.
