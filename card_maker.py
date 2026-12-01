"""
Premium MegaNaukri card = 3D illustration (Gemini, made once in the monthly batch, no text)
                          + text/layout drawn here (always correct spelling).

    python card_maker.py ci-015            -> content/cards/ci-015.png from content/cards/raw/ci-015.jpg
    python card_maker.py all               -> every post in career.md that has a raw image

Card text comes from the post block in content/career.md:
    hook:       *word* = orange gradient
    card_sub:   one grey line under the hook
    card_box:   title of the small checklist box (e.g. TOP 1/3 SHOULD SHOW)
    card_points: 3 points separated by |
    card_tag:   small pill top-right (RESUME, INTERVIEW...)
    card_chip:  optional red chip on the illustration ("Not read. Skipped.")
"""

import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(HERE, "assets", "fonts")
RAW_DIR = os.path.join(HERE, "content", "cards", "raw")
OUT_DIR = os.path.join(HERE, "content", "cards")

S = 2
W = H = 1080 * S
BG = (7, 9, 15)
A1, A2 = (255, 122, 26), (255, 196, 70)
WHITE = (246, 247, 250)
MUTED = (150, 156, 175)
GREEN = (52, 211, 120)
RED = (255, 77, 77)
PAD = 84 * S


def font(name, size):
    return ImageFont.truetype(os.path.join(FD, name), int(size * S))


def layer():
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def tracked(d, xy, text, fnt, fill, spacing):
    x, y = xy
    for c in text:
        d.text((x, y), c, font=fnt, fill=fill, anchor="lm")
        x += d.textlength(c, font=fnt) + spacing
    return x - xy[0] - spacing


def tracked_width(text, fnt, spacing):
    d = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    return sum(d.textlength(c, font=fnt) for c in text) + spacing * (len(text) - 1)


def shadow(img, box, r, blur=30, alpha=130, dy=18):
    l, d = layer()
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0 + dy * S, x1, y1 + dy * S], radius=r, fill=(0, 0, 0, alpha))
    img.alpha_composite(l.filter(ImageFilter.GaussianBlur(blur * S)))


def glass(img, box, r):
    x0, y0, x1, y1 = [int(v) for v in box]
    region = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(30 * S))
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=r, fill=255)
    img.paste(region, (x0, y0), mask)
    l, d = layer()
    d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=(255, 255, 255, 16), outline=(255, 255, 255, 40), width=2 * S)
    d.line([(x0 + r, y0 + 2 * S), (x1 - r, y0 + 2 * S)], fill=(255, 255, 255, 60), width=1 * S)
    img.alpha_composite(l)


def chip(img, x, y, text, color=RED):
    l, d = layer()
    f = font("Inter-Bold.otf", 22)
    w, h = d.textlength(text, font=f) + 84 * S, 52 * S
    shadow(img, (x, y, x + w, y + h), h // 2, blur=18, alpha=140, dy=12)
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=(18, 20, 30, 245), outline=color + (200,), width=2 * S)
    cx, cy = x + 30 * S, y + h // 2
    d.ellipse([cx - 14 * S, cy - 14 * S, cx + 14 * S, cy + 14 * S], fill=color + (255,))
    d.line([(cx - 6 * S, cy - 6 * S), (cx + 6 * S, cy + 6 * S)], fill=(18, 20, 30), width=4 * S)
    d.line([(cx - 6 * S, cy + 6 * S), (cx + 6 * S, cy - 6 * S)], fill=(18, 20, 30), width=4 * S)
    d.text((x + 56 * S, cy), text, font=f, fill=WHITE, anchor="lm")
    img.alpha_composite(l)


def remove_gemini_mark(im):
    """Gemini puts a small sparkle at the same spot (bottom-right) of every 1024px image.
    Paint it out with OpenCV inpainting using a fixed mask of that sparkle."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        print("[WARN] opencv not installed, watermark left as is")
        return im
    if im.size != (1024, 1024):
        im = im.resize((1024, 1024), Image.LANCZOS)
    arr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    mask = np.zeros(arr.shape[:2], np.uint8)
    wm = cv2.imread(os.path.join(HERE, "assets", "gemini_wm_mask.png"), cv2.IMREAD_GRAYSCALE)
    mask[872:872 + wm.shape[0], 872:872 + wm.shape[1]] = wm
    out = cv2.inpaint(arr, mask, 6, cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))


def background(raw_path, shift=40):
    """Gemini image -> canvas. Hides Gemini's small sparkle watermark (bottom-right)."""
    src = Image.open(raw_path).convert("RGB").resize((W, W), Image.LANCZOS)  # raw is already cleaned
    img = Image.new("RGBA", (W, H), BG + (255,))
    bottom = src.crop((0, W - 4, W, W)).resize((W, shift * S + 4))
    img.paste(bottom, (0, H - shift * S - 4))
    img.paste(src, (0, -shift * S))
    seam = img.crop((0, H - shift * S - 40 * S, W, H - shift * S + 40 * S)).filter(ImageFilter.GaussianBlur(20 * S))
    img.paste(seam, (0, H - shift * S - 40 * S))
    l, d = layer()
    d.ellipse([-W * 0.4, -H * 0.4, W * 0.75, H * 0.6], fill=(0, 0, 0, 90))
    img.alpha_composite(l.filter(ImageFilter.GaussianBlur(120 * S)))
    return img


