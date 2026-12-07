# Export sprites (paper-cutout cards) and a per-frame timeline for the 3D Remotion build.
import os, sys, json, math
import numpy as np
from PIL import Image, ImageFilter, ImageChops
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as B

R3D = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "r3d")
OUT = os.path.join(R3D, "public")
TLP = os.path.join(R3D, "src", "timeline.json")
import shutil; shutil.rmtree(f"{OUT}/sprites", ignore_errors=True); os.makedirs(f"{OUT}/sprites", exist_ok=True)

def paper(im, margin=14, edge=3):
    """White paper margin + thin warm-grey cut edge around the alpha shape (diorama look)."""
    pad = margin + edge + 6
    base = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    base.alpha_composite(im, (pad, pad))
    a = base.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    m1 = a.filter(ImageFilter.MaxFilter(2 * margin + 1)).filter(ImageFilter.GaussianBlur(1.2))
    m2 = m1.filter(ImageFilter.MaxFilter(2 * edge + 1))
    out = Image.new("RGBA", base.size, (0, 0, 0, 0))
    out.paste(Image.new("RGBA", base.size, (170, 155, 140, 255)), (0, 0), m2)
    out.paste(Image.new("RGBA", base.size, (252, 250, 245, 255)), (0, 0), m1)
    out.alpha_composite(base)
    return out

def save_sprite(name, im):
    p = paper(im)
    p.save(f"{OUT}/sprites/{name}.png")
    return [p.width, p.height]

sizes = {}
scenes, frames = [], []
t0 = 0
for si, sc in enumerate(B.timeline):
    s = sc["s"]
    n = int(round(sc["dur"] * B.FPS))
    caps = s["caps"]
    lens = np.array([len(c) for c in caps], float)
    bounds = list(np.concatenate([[0], np.cumsum(lens) / lens.sum()]) * sc["vdur"])
    scenes.append(dict(id=s["id"], bg=s["bg"], start=t0, n=n, vdur=sc["vdur"], add=s.get("add"), add_at=s.get("add_at"),
                       step=s.get("step"), caps=caps, bounds=bounds, big=s.get("big"),
                       props=[[p[0], p[1], p[2]] for p in s["props"]], before=sc["before"]))
    for fi in range(n):
        lt = fi / B.FPS
        talk = sc["env"][min(fi, len(sc["env"]) - 1)]
        mouth = 0 if talk < 0.18 else (1 if talk < 0.5 else 2)
        blink = (fi % 97) < 3
        expr = "normal"
        if "add" in s and 0 < lt - s["add_at"] * sc["vdur"] < 1.1: expr = "shock"
        if s["id"] == "reveal" and lt > 0.2 * sc["vdur"]: expr = "shock"
        if s["id"] in ("hook", "comments"): expr = "smug" if (s["id"] == "comments" or lt > 0.6 * sc["vdur"]) else expr
        if expr != "normal": blink = False
        key = f"{s['pose']}_{mouth}_{int(blink)}_{expr}"
        if key not in sizes:
            sizes[key] = save_sprite("char_" + key, B.character(s["pose"], mouth, blink, expr))
        val = B.counter_value(sc, lt)
        hot = bool("add" in s and 0 < lt - s["add_at"] * sc["vdur"] < 0.9)
        frames.append(dict(c=key, v=B.ar_num(val), h=hot))
    t0 += n

for name in sorted({p[0] for sc in scenes for p in sc["props"]}):
    sizes["prop_" + name] = save_sprite("prop_" + name, B.prop(name))

json.dump(dict(fps=B.FPS, total=t0, scenes=scenes, frames=frames, sizes=sizes, comments=B.COMMENTS),
          open(TLP, "w"), ensure_ascii=False)
print("frames", t0, "char sprites", sum(k.startswith(("point", "raise", "shrug", "down")) for k in sizes), "props", sum(k.startswith("prop_") for k in sizes))

# label tags (white pill + red pointer) for props
from PIL import ImageDraw
labels = {}
for sc in scenes:
    for p in sc["props"]:
        if p[2] and p[2] not in labels:
            pl = B.pill(p[2], size=44, bg=(255, 255, 255, 250), fg=(25, 20, 15))
            im = Image.new("RGBA", (pl.width, pl.height + 30), (0, 0, 0, 0)); im.alpha_composite(pl, (0, 0))
            d = ImageDraw.Draw(im); cx = pl.width // 2
            d.polygon((cx - 18, pl.height - 6, cx + 18, pl.height - 6, cx, pl.height + 26), fill=(230, 60, 45))
            fn = f"lab_{len(labels)}"; im.save(f"{OUT}/sprites/{fn}.png"); labels[p[2]] = [fn, im.width, im.height]
d = json.load(open(TLP)); d["labels"] = labels
json.dump(d, open(TLP, "w"), ensure_ascii=False)
print("labels", len(labels))
