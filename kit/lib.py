import sys, os, math, subprocess, wave, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import arabic_reshaper
from bidi.algorithm import get_display
KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.getcwd())
import script as _script
from script import SCENES

W, H, FPS = 1080, 1920, 30
FONT = os.path.join(KIT, "Cairo.ttf")
OUT = "scenes"
PAD = 0.28
ONLY = sys.argv[1:]  # optional: scene ids, or "still:<id>:<t>"

def font(size, weight="Black"):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_name(weight)
    return f

AR_DIG = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
def ar_num(n):
    return f"{n:,}".replace(",", "٬").translate(AR_DIG)

def shape(word):
    return word  # Pillow+raqm shapes and orders Arabic itself

def _is_ar(t): return isinstance(t, str) and any("\u0600" <= c <= "\u06ff" for c in t)
_otext = ImageDraw.ImageDraw.text
def _text(self, xy, text, *a, **k):
    if _is_ar(text): k.setdefault("direction", "rtl")
    return _otext(self, xy, text, *a, **k)
ImageDraw.ImageDraw.text = _text
for _m in ("getbbox", "getlength"):
    def _wrap(orig):
        def f(self, text, *a, **k):
            if _is_ar(text): k.setdefault("direction", "rtl")
            return orig(self, text, *a, **k)
        return f
    setattr(ImageFont.FreeTypeFont, _m, _wrap(getattr(ImageFont.FreeTypeFont, _m)))

# ---------- text ----------
_txt_cache = {}
def caption_img(text, size=92, color=(255, 255, 255), hi=(255, 206, 46), stroke=10, maxw=980):
    key = (text, size, color, hi, stroke)
    if key in _txt_cache: return _txt_cache[key]
    f = font(size)
    # tokens: split by spaces, highlight segments marked with *
    words = []
    on = False
    for w in text.split(" "):
        parts, cur = [], ""
        for ch in w:
            if ch == "*":
                if cur: parts.append((cur, on))
                cur, on = "", not on
            else: cur += ch
        if cur: parts.append((cur, on))
        if not parts: continue
        # mixed highlight inside a word ("و*عدس*"): render parts in RTL order within word
        words.append(parts)
    sp = f.getlength(" ")
    def wimg(parts):
        segs = []
        full = "".join(p for p, _ in parts)
        # shape whole word for correct joining, then color by part lengths (approx: per part shaping)
        for p, on in parts:
            s = shape(p) if any("؀" <= c <= "ۿ" for c in p) else p
            bb = f.getbbox(s, stroke_width=stroke)
            im = Image.new("RGBA", (bb[2] - bb[0] + 4, int(size * 1.9)), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((-bb[0] + 2, int(size * 0.35)), s, font=f, fill=hi if on else color,
                                    stroke_width=stroke, stroke_fill=(25, 18, 10))
            segs.append(im)
        ov = stroke + 6
        wsum = sum(s.width for s in segs) - ov * (len(segs) - 1)
        im = Image.new("RGBA", (wsum, segs[0].height), (0, 0, 0, 0))
        x = wsum
        for s in segs:  # first part on the right (RTL)
            x -= s.width
            im.alpha_composite(s, (max(x, 0), 0))
            x += ov
        return im
    imgs = [wimg(p) for p in words]
    # lines
    lines, cur, cw = [], [], 0
    for im in imgs:
        if cur and cw + sp + im.width > maxw:
            lines.append(cur); cur, cw = [], 0
        cw += (sp if cur else 0) + im.width; cur.append(im)
    if cur: lines.append(cur)
    lh = imgs[0].height
    tw = max(sum(i.width for i in l) + sp * (len(l) - 1) for l in lines)
    out = Image.new("RGBA", (int(tw) + 4, int(lh * 0.8 * (len(lines) - 1) + lh)), (0, 0, 0, 0))
    for li, l in enumerate(lines):
        lw = sum(i.width for i in l) + sp * (len(l) - 1)
        x = (out.width + lw) / 2
        for im in l:  # right to left
            x -= im.width
            out.alpha_composite(im, (int(x), int(li * lh * 0.8)))
            x -= sp
    _txt_cache[key] = out
    return out

def pill(text, size=40, bg=(30, 24, 18, 235), fg=(255, 255, 255), pad=(30, 12), border=None, radius=None):
    f = font(size, "Bold")
    s = shape(text)
    bb = f.getbbox(s)
    w, h = bb[2] - bb[0] + pad[0] * 2, int(size * 1.25) + pad[1] * 2
    im = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, w + 3, h + 3), radius=radius or h // 2, fill=bg,
                        outline=border, width=4 if border else 0)
    d.text((4 + pad[0] - bb[0], 4 + pad[1] + int(size * 0.62)), s, font=f, fill=fg, anchor="ls")
    return im

def scaled(im, k):
    if abs(k - 1) < 1e-3: return im
    k = max(k, 0.02)
    return im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.BILINEAR)

def paste_c(dst, im, cx, cy, k=1.0, alpha=1.0):
    im = scaled(im, k)
    if alpha < 1:
        im = im.copy(); a = im.getchannel("A").point(lambda v: int(v * alpha)); im.putalpha(a)
    dst.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))

def ease_back(t):
    t = min(max(t, 0), 1); c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2

# ---------- supersampled drawing ----------
SS = 2
def canvas(w, h):
    im = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0)); return im, ImageDraw.Draw(im)
