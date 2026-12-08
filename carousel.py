"""Instagram/Facebook carousel for the daily job drops.

Slides (1080x1350, 4:5):
  1. Cover   - hook + list of companies + "swipe"
  2..n+1     - one slide per company (big name, role small, apply link in bio)
  last       - follow / save / share
Theme changes by weekday so the feed does not look the same every day.
"""
import os
from datetime import datetime, timedelta, timezone
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(HERE, "assets", "fonts")
W, H = 1080, 1350
OFF = 0     # extra top offset for tall (reel) frames
BOT = 0     # extra bottom safe area (Reels caption/buttons sit there)


def set_size(h):
    """1350 = feed carousel, 1920 = reel frame."""
    global H, OFF, BOT
    H = h
    OFF = (h - 1350) // 2 if h > 1350 else 0
    BOT = 260 if h > 1350 else 0

# bg1, bg2 (gradient), accent, text, muted, name
THEMES = [
    ("#0B1E5B", "#1D4ED8", "#FACC15", "#FFFFFF", "#BFD3FF", "Royal"),    # Mon
    ("#111111", "#262626", "#FACC15", "#FFFFFF", "#A3A3A3", "Black-Gold"),  # Tue
    ("#064E3B", "#0F766E", "#FDE68A", "#FFFFFF", "#A7F3D0", "Emerald"),  # Wed
    ("#3B0764", "#7C3AED", "#F0ABFC", "#FFFFFF", "#DDD6FE", "Violet"),   # Thu
    ("#7C2D12", "#EA580C", "#FFFFFF", "#FFFFFF", "#FED7AA", "Sunset"),   # Fri
    ("#F8FAFC", "#E2E8F0", "#2563EB", "#0F172A", "#475569", "Clean"),    # Sat
    ("#0F172A", "#1E293B", "#22D3EE", "#FFFFFF", "#94A3B8", "Midnight"), # Sun
]
HOOKS = [  # (kicker above, line below the big company name) - all true, no fake urgency
    ("Stop scrolling.", "is hiring freshers right now"),
    ("Fresher? Read this.", "is hiring. Did you apply yet?"),
    ("Most freshers will miss this.", "is hiring today. Don't be most freshers."),
    ("Your next job could be on slide 2.", "+ {more} more companies hiring today"),
    ("Save this before it's gone from your feed.", "is hiring freshers today"),
    ("No campus placement? No problem.", "is hiring off-campus today"),
    ("Tag the friend who needs this.", "is hiring freshers today"),
]
HANDLE = "@offcampusjob"


def F(name, size):
    return ImageFont.truetype(os.path.join(FD, name), size)


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def bg(theme):
    c1, c2 = rgb(theme[0]), rgb(theme[1])
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
    # soft glow circles for depth
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    a = rgb(theme[2])
    g.ellipse((W - 520, -260, W + 260, 520), fill=a + (55,))
    g.ellipse((-300, H - 420, 380, H + 260), fill=a + (35,))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    im.paste(glow, (0, 0), glow)
    return im


def wrap(d, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if cur and d.textlength(t, font=fnt) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def balance(d, lines, fnt, max_w):
    """Avoid a lonely last word: split 2-line text near the middle."""
    if len(lines) != 2 or len(lines[1].split()) > 2:
        return lines
    words = (lines[0] + " " + lines[1]).split()
    best = lines
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if d.textlength(a, font=fnt) <= max_w and d.textlength(b, font=fnt) <= max_w:
            if abs(len(a) - len(b)) < abs(len(best[0]) - len(best[1])):
                best = [a, b]
    return best


def fit(d, text, name, start, max_w, max_lines, min_size=60):
    size = start
    while size > min_size:
        f = F(name, size)
        ls = wrap(d, text, f, max_w)
        if len(ls) <= max_lines and all(d.textlength(l, font=f) <= max_w for l in ls):
            return f, balance(d, ls, f, max_w)
        size -= 6
    f = F(name, min_size)
    return f, wrap(d, text, f, max_w)[:max_lines]


def pill(d, x, y, text, theme, solid=True, size=30):
    f = F("Inter-Bold.otf", size)
    w = d.textlength(text, font=f) + 56
    h = size + 30
    acc, txt = rgb(theme[2]), rgb(theme[3])
    if solid:
        dark = sum(acc) > 450
        d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=acc)
        d.text((x + 28, y + h / 2), text, font=f, fill=(15, 23, 42) if dark else (255, 255, 255), anchor="lm")
    else:
        d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, outline=acc, width=3)
        d.text((x + 28, y + h / 2), text, font=f, fill=acc, anchor="lm")
    return w


