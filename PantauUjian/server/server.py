"""Server PantauUjian v2. Jalankan: python server.py   (tanpa pip install)"""
import csv, hashlib, io, json, math, os, re, secrets, socket, sqlite3, threading, time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('PORT', 8000))
PUTUS_MS = 15000            # tanpa laporan selama ini = koneksi terputus
JENDELA_MS = 5 * 60000      # aturan intipan berulang
BATAS_ULANG = 3
BUKA_AWAL_MS = 30 * 60000   # mahasiswa boleh bergabung 30 menit sebelum mulai
LOGIN_MS = 30 * 86400000
SANDI_ITER = 100_000
ABJAD = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

db = sqlite3.connect(os.environ.get('DB') or os.path.join(HERE, 'pantau.db'), check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript('''
create table if not exists pengaturan(k text primary key, v text);
create table if not exists pengguna(id integer primary key, peran text not null, uid text unique not null,
  nama text not null, sandi text not null, garam text not null, dibuat int);
create table if not exists login(token text primary key, pengguna int, dibuat int);
create table if not exists ujian(id integer primary key, kode text unique not null, dosen int not null,
  mata_kuliah text, kelas text, judul text, batas real, mulai int, selesai int, diakhiri int, dibuat int);
create table if not exists peserta(id integer primary key, ujian int not null, mahasiswa int not null, token text,
  perangkat text, android text, gabung int, terakhir int, siap int default 0, selesai int default 0,
  gabung_ulang int default 0, putus int default 0, putus_terlama int default 0, aktif text,
  unique(ujian, mahasiswa));
create table if not exists kejadian(peserta int, wid text, mulai int, durasi int, kunci_dibuka int,
  tunda int default 0, label text default '', primary key(peserta, wid));
create index if not exists i_peserta_token on peserta(token);
''')
kunci = threading.Lock()
now = lambda: int(time.time() * 1000)


class Galat(Exception):
    def __init__(self, pesan, status=400):
        self.pesan, self.status = pesan, status


class Mentah:
    def __init__(self, isi, tipe, nama=None):
        self.isi, self.tipe, self.nama = isi, tipe, nama


def satu(q, *a):
    return db.execute(q, a).fetchone()


def semua(q, *a):
    return db.execute(q, a).fetchall()


def ambil_kode_dosen():
    v = os.environ.get('KODE_DOSEN')
    if v:
        return v
    r = satu("select v from pengaturan where k='kode_dosen'")
    if r:
        return r['v']
    v = ''.join(secrets.choice(ABJAD) for _ in range(6))
    db.execute("insert into pengaturan values('kode_dosen',?)", (v,))
    db.commit()
    return v


KODE_DOSEN = ambil_kode_dosen()
gagal_masuk = {}   # uid -> (jumlah, waktu pertama)


# ---------- akun ----------
def hash_sandi(sandi, garam):
    return hashlib.pbkdf2_hmac('sha256', sandi.encode(), bytes.fromhex(garam), SANDI_ITER).hex()


def data_pengguna(p):
    return {'id': p['id'], 'peran': p['peran'], 'uid': p['uid'], 'nama': p['nama']}


def buat_login(p):
    token = secrets.token_hex(24)
    db.execute('insert into login values(?,?,?)', (token, p['id'], now()))
    db.execute('delete from login where dibuat<?', (now() - LOGIN_MS,))
    return {'token': token, 'pengguna': data_pengguna(p)}


def daftar(user, d, q):
    peran = d.get('peran')
    uid = str(d.get('id', '')).strip().lower()
    nama = ' '.join(str(d.get('nama', '')).split())
    sandi = str(d.get('sandi', ''))
    if peran not in ('dosen', 'mahasiswa'):
        raise Galat('Peran tidak valid')
    if not 2 <= len(nama) <= 60:
        raise Galat('Nama harus 2 sampai 60 huruf')
    if not re.fullmatch(r'[\w.@+-]{3,40}', uid):
        raise Galat('NIM atau ID hanya boleh huruf, angka, titik, dan strip (3 sampai 40 karakter)')
    if len(sandi) < 6:
        raise Galat('Kata sandi minimal 6 karakter')
    if peran == 'dosen' and not secrets.compare_digest(str(d.get('kode_dosen', '')).strip().upper().encode(), KODE_DOSEN.encode()):
        raise Galat('Kode pendaftaran dosen salah. Lihat di jendela terminal server.', 403)
    if satu('select 1 from pengguna where uid=?', uid):
        raise Galat('NIM atau ID ini sudah terdaftar. Silakan masuk.', 409)
    garam = secrets.token_hex(16)
    cur = db.execute('insert into pengguna(peran,uid,nama,sandi,garam,dibuat) values(?,?,?,?,?,?)',
                     (peran, uid, nama, hash_sandi(sandi, garam), garam, now()))
    return buat_login(satu('select * from pengguna where id=?', cur.lastrowid))


def masuk(user, d, q):
    uid = str(d.get('id', '')).strip().lower()
    t = now()
    n, awal = gagal_masuk.get(uid, (0, t))
    if t - awal > 300000:
        n, awal = 0, t
    if n >= 5:
        raise Galat('Terlalu banyak percobaan. Coba lagi beberapa menit lagi.', 429)
    p = satu('select * from pengguna where uid=?', uid)
    if not p or not secrets.compare_digest(hash_sandi(str(d.get('sandi', '')), p['garam']), p['sandi']):
        gagal_masuk[uid] = (n + 1, awal)
        raise Galat('NIM/ID atau kata sandi salah', 401)
    gagal_masuk.pop(uid, None)
    return buat_login(p)


def keluar(user, d, q):
    db.execute('delete from login where pengguna=? and token=?', (user['id'], user['_token']))
    return {}


# ---------- aturan ----------
def selesai_efektif(u):
    return min(u['selesai'], u['diakhiri']) if u['diakhiri'] else u['selesai']


def status_ujian(u, t):
    if u['diakhiri'] or t >= u['selesai']:
        return 'selesai'
    return 'dijadwalkan' if t < u['mulai'] else 'berlangsung'


def info_ujian(u, t=None):
    t = t or now()
    d = satu('select nama from pengguna where id=?', u['dosen'])
    return {'kode': u['kode'], 'mata_kuliah': u['mata_kuliah'], 'kelas': u['kelas'], 'judul': u['judul'],
            'batas': u['batas'], 'mulai': u['mulai'], 'selesai': selesai_efektif(u), 'selesai_rencana': u['selesai'],
            'status': status_ujian(u, t), 'dosen': d['nama'] if d else '', 'waktu_server': t}


def jenis(k, batas):
    if k['kunci_dibuka']:
        return 'dibuka'
    return 'lama' if k['durasi'] > batas * 1000 else 'singkat'


def berulang(waktu):
    waktu = sorted(waktu)
    return any(waktu[i + BATAS_ULANG - 1] - waktu[i] <= JENDELA_MS for i in range(len(waktu) - BATAS_ULANG + 1))


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * (c - r) / d, 1), round(100 * (c + r) / d, 1)]


