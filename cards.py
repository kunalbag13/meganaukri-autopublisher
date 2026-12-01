"""
Auto text-card images for the 9 PM posts (1080x1080, dark theme).
Big hook in the middle, coloured label on top, MEGANAUKRI footer. No illustrations.

    make_card("CAREER INTELLIGENCE #15", "Your resume is not getting rejected. It is not getting READ.", "career", "out.png")

A word written in *stars* is painted in the accent colour.
"""

import os
import re

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "assets", "fonts")
W = H = 1080
PAD = 90

THEMES = {  # (accent, soft accent for the label background)
    "career": ((255, 140, 40), (58, 36, 18)),     # orange
    "resource": ((46, 204, 113), (18, 52, 34)),   # green
    "weekend": ((80, 170, 255), (18, 40, 66)),    # blue
    "poll": ((190, 120, 255), (44, 28, 66)),      # purple
    "quiz": ((255, 200, 50), (60, 50, 16)),       # yellow
    "custom": ((255, 140, 40), (58, 36, 18)),
}
BG_TOP, BG_BOTTOM = (20, 22, 30), (8, 9, 13)
WHITE, GREY = (245, 246, 250), (150, 155, 170)


def font(weight, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, f"Poppins-{weight}.ttf"), size)


def _tokens(text):
    """Words as lists of (piece, is_accent) runs. Text inside *stars* gets the accent colour,
    and punctuation stays glued to its word: '*read*.' -> [('read', True), ('.', False)]."""
    words, cur, hot = [], [], False
    buf = ""
    for ch in text:
        if ch == "*":
            if buf:
                cur.append((buf, hot))
                buf = ""
            hot = not hot
        elif ch.isspace():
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


def _word_text(word):
    return "".join(p for p, _ in word)


def _wrap(draw, words, fnt, max_w):
    lines, cur = [], []
    for w in words:
        trial = " ".join(_word_text(x) for x in cur + [w])
        if cur and draw.textlength(trial, font=fnt) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def make_card(label, hook, theme="career", path="card.png", sub=""):
    accent, soft = THEMES.get(theme, THEMES["custom"])
    img = Image.new("RGB", (W, H), BG_BOTTOM)
    d = ImageDraw.Draw(img)
    for y in range(H):  # vertical gradient
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(BG_TOP[i] * (1 - t) + BG_BOTTOM[i] * t) for i in range(3)))
    d.rectangle([0, 0, W, 12], fill=accent)  # top strip

    # label pill
    lf = font("Bold", 34)
    lw = d.textlength(label.upper(), font=lf)
    d.rounded_rectangle([PAD, 110, PAD + lw + 56, 110 + 66], radius=33, fill=soft, outline=accent, width=3)
    d.text((PAD + 28, 110 + 33), label.upper(), font=lf, fill=accent, anchor="lm")

    # hook: largest size that fits
    tokens = _tokens(hook)
    box_top, box_bottom = 250, H - 260
    for size in range(92, 40, -4):
        hf = font("Bold", size)
        lines = _wrap(d, tokens, hf, W - 2 * PAD)
        lh = int(size * 1.22)
        if len(lines) * lh <= box_bottom - box_top:
            break
    y = box_top + ((box_bottom - box_top) - len(lines) * lh) // 2
    for line in lines:
        x = PAD
        for i, word in enumerate(line):
            runs = word + ([(" ", False)] if i < len(line) - 1 else [])
            for piece, hot in runs:
                d.text((x, y), piece, font=hf, fill=accent if hot else WHITE)
                x += d.textlength(piece, font=hf)
        y += lh

    if sub:
        sf = font("Medium", 34)
        d.text((PAD, H - 235), sub, font=sf, fill=GREY)

    # footer
    d.line([(PAD, H - 165), (W - PAD, H - 165)], fill=(45, 48, 60), width=2)
    d.text((PAD, H - 100), "MEGA", font=font("Bold", 46), fill=WHITE, anchor="lm")
    mx = PAD + d.textlength("MEGA", font=font("Bold", 46))
    d.text((mx, H - 100), "NAUKRI", font=font("Bold", 46), fill=accent, anchor="lm")
    d.text((W - PAD, H - 100), "meganaukri.in", font=font("Medium", 32), fill=GREY, anchor="rm")
    img.save(path, "PNG", optimize=True)
    return path


if __name__ == "__main__":
    make_card("Career Intelligence #15", "Your resume is not getting rejected. It is not getting *read*.", "career", "test_career.png",
              sub="Save this before your next application")
    make_card("Free Resource", "ATS-friendly fresher resume template (*Word + PDF*)", "resource", "test_resource.png")
    make_card("Weekend Apply List", "*7 jobs* still open. Apply before Monday.", "weekend", "test_weekend.png")
    make_card("Tum Decide Karo", "What should Monday's post be about?", "poll", "test_poll.png")
    print("ok")