def footer(d, theme, idx=None, total=None):
    mut = rgb(theme[4])
    d.text((80, H - 90 - BOT), "MegaNaukri", font=F("InterDisplay-ExtraBold.otf", 34), fill=rgb(theme[3]), anchor="lm")
    d.text((80 + d.textlength("MegaNaukri", font=F("InterDisplay-ExtraBold.otf", 34)) + 16, H - 90 - BOT),
           "· Since 2019", font=F("Inter-Medium.otf", 28), fill=mut, anchor="lm")
    if idx is not None:
        d.text((W - 80, H - 90 - BOT), f"{idx}/{total}", font=F("Inter-Bold.otf", 30), fill=mut, anchor="rm")


def cover(posts, theme, date, hook, y0=None):
    if y0 is None:
        probe = cover(posts, theme, date, hook, y0=0)
        top_free, bottom = 200 + OFF // 3, H - 240 - BOT
        y0 = max(0, (bottom - top_free - probe) // 2)
        return cover(posts, theme, date, hook, y0=y0)
    im = bg(theme)
    d = ImageDraw.Draw(im)
    txt, acc, mut = rgb(theme[3]), rgb(theme[2]), rgb(theme[4])
    kicker, tail = hook
    pill(d, 80, 90 + OFF // 3, f"{date}  •  Off-Campus Jobs", theme)
    fk, kl = fit(d, kicker, "InterDisplay-ExtraBold.otf", 70, W - 160, 2, 44)
    y = 200 + OFF // 3 + y0
    for l in kl:
        d.text((80, y), l, font=fk, fill=txt)
        y += int(fk.size * 1.15)
    y += 30
    top = posts[0].get("company", "") if posts else ""
    fb, bl = fit(d, top, "InterDisplay-Black.otf", 210, W - 160, 2, 90)
    for l in bl:
        d.text((80, y), l, font=fb, fill=acc)
        y += int(fb.size * 1.0)
    y += 20
    ft, tl = fit(d, tail, "Poppins-Bold.ttf", 56, W - 160, 2, 36)
    for l in tl:
        d.text((80, y), l, font=ft, fill=txt)
        y += int(ft.size * 1.3)
    rest = [p.get("company", "") for p in posts[1:6]]
    if rest:
        y += 30
        d.line((80, y, 240, y), fill=acc, width=6)
        y += 40
        d.text((80, y), "Also hiring:", font=F("Inter-SemiBold.otf", 34), fill=mut)
        y += 56
        fl = F("Poppins-Bold.ttf", 40)
        x = 80
        for name in rest:
            w = d.textlength(name, font=fl) + 56
            if x + w > W - 80:
                x = 80
                y += 78
            d.rounded_rectangle((x, y, x + w, y + 62), radius=31, outline=mut, width=2)
            d.text((x + w / 2, y + 31), name, font=fl, fill=txt, anchor="mm")
            x += w + 16
        y += 62
    if y0 == 0:
        return y - 200 - OFF // 3
    d.text((W - 80, H - 190 - BOT), (CTA or ("Watch till the end" if H > 1350 else "Swipe  →")), font=F("InterDisplay-ExtraBold.otf", 44), fill=acc, anchor="rm")
    footer(d, theme)
    return im


def company(p, theme, idx, total):
    im = bg(theme)
    d = ImageDraw.Draw(im)
    txt, acc, mut = rgb(theme[3]), rgb(theme[2]), rgb(theme[4])
    d.text((80, 150 + OFF // 2), f"{idx - 1:02d}", font=F("InterDisplay-Black.otf", 200), fill=acc + (0,) if False else acc)
    pill(d, 80, 430 + OFF // 2, "HIRING NOW", theme, solid=False)
    f, lines = fit(d, p.get("company", ""), "InterDisplay-Black.otf", 150, W - 160, 3, 70)
    y = 540 + OFF // 2
    for l in lines:
        d.text((80, y), l, font=f, fill=txt)
        y += int(f.size * 1.05)
    role = (p.get("role") or "").strip()
    if role:
        fr, rl = fit(d, role, "Poppins-Medium.ttf", 48, W - 160, 2, 34)
        y += 20
        for l in rl:
            d.text((80, y), l, font=fr, fill=mut)
            y += int(fr.size * 1.3)
    # apply box
    by = H - 330 - BOT
    d.rounded_rectangle((80, by, W - 80, by + 150), radius=36, fill=acc)
    dark = sum(acc) > 450
    c = (15, 23, 42) if dark else (255, 255, 255)
    d.text((W / 2, by + 52), "Apply link in bio", font=F("InterDisplay-ExtraBold.otf", 48), fill=c, anchor="mm")
    d.text((W / 2, by + 108), f"{HANDLE}  •  meganaukri.in", font=F("Inter-SemiBold.otf", 30), fill=c, anchor="mm")
    footer(d, theme, idx, total)
    return im


def outro(theme, idx, total):
    im = bg(theme)
    d = ImageDraw.Draw(im)
    txt, acc, mut = rgb(theme[3]), rgb(theme[2]), rgb(theme[4])
    f = F("InterDisplay-Black.otf", 104)
    y = 220 + OFF
    for l in ["New jobs.", "Every day.", "11 AM & 7 PM."]:
        d.text((80, y), l, font=f, fill=txt if l != "11 AM & 7 PM." else acc)
        y += 118
    y += 60
    fi = F("Poppins-Medium.ttf", 44)
    for icon, t in [("➜", f"Follow {HANDLE}"), ("➜", "Save this for later"), ("➜", "Send it to a friend who needs a job")]:
        d.text((80, y), "•", font=F("Poppins-Bold.ttf", 60), fill=acc, anchor="lm")
        d.text((130, y), t, font=fi, fill=txt, anchor="lm")
        y += 90
    y += 40
    d.rounded_rectangle((80, y, W - 80, y + 130), radius=32, outline=acc, width=4)
    d.text((W / 2, y + 65), "Telegram: t.me/meganaukri", font=F("Inter-Bold.otf", 40), fill=txt, anchor="mm")
    footer(d, theme, idx, total)
    return im


CTA = None  # cover call-to-action override (stories)


def pick(now, n):
    """Theme of the weekday + rotating hook (changes every slot)."""
    theme = THEMES[now.weekday()]
    seed = now.toordinal() * 2 + (0 if now.hour < 15 else 1)
    k, t = HOOKS[seed % len(HOOKS)]
    if n < 2 and "{more}" in t:
        k, t = HOOKS[0]
    return theme, (k, t.format(more=max(n - 1, 0)).replace("1 more companies", "1 more company")), seed


def story_frame(posts, out_path, now=None):
    """9:16 story image = reel cover with 'new reel' call to action."""
    global CTA
    now = now or (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30))
    posts = [p for p in posts if p.get("company")][:8]
    theme, hook, _ = pick(now, len(posts))
    set_size(1920)
    CTA = "New Reel on our profile"
    try:
        cover(posts, theme, now.strftime("%d %b"), hook).save(out_path, quality=92)
    finally:
        CTA = None
        set_size(1350)
    return out_path


def make_carousel(posts, out_dir="carousel_out", now=None, height=1350):
    set_size(height)
    now = now or (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30))
    posts = [p for p in posts if p.get("company")][:8]
    n = len(posts)
    theme, hook, _ = pick(now, n)
    os.makedirs(out_dir, exist_ok=True)
    total = n + 2
    slides = [cover(posts, theme, now.strftime("%d %b"), hook)]
    slides += [company(p, theme, i + 2, total) for i, p in enumerate(posts)]
    slides.append(outro(theme, total, total))
    paths = []
    for i, s in enumerate(slides, 1):
        p = os.path.join(out_dir, f"slide{i:02d}.jpg")
        s.save(p, quality=92)
        paths.append(p)
    set_size(1350)
    return paths, hook, theme[5]


if __name__ == "__main__":
    demo = [{"company": "Infosys", "role": "Systems Engineer"},
            {"company": "TCS", "role": "Graduate Trainee"},
            {"company": "Accenture", "role": "Associate Software Engineer"},
            {"company": "Capgemini", "role": "Analyst"},
            {"company": "Wipro", "role": "Project Engineer"}]
    import sys
    day = int(sys.argv[1]) if len(sys.argv) > 1 else None
    now = None
    if day is not None:
        base = datetime(2026, 12, 7, 11)  # Monday
        now = base + timedelta(days=day)
    print(make_carousel(demo, "/tmp/car", now))