KONFIG = [('Langsung (0 dtk)', 0), ('3 dtk', 3), ('5 dtk', 5), ('7 dtk', 7), ('10 dtk', 10), ('Hanya kunci dibuka', None)]


def evaluasi(data):
    """data: daftar (detik, kunci_dibuka, benar_pelanggaran) dari label pengamat."""
    persen = lambda a, b: round(100 * a / b, 1) if b else None
    hasil = []
    for nama, T in KONFIG:
        tp = fp = fn = tn = 0
        for d, b, y in data:
            p = bool(b) or (T is not None and d > T)
            tp += p and y
            fp += p and not y
            fn += (not p) and y
            tn += (not p) and not y
        hasil.append({'nama': nama, 't': T, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
                      'precision': persen(tp, tp + fp), 'recall': persen(tp, tp + fn),
                      'f1': persen(2 * tp, 2 * tp + fp + fn), 'alarm_palsu': persen(fp, fp + tn),
                      'ci_precision': wilson(tp, tp + fp), 'ci_recall': wilson(tp, tp + fn),
                      'ci_alarm': wilson(fp, fp + tn)})
    return {'n': len(data), 'positif': sum(1 for x in data if x[2]), 'hasil': hasil}


def grafik(u, titik, t):
    awal = u['mulai']
    akhir = min(t, selesai_efektif(u))
    total = max(1, (akhir - awal) // 60000 + 1)
    lebar = 1 if total <= 90 else 2 if total <= 180 else 5
    n = (total + lebar - 1) // lebar
    bar = [[0, 0] for _ in range(n)]
    for m, langgar in titik:
        i = (m - awal) // (lebar * 60000)
        if 0 <= i < n:
            bar[i][0 if langgar else 1] += 1
    return {'awal': awal, 'lebar_ms': lebar * 60000, 'langgar': [b[0] for b in bar], 'singkat': [b[1] for b in bar]}


def keadaan(u):
    t = now()
    st = status_ujian(u, t)
    batas = u['batas']
    mhs, titik, berlabel, semua_k = [], [], [], []
    for p in semua('select p.*, m.nama, m.uid from peserta p join pengguna m on m.id=p.mahasiswa where p.ujian=? order by m.nama', u['id']):
        ks = semua('select * from kejadian where peserta=? order by mulai', p['id'])
        selesai = bool(p['selesai']) or st == 'selesai'
        daftar_k = [{'wid': k['wid'], 'mulai': k['mulai'], 'detik': round(k['durasi'] / 1000, 1),
                     'jenis': jenis(k, batas), 'label': k['label']} for k in ks]
        langgar = sum(x['jenis'] != 'singkat' for x in daftar_k)
        putus = not selesai and t - p['terakhir'] > PUTUS_MS
        aktif = next((k for k in ks if k['wid'] == p['aktif']), None) if not selesai else None
        if langgar:
            status = 'pelanggaran'
        elif putus:
            status = 'terputus'
        elif berulang([k['mulai'] for k in ks if jenis(k, batas) == 'singkat']):
            status = 'peringatan'
        elif not p['siap'] and not selesai:
            status = 'belum siap'
        elif st == 'dijadwalkan':
            status = 'menunggu'
        else:
            status = 'aman'
        for k in ks:
            titik.append((k['mulai'], jenis(k, batas) != 'singkat'))
            semua_k.append((k['durasi'] / 1000, k['kunci_dibuka']))
            if k['label'] in ('pelanggaran', 'wajar'):
                berlabel.append((k['durasi'] / 1000, k['kunci_dibuka'], k['label'] == 'pelanggaran'))
        mhs.append({'id': p['id'], 'nama': p['nama'], 'nim': p['uid'], 'perangkat': p['perangkat'], 'android': p['android'],
                    'status': status, 'selesai': selesai, 'selesai_manual': bool(p['selesai']), 'putus': putus,
                    'jumlah_putus': p['putus'], 'gabung_ulang': p['gabung_ulang'], 'pelanggaran': langgar,
                    'menyala': round((aktif['durasi'] + (0 if putus else t - p['terakhir'])) / 1000) if aktif else None,
                    'kejadian': daftar_k})
    hitung = lambda s: sum(m['status'] == s for m in mhs)
    ringkas = {'hadir': len(mhs), 'aman': hitung('aman') + hitung('menunggu'), 'pelanggaran': hitung('pelanggaran'),
               'peringatan': hitung('peringatan'), 'terputus': hitung('terputus'), 'belum_siap': hitung('belum siap'),
               'selesai': sum(m['selesai'] for m in mhs), 'kejadian': len(semua_k)}
    simulasi = []
    for nama, T in KONFIG:
        flag = [(d, b) for d, b in semua_k if b or (T is not None and d > T)]
        simulasi.append({'nama': nama, 't': T, 'kejadian': len(flag)})
    # jumlah mahasiswa terdeteksi per konfigurasi
    for s in simulasi:
        T = s['t']
        s['mahasiswa'] = sum(1 for m in mhs if any(k['jenis'] == 'dibuka' or (T is not None and k['detik'] > T) for k in m['kejadian']))
    return {'ujian': info_ujian(u, t), 'ringkas': ringkas, 'mahasiswa': mhs, 'grafik': grafik(u, titik, t),
            'simulasi': simulasi, 'evaluasi': evaluasi(berlabel)}


# ---------- dosen ----------
def milik(user, kode):
    u = satu('select * from ujian where kode=?', str(kode).upper())
    if not u or u['dosen'] != user['id']:
        raise Galat('Ujian tidak ditemukan', 404)
    return u


def klem(v, a, b):
    return max(a, min(b, v))


def buat_ujian(user, d, q):
    mk = ' '.join(str(d.get('mata_kuliah', '')).split())[:80]
    kelas = ' '.join(str(d.get('kelas', '')).split())[:30]
    judul = ' '.join(str(d.get('judul', '')).split())[:60]
    if not mk or not kelas:
        raise Galat('Mata kuliah dan kelas wajib diisi')
    durasi = klem(int(d.get('durasi_menit', 90)), 5, 480)
    batas = klem(float(d.get('batas', 5)), 1, 60)
    t = now()
    mulai = int(d['mulai']) if d.get('mulai') else t
    if mulai < t - 120000:
        raise Galat('Waktu mulai sudah lewat')
    if mulai > t + 90 * 86400000:
        raise Galat('Waktu mulai terlalu jauh')
    while True:
        kode = ''.join(secrets.choice(ABJAD) for _ in range(5))
        if not satu('select 1 from ujian where kode=?', kode):
            break
    db.execute('insert into ujian(kode,dosen,mata_kuliah,kelas,judul,batas,mulai,selesai,dibuat) values(?,?,?,?,?,?,?,?,?)',
               (kode, user['id'], mk, kelas, judul, batas, mulai, mulai + durasi * 60000, t))
    return info_ujian(satu('select * from ujian where kode=?', kode), t)


def daftar_ujian(user, d, q):
    t, out = now(), []
    for u in semua('select * from ujian where dosen=? order by mulai desc', user['id']):
        i = info_ujian(u, t)
        r = satu('select count(distinct p.id) n, count(distinct case when k.kunci_dibuka=1 or k.durasi>? then p.id end) l,'
                 ' count(k.wid) kj from peserta p left join kejadian k on k.peserta=p.id where p.ujian=?', u['batas'] * 1000, u['id'])
        i.update({'peserta': r['n'], 'melanggar': r['l'], 'kejadian': r['kj']})
        out.append(i)
    return {'ujian': out, 'waktu_server': t}


def detail_ujian(user, d, q, kode):
    return keadaan(milik(user, kode))


def atur_ujian(user, d, q, kode):
    u = milik(user, kode)
    t = now()
    st = status_ujian(u, t)
    if 'batas' in d:
        db.execute('update ujian set batas=? where id=?', (klem(float(d['batas']), 1, 60), u['id']))
    if d.get('tambah_menit'):
        if st == 'selesai':
            raise Galat('Ujian sudah selesai')
        db.execute('update ujian set selesai=selesai+? where id=?', (klem(int(d['tambah_menit']), 1, 120) * 60000, u['id']))
    if d.get('mulai_sekarang'):
        if st != 'dijadwalkan':
            raise Galat('Ujian sudah dimulai')
        db.execute('update ujian set mulai=?, selesai=? where id=?', (t, t + (u['selesai'] - u['mulai']), u['id']))
    if d.get('akhiri'):
        if st != 'berlangsung':
            raise Galat('Ujian tidak sedang berlangsung')
        db.execute('update ujian set diakhiri=? where id=?', (t, u['id']))
    return info_ujian(satu('select * from ujian where id=?', u['id']))


def hapus_ujian(user, d, q, kode):
    u = milik(user, kode)
    if status_ujian(u, now()) != 'dijadwalkan':
        raise Galat('Hanya ujian yang belum dimulai yang bisa dihapus')
    db.execute('delete from kejadian where peserta in (select id from peserta where ujian=?)', (u['id'],))
    db.execute('delete from peserta where ujian=?', (u['id'],))
    db.execute('delete from ujian where id=?', (u['id'],))
    return {}


def tandai_selesai(user, d, q, kode):
    u = milik(user, kode)
    nilai = int(bool(d.get('selesai', True)))
    sql, arg = 'update peserta set selesai=?, aktif=null, terakhir=? where ujian=?', [nilai, now(), u['id']]
    if d.get('id'):
        sql += ' and id=?'
        arg.append(int(d['id']))
    db.execute(sql, arg)
    return {}


def beri_label(user, d, q, kode):
    u = milik(user, kode)
    label = str(d.get('label', ''))
    if label not in ('pelanggaran', 'wajar', ''):
        raise Galat('Label tidak valid')
    if not satu('select 1 from peserta where id=? and ujian=?', int(d['peserta']), u['id']):
        raise Galat('Peserta tidak ditemukan', 404)
    db.execute('update kejadian set label=? where peserta=? and wid=?', (label, int(d['peserta']), str(d['wid'])))
    return {}


def ekspor(user, d, q, kode):
    u = milik(user, kode)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['nama', 'nim', 'perangkat', 'android', 'waktu_mulai', 'durasi_detik', 'kunci_dibuka', 'tunda_detik',
                'jumlah_putus', 'putus_terlama_detik', 'label_pengamat', 'ujian', 'mata_kuliah', 'kelas'])
    aman = lambda v: "'" + v if str(v)[:1] in ('=', '+', '-', '@') else v   # cegah rumus di Excel
    for r in semua('select m.nama, m.uid, p.perangkat, p.android, p.putus, p.putus_terlama, k.* from kejadian k '
                   'join peserta p on p.id=k.peserta join pengguna m on m.id=p.mahasiswa where p.ujian=? order by k.mulai', u['id']):
        w.writerow([aman(r['nama']), aman(r['uid']), aman(r['perangkat'] or ''), aman(r['android'] or ''),
                    time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(r['mulai'] / 1000)), r['durasi'] / 1000,
                    r['kunci_dibuka'], r['tunda'] / 1000 if r['tunda'] else '', r['putus'], r['putus_terlama'] / 1000,
                    r['label'], u['kode'], aman(u['mata_kuliah']), aman(u['kelas'])])
    return Mentah('\ufeff' + out.getvalue(), 'text/csv', f"kejadian_{u['kode']}.csv")


