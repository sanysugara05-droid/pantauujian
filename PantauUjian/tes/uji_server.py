import json, os, subprocess, sys, time, urllib.request, urllib.error
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server')
import tempfile
DBF = os.path.join(tempfile.gettempdir(), 'pantau_uji.db')
for f in (DBF, DBF + '-journal'):
    if os.path.exists(f): os.remove(f)
env = dict(os.environ, PORT='8766', DB=DBF, KODE_DOSEN='ABC123')
srv = subprocess.Popen([sys.executable, 'server.py'], cwd=S, env=env, stdout=subprocess.DEVNULL); time.sleep(1)
B = 'http://localhost:8766'
jml = {'ok': 0, 'gagal': 0}
def api(m, p, d=None, tok=None, raw=False):
    r = urllib.request.Request(B + p, data=None if m == 'GET' else json.dumps(d or {}).encode(), method=m,
                               headers={'Authorization': 'Bearer ' + tok} if tok else {})
    try:
        with urllib.request.urlopen(r) as x:
            b = x.read().decode(); return x.status, (b if raw else json.loads(b))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
def ok(c, m):
    jml['ok' if c else 'gagal'] += 1; print(('OK   ' if c else 'GAGAL'), m)
try:
    # akun
    ok(api('POST', '/api/daftar', {'peran': 'dosen', 'id': 'dosen1', 'nama': 'Dr. Budi', 'sandi': 'rahasia1', 'kode_dosen': 'SALAH'})[0] == 403, 'dosen tanpa kode benar ditolak')
    s, r = api('POST', '/api/daftar', {'peran': 'dosen', 'id': 'dosen1', 'nama': 'Dr. Budi', 'sandi': 'rahasia1', 'kode_dosen': 'abc123'}); ok(s == 200, 'dosen daftar'); D = r['token']
    s, r = api('POST', '/api/daftar', {'peran': 'dosen', 'id': 'dosen2', 'nama': 'Dr. Sari', 'sandi': 'rahasia2', 'kode_dosen': 'ABC123'}); D2 = r['token']
    M = {}
    for n, i in (('Ani', '2301001'), ('Budi', '2301002'), ('Cici', '2301003'), ('Dedi', '2301004'), ('Eka', '2301005')):
        s, r = api('POST', '/api/daftar', {'peran': 'mahasiswa', 'id': i, 'nama': n, 'sandi': 'sandi123'}); M[n] = r['token']
    ok(api('POST', '/api/daftar', {'peran': 'mahasiswa', 'id': '2301001', 'nama': 'Ani', 'sandi': 'sandi123'})[0] == 409, 'NIM ganda ditolak')
    ok(api('POST', '/api/daftar', {'peran': 'mahasiswa', 'id': '2399999', 'nama': 'X', 'sandi': '123'})[0] == 400, 'sandi pendek / nama pendek ditolak')
    ok(api('POST', '/api/masuk', {'id': '2301001', 'sandi': 'sandi123'})[0] == 200, 'masuk benar')
    for _ in range(5): s, _r = api('POST', '/api/masuk', {'id': '2301002', 'sandi': 'salah'})
    ok(api('POST', '/api/masuk', {'id': '2301002', 'sandi': 'sandi123'})[0] == 429, 'dibatasi setelah 5 salah')
    ok(api('GET', '/api/ujian')[0] == 401, 'tanpa token = 401')
    ok(api('POST', '/api/ujian', {'mata_kuliah': 'X', 'kelas': 'Y'}, M['Ani'])[0] == 403, 'mahasiswa tidak boleh buat ujian')
    ok(api('POST', '/api/gabung', {'kode': 'ABCDE'}, D)[0] == 403, 'dosen tidak boleh gabung')
    # ujian
    now = int(time.time() * 1000)
    ok(api('POST', '/api/ujian', {'mata_kuliah': 'DM', 'kelas': 'A', 'mulai': now - 3600000}, D)[0] == 400, 'waktu mulai lampau ditolak')
    s, u1 = api('POST', '/api/ujian', {'mata_kuliah': 'Data Mining', 'kelas': 'TI-3A', 'judul': 'UTS', 'durasi_menit': 60, 'batas': 5, 'mulai': now - 100000}, D); K = u1['kode']
    ok(s == 200 and u1['status'] == 'berlangsung', 'ujian langsung berlangsung')
    s, u2 = api('POST', '/api/ujian', {'mata_kuliah': 'Arsitektur', 'kelas': 'SI-2B', 'mulai': now + 3 * 3600000, 'durasi_menit': 90}, D)
    ok(u2['status'] == 'dijadwalkan', 'ujian terjadwal')
    ok('belum dibuka' in api('POST', '/api/gabung', {'kode': u2['kode']}, M['Ani'])[1]['galat'], 'gabung terlalu awal ditolak')
    s, u3 = api('POST', '/api/ujian', {'mata_kuliah': 'Jaringan', 'kelas': 'TI-1', 'mulai': now + 20 * 60000, 'durasi_menit': 60}, D)
    s, g3 = api('POST', '/api/gabung', {'kode': u3['kode'], 'perangkat': 'HP', 'android': '13'}, M['Ani']); ok(s == 200, 'gabung 20 menit sebelum mulai boleh')
    api('POST', '/api/lapor', {'token': g3['token'], 'siap': True, 'aktif': None, 'riwayat': [{'id': 'pra', 'mulai': now, 'ms': 9000, 'dibuka': True, 'lalu': 20000}]})
    d3 = api('GET', '/api/ujian/' + u3['kode'], tok=D)[1]
    ok(d3['mahasiswa'][0]['pelanggaran'] == 0 and d3['mahasiswa'][0]['status'] == 'menunggu', 'kejadian sebelum mulai tidak dihitung, status menunggu')
    ok(api('POST', '/api/ujian/' + u3['kode'] + '/atur', {'mulai_sekarang': True}, D)[1]['status'] == 'berlangsung', 'mulai sekarang')
    ok(api('POST', '/api/ujian/' + u3['kode'] + '/hapus', {}, D)[0] == 400, 'ujian berjalan tidak bisa dihapus')
    ok(api('POST', '/api/ujian/' + u2['kode'] + '/hapus', {}, D)[0] == 200 and api('GET', '/api/ujian/' + u2['kode'], tok=D)[0] == 404, 'ujian terjadwal bisa dihapus')
    ok(api('GET', '/api/ujian/' + K, tok=D2)[0] == 404, 'dosen lain tidak bisa melihat ujian')
    # peserta
    T = {}
    for n in ('Ani', 'Budi', 'Cici', 'Dedi', 'Eka'):
        s, r = api('POST', '/api/gabung', {'kode': K.lower(), 'perangkat': 'vivo V2149', 'android': '11'}, M[n]); T[n] = r['token']
    lap = lambda n, **k: api('POST', '/api/lapor', {'token': T[n], 'siap': True, 'aktif': None, 'riwayat': [], **k})
    w = lambda i, ms, dibuka=False, lalu=0: {'id': i, 'mulai': 0, 'ms': ms, 'dibuka': dibuka, 'lalu': lalu}
    lap('Ani', riwayat=[w('a1', 3000, lalu=4000)], tunda={'a1': 240}); lap('Ani', riwayat=[w('a1', 3000, lalu=6000)])
    lap('Budi', riwayat=[w('b1', 2000, lalu=60000), w('b2', 2500, lalu=30000), w('b3', 2200, lalu=0)])
    lap('Cici', riwayat=[w('c1', 1500, True)])
    lap('Dedi', aktif=w('d1', 8000))
    st = lambda: {m['nama']: m for m in api('GET', '/api/ujian/' + K, tok=D)[1]['mahasiswa']}
    s = st()
    ok(s['Ani']['status'] == 'aman' and len(s['Ani']['kejadian']) == 1, 'singkat = aman, kiriman ganda tidak dobel')
    ok(s['Budi']['status'] == 'peringatan', '3 intipan = peringatan')
    ok(s['Cici']['status'] == 'pelanggaran', 'kunci dibuka = pelanggaran')
    ok(s['Dedi']['status'] == 'pelanggaran' and s['Dedi']['menyala'] >= 8, 'layar menyala > batas, detik berjalan')
    ok(abs(int(time.time() * 1000) - 4000 - s['Ani']['kejadian'][0]['mulai']) < 20000, 'waktu mulai memakai selisih "lalu", bukan jam HP')
    api('POST', f'/api/ujian/{K}/atur', {'batas': 10}, D); ok(st()['Dedi']['status'] == 'aman', 'ubah batas dihitung ulang'); api('POST', f'/api/ujian/{K}/atur', {'batas': 5}, D)
    # label + evaluasi (dihitung manual: T=5 -> P75 R75 F75 FA33.3 ; T=10 -> P100 R50 ; kunci -> R25 ; T=0 -> P57.1 R100)
    kasus = [(2.0, 0, 'wajar'), (4.0, 0, 'wajar'), (6.0, 0, 'pelanggaran'), (2.5, 0, 'pelanggaran'), (12.0, 0, 'pelanggaran'), (1.5, 1, 'pelanggaran'), (9.0, 0, 'wajar')]
    for i, (dtk, bk, lb) in enumerate(kasus): lap('Eka', riwayat=[w(f'e{i}', int(dtk * 1000), bool(bk), lalu=(len(kasus) - i) * 10000)])
    eka = st()['Eka']
    for k in eka['kejadian']:
        i = int(k['wid'][1:]); api('POST', f'/api/ujian/{K}/label', {'peserta': eka['id'], 'wid': k['wid'], 'label': kasus[i][2]}, D)
    ev = {h['nama']: h for h in api('GET', '/api/ujian/' + K, tok=D)[1]['evaluasi']['hasil']}
    ok((ev['5 dtk']['precision'], ev['5 dtk']['recall'], ev['5 dtk']['f1'], ev['5 dtk']['alarm_palsu']) == (75.0, 75.0, 75.0, 33.3), f"evaluasi T=5: {ev['5 dtk']['precision']}/{ev['5 dtk']['recall']}/{ev['5 dtk']['f1']}/{ev['5 dtk']['alarm_palsu']}")
    ok((ev['10 dtk']['precision'], ev['10 dtk']['recall']) == (100.0, 50.0), 'evaluasi T=10')
    ok(ev['Hanya kunci dibuka']['recall'] == 25.0 and (ev['Langsung (0 dtk)']['precision'], ev['Langsung (0 dtk)']['recall']) == (57.1, 100.0), 'pembanding kunci-saja dan langsung')
    ok(ev['5 dtk']['ci_recall'][0] < 75.0 < ev['5 dtk']['ci_recall'][1], 'selang kepercayaan membungkus nilai')
    ok(api('POST', f'/api/ujian/{K}/label', {'peserta': eka['id'], 'wid': 'e0', 'label': 'ngawur'}, D)[0] == 400, 'label tidak valid ditolak')
    # terputus
    time.sleep(16); lap('Ani'); lap('Dedi')
    ok(st()['Cici']['putus'] and st()['Cici']['status'] == 'pelanggaran', 'tanpa laporan 16 dtk = terputus')
    ok(st()['Budi']['status'] in ('terputus',), 'peringatan lama + terputus tampil terputus')
    # selesai manual dan otomatis
    ida = st()['Ani']['id']
    api('POST', f'/api/ujian/{K}/selesai', {'id': ida}, D)
    r = lap('Ani', riwayat=[w('a9', 9000)]); ok(r[1]['selesai'] and st()['Ani']['pelanggaran'] == 0, 'selesai manual: HP diberi tahu, kejadian sesudahnya diabaikan')
    ok('ditandai selesai' in api('POST', '/api/gabung', {'kode': K}, M['Ani'])[1]['galat'], 'tidak bisa gabung ulang setelah ditandai selesai')
    sel0 = api('GET', '/api/ujian/' + K, tok=D)[1]['ujian']['selesai']
    api('POST', f'/api/ujian/{K}/atur', {'tambah_menit': 10}, D); ok(api('GET', '/api/ujian/' + K, tok=D)[1]['ujian']['selesai'] == sel0 + 600000, 'perpanjang +10 menit')
    ok(api('POST', f'/api/ujian/{K}/atur', {'akhiri': True}, D)[1]['status'] == 'selesai', 'akhiri ujian')
    ok(lap('Budi')[1]['selesai'] and all(m['selesai'] for m in st().values()), 'ujian berakhir: semua peserta selesai otomatis')
    ok('sudah selesai' in api('POST', '/api/gabung', {'kode': K}, M['Cici'])[1]['galat'], 'gabung ke ujian selesai ditolak')
    # riwayat
    s, rw = api('GET', '/api/riwayat', tok=M['Cici']); it = [x for x in rw['riwayat'] if x['kode'] == K][0]
    ok(it['status'] == 'selesai' and it['pelanggaran'] == 1 and not it['aktif'] and it['mata_kuliah'] == 'Data Mining', 'riwayat mahasiswa lengkap')
    ok(api('GET', f'/api/ujian/{K}/saya', tok=M['Cici'])[1]['kejadian'][0]['jenis'] == 'dibuka', 'detail kejadian milik sendiri')
    ok(api('GET', f'/api/ujian/{K}/saya', tok=M['Budi'])[0] == 200 and api('GET', f'/api/ujian/{u3["kode"]}/saya', tok=M['Budi'])[0] == 404, 'hanya bisa lihat ujian yang diikuti')
    aktif = [x for x in api('GET', '/api/riwayat', tok=M['Ani'])[1]['riwayat'] if x['kode'] == u3['kode']][0]
    ok(aktif['aktif'] and 'token' in aktif, 'ujian yang sedang jalan ditandai aktif (untuk lanjut setelah aplikasi dibuka ulang)')
    s, lst = api('GET', '/api/ujian', tok=D); ok(len(lst['ujian']) == 2 and lst['ujian'][0]['peserta'] >= 1, 'daftar ujian dosen')
    csv = api('GET', f'/api/ujian/{K}/csv', tok=D, raw=True)[1]
    ok('label_pengamat' in csv and 'Data Mining' in csv and 'pelanggaran' in csv, 'CSV berisi label dan mata kuliah')
    ok(api('POST', '/api/keluar', {}, D)[0] == 200 and api('GET', '/api/ujian', tok=D)[0] == 401, 'keluar mencabut token')
    html = urllib.request.urlopen(B + '/gabung?kode=' + K).read().decode(); ok('pantauujian://gabung?server=' in html and K in html, 'halaman /gabung membuat tautan aplikasi')
finally:
    srv.terminate()
print(f"\n{jml['ok']} lolos, {jml['gagal']} gagal")
