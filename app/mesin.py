"""Mesin: transkrip, persiapan klip, pemotongan jeda, dan render."""
import json, os, re, shutil, subprocess, sys, threading, time, wave
from pathlib import Path
import cv2
import numpy as np
import bingkai
import efek
import teks

AKAR = Path(__file__).resolve().parent.parent
PROYEK, GAYA = AKAR / "proyek", AKAR / "gaya"
HASIL = AKAR.parent / "Hasil Aplikasi"
FPS, SR = 30, 48000
SEMBUNYI = dict(creationflags=0x08000000) if os.name == "nt" else {}
PAD = 4.0


class Batal(Exception):
    pass


def ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def jalan(args):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                       stdin=subprocess.DEVNULL, capture_output=True, **SEMBUNYI)
    if r.returncode:
        raise RuntimeError("FFmpeg: " + r.stderr.decode("utf8", "replace")[-400:])


_enc = None


def encoder():
    global _enc
    if _enc is None:
        try:
            jalan(["-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"])
            _enc = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0", "-maxrate", "18M", "-bufsize", "36M"]
        except RuntimeError:
            _enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    return _enc


def tulis(p, d):
    """Tulis lewat file sementara supaya proyek tidak rusak kalau aplikasi mati di tengah jalan."""
    t = Path(str(p) + ".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    for i in range(5):
        try:
            return os.replace(t, p)
        except PermissionError:
            time.sleep(.1)
    os.replace(t, p)


def info(video):
    c = cv2.VideoCapture(str(video))
    if not c.isOpened():
        raise RuntimeError("Video ini tidak bisa dibuka.")
    fps, n = c.get(cv2.CAP_PROP_FPS) or 30, c.get(cv2.CAP_PROP_FRAME_COUNT)
    d = dict(w=int(c.get(3)), h=int(c.get(4)), durasi=n / fps)
    c.release()
    return d


# ---------- transkrip ----------
def _dll_cuda():
    if os.name != "nt":
        return
    for d in Path(sys.prefix).glob("Lib/site-packages/nvidia/*/bin"):
        os.add_dll_directory(str(d))
        os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def transkrip(video, folder, bahasa, lapor, batal):
    lapor(0, "Mengambil suara dari video")
    wav = folder / "suara16.wav"
    jalan(["-i", video, "-vn", "-ac", 1, "-ar", 16000, "-c:a", "pcm_s16le", wav])
    # suara dibaca sendiri, tidak lewat PyAV yang versinya sering tidak cocok dengan faster-whisper
    with wave.open(str(wav)) as w:
        suara = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    _dll_cuda()
    from faster_whisper import WhisperModel
    import ctranslate2
    lapor(0.02, "Memuat Whisper (pertama kali mengunduh sekitar 1,6 GB)")
    simpan = str(AKAR / "model-whisper")
    pilihan = [("large-v3-turbo", "cuda", "int8_float16"), ("small", "cpu", "int8")]
    if not ctranslate2.get_cuda_device_count():
        pilihan = pilihan[1:]  # tanpa GPU NVIDIA, model besar tidak perlu diunduh
    salah = None
    for nama, alat, tipe in pilihan:
        try:
            m = WhisperModel(nama, device=alat, compute_type=tipe, download_root=simpan)
            kata = []
            seg, inf = m.transcribe(suara, language=bahasa or None, word_timestamps=True, vad_filter=True,
                                    condition_on_previous_text=False, beam_size=5)
            for s in seg:
                if batal():
                    raise Batal()
                for w in s.words or []:
                    if w.word.strip():
                        kata.append(dict(s=round(float(w.start), 3), e=round(float(max(w.end, w.start + .05)), 3), t=w.word.strip()))
                lapor(.03 + .97 * min(1, s.end / max(1, inf.duration)),
                      "Membuat transkrip" + (" di GPU" if alat == "cuda" else " di CPU, ini lebih lama"))
            wav.unlink(missing_ok=True)
            return kata, inf.language, alat
        except Batal:
            wav.unlink(missing_ok=True)
            raise
        except Exception as e:
            salah = e
            print("Whisper", alat, "gagal:", e, flush=True)
            lapor(.02, "GPU belum bisa dipakai, pindah ke CPU")
    raise RuntimeError(f"Transkrip gagal: {salah}")


def rapikan(kata):
    """Sambung pecahan kata ('-siap', ',3', '%') dan tandai awal kalimat walau Whisper tidak memberi titik."""
    out = []
    for w in kata:
        t = w["t"]
        if out and w["s"] - out[-1]["e"] < .6 and (t == "%" or re.match(r"[-,.%]\w", t) or (out[-1]["t"][-1:] == "-" and len(out[-1]["t"]) > 1)):
            out[-1]["t"] += t
            out[-1]["e"] = w["e"]
        else:
            out.append(dict(w))
    kecil = {teks.bersih(w["t"]) for w in out if w["t"][:1].islower()} | teks.UMUM
    for i, w in enumerate(out):
        lalu = out[i - 1] if i else None
        t = w["t"].lstrip("\"'*")
        # huruf besar pada kata yang di tempat lain ditulis kecil berarti awal kalimat, bukan nama
        w["a"] = int(not lalu or lalu["t"].rstrip("\"'")[-1:] in ".?!" or w["s"] - lalu["e"] > .9
                     or (t[:1].isupper() and not t[1:2].isupper() and teks.bersih(t) in kecil))
    return out


def kalimat(kata):
    out, a = [], 0
    for i, w in enumerate(kata):
        n = i + 1 - a
        ujung = i + 1 == len(kata)
        if ujung or (kata[i + 1].get("a") and (n >= 3 or w["t"][-1:] in ".?!" or kata[i + 1]["s"] - w["e"] > .9)) or n >= 34:
            out.append([a, i + 1])
            a = i + 1
    return out


# ---------- klip ----------
_kunci, _kunci_klip, _diam = threading.Lock(), {}, {}


def siapkan(P, folder, k, lapor=lambda p, t: None):
    with _kunci:
        kk = _kunci_klip.setdefault(k["id"], threading.Lock())
    with kk:
        return _siapkan(P, folder, k, lapor)


def _siapkan(P, folder, k, lapor=lambda p, t: None):
    """Potong bagian klip jadi 1080p30 rata, lalu cari wajah. Disimpan supaya tidak diulang."""
    f = folder / "klip" / k["id"]
    f.mkdir(parents=True, exist_ok=True)
    meta = f / "meta.json"
    if meta.exists():
        m = json.loads(meta.read_text("utf8"))
        if m["awal"] <= max(0, k["mulai"] - .3) and m["awal"] + m["n"] / FPS >= min(P["durasi"], k["akhir"] + .3) - .1:
            return m, f
    lapor(0, "Memotong bagian klip")
    awal = max(0.0, k["mulai"] - PAD)
    d = min(P["durasi"], k["akhir"] + PAD) - awal
    skala = "scale=-2:'min(1080,ih)'" if P["w"] >= P["h"] else "scale='min(1080,iw)':-2"
    jalan(["-ss", f"{awal:.3f}", "-i", P["video"], "-t", f"{d:.3f}", "-map", "0:v:0", "-an", "-vf", f"{skala},fps={FPS}",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", 14, "-g", 30, "-pix_fmt", "yuv420p", f / "mentah.mp4"])
    jalan(["-ss", f"{awal:.3f}", "-i", P["video"], "-t", f"{d:.3f}", "-map", "0:a:0", "-ac", 2, "-ar", SR, "-c:a", "pcm_s16le", f / "suara.wav"])
    an = bingkai.analisis(f / "mentah.mp4", lambda p: lapor(.3 + .7 * p, "Mencari wajah pembicara"))
    m = dict(awal=awal, **an)
    tulis(meta, m)
    return m, f


def kata_klip(P, k):
    return [w for w in P["kata"] if k["mulai"] <= (w["s"] + w["e"]) / 2 < k["akhir"]]


def baca_suara(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2)


def bagian(P, k, suara, awal):
    """Daftar potongan (mulai, akhir) yang dipakai, setelah jeda hening dibuang."""
    a, z = k["mulai"], k["akhir"]
    ws = kata_klip(P, k)
    if not k.get("jeda", True) or not ws:
        return [(a, z)], ws
    mono = np.abs(suara.astype(np.float32)).mean(1)
    blok = SR // 50
    r = mono[:len(mono) // blok * blok].reshape(-1, blok).mean(1)
    # hening = jauh di bawah tingkat suara bicara; tawa dan reaksi tetap dipertahankan
    batas = max(60.0, np.percentile(r, 85) * .12)
    buang = []
    titik = [(a, ws[0]["s"])] + [(x["e"], y["s"]) for x, y in zip(ws, ws[1:])] + [(ws[-1]["e"], z)]
    for x, y in titik:
        if y - x < .45:
            continue
        i, j = int((x - awal) * 50), int((y - awal) * 50)
        diam = r[max(0, i):max(0, j)] < batas
        m = None
        for q, v in enumerate(list(diam) + [False]):
            if v and m is None:
                m = q
            elif not v and m is not None:
                if q - m >= 18:
                    buang.append((x + m / 50 + .12, x + q / 50 - .08))
                m = None
    out, p = [], a
    for x, y in buang:
        x, y = max(a, x), min(z, y)
        if y - x > .1:
            if x - p > .05:
                out.append((p, x))
            p = y
    if z - p > .05:
        out.append((p, z))
    # bulatkan ke batas frame supaya gambar dan suara tidak bergeser
    q = lambda v: round((v - awal) * FPS) / FPS + awal
    return [(q(x), q(y)) for x, y in out], ws


def peta(ws, segs):
    out, t = [], 0.0
    for x, y in segs:
        for w in ws:
            m = (w["s"] + w["e"]) / 2
            if x <= m < y:
                out.append(dict(s=t + max(w["s"], x) - x, e=t + min(w["e"], y) - x, t=w["t"], a=w.get("a", 0)))
        t += y - x
    return out


def rakit_suara(suara, segs, awal, keluar, olah=None):
    lem = np.linspace(0, 1, int(SR * .008))[:, None]
    bag = []
    for x, y in segs:
        n = round((y - x) * SR)
        i = round((x - awal) * SR)
        s = suara[max(0, i):i + n].astype(np.float32)
        if len(s) < n:
            s = np.vstack([s, np.zeros((n - len(s), 2), np.float32)])
        s = s.copy()
        s[:len(lem)] *= lem
        s[-len(lem):] *= lem[::-1]
        bag.append(s)
    d = np.concatenate(bag).astype(np.int16)
    if olah:
        d = olah(d)
    with wave.open(str(keluar), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(d.tobytes())


def muat_gaya(id):
    p = GAYA / f"{re.sub(r'[^a-z0-9-]', '', id)}.json"
    if not p.exists():
        p = sorted(GAYA.glob("*.json"))[0]
    return json.loads(p.read_text("utf8"))


def render(P, folder, k, keluar, kecil=False, lapor=lambda p, t: None, batal=lambda: False):
    m, f = siapkan(P, folder, k, lambda p, t: lapor(p * .3, t))
    if kecil:
        for x in f.glob("pratinjau-*.mp4"):
            try:
                x.unlink()
            except OSError:
                pass
    suara = baca_suara(f / "suara.wav")
    segs, ws = bagian(P, k, suara, m["awal"])
    r = bingkai.rencana(m, k.get("bingkai", "auto"), k.get("dekat", True))
    ow, oh = (540, 960) if kecil else (1080, 1920)
    kata, gaya, e = peta(ws, segs), muat_gaya(k["gaya"]), efek.isi(k)
    cap = teks.Caption(kata, gaya, ow / 1080)
    tt = efek.titik(kata, gaya)
    zz, zp = efek.zoom(tt, sum(y - x for x, y in segs), e, FPS)
    jd = efek.jadwal(kata, tt, zp, e)
    wav = f / f"rakit{'-kecil' if kecil else ''}.wav"
    rakit_suara(suara, segs, m["awal"], wav, lambda d: efek.campur(d, jd, e, ffmpeg(), SEMBUNYI))
    total = sum(round((y - x) * FPS) for x, y in segs)
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "24"] if kecil else encoder()
    keluar = Path(keluar)
    keluar.parent.mkdir(parents=True, exist_ok=True)
    tmp = keluar.with_name("_sedang-dibuat_" + keluar.name)
    log = open(f / "ffmpeg.log", "wb")
    pr = subprocess.Popen([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{ow}x{oh}",
                           "-r", str(FPS), "-i", "-", "-i", str(wav), "-map", "0:v", "-map", "1:a",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *enc,
                           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                           "-shortest", "-movflags", "+faststart", str(tmp)],
                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, **SEMBUNYI)
    v = cv2.VideoCapture(str(f / "mentah.mp4"))
    di, jadi, ok = 0, 0, False
    try:
        fr = None
        for x, y in segs:
            a = round((x - m["awal"]) * FPS)
            for q in range(a, a + round((y - x) * FPS)):
                while di < q and v.grab():
                    di += 1
                g, b = v.read()
                di += 1
                if g:
                    fr = b
                if fr is None:
                    raise RuntimeError("Potongan video kosong.")
                gb = bingkai.terapkan(fr, r[min(q, len(r) - 1)], ow, oh, float(zz[min(jadi, len(zz) - 1)]))
                gb = cap.gambar(gb, jadi / FPS)
                pr.stdin.write(np.ascontiguousarray(gb).data)
                jadi += 1
                if jadi % 15 == 0:
                    if batal():
                        raise Batal()
                    lapor(.3 + .7 * jadi / total, "Merender")
        pr.stdin.close()
        ok = pr.wait() == 0
    except (BrokenPipeError, OSError):
        ok = False
    finally:
        v.release()
        if not ok:
            pr.kill()
            pr.wait()
        log.close()
        if not ok:
            tmp.unlink(missing_ok=True)
    if not ok:
        raise RuntimeError("Render gagal: " + (f / "ffmpeg.log").read_text("utf8", "replace")[-300:])
    try:
        os.replace(tmp, keluar)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{keluar.name} sedang dibuka aplikasi lain. Tutup dulu, lalu ekspor lagi.")
    return dict(durasi=jadi / FPS, dibuang=round(k["akhir"] - k["mulai"] - jadi / FPS, 2))


def gambar_diam(P, folder, k, t, gaya, lebar=540):
    """Satu frame jadi pada waktu sumber t."""
    m, f = siapkan(P, folder, k)
    i = int(np.clip(round((t - m["awal"]) * FPS), 0, m["n"] - 1))
    tanda = (k["id"], m["awal"], m["n"], i, k.get("bingkai", "auto"), k.get("dekat", True))
    with _kunci:
        # frame dasar disimpan supaya contoh semua gaya muncul cepat
        im = _diam.get(tanda)
        if im is None:
            r = bingkai.rencana(m, tanda[4], tanda[5])
            v = cv2.VideoCapture(str(f / "mentah.mp4"))
            v.set(cv2.CAP_PROP_POS_FRAMES, i)
            g, fr = v.read()
            v.release()
            if not g:
                raise RuntimeError("Frame tidak terbaca.")
            im = bingkai.terapkan(fr, r[i], 540, 960)
            while len(_diam) > 6:
                _diam.pop(next(iter(_diam)))
            _diam[tanda] = im
    im = im.copy() if lebar == 540 else cv2.resize(im, (lebar, lebar * 16 // 9), interpolation=cv2.INTER_AREA)
    ws = kata_klip(P, k)
    return teks.Caption(ws, gaya, lebar / 1080).gambar(im, t)


# ---------- referensi ----------
def baca_referensi(video, folder):
    """Ambil contoh frame, ritme potongan, dan warna mencolok dari video referensi."""
    folder.mkdir(parents=True, exist_ok=True)
    v = cv2.VideoCapture(str(video))
    fps, n = v.get(cv2.CAP_PROP_FPS) or 30, int(v.get(cv2.CAP_PROP_FRAME_COUNT))
    ambil = {int(n * (i + .5) / 12) for i in range(12)}
    langkah = max(1, round(fps / 5))
    lalu, potong, i, no, hist = None, 0, 0, 0, np.zeros(180)
    batas = int(fps * 180)
    while i < n and v.grab():
        if i % langkah == 0 and i < batas or i in ambil:
            _, fr = v.retrieve()
            mini = cv2.resize(fr, (240, 136))
            if lalu is not None and bingkai._potong(lalu, mini):
                potong += 1
            if lalu is not None:
                hsv = cv2.cvtColor(mini, cv2.COLOR_BGR2HSV)
                beda = cv2.absdiff(mini, lalu).max(2) > 60
                pas = beda & (hsv[..., 1] > 165) & (hsv[..., 2] > 110)
                pas[:40] = False
                hist += np.bincount(hsv[..., 0][pas], minlength=180)[:180]
            lalu = mini
            if i in ambil:
                h, w = fr.shape[:2]
                cv2.imwrite(str(folder / f"{no:02d}.jpg"), cv2.resize(fr, (270, round(270 * h / w))), [1, 85])
                no += 1
        i += 1
    v.release()
    warna = []
    hal = np.convolve(np.r_[hist[-4:], hist, hist[:4]], np.ones(9), "valid")
    for _ in range(4):
        p = int(hal.argmax())
        if hal[p] <= 0 or (warna and hal[p] < hal_maks * .08):
            break
        hal_maks = hal[p] if not warna else hal_maks
        b, g, r = cv2.cvtColor(np.uint8([[[p, 225, 225]]]), cv2.COLOR_HSV2BGR)[0, 0]
        warna.append(f"#{r:02X}{g:02X}{b:02X}")
        for q in range(-14, 15):
            hal[(p + q) % 180] = 0
    return dict(frame=no, warna=warna, potong_per_menit=round(potong / max(1, min(i, batas) / fps) * 60, 1))
