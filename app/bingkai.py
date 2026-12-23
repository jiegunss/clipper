"""Ubah 16:9 jadi 9:16 dengan mengikuti wajah pembicara (YuNet)."""
from pathlib import Path
import cv2
import numpy as np

MODEL = Path(__file__).resolve().parent / "model" / "face_detection_yunet_2023mar.onnx"
FPS, LANGKAH = 30, 5


def _potong(a, b):
    ha, hb = (cv2.calcHist([cv2.cvtColor(i, cv2.COLOR_BGR2HSV)], [0, 1], None, [24, 24], [0, 180, 0, 256]) for i in (a, b))
    mad = float(cv2.absdiff(a, b).mean()) / 255
    return mad > 0.09 and cv2.compareHist(ha, hb, cv2.HISTCMP_CORREL) < 0.75


def analisis(video, lapor=lambda p: None):
    cap = cv2.VideoCapture(str(video))
    w, h = int(cap.get(3)), int(cap.get(4))
    n = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    aw = min(960, w)
    ah = int(round(h * aw / w))
    det = cv2.FaceDetectorYN.create(str(MODEL), "", (aw, ah), 0.6, 0.3, 500)
    contoh, lalu, abu0, shot, i = [], None, None, 0, 0
    while cap.grab():
        if i % LANGKAH == 0:
            _, fr = cap.retrieve()
            kecil = cv2.resize(fr, (aw, ah), interpolation=cv2.INTER_AREA)
            mini = cv2.resize(kecil, (240, 136))
            abu = cv2.cvtColor(kecil, cv2.COLOR_BGR2GRAY)
            if lalu is not None and _potong(lalu, mini):
                shot += 1
                abu0 = None
            _, muka = det.detect(kecil)
            wajah = []
            for m in (muka if muka is not None else []):
                x, y, mw, mh = m[:4]
                if mh < ah * 0.05:
                    continue
                gerak = 0.0
                if abu0 is not None:
                    mx, my = (m[10] + m[12]) / 2, (m[11] + m[13]) / 2
                    x0, x1 = int(max(0, mx - mw * .3)), int(min(aw, mx + mw * .3))
                    y0, y1 = int(max(0, my - mh * .15)), int(min(ah, my + mh * .25))
                    if x1 > x0 + 2 and y1 > y0 + 2:
                        gerak = float(cv2.absdiff(abu0[y0:y1, x0:x1], abu[y0:y1, x0:x1]).mean())
                wajah.append(dict(x=float((x + mw / 2) / aw), y=float((y + mh / 2) / ah), h=float(mh / ah), g=gerak))
            wajah.sort(key=lambda d: d["x"])
            contoh.append(dict(f=i, shot=shot, w=wajah))
            lalu, abu0 = mini, abu
            if i % 60 == 0:
                lapor(i / n)
        i += 1
    cap.release()
    return dict(w=w, h=h, n=i, contoh=contoh)