# ---------- mahasiswa ----------
def gabung(user, d, q):
    kode = str(d.get('kode', '')).strip().upper()
    u = satu('select * from ujian where kode=?', kode)
    if not u:
        raise Galat('Kode ujian tidak ditemukan', 404)
    t = now()
    st = status_ujian(u, t)
    if st == 'selesai':
        raise Galat('Ujian ini sudah selesai')
    if t < u['mulai'] - BUKA_AWAL_MS:
        raise Galat('Ujian belum dibuka. Anda bisa bergabung 30 menit sebelum mulai.')
    token = secrets.token_hex(16)
    info = (str(d.get('perangkat', ''))[:60], str(d.get('android', ''))[:20])
    p = satu('select * from peserta where ujian=? and mahasiswa=?', u['id'], user['id'])
    if p:
        if p['selesai']:
            raise Galat('Anda sudah ditandai selesai oleh pengawas')
        db.execute('update peserta set token=?, perangkat=?, android=?, terakhir=?, siap=0, aktif=null,'
                   ' gabung_ulang=gabung_ulang+1 where id=?', (token, *info, t, p['id']))
    else:
        db.execute('insert into peserta(ujian,mahasiswa,token,perangkat,android,gabung,terakhir) values(?,?,?,?,?,?,?)',
                   (u['id'], user['id'], token, *info, t, t))
    return {'token': token, 'ujian': info_ujian(u, t)}


