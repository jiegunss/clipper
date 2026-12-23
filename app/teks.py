"""Caption: memecah kata jadi tampilan, menata, lalu menggambar di atas frame."""
import bisect, re
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FONT = Path(__file__).resolve().parent.parent / "font"
W, H = 1080, 1920
BAWAAN = dict(
    tata="rata", kata=4, per_baris=3, y=0.66, lebar=0.80, muncul="sekaligus", animasi="pop",
    font_biasa="Montserrat-Medium", ukuran_biasa=54, warna_biasa="#FFFFFF",
    font_tekan="Montserrat-ExtraBold", ukuran_tekan=92, warna_tekan="#FFFFFF",
    sorot="warna", warna_sorot="#FFD13B", radius=0, tepi=0, warna_tepi="#000000",
    bayangan=0.6, besar=False, gelap=0.0, latar=False)
UMUM = set("""yang dan di ke dari itu ini ada aja saja sih ya kan nah jadi kalau kalo karena tapi tetapi atau untuk
buat dengan sama gua gue lu lo aku kamu dia mereka kita kami saya anda udah sudah belum akan bisa lagi juga pun kayak
kaya seperti gitu gini begitu begini apa siapa kenapa gimana bagaimana dong deh kok loh lah tuh nih pada dalam oleh
the a an and or but is are was were be to of in on at for with that this it its i you he she we they so if as my your
not do does did have has had will would can could just like tidak nggak gak enggak ga bukan mau pas terus emang memang""".split())


def lengkap(g):
    return {**BAWAAN, **g}


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


@lru_cache(256)
def huruf(nama, px):
    p = FONT / f"{nama}.ttf"
    if not p.exists():
        p = FONT / "Montserrat-ExtraBold.ttf"
    return ImageFont.truetype(str(p), max(6, int(px)))


def bersih(t):
    return re.sub(r"[^\w]", "", t.lower())


def pecah(kata, g):
    """kata: [{s,e,t}] -> daftar kelompok, tiap kelompok tampil bersamaan."""
    out, now = [], []
    for w in kata:
        if not w["t"].strip("* "):
            continue
        if now:
            jeda = w["s"] - now[-1]["e"]
            akhir = now[-1]["t"].rstrip("\"'*")[-1:]
            if len(now) >= g["kata"] or jeda > 0.7 or akhir in ".?!" or (akhir == "," and len(now) >= 2) or (w.get("a") and len(now) >= 2):
                out.append(now)
                now = []
        now.append(w)
    if now:
        out.append(now)
    return out


def pilih_tekan(ws):
    """Kembalikan (awal, akhir) kata yang ditekankan. Tanda * dari pengguna selalu menang."""
    b = [i for i, w in enumerate(ws) if w["t"].startswith("*")]
    if b:
        return b[0], b[-1] + 1
    def nilai(w):
        k = bersih(w["t"])
        if not k or k in UMUM:
            return 0
        return len(k) + (8 if any(c.isdigit() for c in k) else 0) + (3 if w["t"][:1].isupper() else 0)
    n = [nilai(w) for w in ws]
    if max(n) < 4:
        return None
    i = n.index(max(n))
    a, z = i, i + 1
    if z < len(ws) and n[z] >= 3 and len(ws[i]["t"] + ws[z]["t"]) <= 15:
        z += 1
    elif a > 0 and n[a - 1] >= 3 and len(ws[i]["t"] + ws[a - 1]["t"]) <= 15:
        a -= 1
    return a, z