def rencana(an, mode="auto", dekat=True):
    """-> daftar per frame: ('p',cx,cy,zoom) | ('s',kiri,kanan) | ('u',)"""
    n, W, H = an["n"], an["w"], an["h"]
    out = [("p", .5, .5, 1.0)] * n
    if mode == "utuh":
        return [("u",)] * n
    lebar = min(1.0, H * 9 / 16 / W)
    shot = {}
    for c in an["contoh"]:
        shot.setdefault(c["shot"], []).append(c)
    kunci = sorted(shot)
    for a, sid in enumerate(kunci):
        cs = shot[sid]
        f0 = cs[0]["f"]
        f1 = shot[kunci[a + 1]][0]["f"] if a + 1 < len(kunci) else n
        ada = [c for c in cs if c["w"]]
        if len(ada) < 0.2 * len(cs):
            out[f0:f1] = [("u",) if mode == "auto" else ("p", .5, .5, 1.0)] * (f1 - f0)
            continue
        dua = [c for c in ada if len(c["w"]) >= 2 and c["w"][-1]["x"] - c["w"][0]["x"] > lebar * .55]
        ramai = len(dua) >= .45 * len(ada)
        if ramai and mode == "dua":
            k = [np.median([[c["w"][j][q] for q in "xyh"] for c in dua], 0).tolist() for j in (0, -1)]
            out[f0:f1] = [("s", k[0], k[1])] * (f1 - f0)
            continue
        if ramai:
            med = [np.median([[c["w"][j][q] for q in "xyh"] for c in dua], 0) for j in (0, -1)]
        else:
            m = np.median([[max(c["w"], key=lambda d: d["h"])[q] for q in "xyh"] for c in ada], 0)
            med = [m, m]
        # skor bicara per contoh, dihaluskan, lalu pindah kamera hanya bila menang jelas
        sk = np.array([[min(c["w"], key=lambda d: abs(d["x"] - m[0]))["g"] if c["w"] else 0 for m in med] for c in cs], float)
        inti = np.ones(9) / 9
        if len(sk) > 9:
            sk = np.stack([np.convolve(sk[:, j], inti, "same") for j in (0, 1)], 1)
        sisi = int(sk[:6].sum(0).argmax()) if mode not in ("kiri", "kanan") else (0 if mode == "kiri" else 1)
        terakhir, pos = -99, None
        for i, c in enumerate(cs):
            if ramai and mode == "auto" and sk[i, 1 - sisi] > sk[i, sisi] * 1.25 + .3 and i - terakhir > 9:
                sisi, terakhir, pos = 1 - sisi, i, None
            m = med[sisi]
            dkt = min(c["w"], key=lambda d: abs(d["x"] - m[0])) if c["w"] else None
            sas = (dkt["x"], dkt["y"]) if dkt and abs(dkt["x"] - m[0]) < .15 else (float(m[0]), float(m[1]))
            if pos is None:
                pos = (float(m[0]), float(m[1]))
            if max(abs(sas[0] - pos[0]), abs(sas[1] - pos[1])) > .03:
                pos = tuple(p * .85 + s * .15 for p, s in zip(pos, sas))
            z = float(np.clip(.20 / m[2], 1.0, 1.9)) if dekat else 1.0
            fz = cs[i + 1]["f"] if i + 1 < len(cs) else f1
            out[c["f"]:fz] = [("p", pos[0], pos[1], z)] * (fz - c["f"])
        # haluskan gerak antar contoh (bukan saat pindah pembicara)
        for f in range(f0 + 1, f1):
            p, q = out[f - 1], out[f]
            if p[0] == q[0] == "p" and abs(p[1] - q[1]) < .08:
                out[f] = ("p", p[1] + (q[1] - p[1]) * .2, p[2] + (q[2] - p[2]) * .2, q[3])
    return out


def _iris(fr, cx, cy, tinggi, ow, oh, atas=.36):
    h, w = fr.shape[:2]
    ch = min(h, tinggi)
    cw = ch * ow / oh
    if cw > w:
        cw, ch = w, w * oh / ow
    x = float(np.clip(cx * w - cw / 2, 0, w - cw))
    y = float(np.clip(cy * h - ch * atas, 0, h - ch))
    s = ow / cw
    M = np.float32([[s, 0, -x * s], [0, s, -y * s]])
    if s < .8:
        a, b, c, d = int(y), int(y + ch), int(x), int(x + cw)
        return cv2.resize(fr[a:b, c:d], (ow, oh), interpolation=cv2.INTER_AREA)
    return cv2.warpAffine(fr, M, (ow, oh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def terapkan(fr, p, ow=1080, oh=1920, zoom=1.0):
    if zoom > 1.001 and p[0] == "p":
        p = ("p", p[1], p[2], p[3] * zoom)
    elif zoom > 1.001:
        im = terapkan(fr, p, ow, oh)
        M = np.float32([[zoom, 0, (1 - zoom) * ow / 2], [0, zoom, (1 - zoom) * oh / 2]])
        return cv2.warpAffine(im, M, (ow, oh), flags=cv2.INTER_LINEAR)
    h, w = fr.shape[:2]
    if p[0] == "s":
        ph = oh // 2
        bag = [_iris(fr, q[0], q[1], h * min(1, max(.5, q[2] / .26)), ow, ph, .42) for q in p[1:]]
        return np.vstack(bag)
    if p[0] == "u" and w / h > .6:
        kc = cv2.resize(fr, (96, 54))
        x = int((96 - 54 * 9 / 16) / 2)
        bg = cv2.resize(cv2.GaussianBlur(kc[:, x:96 - x], (0, 0), 2), (ow, oh), interpolation=cv2.INTER_CUBIC)
        bg = cv2.convertScaleAbs(bg, alpha=.42)
        fh = round(h * ow / w)
        y = (oh - fh) // 2
        bg[y:y + fh] = cv2.resize(fr, (ow, fh), interpolation=cv2.INTER_AREA)
        return bg
    if p[0] == "u":
        return cv2.resize(fr, (ow, oh))
    return _iris(fr, p[1], p[2], h / p[3], ow, oh)