def simpan(u, pid, w, t):
    """Simpan satu kali layar menyala. Aman dikirim berulang."""
    wid = str(w['id'])[:40]
    lalu = w.get('lalu')
    mulai = t - int(lalu) if lalu is not None and 0 <= int(lalu) < 86400000 else int(w['mulai'])
    durasi, dibuka = max(0, int(w['ms'])), int(bool(w['dibuka']))
    if mulai < u['mulai'] or mulai > selesai_efektif(u):
        return wid   # di luar waktu ujian: diterima tetapi tidak dicatat
    db.execute('insert or ignore into kejadian(peserta,wid,mulai,durasi,kunci_dibuka) values(?,?,?,?,?)', (pid, wid, mulai, durasi, dibuka))
    db.execute('update kejadian set durasi=max(durasi,?), kunci_dibuka=max(kunci_dibuka,?) where peserta=? and wid=?',
               (durasi, dibuka, pid, wid))
    return wid


def lapor(user, d, q):
    p = satu('select * from peserta where token=?', str(d.get('token', '')))
    if not p:
        raise Galat('Sesi tidak dikenal, silakan gabung ulang', 401)
    u = satu('select * from ujian where id=?', p['ujian'])
    t = now()
    if p['selesai'] or status_ujian(u, t) == 'selesai':
        return {'selesai': True, 'diterima': []}
    if t - p['terakhir'] > PUTUS_MS:
        db.execute('update peserta set putus=putus+1, putus_terlama=max(putus_terlama,?) where id=?', (t - p['terakhir'], p['id']))
    diterima = [simpan(u, p['id'], w, t) for w in d.get('riwayat', [])[:500]]
    aktif = d.get('aktif')
    if aktif:
        simpan(u, p['id'], aktif, t)
    for wid, ms in list(d.get('tunda', {}).items())[:500]:
        db.execute('update kejadian set tunda=? where peserta=? and wid=? and tunda=0', (max(1, int(ms)), p['id'], str(wid)[:40]))
    db.execute('update peserta set terakhir=?, siap=?, aktif=? where id=?',
               (t, int(bool(d.get('siap'))), str(aktif['id'])[:40] if aktif else None, p['id']))
    return {'selesai': False, 'diterima': diterima}


