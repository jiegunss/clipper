"""Server lokal + jendela aplikasi. Hanya bisa diakses dari komputer ini."""
import json, mimetypes, os, re, secrets, shutil, subprocess, sys, threading, time, traceback, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cv2
import efek
import mesin
import pemilih

PORT = int(os.environ.get("CLIPPER_PORT", 8765))
TOKEN = secrets.token_urlsafe(18)
UI = Path(__file__).resolve().parent / "ui" / "index.html"
REF = mesin.AKAR / "referensi"
for d in (mesin.PROYEK, mesin.GAYA, REF):
    d.mkdir(exist_ok=True)
kunci = threading.RLock()
muat = {}
kerja = dict(buka=None, jenis=None, teks="", p=0, id=None, klip=None, salah=None, selesai=0, pesan="")
stop = threading.Event()
denyut = [time.time()]


def aman(x):
    x = str(x)
    if not re.fullmatch(r"[a-z0-9-]{1,60}", x):
        raise ValueError("Nama tidak sah.")
    return x


def slug(t):
    return (re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-") or "klip")[:46].strip("-")


def proyek(id):
    id = aman(id)
    with kunci:
        if id not in muat:
            P = json.loads((mesin.PROYEK / id / "proyek.json").read_text("utf8"))
            if P.get("versi", 1) < 2:
                P["kata"] = mesin.rapikan(P["kata"])
                P["kalimat"], P["versi"] = mesin.kalimat(P["kata"]), 2
                simpan(P)
            muat[id] = P
        return muat[id]


def simpan(P):
    with kunci:
        mesin.tulis(mesin.PROYEK / P["id"] / "proyek.json", P)


def cari_klip(P, kid):
    k = next((k for k in P["klip"] if k["id"] == kid), None)
    if not k:
        raise ValueError("Klip tidak ditemukan.")
    return k


def mulai(jenis, fungsi, **ket):
    with kunci:
        if kerja["jenis"]:
            raise ValueError("Masih ada pekerjaan yang berjalan. Tunggu selesai atau batalkan dulu.")
        stop.clear()
        kerja.update(dict(buka=None, jenis=jenis, teks="Menyiapkan", p=0, id=None, klip=None, salah=None, pesan=""), **ket)

    def lapor(p, t):
        kerja.update(p=round(p, 4), teks=t)

    def lari():
        salah, pesan = None, ""
        try:
            pesan = fungsi(lapor) or ""
        except mesin.Batal:
            pesan = "Dibatalkan."
        except Exception as e:
            traceback.print_exc()
            salah = str(e) or type(e).__name__
        with kunci:
            kerja.update(jenis=None, salah=salah, pesan=pesan, selesai=kerja["selesai"] + 1)
    threading.Thread(target=lari, daemon=True).start()


def pasang(P, daftar):
    """Tambahkan klip temuan ke proyek, lewati yang bagiannya sudah ada."""
    ws, n = P["kata"], 0
    gaya = P["klip"][-1]["gaya"] if P["klip"] else gaya_terakhir()
    ef = efek.isi(P["klip"][-1] if P["klip"] else {})
    for x in sorted(daftar, key=lambda x: -x["nilai"]):
        a, z = x["mulai"], x["akhir"]
        if any(min(z, k["akhir"]) - max(a, k["mulai"]) > .4 * min(z - a, k["akhir"] - k["mulai"]) for k in P["klip"]):
            continue
        lalu = max((w["e"] for w in ws if w["s"] < a - .01), default=0)
        nanti = min((w["s"] for w in ws if w["s"] > z - .01), default=P["durasi"])
        P["klip"].append(dict(id="k" + secrets.token_hex(6), judul=x["judul"][:120], mulai=round(max(0, a - .15, min(lalu, a)), 3),
                              akhir=round(min(P["durasi"], z + .25, max(nanti, z)), 3), gaya=gaya, bingkai="auto", dekat=True, jeda=True,
                              nilai=x["nilai"], hasil=None, **ef))
        n += 1
    return n


def gaya_terakhir():
    ada = {p.stem for p in mesin.GAYA.glob("*.json")}
    for f in sorted(mesin.PROYEK.glob("*/proyek.json"), key=lambda f: -f.stat().st_mtime):
        try:
            for k in json.loads(f.read_text("utf8"))["klip"]:
                if k["gaya"] in ada:
                    return k["gaya"]
        except Exception:
            pass
    return sorted(ada)[0]


def cari(d):
    P = proyek(d["id"])

    def fungsi(lapor):
        daftar, catatan = pemilih.pilih(P, d.get("cara"), lapor, stop.is_set, mesin.SEMBUNYI)
        with kunci:
            n = pasang(P, daftar)
            simpan(P)
        return (f"{n} klip baru ditambahkan." if n else "Tidak ada bagian baru yang cukup kuat.") + catatan
    mulai("cari", fungsi, id=P["id"])


def baru(d):
    v = Path(d["video"])
    if not v.is_file():
        raise ValueError("File video tidak ditemukan.")
    i = mesin.info(v)
    id = f"{slug(v.stem)[:30].strip('-')}-{time.strftime('%m%d%H%M%S')}"
    f = mesin.PROYEK / id
    P = dict(id=id, nama=v.stem, video=str(v), bahasa=d.get("bahasa", ""), kata=[], kalimat=[], klip=[], siap=False, dibuat=time.time(), **i)

    def fungsi(lapor):
        f.mkdir(parents=True, exist_ok=True)
        try:
            P["kata"], P["bahasa"], P["alat"] = mesin.transkrip(v, f, P["bahasa"], lapor, stop.is_set)
            if not P["kata"]:
                raise RuntimeError("Tidak ada ucapan yang terbaca di video ini.")
        except BaseException:
            shutil.rmtree(f, ignore_errors=True)
            raise
        P["kata"] = mesin.rapikan(P["kata"])
        P["kalimat"], P["siap"], P["versi"] = mesin.kalimat(P["kata"]), True, 2
        with kunci:
            muat[id] = P
        simpan(P)
        catatan = ""
        try:
            daftar, catatan = pemilih.pilih(P, d.get("cara"), lapor, stop.is_set, mesin.SEMBUNYI)
            pasang(P, daftar)
            simpan(P)
            if P["klip"] and not stop.is_set():
                mesin.siapkan(P, f, P["klip"][0], lambda p, t: lapor(p, "Menyiapkan klip pertama"))
        except Exception:
            # transkripnya sudah aman, jadi proyek tetap dibuka
            traceback.print_exc()
        kerja["buka"] = id
        return (f"{len(P['klip'])} klip siap." if P["klip"] else "Belum ketemu klip yang cocok. Tambahkan sendiri lewat tombol di bawah.") + catatan
    mulai("transkrip", fungsi, id=id)
    return dict(id=id)


def ekspor(d):
    P = proyek(d["id"])
    ks = [json.loads(json.dumps(cari_klip(P, x))) for x in d["klip"]]
    out = mesin.HASIL / slug(P["nama"])

    def fungsi(lapor):
        for i, k in enumerate(ks):
            kerja["klip"] = k["id"]
            no = next(n for n, x in enumerate(P["klip"], 1) if x["id"] == k["id"])
            nama = f"{no:02d}_{slug(k['judul'])}_{slug(k['gaya'])}.mp4"
            h = mesin.render(P, mesin.PROYEK / P["id"], k, out / nama, False,
                             lambda p, t: lapor((i + p) / len(ks), f"Klip {i + 1} dari {len(ks)}: {t.lower()}"), stop.is_set)
            with kunci:
                for x in P["klip"]:
                    if x["id"] == k["id"]:
                        x["hasil"] = dict(file=nama, **h)
            simpan(P)
        return f"{len(ks)} klip selesai, ada di folder Hasil Aplikasi."
    mulai("ekspor", fungsi, id=P["id"])


def pratinjau(d):
    P = proyek(d["id"])
    k = json.loads(json.dumps(cari_klip(P, d["klip"])))
    f = mesin.PROYEK / P["id"]
    mulai("pratinjau", lambda lapor: mesin.render(P, f, k, f / "klip" / aman(k["id"]) / f"pratinjau-{kerja['selesai'] + 1}.mp4", True, lapor, stop.is_set) and None,
          id=P["id"], klip=k["id"])
    return dict(file=f"pratinjau-{kerja['selesai'] + 1}.mp4")


def bersih_klip(P, ks):
    out = []
    for k in ks:
        a, z = max(0.0, float(k["mulai"])), min(float(P["durasi"]), float(k["akhir"]))
        if z - a < 1:
            raise ValueError("Klip minimal 1 detik.")
        if z - a > 600:
            raise ValueError("Klip maksimal 10 menit.")
        lama = next((x for x in P["klip"] if x["id"] == k["id"]), {})
        out.append(dict(id=aman(k["id"]), judul=str(k["judul"])[:120], mulai=round(a, 3), akhir=round(z, 3), gaya=aman(k["gaya"]),
                        bingkai=k.get("bingkai", "auto"), dekat=bool(k.get("dekat", True)), jeda=bool(k.get("jeda", True)),
                        nilai=k.get("nilai"), hasil=lama.get("hasil"), **efek.isi(k)))
    return out


def semua_gaya():
    out = []
    for p in sorted(mesin.GAYA.glob("*.json")):
        try:
            out.append(dict(mesin.teks.lengkap(json.loads(p.read_text("utf8"))), id=p.stem))
        except Exception as e:
            print("Gaya rusak:", p.name, e, flush=True)
    return out


def simpan_gaya(d):
    B = mesin.teks.BAWAAN
    g = {k: type(B[k])(d[k]) for k in B if k in d}
    for k in ("warna_biasa", "warna_tekan", "warna_sorot", "warna_tepi"):
        if k in g and not re.fullmatch(r"#[0-9a-fA-F]{6}", g[k]):
            raise ValueError("Kode warna harus seperti #FFCC00.")
    for k, a, b in (("kata", 1, 12), ("per_baris", 1, 8), ("y", .15, .9), ("lebar", .3, .95), ("ukuran_biasa", 20, 200),
                    ("ukuran_tekan", 20, 260), ("radius", 0, 80), ("tepi", 0, 24), ("bayangan", 0, 1), ("gelap", 0, .9)):
        if k in g:
            g[k] = min(b, max(a, g[k]))
    g["nama"] = str(d["nama"])[:40] or "Gaya baru"
    for k in ("dari", "ref"):
        if d.get(k):
            g[k] = d[k]
    id = aman(d["id"]) if d.get("id") else f"{slug(g['nama'])}-{time.strftime('%m%d%H%M%S')}"
    mesin.tulis(mesin.GAYA / f"{id}.json", g)
    return dict(id=id)


def referensi(d):
    v = Path(d["video"])
    mesin.info(v)
    rid = f"{slug(v.stem)[:30].strip('-')}-{time.strftime('%m%d%H%M%S')}"
    f = REF / rid
    r = mesin.baca_referensi(v, f)
    shutil.copy2(v, f / ("asli" + v.suffix.lower()))
    g = mesin.teks.lengkap(mesin.muat_gaya(d["dasar"]))
    if r["warna"]:
        g["warna_sorot"] = r["warna"][0]
    g.update(nama=v.stem[:40], dari=v.name, ref=dict(id=rid, **r))
    return simpan_gaya(g)


DIALOG = """
import sys, tkinter as tk
from tkinter import filedialog
try:
    import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception: pass
r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)
p = filedialog.askopenfilename(parent=r, title=sys.argv[1], filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm *.m4v'), ('Semua', '*.*')])
sys.stdout.buffer.write(p.encode('utf8'))
"""


def pilih(d):
    r = subprocess.run([sys.executable, "-c", DIALOG, d.get("judul", "Pilih video")], capture_output=True, **mesin.SEMBUNYI)
    if r.returncode:
        raise RuntimeError("Jendela pilih file gagal dibuka. Tempel alamat filenya secara manual.")
    return dict(video=r.stdout.decode("utf8").strip())


class S(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(s, *a):
        pass

    def kirim(s, isi, tipe="application/json", kode=200):
        if not isinstance(isi, bytes):
            isi = json.dumps(isi, ensure_ascii=False).encode("utf8")
        s.send_response(kode)
        s.send_header("Content-Type", tipe)
        s.send_header("Content-Length", str(len(isi)))
        s.send_header("Cache-Control", "no-store")
        s.end_headers()
        s.wfile.write(isi)

    def berkas(s, p):
        n = p.stat().st_size
        a, z, kode = 0, n - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)", s.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            if m[1]:
                a, z = int(m[1]), min(n - 1, int(m[2] or n - 1))
            else:
                a = max(0, n - int(m[2]))
            kode = 206
            if a >= n or a > z:
                return s.kirim(b"", kode=416)
        s.send_response(kode)
        s.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "video/mp4")
        s.send_header("Accept-Ranges", "bytes")
        s.send_header("Content-Length", str(z - a + 1))
        if kode == 206:
            s.send_header("Content-Range", f"bytes {a}-{z}/{n}")
        s.end_headers()
        with open(p, "rb") as f:
            f.seek(a)
            sisa = z - a + 1
            while sisa > 0:
                b = f.read(min(1 << 18, sisa))
                if not b:
                    break
                s.wfile.write(b)
                sisa -= len(b)

    def izin(s, q):
        return secrets.compare_digest(s.headers.get("X-Kunci") or q.get("k", ""), TOKEN)

    def proses(s, post):
        if s.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            s.close_connection = True
            return s.kirim(dict(salah="Ditolak."), kode=403)
        u = urlparse(s.path)
        q = {a: b[0] for a, b in parse_qs(u.query).items()}
        try:
            if not post and u.path == "/":
                return s.kirim(UI.read_bytes().replace(b"__KUNCI__", TOKEN.encode()), "text/html; charset=utf-8")
            if not post and u.path == "/hidup":
                return s.kirim(dict(app="clipper"))
            if not s.izin(q):
                s.close_connection = True
                return s.kirim(dict(salah="Ditolak."), kode=403)
            denyut[0] = time.time()
            if post:
                d = json.loads(s.rfile.read(int(s.headers.get("Content-Length", 0))) or b"{}")
                return s.kirim(s.post(u.path, d) or dict(ok=True))
            return s.get(u.path, q)
        except (ConnectionError, TimeoutError):
            s.close_connection = True
        except Exception as e:
            if not isinstance(e, ValueError):
                traceback.print_exc()
            try:
                s.kirim(dict(salah=str(e) or type(e).__name__), kode=400)
            except OSError:
                pass

    def do_GET(s):
        s.proses(False)

    def do_POST(s):
        s.proses(True)

    def get(s, p, q):
        if p == "/api/status":
            return s.kirim(kerja)
        if p == "/api/alat":
            return s.kirim(dict(claude=bool(pemilih.alat_claude())))
        if p == "/api/daftar":
            out = []
            for f in mesin.PROYEK.glob("*/proyek.json"):
                try:
                    P = proyek(f.parent.name)
                    out.append(dict(id=P["id"], nama=P["nama"], durasi=P["durasi"], klip=len(P["klip"]), dibuat=P["dibuat"]))
                except Exception as e:
                    print("Proyek rusak:", f, e, flush=True)
            return s.kirim(sorted(out, key=lambda x: -x["dibuat"]))
        if p == "/api/gaya":
            return s.kirim(dict(gaya=semua_gaya(), font=sorted(f.stem for f in mesin.teks.FONT.glob("*.ttf"))))
        if p == "/api/proyek":
            return s.kirim(proyek(q["id"]))
        if p == "/api/gambar":
            P = proyek(q["id"])
            g = json.loads(q["isi"]) if "isi" in q else mesin.muat_gaya(q["gaya"])
            im = mesin.gambar_diam(P, mesin.PROYEK / P["id"], cari_klip(P, q["klip"]), float(q["t"]), g, 270 if q.get("kecil") else 540)
            return s.kirim(cv2.imencode(".jpg", im, [1, 88])[1].tobytes(), "image/jpeg")
        if p == "/media/sumber":
            return s.berkas(Path(proyek(q["id"])["video"]))
        if p == "/media/pratinjau":
            if not re.fullmatch(r"pratinjau-\d+\.mp4", q["file"]):
                raise ValueError("Nama tidak sah.")
            return s.berkas(mesin.PROYEK / aman(q["id"]) / "klip" / aman(q["klip"]) / q["file"])
        if p == "/media/ref":
            return s.berkas(REF / aman(q["id"]) / f"{int(q['n']):02d}.jpg")
        s.kirim(dict(salah="Tidak ada."), kode=404)

    def post(s, p, d):
        if p == "/api/pilih":
            return pilih(d)
        if p == "/api/baru":
            return baru(d)
        if p == "/api/simpan":
            P = proyek(d["id"])
            with kunci:
                if "klip" in d:
                    P["klip"] = bersih_klip(P, d["klip"])
                for i, t in (d.get("kata") or {}).items():
                    P["kata"][int(i)]["t"] = str(t)[:80]
                simpan(P)
            return None
        if p == "/api/pratinjau":
            return pratinjau(d)
        if p == "/api/ekspor":
            return ekspor(d)
        if p == "/api/cari":
            return cari(d)
        if p == "/api/batal":
            stop.set()
            return None
        if p == "/api/gaya":
            return simpan_gaya(d)
        if p == "/api/gaya/hapus":
            if len(list(mesin.GAYA.glob("*.json"))) < 2:
                raise ValueError("Sisakan minimal satu gaya.")
            (mesin.GAYA / f"{aman(d['id'])}.json").unlink()
            return None
        if p == "/api/referensi":
            return referensi(d)
        if p == "/api/hapus-proyek":
            with kunci:
                if kerja["jenis"] and kerja["id"] == d["id"]:
                    raise ValueError("Proyek ini sedang dikerjakan.")
                muat.pop(aman(d["id"]), None)
                shutil.rmtree(mesin.PROYEK / aman(d["id"]))
            return None
        if p == "/api/buka-hasil":
            f = mesin.HASIL / slug(proyek(d["id"])["nama"])
            f.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(f)
            return dict(folder=str(f))
        raise ValueError("Perintah tidak dikenal.")


def jendela():
    url = f"http://127.0.0.1:{PORT}/"
    if os.name == "nt":
        for akar in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            for sub in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = Path(os.environ.get(akar, "")) / sub
                if p.is_file():
                    return subprocess.Popen([str(p), f"--app={url}", "--window-size=1440,900"])
    webbrowser.open(url)


def main():
    tanpa = "--tanpa-jendela" in sys.argv
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/hidup", timeout=1) as r:
            if json.load(r).get("app") == "clipper":
                print("Clipper sudah terbuka, menampilkan jendelanya.")
                return jendela()
    except Exception:
        pass
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), S)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("Clipper berjalan. Biarkan jendela hitam ini terbuka selama dipakai.", flush=True)
    if not tanpa:
        jendela()
    # mati sendiri setelah jendelanya ditutup, kecuali masih ada pekerjaan
    while tanpa or kerja["jenis"] or time.time() - denyut[0] < 180:
        time.sleep(1)


if __name__ == "__main__":
    main()