def down(im): return im.resize((im.width // SS, im.height // SS), Image.LANCZOS)
def S(*v): return [x * SS for x in v]

SKIN, SKIN_D = (226, 166, 120), (196, 132, 92)
SHIRT, SHIRT_D = (40, 150, 95), (28, 118, 72)
PANTS = (52, 64, 110)
INK = (35, 25, 20)

# ---------- character: original 3D-shaded guy (mustard hoodie, black fade, light beard) ----------
HOOD, HOOD_D = (232, 170, 40), (196, 132, 24)
PANT2 = (196, 178, 140)
SKIN3 = (214, 160, 118)

def _shade(canvas_img, mask, base, hl=(0.35, 0.25), strength=0.55, ao=7):
    bb = mask.getbbox()
    if not bb: return
    x0, y0, x1, y1 = bb
    pad = ao * SS * 2
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(mask.width, x1 + pad), min(mask.height, y1 + pad)
    m = mask.crop((x0, y0, x1, y1))
    blur = np.asarray(m.filter(ImageFilter.GaussianBlur(ao * SS)), np.float32) / 255
    mm = np.asarray(m, np.float32) / 255
    h, w = mm.shape
    bx0, by0, bx1, by1 = [v - o for v, o in zip(bb, (x0, y0, x0, y0))]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    hx, hy = bx0 + (bx1 - bx0) * hl[0], by0 + (by1 - by0) * hl[1]
    d = np.sqrt((xx - hx) ** 2 + (yy - hy) ** 2) / (np.hypot(bx1 - bx0, by1 - by0) + 1)
    sh = np.clip(1.2 - strength * d * 1.6, 0.55, 1.25) * (0.72 + 0.28 * np.clip(blur * 1.6, 0, 1))
    rgb = np.clip(np.array(base, np.float32)[None, None, :] * sh[..., None], 0, 255)
    layer = Image.fromarray(np.dstack([rgb, mm * 255]).astype(np.uint8), "RGBA")
    canvas_img.alpha_composite(layer, (x0, y0))

def _part(im, base, fn, **kw):
    m = Image.new("L", im.size, 0); fn(ImageDraw.Draw(m)); _shade(im, m, base, **kw)

def _capsule(d, a, b, r):
    d.line(S(*a, *b), fill=255, width=int(r * 2 * SS))
    for p in (a, b): d.ellipse(S(p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=255)

FURC, FURC_L, SPOT, PINK = (178, 181, 186), (234, 233, 228), (92, 92, 98), (240, 160, 170)
def draw_character(pose="point", mouth=0, blink=False, expr="normal"):
    # original mascot "Basbousa": a spotted Egyptian Mau cat with green eyes, gold earring and sneakers
    CW, CH = 600, 760
    im, d = canvas(CW, CH)
    cx = 300
    def limb(a, b, w=36, c=FURC):
        d.line(S(*a, *b), fill=c, width=int(w * SS))
        for p in (a, b): d.ellipse(S(p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=c)
    # tail (behind), curling up with dark rings
    pts = [(cx + 60, 560), (cx + 140, 560), (cx + 190, 510), (cx + 205, 440), (cx + 185, 385)]
    for p, q in zip(pts, pts[1:]): limb(p, q, 30)
    for p in pts[2:]: d.ellipse(S(p[0] - 15, p[1] - 8, p[0] + 15, p[1] + 8), fill=SPOT)
    d.ellipse(S(cx + 168, 365, cx + 202, 400), fill=SPOT)
    # legs + sneakers
    for sgn in (-1, 1):
        limb((cx + sgn * 45, 540), (cx + sgn * 52, 680), 40)
        x0 = cx + sgn * 52
        d.rounded_rectangle(S(x0 - 45 + sgn * 12, 668, x0 + 45 + sgn * 12, 722), radius=24 * SS, fill=(250, 250, 250))
        d.rectangle(S(x0 - 45 + sgn * 12, 706, x0 + 45 + sgn * 12, 722), fill=(40, 110, 200))
        d.line(S(x0 - 20 + sgn * 12, 686, x0 + 15 + sgn * 12, 686), fill=(40, 110, 200), width=5 * SS)
    # body + belly + spots
    d.ellipse(S(cx - 100, 320, cx + 100, 585), fill=FURC)
    d.ellipse(S(cx - 60, 370, cx + 60, 575), fill=FURC_L)
    for (x, y, r) in ((-80, 380, 13), (-88, 450, 11), (-70, 520, 12), (80, 390, 12), (86, 460, 13), (72, 530, 11), (-40, 340, 9), (45, 340, 9)):
        d.ellipse(S(cx + x - r, y - r * 0.8, cx + x + r, y + r * 0.8), fill=SPOT)
    sh_l, sh_r = (cx - 88, 370), (cx + 88, 370)
    poses = {
        "point": [(sh_l, (cx - 130, 450), (cx - 130, 530)), (sh_r, (cx + 165, 330), (cx + 225, 260))],
        "raise": [(sh_l, (cx - 160, 280), (cx - 175, 180)), (sh_r, (cx + 160, 280), (cx + 175, 180))],
        "shrug": [(sh_l, (cx - 165, 440), (cx - 230, 380)), (sh_r, (cx + 165, 440), (cx + 230, 380))],
        "down":  [(sh_l, (cx - 130, 450), (cx - 130, 530)), (sh_r, (cx + 130, 450), (cx + 130, 530))],
    }
    for (s_, e, h) in poses[pose]:
        limb(s_, e, 34); limb(e, h, 30)
        d.ellipse(S(h[0] - 26, h[1] - 26, h[0] + 26, h[1] + 26), fill=FURC_L)
        for k in (-1, 0, 1): d.line(S(h[0] + k * 9, h[1] - 22, h[0] + k * 9, h[1] - 8), fill=(160, 160, 160), width=3 * SS)
    # head with pointy ears
    hx, hy = cx, 215
    for sgn in (-1, 1):
        d.polygon(S(hx + sgn * 40, hy - 85, hx + sgn * 128, hy - 175, hx + sgn * 120, hy - 30), fill=FURC)
        d.polygon(S(hx + sgn * 62, hy - 85, hx + sgn * 118, hy - 148, hx + sgn * 112, hy - 50), fill=PINK)
    d.ellipse(S(hx - 125, hy - 110, hx + 125, hy + 105), fill=FURC)
    d.polygon(S(hx - 120, hy + 10, hx - 150, hy + 45, hx - 100, hy + 70), fill=FURC)   # cheek fluff
    d.polygon(S(hx + 120, hy + 10, hx + 150, hy + 45, hx + 100, hy + 70), fill=FURC)
    d.ellipse(S(hx - 70, hy + 20, hx + 70, hy + 100), fill=FURC_L)  # muzzle
    # forehead "M" stripes (Mau marking)
    for k in (-1, 0, 1):
        d.line(S(hx + k * 28, hy - 100, hx + k * 22, hy - 55), fill=SPOT, width=8 * SS)
    for sgn in (-1, 1):
        d.line(S(hx + sgn * 95, hy - 10, hx + sgn * 120, hy - 20), fill=SPOT, width=6 * SS)
    # gold earring
    d.ellipse(S(hx + 100, hy - 60, hx + 124, hy - 36), outline=(245, 195, 50), width=6 * SS)
    # eyes (big green)
    for ex in (hx - 50, hx + 50):
        if expr == "cry":
            d.arc(S(ex - 28, hy - 30, ex + 28, hy + 10), 200, 340, fill=INK, width=7 * SS)
            d.rounded_rectangle(S(ex - 9, hy - 6, ex + 9, hy + 110), radius=9 * SS, fill=(110, 190, 245))
        elif expr == "shock":
            d.ellipse(S(ex - 36, hy - 48, ex + 36, hy + 30), fill=(255, 255, 255))
            d.ellipse(S(ex - 9, hy - 18, ex + 9, hy + 4), fill=INK)
        elif expr == "smug":
            d.ellipse(S(ex - 32, hy - 34, ex + 32, hy + 28), fill=(140, 200, 90))
            d.ellipse(S(ex - 7, hy - 20, ex + 7, hy + 24), fill=INK)
            d.rectangle(S(ex - 34, hy - 38, ex + 34, hy - 2), fill=FURC)
            d.line(S(ex - 32, hy - 2, ex + 32, hy - 2), fill=INK, width=6 * SS)
        elif blink:
            d.arc(S(ex - 28, hy - 24, ex + 28, hy + 12), 20, 160, fill=INK, width=7 * SS)
        else:
            d.ellipse(S(ex - 32, hy - 38, ex + 32, hy + 28), fill=(140, 200, 90))
            d.ellipse(S(ex - 32, hy - 38, ex + 32, hy + 28), outline=INK, width=4 * SS)
            d.ellipse(S(ex - 8, hy - 30, ex + 8, hy + 20), fill=INK)
            d.ellipse(S(ex - 18, hy - 26, ex - 6, hy - 14), fill=(255, 255, 255))
    if expr == "shock":
        for sgn in (-1, 1): d.arc(S(hx + sgn * 50 - 34, hy - 95, hx + sgn * 50 + 34, hy - 55), 200, 340, fill=INK, width=8 * SS)
    # nose, whiskers, mouth
    d.polygon(S(hx - 16, hy + 28, hx + 16, hy + 28, hx, hy + 46), fill=(230, 120, 140))
    for sgn in (-1, 1):
        for dy, ang in ((50, -0.08), (62, 0.0), (74, 0.1)):
            d.line(S(hx + sgn * 55, hy + dy, hx + sgn * 150, hy + dy + ang * 120), fill=(90, 90, 90), width=3 * SS)
    my = hy + 66
    if expr == "shock" and mouth == 0:
        d.ellipse(S(hx - 18, my - 8, hx + 18, my + 30), fill=(110, 30, 45))
    elif expr == "smug" and mouth == 0:
        d.arc(S(hx - 34, my - 22, hx + 34, my + 10), 10, 120, fill=INK, width=6 * SS)
    elif mouth == 0:
        d.arc(S(hx - 30, my - 16, hx, my + 10), 0, 160, fill=INK, width=5 * SS)
        d.arc(S(hx, my - 16, hx + 30, my + 10), 20, 180, fill=INK, width=5 * SS)
    else:
        h = 12 + 14 * mouth
        d.chord(S(hx - 30, my - 14, hx + 30, my - 4 + h * 1.6), 0, 180, fill=(110, 30, 45))
        d.ellipse(S(hx - 15, my + h * 0.55, hx + 15, my + h * 1.25), fill=(240, 120, 140))
        d.polygon(S(hx - 22, my - 6, hx - 14, my + 8, hx - 6, my - 6), fill=(255, 255, 255))
        d.polygon(S(hx + 6, my - 6, hx + 14, my + 8, hx + 22, my - 6), fill=(255, 255, 255))
    return down(im)

_char = {}
def character(pose, mouth, blink, expr="normal"):
    k = (pose, mouth, blink, expr)
    if k not in _char: _char[k] = draw_character(pose, mouth, blink, expr)
    return _char[k]

# ---------- props ----------
def prop_koshari():
    im, d = canvas(460, 300)
    d.ellipse(S(20, 150, 440, 290), fill=(200, 205, 215))  # plate
    d.ellipse(S(40, 160, 420, 270), fill=(235, 238, 244))
    d.pieslice(S(70, 30, 390, 300), 180, 360, fill=(150, 95, 55))  # lentil/rice dome
    rnd = random.Random(3)
    for _ in range(90):  # rice grains
        x, y = rnd.uniform(110, 350), rnd.uniform(110, 165)
        d.ellipse(S(x, y, x + 9, y + 5), fill=(250, 246, 232))
    for _ in range(26):  # macaroni tubes
        x, y = rnd.uniform(110, 330), rnd.uniform(70, 150)
        d.rounded_rectangle(S(x, y, x + 34, y + 14), radius=6 * SS, fill=(240, 196, 80), outline=(205, 150, 50), width=2 * SS)
    d.chord(S(130, 40, 330, 190), 190, 350, fill=(205, 45, 35))  # sauce
    for _ in range(40):  # fried onions
        x, y = rnd.uniform(150, 310), rnd.uniform(45, 110)
        d.arc(S(x, y, x + 22, y + 14), 0, 220, fill=(110, 55, 20), width=5 * SS)
    for _ in range(12):  # chickpeas
        x, y = rnd.uniform(130, 330), rnd.uniform(120, 160)
        d.ellipse(S(x, y, x + 14, y + 14), fill=(230, 190, 120))
    return down(im)

def prop_sack(label, color=(196, 160, 110)):
    im, d = canvas(240, 260)
    d.rounded_rectangle(S(20, 60, 220, 250), radius=50 * SS, fill=color)
    d.polygon(S(55, 70, 120, 20, 185, 70), fill=tuple(c - 25 for c in color))
    d.rectangle(S(85, 45, 155, 62), fill=(120, 80, 50))
    out = down(im)
    if label:
        f = font(44); s = shape(label)
        ImageDraw.Draw(out).text((120, 160), s, font=f, fill=(90, 50, 20), anchor="mm")
    return out

def prop_rice():
    im = prop_sack("رز", (232, 224, 200)); return im
def prop_lentil():
    return prop_sack("عدس", (200, 140, 80))
def prop_pasta():
    im, d = canvas(220, 220)
    d.rounded_rectangle(S(30, 30, 190, 210), radius=16 * SS, fill=(30, 90, 170))
    d.rectangle(S(30, 90, 190, 150), fill=(250, 250, 250))
    rnd = random.Random(5)
    for _ in range(6):
        x, y = rnd.uniform(45, 150), rnd.uniform(98, 130)
        d.rounded_rectangle(S(x, y, x + 30, y + 13), radius=5 * SS, fill=(240, 196, 80))
    return down(im)
def prop_tomato():
    im, d = canvas(200, 200)
    d.ellipse(S(20, 40, 180, 190), fill=(220, 45, 40)); d.ellipse(S(55, 70, 85, 100), fill=(245, 120, 110))
    d.polygon(S(100, 30, 80, 55, 100, 48, 120, 55), fill=(40, 140, 60)); return down(im)
def prop_garlic():
    im, d = canvas(170, 190)
    d.ellipse(S(20, 50, 150, 180), fill=(248, 244, 232)); d.line(S(85, 60, 85, 175), fill=(220, 210, 190), width=3 * SS)
    d.polygon(S(70, 60, 85, 15, 100, 60), fill=(240, 236, 220)); return down(im)
def prop_onion():
    im, d = canvas(200, 210)
    d.ellipse(S(25, 50, 175, 200), fill=(170, 60, 120)); d.polygon(S(85, 60, 100, 10, 115, 60), fill=(150, 50, 100))
    d.arc(S(55, 65, 145, 195), 100, 260, fill=(200, 110, 160), width=4 * SS); return down(im)
def prop_stove():
    im, d = canvas(360, 300)
    d.rounded_rectangle(S(20, 120, 340, 290), radius=14 * SS, fill=(220, 222, 226))
    d.rectangle(S(20, 120, 340, 140), fill=(60, 60, 66))
    for x in (110, 250):
        d.ellipse(S(x - 40, 126, x + 40, 140), fill=(30, 30, 34))
    d.rounded_rectangle(S(70, 30, 170, 125), radius=10 * SS, fill=(160, 165, 175))  # pot
    d.rectangle(S(55, 40, 185, 52), fill=(130, 135, 145))
    for i in range(3):
        d.arc(S(95 + i * 25, -10, 125 + i * 25, 30), 200, 340, fill=(255, 255, 255), width=4 * SS)
    d.rectangle(S(60, 170, 300, 270), outline=(160, 160, 170), width=4 * SS)
    return down(im)
def prop_cylinder():
    im, d = canvas(170, 300)
    d.rounded_rectangle(S(25, 60, 145, 290), radius=40 * SS, fill=(40, 90, 170))
    d.rectangle(S(65, 25, 105, 65), fill=(120, 120, 130)); d.rectangle(S(55, 15, 115, 30), fill=(90, 90, 100))
    d.rectangle(S(25, 140, 145, 160), fill=(30, 70, 140)); return down(im)
def prop_sign():
    im, d = canvas(300, 260)
    d.rectangle(S(140, 120, 160, 260), fill=(120, 85, 50))
    d.rounded_rectangle(S(10, 20, 290, 140), radius=12 * SS, fill=(250, 250, 245), outline=(120, 85, 50), width=6 * SS)
    out = down(im); f = font(38)
    ImageDraw.Draw(out).text((150, 40), shape(getattr(_script, "SIGN", "للإيجار")), font=f, fill=(200, 40, 30), anchor="mm")
    return out
def prop_water():
    im, d = canvas(200, 240)
    d.polygon(S(100, 10, 30, 140, 170, 140), fill=(70, 160, 230)); d.ellipse(S(30, 80, 170, 220), fill=(70, 160, 230))
    d.ellipse(S(60, 120, 90, 160), fill=(170, 220, 255)); return down(im)
def prop_plane():
    im, d = canvas(520, 220)
    d.rounded_rectangle(S(30, 90, 470, 150), radius=30 * SS, fill=(250, 250, 252))
    d.polygon(S(410, 92, 480, 20, 505, 20, 470, 100), fill=(30, 130, 80))
    d.polygon(S(180, 140, 300, 140, 230, 210, 190, 210), fill=(225, 228, 235))
    d.polygon(S(200, 95, 290, 95, 240, 50, 215, 50), fill=(215, 218, 225))
    d.rectangle(S(60, 112, 440, 122), fill=(30, 130, 80))
    for x in range(90, 400, 34): d.ellipse(S(x, 100, x + 14, 112), fill=(80, 130, 180))
    d.ellipse(S(25, 95, 75, 145), fill=(250, 250, 252))
    return down(im)
def prop_mill():
    im, d = canvas(360, 420)
    d.rectangle(S(60, 160, 300, 420), fill=(205, 175, 130))
    d.polygon(S(40, 165, 180, 70, 320, 165), fill=(150, 70, 50))
    d.rectangle(S(150, 300, 210, 420), fill=(110, 75, 45))
    cx, cy = 180, 120
    for a in range(0, 360, 90):
        r = math.radians(a + 20)
        d.line(S(cx, cy, cx + 150 * math.cos(r), cy + 150 * math.sin(r)), fill=(240, 235, 225), width=22 * SS)
    d.ellipse(S(cx - 18, cy - 18, cx + 18, cy + 18), fill=(90, 60, 40))
    return down(im)

def prop_sandwich():
    im, d = canvas(440, 300)
    d.pieslice(S(20, 20, 420, 420), 180, 360, fill=(214, 160, 96))
    d.chord(S(40, 50, 400, 300), 180, 360, fill=(120, 72, 40))
    rnd = random.Random(9)
    for _ in range(40):
        x, y = rnd.uniform(90, 350), rnd.uniform(70, 160)
        d.ellipse(S(x, y, x + 20, y + 14), fill=(150, 95, 55))
    for x in (120, 200, 290): d.ellipse(S(x, 60, x + 40, 90), fill=(60, 160, 70))
    for x in (160, 250): d.ellipse(S(x, 70, x + 34, 100), fill=(220, 50, 40))
    d.rectangle(S(20, 210, 420, 222), fill=(190, 140, 80))
    for _ in range(25):
        x, y = rnd.uniform(60, 380), rnd.uniform(160, 205)
        d.ellipse(S(x, y, x + 6, y + 4), fill=(170, 120, 70))
    return down(im)
def prop_bread():
    im, d = canvas(240, 240)
    d.ellipse(S(10, 40, 230, 220), fill=(214, 160, 96)); d.ellipse(S(30, 55, 210, 200), fill=(226, 178, 114))
    rnd = random.Random(4)
    for _ in range(40):
        x, y = rnd.uniform(40, 200), rnd.uniform(70, 190)
        d.ellipse(S(x, y, x + 6, y + 4), fill=(170, 115, 60))
    return down(im)
def prop_oil():
    im, d = canvas(140, 300)
    d.rounded_rectangle(S(25, 90, 115, 290), radius=22 * SS, fill=(150, 160, 40))
    d.rectangle(S(52, 30, 88, 95), fill=(150, 160, 40)); d.rectangle(S(48, 15, 92, 35), fill=(200, 160, 40))
    d.rounded_rectangle(S(30, 160, 110, 230), radius=8 * SS, fill=(250, 245, 225))
    out = down(im); ImageDraw.Draw(out).text((70, 195), shape("زيت"), font=font(34), fill=(80, 90, 20), anchor="mm")
    return out
def prop_oven():
    im, d = canvas(340, 300)
    d.rectangle(S(20, 140, 320, 290), fill=(170, 80, 50))
    d.pieslice(S(20, 10, 320, 270), 180, 360, fill=(170, 80, 50))
    for y in range(160, 290, 30):
        for x in range(20 + (y // 30 % 2) * 30, 320, 60): d.rectangle(S(x, y, x + 56, y + 26), outline=(130, 55, 35), width=3 * SS)
    d.pieslice(S(110, 150, 230, 290), 180, 360, fill=(40, 20, 15)); d.rectangle(S(110, 219, 230, 290), fill=(40, 20, 15))
    d.ellipse(S(135, 220, 205, 280), fill=(255, 150, 40)); d.ellipse(S(150, 235, 190, 275), fill=(255, 220, 90))
    return down(im)
def prop_dam():
    im, d = canvas(560, 380)
    d.rectangle(S(0, 120, 230, 380), fill=(60, 140, 200))
    for y in range(140, 380, 40): d.line(S(10, y, 220, y), fill=(120, 190, 235), width=4 * SS)
    d.polygon(S(200, 60, 320, 60, 400, 380, 160, 380), fill=(175, 175, 170))
    d.rectangle(S(190, 40, 330, 62), fill=(130, 130, 125))
    for x in (240, 280): d.rectangle(S(x, 120, x + 20, 380), fill=(150, 150, 145))
    d.polygon(S(330, 300, 560, 330, 560, 380, 330, 380), fill=(70, 150, 210))
    for i in range(5): d.line(S(340 + i * 40, 320 + i * 3, 380 + i * 40, 330 + i * 3), fill=(255, 255, 255), width=4 * SS)
    return down(im)
def prop_olive():
    im, d = canvas(300, 400)
    d.polygon(S(130, 400, 170, 400, 165, 220, 135, 220), fill=(110, 80, 55))
    for cx_, cy_, r in ((150, 150, 110), (80, 190, 70), (220, 190, 70), (150, 80, 70)):
        d.ellipse(S(cx_ - r, cy_ - r, cx_ + r, cy_ + r), fill=(120, 150, 90))
    rnd = random.Random(6)
    for _ in range(26):
        x, y = rnd.uniform(40, 260), rnd.uniform(40, 240)
        d.ellipse(S(x, y, x + 14, y + 18), fill=(50, 45, 40))
    return down(im)
def prop_sun():
    im, d = canvas(520, 520)
    c = 260
    for a in range(0, 360, 20):
        r = math.radians(a)
        d.polygon(S(c + 170 * math.cos(r - 0.12), c + 170 * math.sin(r - 0.12), c + 250 * math.cos(r), c + 250 * math.sin(r),
                    c + 170 * math.cos(r + 0.12), c + 170 * math.sin(r + 0.12)), fill=(255, 170, 40))
    d.ellipse(S(c - 180, c - 180, c + 180, c + 180), fill=(255, 210, 60))
    d.ellipse(S(c - 150, c - 150, c + 150, c + 150), fill=(255, 225, 90))
    for ex in (c - 60, c + 60): d.ellipse(S(ex - 14, c - 50, ex + 14, c - 10), fill=INK)
    d.arc(S(c - 70, c - 20, c + 70, c + 80), 20, 160, fill=INK, width=8 * SS)
    return down(im)

def prop_molokhia():
    im, d = canvas(460, 320)
    d.ellipse(S(10, 170, 450, 310), fill=(200, 205, 215))  # plate
    d.ellipse(S(30, 180, 430, 295), fill=(235, 238, 244))
    d.chord(S(60, 60, 300, 290), 0, 180, fill=(250, 250, 250))  # bowl
    d.ellipse(S(60, 120, 300, 200), fill=(70, 120, 35))  # green soup
    d.ellipse(S(85, 135, 275, 185), fill=(95, 150, 45))
    rnd = random.Random(11)
    for _ in range(30):
        x, y = rnd.uniform(100, 250), rnd.uniform(140, 175)
        d.ellipse(S(x, y, x + 8, y + 5), fill=(60, 105, 30))
    d.arc(S(60, 120, 300, 200), 0, 180, fill=(220, 222, 228), width=5 * SS)
    # chicken drumstick
    d.ellipse(S(300, 150, 420, 240), fill=(196, 120, 50)); d.ellipse(S(315, 160, 400, 220), fill=(220, 150, 70))
    d.line(S(310, 200, 260, 250), fill=(245, 238, 225), width=16 * SS)
    d.ellipse(S(245, 238, 272, 262), fill=(245, 238, 225))
    for i in range(3):
        d.arc(S(140 + i * 30, 40, 170 + i * 30, 110), 200, 340, fill=(255, 255, 255), width=4 * SS)
    return down(im)
def prop_greens():
    im, d = canvas(220, 280)
    d.rectangle(S(100, 170, 120, 270), fill=(80, 130, 50))
    for cx_, cy_ in ((110, 70), (60, 110), (160, 110), (85, 150), (140, 150), (110, 120)):
        d.ellipse(S(cx_ - 48, cy_ - 34, cx_ + 48, cy_ + 34), fill=(60, 140, 50), outline=(40, 105, 35), width=3 * SS)
        d.line(S(cx_ - 30, cy_, cx_ + 30, cy_), fill=(120, 190, 90), width=3 * SS)
    d.rectangle(S(92, 200, 128, 220), fill=(200, 60, 50))
    return down(im)
def prop_hen():
    im, d = canvas(260, 260)
    d.line(S(110, 200, 105, 250), fill=(230, 150, 40), width=6 * SS); d.line(S(150, 200, 155, 250), fill=(230, 150, 40), width=6 * SS)
    d.ellipse(S(40, 80, 220, 220), fill=(250, 248, 240), outline=(210, 205, 195), width=3 * SS)  # body
    d.polygon(S(40, 120, 10, 70, 30, 150), fill=(245, 242, 232))  # tail
    d.ellipse(S(160, 40, 240, 120), fill=(250, 248, 240))  # head
    d.polygon(S(180, 45, 190, 20, 200, 40, 212, 22, 220, 48), fill=(220, 40, 40))  # comb
    d.polygon(S(236, 75, 258, 85, 236, 92), fill=(240, 170, 40))  # beak
    d.ellipse(S(222, 92, 236, 112), fill=(220, 40, 40))  # wattle
    d.ellipse(S(208, 65, 220, 77), fill=INK)
    d.arc(S(80, 110, 170, 190), 200, 340, fill=(210, 205, 195), width=5 * SS)  # wing
    return down(im)

def prop_mahshi():
    im, d = canvas(480, 320)
    d.rounded_rectangle(S(10, 120, 470, 310), radius=30 * SS, fill=(150, 152, 160))  # tray
    d.rounded_rectangle(S(28, 132, 452, 292), radius=24 * SS, fill=(190, 80, 40))  # tomato sauce
    rnd = random.Random(21)
    for row in range(3):  # rolled vine leaves
        for i in range(6):
            x, y = 50 + i * 36 + (row % 2) * 14, 150 + row * 42
            d.rounded_rectangle(S(x, y, x + 32, y + 36), radius=12 * SS, fill=(85, 110, 45), outline=(60, 85, 30), width=2 * SS)
            d.line(S(x + 6, y + 18, x + 26, y + 18), fill=(120, 145, 70), width=2 * SS)
    for x, c in ((300, (95, 150, 60)), (360, (95, 150, 60))):  # zucchini
        d.ellipse(S(x, 150, x + 52, 270), fill=c, outline=(60, 110, 40), width=3 * SS)
        d.ellipse(S(x + 10, 150, x + 42, 172), fill=(245, 240, 220))
    d.ellipse(S(405, 165, 455, 230), fill=(80, 160, 70))  # pepper
    d.ellipse(S(405, 220, 455, 280), fill=(220, 60, 40))
    for i in range(3):
        d.arc(S(150 + i * 50, 40, 185 + i * 50, 120), 200, 340, fill=(255, 255, 255), width=4 * SS)
    return down(im)
def prop_vine():
    im, d = canvas(240, 240)
    pts = []
    for k in range(10):
        a = math.radians(-90 + k * 36); r = 105 if k % 2 == 0 else 60
        pts += [120 + r * math.cos(a), 130 + r * math.sin(a)]
    d.polygon(S(*pts), fill=(90, 140, 55), outline=(60, 100, 35))
    for k in range(0, 10, 2):
        a = math.radians(-90 + k * 36)
        d.line(S(120, 130, 120 + 90 * math.cos(a), 130 + 90 * math.sin(a)), fill=(140, 185, 95), width=3 * SS)
    d.line(S(120, 130, 120, 235), fill=(90, 70, 40), width=5 * SS)
    return down(im)
def prop_zucchini():
    im, d = canvas(300, 160)
    d.ellipse(S(20, 30, 280, 130), fill=(70, 130, 50), outline=(45, 95, 35), width=3 * SS)
    for y in (60, 80, 100): d.line(S(50, y, 250, y), fill=(110, 170, 80), width=3 * SS)
    d.rectangle(S(265, 65, 292, 95), fill=(150, 170, 90))
    return down(im)
def prop_moon():
    im, d = canvas(480, 480)
    c = 240
    d.ellipse(S(c - 210, c - 210, c + 210, c + 210), fill=(225, 225, 215))
    for x, y, r in ((170, 150, 40), (310, 200, 55), (200, 320, 35), (320, 340, 25), (120, 250, 22)):
        d.ellipse(S(x - r, y - r, x + r, y + r), fill=(195, 195, 185))
    d.line(S(240, 60, 240, 4), fill=(90, 90, 90), width=6 * SS)
    d.polygon(S(240, 4, 300, 18, 240, 32), fill=(200, 40, 30))
    return down(im)

def prop_hawawshi():
    im, d = canvas(480, 320)
    d.ellipse(S(10, 190, 470, 310), fill=(200, 205, 215))  # plate
    d.ellipse(S(30, 200, 450, 295), fill=(235, 238, 244))
    rnd = random.Random(31)
    for x0 in (50, 250):  # two halves of a baladi loaf, crisp and stuffed
        d.pieslice(S(x0, 110, x0 + 180, 330), 180, 360, fill=(196, 120, 50))
        d.pieslice(S(x0 + 10, 120, x0 + 170, 320), 180, 360, fill=(214, 140, 64))
        d.rectangle(S(x0, 212, x0 + 180, 226), fill=(150, 80, 40))  # meat layer
        for _ in range(14):
            x, y = rnd.uniform(x0 + 12, x0 + 165), rnd.uniform(210, 224)
            d.ellipse(S(x, y, x + 10, y + 7), fill=(110, 55, 30))
        for _ in range(4):
            x = rnd.uniform(x0 + 20, x0 + 150)
            d.ellipse(S(x, 213, x + 14, 221), fill=(90, 160, 70))  # pepper bits
        for _ in range(12):
            x, y = rnd.uniform(x0 + 30, x0 + 150), rnd.uniform(140, 205)
            d.ellipse(S(x, y, x + 6, y + 4), fill=(160, 95, 40))
        d.line(S(x0 + 4, 226, x0 + 176, 226), fill=(170, 100, 45), width=6 * SS)
    for i in range(3):
        d.arc(S(150 + i * 60, 30, 185 + i * 60, 110), 200, 340, fill=(255, 255, 255), width=4 * SS)
    return down(im)
def prop_cow():
    im, d = canvas(320, 260)
    for x in (80, 115, 205, 240): d.rectangle(S(x, 170, x + 22, 250), fill=(245, 242, 235))
    for x in (80, 115, 205, 240): d.rectangle(S(x, 238, x + 22, 252), fill=(60, 50, 45))
    d.rounded_rectangle(S(60, 80, 270, 195), radius=50 * SS, fill=(250, 248, 242), outline=(200, 195, 185), width=3 * SS)
    for x, y, r in ((120, 110, 26), (200, 150, 30), (230, 100, 18)): d.ellipse(S(x - r, y - r, x + r, y + r), fill=(60, 50, 45))
    d.line(S(62, 110, 30, 170), fill=(200, 195, 185), width=6 * SS); d.ellipse(S(20, 160, 40, 185), fill=(60, 50, 45))
    d.ellipse(S(240, 40, 320, 130), fill=(250, 248, 242), outline=(200, 195, 185), width=3 * SS)  # head
    d.ellipse(S(255, 95, 318, 135), fill=(240, 170, 170))  # muzzle
    for x in (272, 298): d.ellipse(S(x - 4, 108, x + 4, 116), fill=(140, 80, 80))
    d.ellipse(S(260, 62, 272, 76), fill=INK); d.ellipse(S(290, 62, 302, 76), fill=INK)
    d.polygon(S(250, 48, 238, 20, 262, 42), fill=(230, 210, 160)); d.polygon(S(310, 48, 322, 20, 298, 42), fill=(230, 210, 160))
    return down(im)

def prop_tea():
    im, d = canvas(300, 380)
    d.ellipse(S(20, 300, 280, 370), fill=(200, 205, 215))  # saucer
    d.ellipse(S(40, 308, 260, 358), fill=(235, 238, 244))
    d.polygon(S(70, 90, 230, 90, 205, 335, 95, 335), fill=(225, 238, 245))  # glass
    d.polygon(S(78, 135, 222, 135, 205, 330, 95, 330), fill=(165, 55, 25))  # tea
    d.polygon(S(85, 140, 120, 140, 110, 320, 100, 320), fill=(200, 90, 45))
    d.line(S(70, 90, 230, 90), fill=(250, 252, 255), width=6 * SS)
    for cx_, cy_ in ((140, 95), (175, 80), (115, 75)):  # mint leaves on top
        d.ellipse(S(cx_ - 26, cy_ - 15, cx_ + 26, cy_ + 15), fill=(60, 160, 70), outline=(35, 115, 45), width=3 * SS)
        d.line(S(cx_ - 18, cy_, cx_ + 18, cy_), fill=(140, 210, 130), width=3 * SS)
    d.line(S(190, 335, 240, 20), fill=(190, 195, 205), width=7 * SS)  # spoon
    for i in range(3):
        d.arc(S(95 + i * 40, -10, 130 + i * 40, 60), 200, 340, fill=(255, 255, 255), width=4 * SS)
    return down(im)
def prop_mint():
    im, d = canvas(220, 280)
    d.line(S(110, 270, 110, 40), fill=(70, 120, 50), width=8 * SS)
    for y, side in ((60, 0), (100, 1), (140, 0), (180, 1), (220, 0)):
        x = 110 + (40 if side else -40)
        d.ellipse(S(x - 42, y - 22, x + 42, y + 22), fill=(60, 165, 75), outline=(35, 120, 45), width=3 * SS)
        d.line(S(x - 30, y, x + 30, y), fill=(140, 215, 140), width=3 * SS)
    d.ellipse(S(85, 20, 135, 60), fill=(80, 185, 90))
    return down(im)
def prop_teabox():
    im, d = canvas(220, 260)
    d.rounded_rectangle(S(25, 40, 195, 250), radius=12 * SS, fill=(200, 40, 40))
    d.rectangle(S(25, 40, 195, 80), fill=(240, 200, 60))
    d.ellipse(S(65, 120, 155, 210), fill=(250, 245, 230))
    d.ellipse(S(90, 140, 130, 190), fill=(60, 150, 60))
    out = down(im); ImageDraw.Draw(out).text((110, 60), shape("شاي"), font=font(34), fill=(150, 30, 30), anchor="mm")
    return out
def prop_teabush():
    im, d = canvas(380, 340)
    d.polygon(S(10, 330, 190, 40, 370, 330), fill=(150, 120, 80))  # mountain
    d.polygon(S(150, 105, 190, 40, 230, 105, 205, 95, 190, 115, 172, 95), fill=(250, 250, 245))
    rnd = random.Random(41)
    for row in range(4):  # rows of tea bushes up the slope
        y = 300 - row * 50
        for k in range(5 - row):
            x = 190 - (4 - row) * 34 + k * 68 + rnd.uniform(-6, 6)
            d.ellipse(S(x - 30, y - 18, x + 30, y + 18), fill=(50, 140, 60), outline=(30, 100, 40), width=2 * SS)
    return down(im)
def prop_cane():
    im, d = canvas(300, 400)
    for i, x in enumerate((60, 110, 160, 210, 250)):
        top = 40 + (i % 2) * 30
        d.rectangle(S(x, top, x + 22, 395), fill=(170, 150, 70))
        for y in range(top + 50, 395, 60): d.rectangle(S(x - 2, y, x + 24, y + 7), fill=(120, 100, 45))
        d.polygon(S(x + 11, top, x - 40, top - 30, x + 11, top + 15), fill=(80, 150, 60))
        d.polygon(S(x + 11, top + 5, x + 60, top - 25, x + 11, top + 20), fill=(70, 135, 55))
    return down(im)

PROPS = dict(sandwich=prop_sandwich, bread=prop_bread, oil=prop_oil, oven=prop_oven, dam=prop_dam,
             olive=prop_olive, olive2=prop_olive, sun=prop_sun,
             beans=lambda: prop_sack("فول", (170, 120, 70)), flour=lambda: prop_sack("دقيق", (245, 240, 230)),
             koshari=prop_koshari, rice=prop_rice, lentil=prop_lentil, pasta=prop_pasta, tomato=prop_tomato,
             garlic=prop_garlic, onion=prop_onion, stove=prop_stove, cylinder=prop_cylinder, sign=prop_sign,
             water=prop_water, plane=prop_plane, mill=prop_mill,
             sack=lambda: prop_sack("سماد", (210, 200, 175)),
             molokhia=prop_molokhia, greens=prop_greens, hen=prop_hen, hen2=prop_hen,
             mahshi=prop_mahshi, vine=prop_vine, zucchini=prop_zucchini, moon=prop_moon,
             hawawshi=prop_hawawshi, cow=prop_cow,
             tea=prop_tea, mint=prop_mint, teabox=prop_teabox, teabush=prop_teabush, cane=prop_cane,
             sugar=lambda: prop_sack("سكر", (245, 245, 240)))
_prop = {}
def prop(name):
    if name not in _prop: _prop[name] = PROPS[name]()
    return _prop[name]

# ---------- backgrounds ----------
def vgrad(d, box, top, bot):
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        t = (y - y0) / max(1, y1 - y0)
        d.line((x0, y, x1, y), fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))

def bg_kitchen():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, H), (242, 214, 170), (222, 186, 140))
    for y in range(820, 1180, 60):  # tiled backsplash
        for x in range((y // 60 % 2) * 30 - 60, W, 120):
            d.rectangle((x, y, x + 114, y + 54), fill=(236, 240, 236), outline=(205, 210, 205))
    # window with green wooden shutters
    d.rectangle((300, 260, 780, 760), fill=(180, 140, 100))
    vgrad(d, (330, 290, 750, 730), (130, 195, 240), (210, 235, 250))
    d.rectangle((536, 290, 544, 730), fill=(180, 140, 100)); d.rectangle((330, 506, 750, 514), fill=(180, 140, 100))
    for sx in (190, 790):
        d.rectangle((sx, 250, sx + 100, 770), fill=(46, 120, 90))
        for y in range(270, 760, 26): d.line((sx + 8, y, sx + 92, y + 8), fill=(30, 92, 68), width=5)
    d.rectangle((280, 760, 800, 790), fill=(200, 160, 120))
    # plant on sill
    d.rectangle((640, 700, 700, 762), fill=(190, 90, 50))
    for a in (-30, 0, 30): d.ellipse((650 + a, 640, 690 + a, 710), fill=(60, 150, 70))
    # shelf with jars
    d.rectangle((40, 560, 220, 576), fill=(140, 95, 60))
    for i, c in enumerate([(220, 60, 40), (240, 200, 90), (150, 95, 55)]):
        d.rounded_rectangle((52 + i * 58, 470, 100 + i * 58, 560), radius=10, fill=c)
        d.rectangle((56 + i * 58, 462, 96 + i * 58, 476), fill=(90, 90, 90))
    return im

def kitchen_table_front(img):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 1240, W, 1270), fill=(235, 232, 224))      # counter top
    d.rectangle((0, 1270, W, H), fill=(165, 110, 70))          # cabinet
    for x in range(0, W, 270):
        d.rounded_rectangle((x + 20, 1300, x + 250, 1880), radius=12, outline=(135, 88, 55), width=6)
        d.rounded_rectangle((x + 125, 1330, x + 145, 1400), radius=6, fill=(230, 200, 120))

def bg_field():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, 900), (110, 180, 240), (200, 230, 250))
    d.ellipse((780, 140, 920, 280), fill=(255, 230, 120))
    for x, h in ((80, 320), (930, 380), (200, 260)):   # palms
        d.line((x, 900, x + 20, 900 - h), fill=(120, 85, 50), width=18)
        for a in range(0, 360, 50):
            r = math.radians(a)
            d.line((x + 20, 900 - h, x + 20 + 110 * math.cos(r), 900 - h + 55 * math.sin(r) + 30), fill=(40, 130, 60), width=16)
    d.rectangle((420, 790, 540, 900), fill=(235, 220, 190)); d.rectangle((560, 820, 650, 900), fill=(220, 200, 170))
    vgrad(d, (0, 900, W, H), (90, 170, 80), (60, 140, 60))
    for i in range(14):  # paddy rows with water glints
        y = 920 + int(i ** 1.45 * 14)
        d.line((0, y, W, y), fill=(70, 140, 170), width=3 + i // 3)
    return im

def bg_airport():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, 1050), (90, 160, 235), (200, 228, 250))
    for cx, cy in ((200, 300), (760, 420), (480, 180)):
        for dx in (-70, 0, 70): d.ellipse((cx + dx - 70, cy - 40, cx + dx + 70, cy + 40), fill=(255, 255, 255))
    vgrad(d, (0, 1050, W, H), (215, 195, 150), (195, 170, 125))
    d.polygon((380, 1050, 700, 1050, 1080, H, 0, H), fill=(70, 72, 78))
    for i in range(8):
        y0 = 1080 + int(i ** 1.5 * 30); y1 = y0 + 20 + i * 8
        d.polygon((535, y0, 545, y0, 547 + i * 2, y1, 533 - i * 2, y1), fill=(240, 240, 240))
    d.rectangle((40, 940, 330, 1050), fill=(225, 225, 230)); d.rectangle((40, 920, 330, 945), fill=(30, 130, 80))
    d.rectangle((250, 780, 290, 940), fill=(210, 210, 215)); d.rectangle((225, 750, 315, 800), fill=(80, 150, 200))
    return im