def saya(user, d, q, kode):
    u = satu('select * from ujian where kode=?', kode.upper())
    p = u and satu('select * from peserta where ujian=? and mahasiswa=?', u['id'], user['id'])
    if not p:
        raise Galat('Anda belum bergabung di ujian ini', 404)
    t = now()
    st = status_ujian(u, t)
    ks = semua('select * from kejadian where peserta=? order by mulai', p['id'])
    ev = [{'mulai': k['mulai'], 'detik': round(k['durasi'] / 1000, 1), 'jenis': jenis(k, u['batas'])} for k in ks]
    return {'ujian': info_ujian(u, t), 'selesai': bool(p['selesai']) or st == 'selesai', 'siap': bool(p['siap']),
            'putus': p['putus'], 'pelanggaran': sum(e['jenis'] != 'singkat' for e in ev), 'kejadian': ev}


def riwayat(user, d, q):
    t, out = now(), []
    for r in semua('select p.id pid, p.selesai psel, p.token ptoken, u.* from peserta p join ujian u on u.id=p.ujian '
                   'where p.mahasiswa=? order by u.mulai desc', user['id']):
        ks = semua('select * from kejadian where peserta=?', r['pid'])
        i = info_ujian(r, t)
        i.update({'pelanggaran': sum(jenis(k, r['batas']) != 'singkat' for k in ks), 'kejadian': len(ks)})
        i['aktif'] = not r['psel'] and i['status'] != 'selesai'
        if i['aktif']:
            i['token'] = r['ptoken']
        out.append(i)
    return {'riwayat': out, 'waktu_server': t}


