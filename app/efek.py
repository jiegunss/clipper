"""SFX dan zoom otomatis. Keduanya jatuh tepat di kata yang ditekankan pada caption."""
import subprocess
from pathlib import Path
import numpy as np
import teks
from pemilih import KUAT, LAWAN

SFX = Path(__file__).resolve().parent.parent / "sfx"
SR = 48000
BAWAAN = dict(sfx="kunci", volume=55, zoom="mengalir", kuat=55)
# seberapa keras tiap suara dibanding suara bicara
KERAS = dict(klik=.16, pop=.42, swish=.40, whoosh=.46, dentum=.85, ding=.34)
_muat = {}


def isi(k):
    """Pengaturan efek satu klip, dilengkapi nilai bawaan dan dibatasi ke rentang yang sah."""
    e = {**BAWAAN, **{x: k[x] for x in BAWAAN if k.get(x) is not None}}
    e["sfx"] = e["sfx"] if e["sfx"] in ("mati", "kunci", "kata") else "kunci"
    e["zoom"] = e["zoom"] if e["zoom"] in ("mati", "mengalir", "menyentak") else "mengalir"
    for x in ("volume", "kuat"):
        e[x] = int(min(100, max(0, float(e[x]))))
    return e


def titik(kata, gaya):
    """Kata kunci tiap tampilan caption: [(waktu, skor, jenis, akhir tampilan)]."""
    out = []
    for n, ws in enumerate(teks.pecah(kata, teks.lengkap(gaya))):
        p = teks.pilih_tekan(ws)
        if p is None:
            continue
        inti = ws[p[0]:p[1]]
        b = [teks.bersih(w["t"]) for w in inti]
        bintang = any(w["t"].startswith("*") for w in inti)
        angka = any(c.isdigit() for x in b for c in x)
        s = 1 + 4 * bintang + 2 * angka + 1.5 * sum(x in KUAT for x in b) + .8 * any(x in LAWAN for x in b)
        s += 1.0 * any(c in w["t"] for w in inti for c in "?!") + .5 * (max(map(len, b)) >= 9) + 1.5 * (n == 0)
        out.append((inti[0]["s"], s, "bintang" if bintang else "angka" if angka else "biasa", ws[-1]["e"]))
    return out


def _pilih(tt, jarak):
    """Ambil yang terkuat dulu, dengan jarak minimal supaya tidak ramai. Kata berbintang boleh lebih rapat."""
    ambil = []
    for x in sorted(tt, key=lambda x: (-x[1], x[0])):
        if all(abs(x[0] - y[0]) >= (.9 if x[2] == "bintang" else jarak) for y in ambil):
            ambil.append(x)
    return sorted(ambil)


def zoom(tt, total, e, fps=30):
    """Pengali zoom untuk tiap frame hasil."""
    n = max(1, round(total * fps))
    z = np.ones(n, np.float32)
    if e["zoom"] == "mati" or e["kuat"] == 0 or not tt:
        return z, []
    t = np.arange(n) / fps
    if e["zoom"] == "mengalir":
        a = .36 * e["kuat"] / 100
        ps = _pilih(tt, 3.2)
        kt, kz = [0.0], [1 + a * .35]
        for i, p in enumerate(ps):
            puncak = p[0] + .25
            if puncak <= kt[-1] + .5:
                continue
            kt.append(puncak)
            kz.append(1 + a * (1 if p[1] >= 2.5 else .72))
            lanjut = ps[i + 1][0] + .25 if i + 1 < len(ps) else total
            if lanjut - puncak > 1.6:
                kt.append(puncak + min(2.6, (lanjut - puncak) * .55))
                kz.append(1.0)
        if total > kt[-1] + .4:
            kt.append(total)
            kz.append(1 + a * .3)
        i = np.clip(np.searchsorted(kt, t, "right") - 1, 0, max(0, len(kt) - 2))
        kt, kz = np.array(kt), np.array(kz)
        if len(kt) > 1:
            u = np.clip((t - kt[i]) / (kt[i + 1] - kt[i]), 0, 1)
            z = kz[i] + (kz[i + 1] - kz[i]) * (u * u * (3 - 2 * u))
        return z.astype(np.float32), ps
    a = .34 * e["kuat"] / 100
    ps = _pilih([x for x in tt if x[1] >= 1.5] or tt, 2.6)
    for i, p in enumerate(ps):
        akhir = min(max(p[3], p[0] + .9), p[0] + 2.4, ps[i + 1][0] - .15 if i + 1 < len(ps) else total)
        s = a * (1 if p[1] >= 2.5 else .7)
        u = np.clip((t - p[0] + .03) / .15, 0, 1)
        naik = 1 - (1 - u) ** 3 + .12 * np.clip((t - p[0]) / 2.4, 0, 1)
        v = np.clip((t - akhir) / .22, 0, 1)
        z = np.maximum(z, 1 + s * naik * (1 - v * v * (3 - 2 * v)))
    return z.astype(np.float32), ps