def bg_wheat():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, 950), (120, 185, 240), (230, 238, 240))
    d.ellipse((120, 160, 250, 290), fill=(255, 225, 110))
    vgrad(d, (0, 950, W, H), (230, 190, 90), (205, 155, 60))
    rnd = random.Random(7)
    for _ in range(420):
        x = rnd.uniform(0, W); y = rnd.uniform(960, H); s = 0.5 + (y - 950) / 900
        d.line((x, y, x + rnd.uniform(-6, 6), y - 40 * s), fill=(185, 135, 45), width=max(2, int(3 * s)))
        d.ellipse((x - 5 * s, y - 52 * s, x + 5 * s, y - 32 * s), fill=(240, 200, 100))
    return im

def bg_reveal():
    im = Image.new("RGBA", (W, H), (25, 18, 12)); d = ImageDraw.Draw(im)
    for r in range(900, 0, -12):
        t = r / 900
        d.ellipse((540 - r, 860 - r, 540 + r, 860 + r), fill=(int(120 - 90 * t), int(70 - 50 * t), int(20 - 10 * t)))
    for a in range(0, 360, 15):
        r = math.radians(a)
        d.polygon((540, 860, 540 + 1400 * math.cos(r), 860 + 1400 * math.sin(r),
                   540 + 1400 * math.cos(r + 0.1), 860 + 1400 * math.sin(r + 0.1)), fill=(70, 45, 18))
    return im.filter(ImageFilter.GaussianBlur(3))