def saya_info(user, d, q):
    return data_pengguna(user)


def info(user, d, q):
    return {'nama': 'PantauUjian', 'versi': 2, 'waktu_server': now(), 'alamat': alamat_lokal()}


def alamat_lokal():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [f'http://{ip}:{PORT}' for ip in dict.fromkeys(ips) if not ip.startswith('127.')] or [f'http://localhost:{PORT}']


RUTE = []
for metode, pola, fungsi, peran in [
    ('GET', r'/api/info', info, None),
    ('POST', r'/api/daftar', daftar, None),
    ('POST', r'/api/masuk', masuk, None),
    ('POST', r'/api/lapor', lapor, None),
    ('POST', r'/api/keluar', keluar, 'any'),
    ('GET', r'/api/saya', saya_info, 'any'),
    ('POST', r'/api/ujian', buat_ujian, 'dosen'),
    ('GET', r'/api/ujian', daftar_ujian, 'dosen'),
    ('GET', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})', detail_ujian, 'dosen'),
    ('POST', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/atur', atur_ujian, 'dosen'),
    ('POST', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/hapus', hapus_ujian, 'dosen'),
    ('POST', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/selesai', tandai_selesai, 'dosen'),
    ('POST', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/label', beri_label, 'dosen'),
    ('GET', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/csv', ekspor, 'dosen'),
    ('POST', r'/api/gabung', gabung, 'mahasiswa'),
    ('GET', r'/api/ujian/(?P<kode>[A-Za-z0-9]{5})/saya', saya, 'mahasiswa'),
    ('GET', r'/api/riwayat', riwayat, 'mahasiswa'),
]:
    RUTE.append((metode, re.compile(pola), fungsi, peran))

HALAMAN = {'/': ('dashboard.html', 'text/html'), '/m': ('mobile.html', 'text/html'), '/qrcode.js': ('qrcode.js', 'text/javascript')}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def kirim(self, isi, tipe='application/json', status=200, nama=None):
        if not isinstance(isi, (bytes, str)):
            isi = json.dumps(isi)
        isi = isi.encode() if isinstance(isi, str) else isi
        self.send_response(status)
        self.send_header('Content-Type', tipe + '; charset=utf-8')
        self.send_header('Content-Length', str(len(isi)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if nama:
            self.send_header('Content-Disposition', f'attachment; filename="{nama}"')
        self.end_headers()
        self.wfile.write(isi)

    def pengguna(self):
        a = self.headers.get('Authorization', '')
        if not a.startswith('Bearer '):
            raise Galat('Silakan masuk terlebih dahulu', 401)
        r = satu('select p.*, l.token _token from login l join pengguna p on p.id=l.pengguna where l.token=? and l.dibuat>?',
                 a[7:], now() - LOGIN_MS)
        if not r:
            raise Galat('Sesi login berakhir, silakan masuk lagi', 401)
        return dict(r)

    def do_GET(self):
        self.jalankan('GET')

    def do_POST(self):
        self.jalankan('POST')

    def jalankan(self, metode):
        try:
            self.tangani(metode)
        except Galat as e:
            self.kirim({'galat': e.pesan}, status=e.status)
        except (KeyError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
            self.kirim({'galat': 'Data tidak valid'}, status=400)

    def tangani(self, metode):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        if metode == 'GET' and path in HALAMAN:
            nama, tipe = HALAMAN[path]
            with open(os.path.join(HERE, nama), 'rb') as f:
                return self.kirim(f.read(), tipe)
        if metode == 'GET' and path == '/gabung':
            return self.halaman_gabung(q.get('kode', [''])[0].upper())
        if metode == 'GET' and path == '/favicon.ico':
            return self.kirim(b'', 'image/x-icon', 204)
        d = {}
        if metode == 'POST':
            panjang = int(self.headers.get('Content-Length', 0))
            if not 0 <= panjang <= 200_000:
                raise Galat('Data terlalu besar', 413)
            d = json.loads(self.rfile.read(panjang) or b'{}')
            if not isinstance(d, dict):
                raise Galat('Data tidak valid')
        for mt, pola, fungsi, peran in RUTE:
            m = pola.fullmatch(path)
            if mt != metode or not m:
                continue
            with kunci, db:
                user = self.pengguna() if peran else None
                if peran in ('dosen', 'mahasiswa') and user['peran'] != peran:
                    raise Galat('Fitur ini hanya untuk ' + peran, 403)
                hasil = fungsi(user, d, q, **m.groupdict())
            if isinstance(hasil, Mentah):
                return self.kirim(hasil.isi, hasil.tipe, nama=hasil.nama)
            return self.kirim(hasil)
        raise Galat('Tidak ada', 404)

    def halaman_gabung(self, kode):
        host = self.headers.get('Host', '')
        if not re.fullmatch(r'[A-Za-z0-9.\-]+(:\d+)?', host) or (kode and not re.fullmatch(r'[A-Z0-9]{4,8}', kode)):
            raise Galat('Tautan tidak valid')
        link = f'pantauujian://gabung?server={quote("http://" + host)}' + (f'&kode={kode}' if kode else '')
        judul = f'Ujian {kode}' if kode else 'Hubungkan aplikasi'
        self.kirim('<!doctype html><html lang="id"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                   '<title>PantauUjian</title><body style="margin:0;font-family:system-ui,sans-serif;background:#f5f7fb;color:#0f172a;'
                   'display:grid;place-items:center;min-height:100vh"><div style="max-width:360px;margin:24px;padding:28px;background:#fff;'
                   'border-radius:20px;box-shadow:0 10px 30px #1e1b4b22;text-align:center">'
                   f'<div style="font-size:13px;color:#64748b;letter-spacing:.08em">PANTAUUJIAN</div><h2 style="margin:6px 0 4px">{escape(judul)}</h2>'
                   '<p style="color:#64748b">Buka tautan ini dengan aplikasi PantauUjian di HP Anda.</p>'
                   f'<a href="{escape(link)}" style="display:block;padding:15px;border-radius:14px;color:#fff;text-decoration:none;font-weight:700;'
                   'background:linear-gradient(135deg,#4f46e5,#7c3aed)">Buka aplikasi PantauUjian</a>'
                   '<p style="font-size:13px;color:#94a3b8;margin-top:18px">Belum punya aplikasinya? Minta file APK dari dosen atau panitia.</p></div>', 'text/html')


if __name__ == '__main__':
    print(f'\nDashboard dosen       : http://localhost:{PORT}\nKode daftar dosen     : {KODE_DOSEN}\n'
          f'Alamat untuk HP       : {", ".join(alamat_lokal())}\n(Ctrl+C untuk berhenti)\n')
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