def _suara(nama, ffmpeg, sembunyi):
    """Suara boleh diganti: taruh file dengan nama yang sama (wav, mp3, atau ogg) di folder sfx."""
    f = next((p for x in (".mp3", ".ogg", ".m4a", ".wav") if (p := SFX / (nama + x)).is_file()), None)
    if f is None:
        return None
    tanda = (str(f), f.stat().st_mtime)
    if _muat.get(nama, (None,))[0] != tanda:
        r = subprocess.run([ffmpeg, "-v", "error", "-i", str(f), "-t", "4", "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
                           stdin=subprocess.DEVNULL, capture_output=True, **sembunyi)
        x = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32)
        m = np.abs(x).max() if len(x) else 0
        if r.returncode or m == 0:
            print("SFX tidak terbaca:", f.name, flush=True)
            return None
        _muat[nama] = (tanda, x / m)
    return _muat[nama][1]


def jadwal(kata, tt, zz, e):
    """[(waktu, nama suara, keras, nada)]"""
    if e["sfx"] == "mati" or e["volume"] == 0:
        return []
    out, kena = [], []
    zt = {x[0] for x in zz}
    for i, (t, s, jenis, _) in enumerate(_pilih(tt, .85)):
        kena.append(t)
        nada = (1.0, .94, 1.07, .98)[i % 4]
        if t in zt and e["zoom"] == "menyentak":
            out.append((t - .27, "whoosh", .8, nada))
            if s >= 2.5:
                out.append((t, "dentum", .9, 1.0))
        elif t in zt and s >= 2.5:
            out.append((t - .27, "whoosh", .65, nada))
        if jenis == "angka":
            out.append((t, "ding", .9, nada))
        else:
            out.append((t, "swish" if i % 3 == 1 else "pop", 1.0 if s >= 2 else .75, nada))
    if e["sfx"] == "kata":
        akhir = -1
        for i, w in enumerate(kata):
            if w["s"] - akhir >= .11 and all(abs(w["s"] - t) > .07 for t in kena):
                out.append((w["s"], "klik", (1.0, .8, .9)[i % 3], (1.0, 1.08, .93, 1.03, .97)[i % 5]))
                akhir = w["s"]
    return sorted(out)


def campur(suara, jd, e, ffmpeg, sembunyi):
    """Tempelkan SFX ke suara bicara (int16 stereo 48 kHz). Kerasnya mengikuti suara bicara di klip itu."""
    if not jd:
        return suara
    blok = SR // 50
    m = np.abs(suara.astype(np.float32)).max(1)
    m = m[:len(m) // blok * blok].reshape(-1, blok).max(1)
    acuan = float(np.percentile(m, 80)) if len(m) else 0
    acuan = min(26000, max(1500, acuan)) * (e["volume"] / 55)
    x = suara.astype(np.float32)
    for t, nama, g, nada in jd:
        s = _suara(nama, ffmpeg, sembunyi)
        if s is None:
            continue
        if nada != 1:
            q = np.arange(0, len(s) - 1, nada)
            s = np.stack([np.interp(q, np.arange(len(s)), s[:, c]) for c in (0, 1)], 1)
        i = round(t * SR)
        if i < 0:
            s, i = s[-i:], 0
        n = min(len(s), len(x) - i)
        if n > 0:
            x[i:i + n] += s[:n] * acuan * KERAS[nama] * g
    # batasi puncak dengan halus supaya tidak pecah
    p = np.abs(x)
    lebih = p > 24000
    x[lebih] = np.sign(x[lebih]) * (24000 + 8000 * np.tanh((p[lebih] - 24000) / 8000))
    return x.astype(np.int16)