def grain(img, amount=9):
    n = Image.effect_noise((W // 2, H // 2), 40).resize((W, H))
    img.alpha_composite(Image.merge("RGBA", (n, n, n, Image.new("L", (W, H), amount))))


def parse_hook(hook):
    """'Your resume ... *read.*' -> list of words, each [(text, accent)]."""
    words, cur, hot, buf = [], [], False, ""
    for ch in hook:
        if ch == "*":
            if buf:
                cur.append((buf, hot))
                buf = ""
            hot = not hot
        elif ch == " ":
            if buf:
                cur.append((buf, hot))
                buf = ""
            if cur:
                words.append(cur)
                cur = []
        else:
            buf += ch
    if buf:
        cur.append((buf, hot))
    if cur:
        words.append(cur)
    return words


def wrap(d, words, fnt, max_w):
    lines, cur = [], []
    for w in words:
        trial = " ".join("".join(p for p, _ in x) for x in cur + [w])
        if cur and d.textlength(trial, font=fnt) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def gradient_piece(img, xy, text, fnt):
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).text(xy, text, font=fnt, fill=255)
    grad = Image.linear_gradient("L").rotate(90).resize((W, H))
    col = Image.composite(Image.new("RGBA", (W, H), A2 + (255,)), Image.new("RGBA", (W, H), A1 + (255,)), grad)
    glow = Image.new("RGBA", (W, H), A1 + (0,))
    glow.putalpha(m.filter(ImageFilter.GaussianBlur(22 * S)).point(lambda a: int(a * 0.55)))
    img.alpha_composite(glow)
    col.putalpha(m)
    img.alpha_composite(col)


def header_and_hook(img, label, tag, hook, sub):
    l, d = layer()
    d.rounded_rectangle([PAD, 76 * S, PAD + 10 * S, 120 * S], radius=5 * S, fill=A1 + (255,))
    tracked(d, (PAD + 26 * S, 98 * S), label.upper(), font("Inter-Bold.otf", 22), A2, 3 * S)
    if tag:
        tf = font("Inter-Bold.otf", 18)
        tw = tracked_width(tag.upper(), tf, 3 * S)
        x1 = W - PAD
        d.rounded_rectangle([x1 - tw - 44 * S, 76 * S, x1, 120 * S], radius=22 * S, fill=(255, 255, 255, 18),
                            outline=(255, 255, 255, 50), width=2 * S)
        tracked(d, (x1 - tw - 22 * S, 98 * S), tag.upper(), tf, (225, 228, 238), 3 * S)
    words = parse_hook(hook)
    for size in (76, 70, 64, 58, 52):  # biggest size that fits in 3 lines (4 at the smallest)
        hf = font("InterDisplay-Black.otf", size)
        lines = wrap(d, words, hf, W - 2 * PAD - 30 * S)
        if len(lines) <= 3 or (size == 52 and len(lines) <= 4):
            break
    lh = int(size * 1.16 * S)
    y = 168 * S
    accents = []
    for line in lines:
        x = PAD
        for i, word in enumerate(line):
            pieces = word + ([(" ", False)] if i < len(line) - 1 else [])
            for txt, hot in pieces:
                if hot:
                    accents.append(((x, y), txt))
                else:
                    d.text((x, y), txt, font=hf, fill=WHITE)
                x += d.textlength(txt, font=hf)
        y += lh
    img.alpha_composite(l)
    for xy, txt in accents:
        gradient_piece(img, xy, txt, hf)
    if sub:  # grey line(s) under the hook, kept narrow so it never runs into the illustration
        l, d = layer()
        sf = font("Inter-Medium.otf", 26)
        sub_lines = wrap(d, [[(w, False)] for w in sub.split()], sf, 470 * S)
        sy = y + 20 * S
        for ln in sub_lines[:2]:
            d.text((PAD, sy), " ".join(p[0][0] for p in ln), font=sf, fill=MUTED)
            sy += 36 * S
        img.alpha_composite(l)
        y = sy - 16 * S
    return y


def checklist(img, title, points, top):
    x0, y0 = PAD, max(top, 620 * S)
    x1, y1 = PAD + 400 * S, y0 + 250 * S
    shadow(img, (x0, y0, x1, y1), 26 * S)
    glass(img, (x0, y0, x1, y1), 26 * S)
    l, d = layer()
    tracked(d, (x0 + 30 * S, y0 + 40 * S), title.upper(), font("Inter-Bold.otf", 17), GREEN, 2 * S)
    pf = font("Inter-SemiBold.otf", 24)
    for i, t in enumerate(points[:3]):
        while d.textlength(t, font=pf) > 300 * S and pf.size > 18 * S:
            pf = font("Inter-SemiBold.otf", pf.size / S - 1)
    for i, t in enumerate(points[:3]):
        cy = y0 + (100 + i * 52) * S
        d.ellipse([x0 + 30 * S, cy - 15 * S, x0 + 60 * S, cy + 15 * S], fill=GREEN + (255,))
        d.line([(x0 + 37 * S, cy), (x0 + 43 * S, cy + 7 * S), (x0 + 54 * S, cy - 7 * S)], fill=BG, width=4 * S, joint="curve")
        d.text((x0 + 78 * S, cy), t, font=pf, fill=WHITE, anchor="lm")
    img.alpha_composite(l)


def footer(img):
    l, d = layer()
    y = H - 88 * S
    d.line([(PAD, y - 52 * S), (560 * S, y - 52 * S)], fill=(255, 255, 255, 28), width=2 * S)
    bf = font("InterDisplay-Black.otf", 38)
    d.text((PAD, y), "MEGA", font=bf, fill=WHITE, anchor="lm")
    d.text((PAD + d.textlength("MEGA", font=bf), y), "NAUKRI", font=bf, fill=(255, 122, 26), anchor="lm")  # brand colour
    txt = "SAVE  ·  SHARE  ·  MEGANAUKRI.IN"
    f = font("Inter-SemiBold.otf", 19)
    tracked(d, (W - PAD - tracked_width(txt, f, 2 * S), y), txt, f, MUTED, 2 * S)
    img.alpha_composite(l)


THEMES = {"orange": ((255, 122, 26), (255, 196, 70)), "green": ((34, 197, 94), (134, 239, 172)),
          "blue": ((59, 130, 246), (125, 211, 252))}


def make(raw_path, out_path, label, hook, sub="", tag="", box="", points=(), chip_text="", shift=40, chip_pos=None,
         theme="orange"):
    global A1, A2
    saved = (A1, A2)
    A1, A2 = THEMES.get(theme, THEMES["orange"])
    try:
        return _make(raw_path, out_path, label, hook, sub, tag, box, points, chip_text, shift, chip_pos)
    finally:
        A1, A2 = saved


def _make(raw_path, out_path, label, hook, sub, tag, box, points, chip_text, shift, chip_pos):
    img = background(raw_path, shift)
    if chip_text:
        cx, cy = chip_pos or (640, 825)
        chip(img, cx * S, cy * S, chip_text)
    bottom = header_and_hook(img, label, tag, hook, sub)
    if box and points:
        checklist(img, box, list(points), bottom + 90 * S)
    footer(img)
    grain(img)
    img.convert("RGB").resize((1080, 1080), Image.LANCZOS).save(out_path, "PNG", optimize=True)
    return out_path


def raw_path_for(pid):
    return next((os.path.join(RAW_DIR, pid + e) for e in (".jpg", ".png") if os.path.exists(os.path.join(RAW_DIR, pid + e))), None)


def card_for(post, out_path, label="Career Intelligence", theme="orange"):
    """Build one card for a post block from career.md (used by the batch AND by the 9 PM run,
    which passes the real number: 'Career Intelligence #17')."""
    raw = raw_path_for(post["id"])
    if not raw:
        return None
    f = post["fields"]
    return make(raw, out_path, label, f.get("hook", ""), f.get("card_sub", ""), f.get("card_tag", post["tag"]),
                f.get("card_box", ""), [x.strip() for x in f.get("card_points", "").split("|") if x.strip()],
                f.get("card_chip", ""), int(f.get("card_shift", 40)),
                tuple(int(v) for v in f["card_chip_pos"].split(",")) if f.get("card_chip_pos") else None, theme)


def clean_raw(pid):
    """Run once after downloading a new Gemini image: removes the sparkle watermark in place."""
    p = raw_path_for(pid)
    remove_gemini_mark(Image.open(p).convert("RGB")).save(p, quality=95)
    print(f"[CLEAN] {p}")


def build_from_bank(ids):
    """Preview cards into content/cards/ (career: no number - the 9 PM run prints the real #N itself)."""
    from night_post import CAREER_FILE, RESOURCE_FILE, parse_bank
    bank = {p["id"]: (p, "Career Intelligence", "orange") for p in parse_bank(CAREER_FILE)}
    bank.update({p["id"]: (p, "Free Resource", "green") for p in parse_bank(RESOURCE_FILE)})
    done = []
    for pid in (bank if ids == ["all"] else ids):
        post, label, theme = bank[pid]
        out = card_for(post, os.path.join(OUT_DIR, pid + ".png"), label, theme)
        if out:
            done.append(out)
            print(f"[CARD] {out}")
        else:
            print(f"[SKIP] {pid}: no raw illustration")
    return done


if __name__ == "__main__":
    if sys.argv[1:2] == ["clean"]:
        for pid in sys.argv[2:]:
            clean_raw(pid)
    else:
        build_from_bank(sys.argv[1:] or ["all"])