def bg_brand():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, H), (24, 110, 70), (12, 60, 40))
    rnd = random.Random(2)
    for _ in range(60):
        x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(10, 40)
        d.ellipse((x - r, y - r, x + r, y + r), outline=(40, 140, 95), width=4)
    return im

def bg_street():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, H), (232, 204, 160), (214, 182, 138))
    for row in range(4):
        y = 120 + row * 430
        for x in (90, 640):
            d.rectangle((x, y, x + 350, y + 280), fill=(80, 120, 140)); d.rectangle((x + 172, y, x + 178, y + 280), fill=(200, 170, 130))
            d.rectangle((x - 30, y + 280, x + 380, y + 300), fill=(200, 170, 130))
            for bx in range(x - 20, x + 380, 30): d.line((bx, y + 200, bx, y + 280), fill=(40, 40, 40), width=6)
            d.line((x - 30, y + 200, x + 380, y + 200), fill=(40, 40, 40), width=8)
        d.rectangle((420, y + 60, 520, y + 130), fill=(235, 235, 235))  # AC unit
    return im

def bg_desert():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, 950), (120, 190, 240), (240, 225, 200))
    d.ellipse((820, 150, 960, 290), fill=(255, 230, 120))
    vgrad(d, (0, 950, W, H), (236, 200, 140), (215, 170, 110))
    for cx_, cy_, rx in ((200, 980, 420), (850, 1000, 380), (500, 1150, 600)):
        d.ellipse((cx_ - rx, cy_ - 90, cx_ + rx, cy_ + 120), fill=(228, 188, 128))
    for x, h in ((90, 300), (980, 260)):
        d.line((x, 980, x + 15, 980 - h), fill=(120, 85, 50), width=16)
        for a in range(0, 360, 50):
            r = math.radians(a)
            d.line((x + 15, 980 - h, x + 15 + 100 * math.cos(r), 980 - h + 50 * math.sin(r) + 30), fill=(40, 130, 60), width=14)
    return im
