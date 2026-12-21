"""Hitung kinerja tiap batas durasi (Tabel 2 naskah).
1. Unduh CSV dari dashboard.
2. Isi kolom label_pengamat dengan: pelanggaran  atau  wajar
3. python evaluasi.py kejadian_XXXXX.csv [file_lain.csv ...]
"""
import csv, sys

data = []
for nama in sys.argv[1:]:
    with open(nama, encoding='utf-8-sig') as f:
        teks = f.read()
    pemisah = ';' if teks.split('\n')[0].count(';') > 3 else ','   # Excel Indonesia memakai ;
    for r in csv.DictReader(teks.splitlines(), delimiter=pemisah):
        label = r['label_pengamat'].strip().lower()
        if label in ('pelanggaran', 'wajar'):
            data.append((r['perangkat'], float(r['durasi_detik'].replace(',', '.')), r['kunci_dibuka'] == '1', label == 'pelanggaran'))
if not data:
    sys.exit('Belum ada baris berlabel. Isi kolom label_pengamat dengan "pelanggaran" atau "wajar".')

persen = lambda a, b: f'{100 * a / b:6.1f}' if b else '     -'


def tabel(judul, baris):
    print(f'\n{judul} (n={len(baris)})\n T(dtk) | Precision | Recall |  F1    | Alarm palsu')
    for t in (3, 5, 7, 10):
        h = [(dibuka or d > t, y) for _, d, dibuka, y in baris]
        tp = sum(p and y for p, y in h); fp = sum(p and not y for p, y in h)
        fn = sum(y and not p for p, y in h); tn = sum(not p and not y for p, y in h)
        print(f' {t:5}  |  {persen(tp, tp + fp)}   | {persen(tp, tp + fn)} | {persen(2 * tp, 2 * tp + fp + fn)} | {persen(fp, fp + tn)}')


tabel('Semua ponsel', data)
for p in sorted({x[0] for x in data}):
    tabel(p, [x for x in data if x[0] == p])
