"""Motion-graphics Reel (1080x1920, 30 fps) for the daily jobs, synced to the music beat.

Scenes: hook (words pop in, big company name punches in) -> "also hiring" chips pop on beats ->
one scene per company (number, name slides in, role, apply pill) -> outro CTA.
Story-style progress bar on top, moving glow in the background, music from assets/music/
starting at its first loud part. Frames are drawn with Pillow and piped into ffmpeg.
"""
import glob
import math
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(HERE, "assets", "fonts")
W, H, FPS = 1080, 1920, 30
SAFE_TOP, SAFE_BOT = 230, 420  # keep text clear of the Reels UI
_fc = {}


def ffmpeg_bin():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def F(name, size):
    k = (name, size)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(os.path.join(FD, name), size)
    return _fc[k]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ------------------------------------------------------------------ easing
def clamp(x):
    return max(0.0, min(1.0, x))


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def out_back(x, s=1.9):
    x = clamp(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


# ------------------------------------------------------------------ music
def pick_track(seed):
    tracks = sorted(glob.glob(os.path.join(HERE, "assets", "music", "*.mp3")))
    return tracks[seed % len(tracks)] if tracks else None


def analyse(track):
    """(start_sec, beat_sec): first loud part of the track and its beat length."""
    try:
        import numpy as np
        sr = 8000
        raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", track, "-t", "70", "-ac", "1", "-ar", str(sr),
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        hop = 80  # 100 per second
        env = np.array([np.sqrt(np.mean(a[i:i + hop] ** 2)) for i in range(0, len(a) - hop, hop)])
        sm = np.convolve(env, np.ones(50) / 50, mode="same")
        thr = 0.8 * np.percentile(sm, 95)
        start_i = int(np.argmax(sm >= thr))
        onset = np.maximum(0, np.diff(env))
        seg = onset[start_i:start_i + 1500]
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
        lags = np.arange(len(ac))
        ok = (lags >= 38) & (lags <= 86)  # 70..160 BPM
        lag = int(lags[ok][np.argmax(ac[ok])])
        beat = lag / 100.0
        win = onset[max(0, start_i - 30):start_i + 30]  # snap start to the strongest onset near it
        start = (max(0, start_i - 30) + int(np.argmax(win))) / 100.0
        return max(0.0, start), beat
    except Exception:
        return 0.0, 0.5


# ------------------------------------------------------------------ drawing helpers
def sprite(text, fnt, fill):
    """Text sprite with a fixed ascent/descent box, so words on one line share the same baseline."""
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    asc, desc = fnt.getmetrics()
    l, _, r, _ = d.textbbox((0, 0), text, font=fnt)
    top = int(asc * 0.18)  # trim empty space above cap height
    im = Image.new("RGBA", (r - l + 8, asc + desc - top + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - top), text, font=fnt, fill=fill)
    return im


def put(canvas, spr, x, y, scale=1.0, alpha=1.0, anchor="l"):
    """Paste sprite with scale/alpha; scaling happens around the sprite's centre."""
    if alpha <= 0.01 or scale <= 0.01:
        return
    s = spr
    if abs(scale - 1) > 0.01:
        s = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        s = s.copy()
        s.putalpha(s.getchannel("A").point(lambda v: int(v * alpha)))
    if anchor == "c":
        x = x - s.width // 2
    else:
        x = x - (s.width - spr.width) // 2
    y = y - (s.height - spr.height) // 2
    canvas.alpha_composite(s, (int(x), int(y)))


def pill_sprite(text, fnt, fg, bg=None, outline=None, pad=30, h=None):
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    w = int(d.textlength(text, font=fnt)) + pad * 2
    h = h or fnt.size + 34
    im = Image.new("RGBA", (w + 4, h + 4), (0, 0, 0, 0))
    dd = ImageDraw.Draw(im)
    if bg:
        dd.rounded_rectangle((2, 2, w + 2, h + 2), radius=h // 2, fill=bg)
    if outline:
        dd.rounded_rectangle((2, 2, w + 2, h + 2), radius=h // 2, outline=outline, width=3)
    dd.text((w / 2 + 2, h / 2 + 2), text, font=fnt, fill=fg, anchor="mm")
    return im


def wrap(text, fnt, max_w):
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and d.textlength(t, font=fnt) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def fit_lines(text, name, start, max_w, max_lines, min_size):
    size = start
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while size > min_size:
        f = F(name, size)
        ls = wrap(text, f, max_w)
        if len(ls) <= max_lines and all(d.textlength(l, font=f) <= max_w for l in ls):
            return f, ls
        size -= 6
    f = F(name, min_size)
    return f, wrap(text, f, max_w)[:max_lines]


# ------------------------------------------------------------------ background
class Background:
    def __init__(self, theme):
        c1, c2 = rgb(theme[0]), rgb(theme[1])
        g = Image.new("RGB", (1, H))
        for y in range(H):
            t = y / H
            g.putpixel((0, y), tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
        self.base = g.resize((W, H)).convert("RGBA")
        a = rgb(theme[2])
        self.blob = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
        ImageDraw.Draw(self.blob).ellipse((150, 150, 750, 750), fill=a + (70,))
        self.blob = self.blob.filter(ImageFilter.GaussianBlur(110))
        self.blob2 = self.blob.resize((700, 700))

    def frame(self, t):
        im = self.base.copy()
        im.alpha_composite(self.blob, (int(420 + 140 * math.sin(t * 0.6)), int(-260 + 120 * math.cos(t * 0.45))))
        im.alpha_composite(self.blob2, (int(-260 + 120 * math.cos(t * 0.5)), int(1250 + 140 * math.sin(t * 0.4))))
        return im


# ------------------------------------------------------------------ scenes
def build(posts, hook, theme, date, beat):
    """Returns list of scenes: (duration, draw(canvas, local_t))."""
    txt, acc, mut = rgb(theme[3]), rgb(theme[2]), rgb(theme[4])
    dark_on_acc = (15, 23, 42) if sum(acc) > 450 else (255, 255, 255)
    kicker, tail = hook
    names = [p.get("company", "") for p in posts]
    b = beat
    while b < 0.42:
        b *= 2
    scenes = []

    # 1. hook
    fk, kl = fit_lines(kicker, "InterDisplay-ExtraBold.otf", 84, W - 160, 3, 56)
    sent = [x for x in re.split(r"(?<=[?.!])\s+", kicker) if x]
    if 1 < len(sent) <= 3:  # one sentence per line reads better ("No campus placement?" / "No problem.")
        for size in range(84, 54, -6):
            f2 = F("InterDisplay-ExtraBold.otf", size)
            if all(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(x, font=f2) <= W - 160 for x in sent):
                fk, kl = f2, sent
                break
    words = []
    y = 700
    for line in kl:
        x = 80
        for w in line.split():
            s = sprite(w, fk, txt)
            words.append((s, x, y))
            x += s.width + int(fk.size * 0.22)
        y += int(fk.size * 1.18)
    fb, bl = fit_lines(names[0], "InterDisplay-Black.otf", 230, W - 160, 2, 100)
    big = [sprite(l, fb, acc) for l in bl]
    big_y = y + 40
    ft, tl = fit_lines(tail, "Poppins-Bold.ttf", 60, W - 160, 2, 40)
    tails = [sprite(l, ft, txt) for l in tl]
    date_p = pill_sprite(f"{date}  •  Off-Campus Jobs", F("Inter-Bold.otf", 34), dark_on_acc, bg=acc)
    t_words = 0.12
    t_big = 0.25 + t_words * len(words)
    d1 = max(2.6, math.ceil((t_big + 1.5) / b) * b)

    def hook_scene(c, t):
        put(c, date_p, 80, SAFE_TOP + 40, alpha=out_cubic(t / 0.3))
        for i, (s, x, yy) in enumerate(words):
            k = (t - 0.15 - i * t_words) / 0.3
            put(c, s, x, yy + 40 * (1 - out_cubic(k)), scale=0.6 + 0.4 * out_back(k), alpha=out_cubic(k * 1.5))
        k = (t - t_big) / 0.35
        yy = big_y
        shake = 10 * math.sin(t * 60) * max(0, 1 - (t - t_big) / 0.25) if t > t_big else 0
        for s in big:
            put(c, s, 80 + shake, yy, scale=1.6 - 0.6 * out_back(k, 1.4), alpha=out_cubic(k * 2))
            yy += int(fb.size * 1.0)
        k2 = (t - t_big - 0.35) / 0.35
        for s in tails:
            put(c, s, 80, yy + 10 + 30 * (1 - out_cubic(k2)), alpha=out_cubic(k2))
            yy += int(ft.size * 1.3)
    scenes.append((d1, hook_scene))

    # 2. also hiring (chips pop on the beat)
    rest = names[1:6]
    if rest:
        title = sprite("Also hiring today", F("InterDisplay-Black.otf", 96), txt)
        chips, x, y = [], 80, 960
        cf = F("Poppins-Bold.ttf", 54)
        for n in rest:
            s = pill_sprite(n if len(n) < 26 else n[:24] + "…", cf, txt, outline=mut, h=96)
            if x + s.width > W - 80:
                x, y = 80, y + 120
            chips.append((s, x, y))
            x += s.width + 20
        step = b / 2 if b > 0.55 else b
        d2 = max(1.8, math.ceil((0.3 + step * len(rest) + 0.7) / b) * b)

        def chips_scene(c, t):
            put(c, title, 80, 780 + 40 * (1 - out_cubic(t / 0.3)), alpha=out_cubic(t / 0.3))
            for i, (s, x, yy) in enumerate(chips):
                k = (t - 0.3 - i * step) / 0.28
                put(c, s, x, yy, scale=out_back(k), alpha=out_cubic(k * 2))
        scenes.append((d2, chips_scene))

    # 3. one scene per company
    nf = F("InterDisplay-Black.otf", 260)
    hp = pill_sprite("HIRING NOW", F("Inter-Bold.otf", 34), acc, outline=acc)
    ap = pill_sprite("Apply link in bio  →", F("InterDisplay-ExtraBold.otf", 52), dark_on_acc, bg=acc, pad=56, h=124)
    dc = max(1.3, round(1.4 / b) * b)
    for i, p in enumerate(posts):
        num = sprite(f"{i + 1:02d}", nf, acc)
        f, ls = fit_lines(p.get("company", ""), "InterDisplay-Black.otf", 170, W - 160, 2, 80)
        nm = [sprite(l, f, txt) for l in ls]
        role = (p.get("role") or "").strip()
        rs = []
        if role:
            fr, rl = fit_lines(role, "Poppins-Medium.ttf", 54, W - 160, 2, 38)
            rs = [(sprite(l, fr, mut), int(fr.size * 1.3)) for l in rl]

        block = len(nm) * int(f.size * 1.04) + 16 + sum(lh for _, lh in rs)
        up = max(0, block - 260)  # long names/roles: lift the whole block

        def comp_scene(c, t, num=num, nm=nm, f=f, rs=rs, up=up):
            k = t / 0.3
            put(c, num, 80 - 120 * (1 - out_cubic(k)), 560 - up, alpha=out_cubic(k))
            put(c, hp, 80, 890 - up, alpha=out_cubic((t - 0.1) / 0.25))
            y = 990 - up
            for j, s in enumerate(nm):
                kk = (t - 0.08 - j * 0.06) / 0.32
                put(c, s, 80 + 260 * (1 - out_cubic(kk)), y, alpha=out_cubic(kk * 1.6))
                y += int(f.size * 1.04)
            y += 16
            for s, lh in rs:
                kk = (t - 0.3) / 0.3
                put(c, s, 80, y + 20 * (1 - out_cubic(kk)), alpha=out_cubic(kk))
                y += lh
            kk = (t - 0.4) / 0.3
            pulse = 1 + 0.03 * math.sin(max(0, t - 0.7) * 9)
            put(c, ap, W // 2, max(H - SAFE_BOT - 150, y + 60), scale=out_back(kk) * pulse, alpha=out_cubic(kk * 2), anchor="c")
        scenes.append((dc, comp_scene))

    # 4. outro
    of = F("InterDisplay-Black.otf", 120)
    lines = [sprite("New jobs.", of, txt), sprite("Every day.", of, txt), sprite("11 AM & 7 PM", of, acc)]
    cta_f = F("Poppins-Medium.ttf", 50)
    ctas = [sprite("Follow @offcampusjob", cta_f, txt), sprite("Save this for later", cta_f, txt),
            sprite("Send it to a friend who needs a job", cta_f, txt)]
    dot = sprite("•", F("Poppins-Bold.ttf", 70), acc)
    tg = pill_sprite("Telegram: t.me/meganaukri", F("Inter-Bold.otf", 44), txt, outline=acc, h=120, pad=60)
    d4 = max(2.6, math.ceil(2.8 / b) * b)

    def outro(c, t):
        y = 620
        for i, s in enumerate(lines):
            k = (t - i * 0.14) / 0.35
            put(c, s, 80, y + 60 * (1 - out_cubic(k)), alpha=out_cubic(k))
            y += 140
        k = (t - 0.55) / 0.35
        if k > 0:
            ImageDraw.Draw(c).rectangle((84, y - 4, 84 + int((lines[2].width - 8) * out_cubic(k)), y + 8), fill=acc)
        y += 70
        for i, s in enumerate(ctas):
            k = (t - 0.8 - i * 0.15) / 0.3
            put(c, dot, 80, y - 2, alpha=out_cubic(k))
            put(c, s, 140 + 60 * (1 - out_cubic(k)), y, alpha=out_cubic(k))
            y += 92
        k = (t - 1.4) / 0.3
        put(c, tg, W // 2, y + 50, scale=out_back(k), alpha=out_cubic(k * 2), anchor="c")
    scenes.append((d4, outro))
    return scenes


def make_reel(posts, hook, theme, out="reel.mp4", seed=0, date=""):
    posts = [p for p in posts if p.get("company")][:8]
    track = pick_track(seed)
    start, beat = analyse(track) if track else (0.0, 0.5)
    scenes = build(posts, hook, theme, date, beat)
    total = sum(d for d, _ in scenes)
    bg = Background(theme)
    acc = rgb(theme[2])
    brand = sprite("MegaNaukri", F("InterDisplay-ExtraBold.otf", 36), rgb(theme[3]))
    since = sprite("· Since 2019", F("Inter-Medium.otf", 30), rgb(theme[4]))
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if track:
        cmd += ["-ss", f"{start:.2f}", "-i", track]
    cmd += ["-map", "0:v"]
    if track:
        cmd += ["-map", "1:a", "-af", f"atrim=0:{total:.2f},afade=t=in:d=0.15,afade=t=out:st={total - 1.0:.2f}:d=1.0",
                "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-t", f"{total:.2f}",
            "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    starts, acc_t = [], 0.0
    for d, _ in scenes:
        starts.append(acc_t)
        acc_t += d
    n = len(scenes)
    gap, x0 = 10, 60
    wseg = (W - 120 - gap * (n - 1)) / n
    for fi in range(int(total * FPS)):
        t = fi / FPS
        idx = max(i for i, s in enumerate(starts) if s <= t + 1e-6)
        d, draw = scenes[idx]
        lt = t - starts[idx]
        base = bg.frame(t)
        c = base.copy()
        draw(c, lt)
        if idx < n - 1 and d - lt < 0.12:  # quick fade-out at the end of each scene
            c = Image.blend(base, c, max(0.0, (d - lt) / 0.12))
        dr = ImageDraw.Draw(c)
        for i in range(n):  # story-style progress bar
            x = x0 + i * (wseg + gap)
            dr.rounded_rectangle((x, 150, x + wseg, 158), radius=4, fill=(255, 255, 255, 70))
            frac = 1.0 if i < idx else (lt / d if i == idx else 0)
            if frac > 0:
                dr.rounded_rectangle((x, 150, x + wseg * frac, 158), radius=4, fill=acc)
        c.alpha_composite(brand, (80, 190))
        c.alpha_composite(since, (80 + brand.width + 10, 196))
        proc.stdin.write(c.convert("RGB").tobytes())
    proc.stdin.close()
    proc.wait()
    return out, (os.path.basename(track) if track else None), round(beat, 3)


if __name__ == "__main__":
    import sys
    from carousel import THEMES
    demo = [{"company": "Infosys", "role": "Systems Engineer"}, {"company": "TCS", "role": "Graduate Trainee"},
            {"company": "Accenture", "role": "Associate Software Engineer"}, {"company": "Capgemini", "role": "Analyst"},
            {"company": "Wipro", "role": "Project Engineer"}]
    day = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    print(make_reel(demo, ("Stop scrolling.", "is hiring freshers right now"), THEMES[day],
                    sys.argv[1] if len(sys.argv) > 1 else "/tmp/reel.mp4", seed=day, date="08 Dec"))