def bg_space():
    im = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(im)
    vgrad(d, (0, 0, W, H), (12, 14, 40), (30, 20, 70))
    rnd = random.Random(8)
    for _ in range(220):
        x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.choice((1, 1, 2, 3))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255))
    d.ellipse((-300, 1480, 900, 2600), fill=(50, 110, 190))
    for cx_, cy_, rx, ry in ((150, 1600, 180, 70), (520, 1700, 140, 60), (300, 1820, 200, 70)):
        d.ellipse((cx_ - rx, cy_ - ry, cx_ + rx, cy_ + ry), fill=(70, 150, 80))
    return im

BGS = dict(desert=bg_desert, space=bg_space, kitchen=bg_kitchen, field=bg_field, airport=bg_airport, wheat=bg_wheat, reveal=bg_reveal,
           brand=bg_brand, street=bg_street)
_bg = {}
def bg(name):
    if name not in _bg: _bg[name] = BGS[name]()
    return _bg[name]

# ---------- audio-driven timing ----------
def read_wav(p):
    with wave.open(p) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768

timeline, t0, total_add = [], 0.0, 0
for s in SCENES:
    v = read_wav(f"vo/{s['id']}.wav")
    dur = len(v) / 44100 + PAD + (0.9 if s["id"] == "comments" else 0)
    hop = 44100 // FPS
    env = np.array([np.sqrt(np.mean(v[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(v) else 0
                    for i in range(int(dur * FPS) + 2)])
    timeline.append(dict(s=s, start=t0, dur=dur, vdur=len(v) / 44100, env=env / (env.max() + 1e-6),
                         before=total_add))
    total_add += s.get("add", 0)
    t0 += dur
TOTAL = t0

# ---------- frame composer ----------
COMMENTS = getattr(_script, "COMMENTS", ["ملوخية!!", "محشي بقى"])

def counter_value(sc, lt):
    s = sc["s"]
    if "add" not in s: return sc["before"]
    t_add = s["add_at"] * sc["vdur"]
    k = min(max((lt - t_add) / 0.7, 0), 1)
    k = 1 - (1 - k) ** 3
    return int(sc["before"] + s["add"] * k)

def frame(sc, fi):
    s, lt = sc["s"], fi / FPS
    img = bg(s["bg"]).copy()
    talk = sc["env"][min(fi, len(sc["env"]) - 1)]
    mouth = 0 if talk < 0.18 else (1 if talk < 0.5 else 2)
    blink = (fi % 97) < 3
    bob = math.sin(lt * 5.5) * 6
    kind = s["bg"]

    expr = "normal"
    if "add" in s and 0 < lt - s["add_at"] * sc["vdur"] < 1.1: expr = "shock"
    if s["id"] == "sauce" and lt > 0.62 * sc["vdur"]: expr = "cry"
    if s["id"] == "reveal" and lt > 0.2 * sc["vdur"]: expr = "shock"
    if s["id"] == "hook" and lt > 0.6 * sc["vdur"]: expr = "smug"
    if s["id"] == "comments": expr = "smug"
    if expr != "normal": blink = False
    def place_char(x, y, k):
        if s["pose"] is None: return
        paste_c(img, character(s["pose"], mouth, blink, expr), x, y + bob, k)

    if kind == "kitchen":
        place_char(540, 1000, 1.0)
        kitchen_table_front(img)
        items = s["props"]
        n = len(items)
        xs = [540] if n == 1 else list(np.linspace(190, 890, n))
        for (name, at, label), x in zip(items, xs):
            k = ease_back((lt - at * sc["vdur"]) / 0.35)
            if k <= 0: continue
            im = prop(name)
            yb = 1250
            kk = k * (1.25 if name in ("koshari", "sandwich") else 1.0) * (0.85 if n > 3 else 1)
            paste_c(img, im, x, yb - im.height * kk / 2 + 10, kk)
            if label: labelled(img, label, x, yb - im.height * kk - 40, k)
    elif kind in ("field", "wheat", "desert"):
        place_char(270, 1180, 0.85)
        for i, (name, at, label) in enumerate(s["props"]):
            k = ease_back((lt - at * sc["vdur"]) / 0.35)
            if k <= 0: continue
            im = prop(name)
            x = 760 if len(s["props"]) == 1 else 650 + i * 260
            yb = 1330 if kind == "field" else 1300
            kk = k * (1.25 if name in ("mill",) else 1.0)
            paste_c(img, im, x, yb - im.height * kk / 2, kk)
            if label: labelled(img, label, x, yb - im.height * kk - 40, k)
    elif kind == "airport":
        p = lt / sc["dur"]
        x = -300 + p * 1700; y = 700 - p * 380
        paste_c(img, prop("plane"), x, y, 1.1)
        labelled(img, "كندا ✈", x - 40, y - 140, 1) if False else labelled(img, "كندا", x - 40, y - 150, 1)
        place_char(260, 1300, 0.85)
    elif kind == "reveal":
        place_char(540, 1420, 0.85)
        k = ease_back((lt - 0.55 * sc["vdur"]) / 0.4)
        if k > 0: paste_c(img, prop(s["props"][0][0]), 540, 1720, 1.3 * k)
    elif kind == "space":
        place_char(300, 1380, 0.8)
        for (name, at, label) in s["props"]:
            k = ease_back((lt - at * sc["vdur"]) / 0.5)
            if k <= 0: continue
            pulse = 1 + 0.03 * math.sin(lt * 4)
            paste_c(img, prop(name), 680, 760, 1.15 * k * pulse)
            if label: labelled(img, label, 680, 440, k)
    elif kind == "brand":
        k = ease_back(lt / 0.5)
        logo = brand_card()
        paste_c(img, logo, 540, 820, k)
    elif kind == "street":
        place_char(540, 1380, 0.55)
        rnd = random.Random(11)
        for i, c in enumerate(COMMENTS):
            at = 0.3 + i * 0.42
            k = ease_back((lt - at) / 0.3)
            if k <= 0: continue
            b = comment_bubble(c)
            x = 300 if i % 2 == 0 else 780
            y = 300 + i * 150
            paste_c(img, b, x, y, k)

    if "big" in s:
        txt, at = s["big"]
        k2 = ease_back((lt - at * sc["vdur"]) / 0.45)
        if k2 > 0:
            yb = 560 if kind == "reveal" else 300
            paste_c(img, caption_img(f"*{txt}*", size=150, stroke=14), 540, yb, k2)
            paste_c(img, caption_img("جنيه", size=80), 540, yb + 160, k2)
    # top HUD: running account + step label
    if s["id"] not in ("hook", "focus", "cta", "comments"):
        val = counter_value(sc, lt)
        hot = "add" in s and 0 < lt - s["add_at"] * sc["vdur"] < 0.9
        p = pill(f"الحساب:  {ar_num(val)} جنيه", size=46,
                 bg=(255, 206, 46, 245) if hot else (30, 24, 18, 235),
                 fg=(30, 20, 10) if hot else (255, 214, 70), border=(255, 206, 46))
        paste_c(img, p, 540, 150, 1.08 if hot else 1.0)
        if s.get("step"):
            paste_c(img, pill(s["step"], size=34, bg=(255, 255, 255, 240), fg=(30, 24, 18)), 540, 240)
        if hot:  # +amount popup
            u = (lt - s["add_at"] * sc["vdur"]) / 0.9
            pop = caption_img(f"*+{ar_num(s['add'])}*", size=78, hi=(120, 255, 120))
            paste_c(img, pop, 540, 340 - u * 60, 1.0, alpha=1 - max(0, u - 0.6) / 0.4)

    # captions (chunks spread across voice duration by length)
    caps = s["caps"]
    lens = np.array([len(c) for c in caps], float)
    bounds = np.concatenate([[0], np.cumsum(lens) / lens.sum()]) * sc["vdur"]
    ci = min(int(np.searchsorted(bounds, lt, side="right") - 1), len(caps) - 1)
    ci = max(ci, 0)
    k = ease_back((lt - bounds[ci]) / 0.18)
    cy = {"kitchen": 1520, "space": 1800, "reveal": 880, "brand": 1350, "street": 1720}.get(kind, 1560)
    paste_c(img, caption_img(caps[ci]), 540, cy, 0.85 + 0.15 * k)
    if expr == "shock":
        t_s = (lt - s["add_at"] * sc["vdur"]) if "add" in s else (lt - 0.2 * sc["vdur"])
        z = 1 + 0.10 * math.exp(-max(t_s, 0) * 3)
        sh = 10 * math.exp(-max(t_s, 0) * 5)
        ox, oy = math.sin(lt * 70) * sh, math.cos(lt * 55) * sh
        w2, h2 = W / z, H / z
        x0 = (W - w2) / 2 + ox; y0 = (H - h2) / 2.6 + oy
        img = img.crop((int(x0), int(y0), int(x0 + w2), int(y0 + h2))).resize((W, H), Image.BILINEAR)
    return img.convert("RGB")

def labelled(img, text, x, y, k):
    if k <= 0: return
    p = pill(text, size=40, bg=(255, 255, 255, 250), fg=(25, 20, 15))
    paste_c(img, p, x, y, k)
    if k < 0.6: return
    d = ImageDraw.Draw(img)
    d.polygon((x - 16, y + 38, x + 16, y + 38, x, y + 62), fill=(230, 60, 45))

_brand = None
def brand_card():
    global _brand
    if _brand: return _brand
    im = Image.new("RGBA", (960, 760), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 959, 759), radius=60, fill=(250, 246, 236))
    d.rounded_rectangle((0, 0, 959, 140), radius=60, fill=(255, 206, 46)); d.rectangle((0, 80, 959, 140), fill=(255, 206, 46))
    d.text((480, 72), shape("جملة من طنطا لكل مصر"), font=font(56), fill=(30, 20, 10), anchor="mm")
    d.text((480, 300), "FoodProductsCompany", font=font(84), fill=(20, 100, 62), anchor="mm")
    d.text((480, 430), shape("رز • عدس • مكرونة • زيت • بقوليات"), font=font(46, "Bold"), fill=(60, 50, 40), anchor="mm")
    d.rounded_rectangle((180, 540, 780, 660), radius=60, fill=(20, 100, 62))
    d.text((480, 598), shape("توصيل بعربياتنا"), font=font(54), fill=(255, 255, 255), anchor="mm")
    _brand = im; return im

_cb = {}
def comment_bubble(text):
    if text in _cb: return _cb[text]
    f = font(40, "Bold"); s = shape(text); w = int(f.getlength(s)) + 130
    im = Image.new("RGBA", (w, 96), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, 95), radius=48, fill=(255, 255, 255, 245), outline=(210, 210, 210), width=3)
    d.ellipse((w - 82, 20, w - 26, 76), fill=(200, 205, 212))
    d.text((w - 100, 50), s, font=f, fill=(40, 40, 40), anchor="rm")
    _cb[text] = im; return im

# ---------- render ----------
def render_scene(sc, idx):
    n = int(round(sc["dur"] * FPS))
    tmp, out = f"{OUT}/{idx:02d}_{sc['s']['id']}.tmp.mp4", f"{OUT}/{idx:02d}_{sc['s']['id']}.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-pix_fmt", "yuv420p", "-r", str(FPS), tmp], stdin=subprocess.PIPE)
    for fi in range(n):
        p.stdin.write(frame(sc, fi).tobytes())
    p.stdin.close()
    if p.wait() == 0: os.replace(tmp, out)
    return out, n / FPS

if __name__ == "__main__":
    if ONLY and ONLY[0] == "stills":
        for spec in ONLY[1:]:
            sid, t = spec.split(":")
            sc = next(x for x in timeline if x["s"]["id"] == sid)
            frame(sc, int(float(t) * sc["vdur"] * FPS)).save(f"still_{sid}_{t}.jpg", quality=88)
        sys.exit()
    with open("timeline.txt", "w") as f:
        for sc in timeline: f.write(f"{sc['s']['id']} {sc['start']:.3f} {sc['dur']:.3f}\n")
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(render_scene, timeline, range(len(timeline))))
    print(res, TOTAL)