class Gambar:
    """Potongan gambar RGBA siap tempel."""
    def __init__(s, img, dx=0, dy=0):
        a = np.asarray(img.convert("RGBA"))
        s.rgb, s.a, s.dx, s.dy = a[:, :, 2::-1].copy(), a[:, :, 3].copy(), dx, dy

    def tempel(s, f, x, y, alpha=1.0, skala=1.0, cx=0, cy=0, potong=None):
        if alpha <= 0.01:
            return
        c, a = s.rgb, s.a
        x, y = x + s.dx, y + s.dy
        if abs(skala - 1) > 0.004:
            h, w = a.shape
            nw, nh = max(1, round(w * skala)), max(1, round(h * skala))
            c, a = cv2.resize(c, (nw, nh)), cv2.resize(a, (nw, nh))
            x, y = cx + (x - cx) * skala, cy + (y - cy) * skala
        x, y = int(round(x)), int(round(y))
        if potong is not None:
            n = max(1, int(a.shape[1] * potong))
            c, a = c[:, :n], a[:, :n]
        h, w = a.shape
        x0, y0, x1, y1 = max(0, x), max(0, y), min(f.shape[1], x + w), min(f.shape[0], y + h)
        if x1 <= x0 or y1 <= y0:
            return
        c, a = c[y0 - y:y1 - y, x0 - x:x1 - x], a[y0 - y:y1 - y, x0 - x:x1 - x]
        m = (a.astype(np.uint16) * int(alpha * 256) >> 8)[:, :, None]
        r = f[y0:y1, x0:x1]
        r[:] = ((r * (255 - m) + c * m + 127) // 255).astype(np.uint8)


class Caption:
    def __init__(s, kata, gaya, k=1.0):
        s.g, s.k = lengkap(gaya), k
        kel = pecah(kata, s.g)
        s.tampil = []
        for i, ws in enumerate(kel):
            habis = kel[i + 1][0]["s"] if i + 1 < len(kel) else ws[-1]["e"] + 0.5
            if habis - ws[-1]["e"] > 0.8:
                habis = ws[-1]["e"] + 0.5
            s.tampil.append(dict(s=ws[0]["s"], e=max(habis, ws[0]["s"] + 0.1), ws=ws, isi=None))
        s.awal = [t["s"] for t in s.tampil]
        s.vin = None

    def teks(s, w):
        t = w["t"].strip().lstrip("*").rstrip("*")
        return t.upper() if s.g["besar"] else t

    def sprite(s, txt, font, warna):
        g, k = s.g, s.k
        tepi = int(round(g["tepi"] * k))
        bl = max(1, int(9 * k))
        pad = tepi + bl * 3 + 2
        l, t, r, b = font.getbbox(txt, anchor="ls")
        w, h = r - l + pad * 2, b - t + pad * 2
        pos = (pad - l, pad - t)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if g["bayangan"] > 0:
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).text((pos[0], pos[1] + int(4 * k)), txt, font=font, fill=int(255 * g["bayangan"]),
                                   anchor="ls", stroke_width=tepi)
            im.putalpha(m.filter(ImageFilter.GaussianBlur(bl)))
        lap = Image.new("RGBA", (w, h), rgb(warna) + (0,))
        d = ImageDraw.Draw(lap)
        if tepi:
            lap2 = Image.new("RGBA", (w, h), rgb(g["warna_tepi"]) + (0,))
            ImageDraw.Draw(lap2).text(pos, txt, font=font, fill=rgb(g["warna_tepi"]) + (255,), anchor="ls", stroke_width=tepi)
            im = Image.alpha_composite(im, lap2)
        d.text(pos, txt, font=font, fill=rgb(warna) + (255,), anchor="ls")
        return Gambar(Image.alpha_composite(im, lap), l - pad, t - pad)

    def kotak(s, w, h, warna, alpha=255):
        im = Image.new("RGBA", (int(w), int(h)), rgb(warna) + (0,))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, int(w) - 1, int(h) - 1), int(s.g["radius"] * s.k), fill=rgb(warna) + (alpha,))
        return Gambar(im)

    def susun(s, ws):
        """Tata letak satu tampilan -> daftar baris, tiap baris berisi kata bergambar."""
        g, k = s.g, s.k
        maks = g["lebar"] * W * k
        if g["tata"] == "campuran":
            p = pilih_tekan(ws)
            bagian = [(ws, False)] if p is None else [(ws[:p[0]], False), (ws[p[0]:p[1]], True), (ws[p[1]:], False)]
        else:
            bagian = [(ws, True)]
        baris = []
        for isi, tekan in bagian:
            if not isi:
                continue
            nama, uk = (g["font_tekan"], g["ukuran_tekan"]) if tekan else (g["font_biasa"], g["ukuran_biasa"])
            per = g["per_baris"] if g["tata"] == "rata" else (9 if tekan else 5)
            f = huruf(nama, uk * k)
            sp = f.getlength(" ")
            now, lw = [], 0
            grup = []
            for w in isi:
                x = f.getlength(s.teks(w))
                if now and (lw + sp + x > maks or len(now) >= per):
                    grup.append(now)
                    now, lw = [], 0
                lw += x + (sp if now else 0)
                now.append(w)
            grup.append(now)
            for gr in grup:
                f2, u2 = f, uk
                tot = f.getlength(" ".join(s.teks(w) for w in gr))
                if tot > maks:
                    u2 = uk * maks / tot
                    f2 = huruf(nama, u2 * k)
                baris.append((gr, tekan, f2, u2 * k))
        tinggi = [u * (1.02 if t else 1.16) for _, t, _, u in baris]
        y = g["y"] * H * k - sum(tinggi) / 2
        hasil = []
        for (gr, tekan, f, u), th in zip(baris, tinggi):
            y += th
            dasar = y - th * 0.22
            sp = f.getlength(" ")
            tot = sum(f.getlength(s.teks(w)) for w in gr) + sp * (len(gr) - 1)
            x = W * k / 2 - tot / 2
            b = dict(tekan=tekan, x=x, w=tot, dasar=dasar, u=u, s=gr[0]["s"], kata=[], kotak=None)
            kunci = g["tata"] == "campuran" and tekan
            warna = g["warna_tekan"] if tekan else g["warna_biasa"]
            if kunci and g["sorot"] == "warna":
                warna = g["warna_sorot"]
            if kunci and g["sorot"] == "kotak":
                b["kotak"] = s.kotak(tot + u * 0.36, u * 0.98, g["warna_sorot"])
            for w in gr:
                t = s.teks(w)
                lw = f.getlength(t)
                q = dict(x=x, w=lw, s=w["s"], n=s.sprite(t, f, warna), a=None, kotak=None)
                if g["tata"] == "rata" and g["sorot"] == "warna":
                    q["a"] = s.sprite(t, f, g["warna_sorot"])
                if g["tata"] == "rata" and g["sorot"] == "kotak":
                    q["kotak"] = s.kotak(lw + u * 0.28, u * 1.12, g["warna_sorot"])
                b["kata"].append(q)
                x += lw + sp
            hasil.append(b)
        if g["latar"] and hasil:
            lw = max(b["w"] for b in hasil) + 70 * k
            atas = hasil[0]["dasar"] - hasil[0]["u"] * 1.05
            hasil[0]["latar"] = (s.kotak(lw, hasil[-1]["dasar"] + hasil[-1]["u"] * 0.55 - atas, "#0A0A0A", 190),
                                 W * k / 2 - lw / 2, atas)
        return hasil

    def gambar(s, f, t):
        g, k = s.g, s.k
        if g["gelap"] > 0:
            if s.vin is None or s.vin.shape[:2] != f.shape[:2]:
                yy, xx = np.mgrid[0:f.shape[0], 0:f.shape[1]].astype(np.float32)
                d = ((xx / f.shape[1] - .5) / .75) ** 2 + ((yy / f.shape[0] - .42) / .72) ** 2
                s.vin = cv2.merge([(255 * (1 - g["gelap"] * np.clip(d, 0, 1))).astype(np.uint8)] * 3)
            f = cv2.multiply(f, s.vin, scale=1 / 255)
        i = bisect.bisect_right(s.awal, t) - 1
        if i < 0 or t >= s.tampil[i]["e"]:
            return f
        T = s.tampil[i]
        if T["isi"] is None:
            T["isi"] = s.susun(T["ws"])
            if i:
                s.tampil[i - 1]["isi"] = None
        semua = [q for b in T["isi"] for q in b["kata"]]
        aktif = max((j for j, q in enumerate(semua) if q["s"] <= t + 1e-6), default=0)
        n = 0
        cx, cy = W * k / 2, g["y"] * H * k
        for b in T["isi"]:
            if "latar" in b:
                im, x, y = b["latar"]
                im.tempel(f, x, y)
        for b in T["isi"]:
            if b["kotak"]:
                p = (t - b["s"] - 0.10) / 0.26
                if p > 0:
                    b["kotak"].tempel(f, b["x"] - b["u"] * 0.18, b["dasar"] - b["u"] * 0.84, potong=1 - (1 - min(1, p)) ** 3)
            satu = g["muncul"] == "sekaligus" or (g["tata"] == "campuran" and b["tekan"])
            mulai0 = T["s"] if g["muncul"] == "sekaligus" else b["s"]
            for q in b["kata"]:
                j, n = n, n + 1
                p = (t - (mulai0 if satu else q["s"])) / 0.16
                if p < 0:
                    continue
                p = min(1.0, p + 0.2)
                e = 1 - (1 - p) ** 3
                al, sk, dy = 1.0, 1.0, 0.0
                if g["animasi"] == "pop":
                    al, sk = min(1, p * 2), 0.80 + 0.20 * e + 0.05 * np.sin(np.pi * p)
                elif g["animasi"] == "naik":
                    al, dy = e, (1 - e) * 26 * k
                elif g["animasi"] == "pudar":
                    al = e
                hid = j == aktif and g["tata"] == "rata"
                qx, qy = (cx, cy) if satu else (q["x"] + q["w"] / 2, b["dasar"] - b["u"] * 0.3)
                if hid and q["kotak"]:
                    q["kotak"].tempel(f, q["x"] - b["u"] * 0.14, b["dasar"] - b["u"] * 0.92 + dy, al, sk, qx, qy)
                (q["a"] if hid and q["a"] else q["n"]).tempel(f, q["x"], b["dasar"] + dy, al, sk, qx, qy)
        return f
