"""Daily job Reels, v3 (Dec 2026): real office/city footage, a creator-style voice-over, one clear idea per Reel.

Two formats:
  spotlight  11 AM (and any batch with one job): ONE company, 15-20 s. Relatable hook -> company card -> facts pop in
             as the voice says them -> "send this to that friend".
  countdown  7 PM: every company of the batch, #5 to #1, best-known one last, so people stay till the end.

Why: Instagram research on 24 Dec 2026 (STATUS.md): the job accounts that grow fast with few posts use real footage, one company, a
big readable card, 12-20 s and word captions. Text-only motion graphics with five companies stayed at ~200 views.

Footage: Pexels (free licence), music: Mixkit (Stock Music Free License). Both are downloaded when needed and cached in
media_cache/, never committed. If a download fails the Reel still renders (plain background / no music).
Voice: reel_voice.py. Nothing in the script is guessed: a fact is spoken only when the job data has it.

  python job_reel.py tests/batch_sample.json spotlight out.mp4      # local test, posts nothing
"""
import json
import math
import os
import re
import subprocess
import sys
import zlib
from datetime import datetime, timedelta, timezone

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from job_facts import fresher, role_short
from reel import F, ffmpeg_bin, fit_lines, out_back, out_cubic, sprite, wrap
from reel_voice import duration, speak

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "media_cache")
EMOJI = os.path.join(HERE, "assets", "emoji")
W, H, FPS, SR = 1080, 1920, 30, 48000
BLACK, WHITE, INK = (0, 0, 0), (255, 255, 255), (17, 24, 39)
ACCENTS = [(255, 214, 10), (163, 255, 18), (64, 224, 255), (255, 159, 28)]  # caption highlight, changes daily
CARD_COLOURS = [(21, 82, 240), (190, 24, 60), (5, 122, 85), (109, 40, 217), (194, 65, 12), (15, 23, 42)]

# Pexels video ids by mood. Every one was looked at before it was added.
CLIPS = {
    "struggle": ["7581268", "32244980", "32244983", "7581228", "9346266"],
    "city": ["36092620", "37222622", "37222615"],
    "building": ["13885687", "37349569", "7065832", "36064039"],
    "office": ["5483082", "19063512", "7652205", "7581331", "7581233", "7581173", "7581267"],
    "win": ["7581329", "7581327", "7581340"],
}
MUSIC = [("738", 0.4), ("369", 13.9), ("431", 14.1), ("101", 0.4), ("1140", 8.1), ("839", 7.8), ("1012", 11.8), ("935", 19.2)]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"}

# (spoken hook, big text on screen, who sends the pop-up message, the message, only for fresher jobs)
HOOKS = [
    ("Campus placement nahi hua? Tension mat le.", "Campus placement nahi hua?", "College Group", "Final placement list aa gayi 💔", True),
    ("Ghar pe sab pooch rahe hain, job lagi kya?", "Ghar pe sab pooch rahe hain...", "Maa ❤️", "Beta, job ka kuch hua?", False),
    ("Sau jagah apply kiya, reply zero? Ek yahan bhi bhej.", "100 applications. 0 replies.", "Inbox", "No new messages 😶", False),
    ("Fresher ho, aur sab experience maangte hain?", "Fresher ho, par sabko experience chahiye?", "HR", "Do you have 2 years of experience?", True),
    ("Tera wo dost, jo roz job dhoondta hai? Ye usko bhej.", "Us dost ko bhej jo roz job dhoondta hai", "Best Friend", "Bhai koi opening ho toh batana 🙏", False),
    ("Degree haath mein hai, par job nahi?", "Degree hai. Job nahi hai.", "Papa", "Aage ka kya socha hai?", False),
    ("Ruk! Aaj ka job alert dekh le pehle.", "Scroll baad mein. Pehle ye dekh.", "Reminder", "Aaj ek job apply karna hai ⏰", False),
]
NUMBER = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}


# ------------------------------------------------------------------ script
def city_of(j):
    """'Bangalore aur Chennai', or '' when the post only says India."""
    parts = [p.strip() for p in re.split(r"\s*(?:&|,|/|\band\b|\bor\b)\s*", j.get("location") or "") if p.strip() and p.strip().lower() != "india"]
    if not parts:
        return ""
    return " aur ".join(parts[:2]) if len(parts) <= 2 else f"{parts[0]} aur {len(parts) - 1} cities"


def years_of(j):
    return sorted(set(re.findall(r"\b(202[4-9])\b", f"{j['experience']} {j['eligibility']}")))


def who_line(j):
    """(spoken sentence, chip text) about who can apply, or (None, None)."""
    ys = years_of(j)
    exp = j["experience"]
    m = re.search(r"(\d+)\s*[-–to]+\s*(\d+)\s*(?:year|yr)", exp, re.I)
    if ys:
        return f"{' aur '.join(ys[-3:])} batch apply kar sakte hain.", f"{', '.join(ys[-3:])} batch"
    if m:
        more = " Matlab freshers bhi." if m.group(1) == "0" else ""
        return f"{m.group(1)} se {m.group(2)} years experience.{more}", f"{m.group(1)}-{m.group(2)} years exp" + (" (freshers OK)" if more else "")
    m = re.search(r"(\d+)\s*\+\s*(?:year|yr)", exp, re.I)
    if m:
        return f"{m.group(1)} plus years experience chahiye.", f"{m.group(1)}+ years exp"
    if fresher(j):
        return "Freshers bhi apply kar sakte hain.", "Freshers can apply"
    return None, None


def short_date(s):
    m = re.search(r"(\d{1,2})\s*([A-Za-z]{3,9})|([A-Za-z]{3,9})\s+(\d{1,2})", s or "")
    if not m:
        return None
    return f"{m.group(1) or m.group(4)} {(m.group(2) or m.group(3)).title()}"


def pick_hook(j, seed):
    ok = [h for h in HOOKS if fresher(j) or not h[4]]
    return ok[seed % len(ok)]


def write_script(jobs, mode, seed, still=False):
    """[(beat name, spoken text, data)]. The screen elements are timed to the first word of their beat."""
    top = jobs[0]
    if mode == "spotlight":
        spoken = pick_hook(top, seed)
        beats = [("hook", spoken[0], spoken), ("who", f"{top['company']} mein hiring chalu hai.", top),
                 ("chip", f"Role hai, {role_short(top['role'])}.", ("💼", role_short(top["role"])))]
        if city_of(top):
            beats.append(("chip", f"Location, {city_of(top)}.", ("📍", city_of(top).replace(" aur ", " & "))))
        say, chip = who_line(top)
        if say:
            beats.append(("chip", say, ("🎓", chip)))
        if not top["salary"].lower().startswith("not"):
            beats.append(("chip", f"Salary, {top['salary'].replace('₹', '').strip()}.", ("💰", top["salary"])))
        date = short_date(top.get("last_date"))
        beats.append(("chip", f"Last date hai {date}.", ("⏰", f"Last date: {date}")) if date else
                     ("chip", "Last date nahi batayi, toh aaj hi apply kar.", ("⏰", "Apply today")))
    else:
        n = len(jobs)
        hook = pick_hook(top, seed + 3)
        first = (f"Abhi bhi hiring chalu hai, {NUMBER.get(n, n)} companies mein." if still else
                 f"Aaj {NUMBER.get(n, n)} companies mein hiring chalu hai.")
        beats = [("hook", f"{first} Number one last mein hai.", hook)]
        for rank in range(n, 0, -1):
            j = jobs[rank - 1]
            beats.append(("rank", f"Number {NUMBER.get(rank, rank)}, {j['company']}. {', '.join(x for x in (role_short(j['role']), city_of(j)) if x)}.", (rank, j)))
    beats.append(("cta", "Link bio mein hai. Aur ye reel us dost ko bhej, jisko sach mein job chahiye.", None))
    return beats


def caption(jobs, mode, seed, still=False):
    """Instagram caption: hook, the job(s) in searchable words, one action each. Links do not work there."""
    from meta_post import JOB_TAGS, comment_dm_on
    top = jobs[0]
    if mode == "spotlight":
        chip = who_line(top)[1]
        date = short_date(top.get("last_date"))
        lines = [pick_hook(top, seed)[1], "", f"🏢 {top['company']} is hiring", f"💼 Role: {top['role']}", f"📍 {top['location']}"]
        lines += [f"🎓 {chip}"] if chip else []
        lines += [f"⏰ Last date: {date}"] if date else []
        if len(jobs) > 1:
            lines += ["", "Also hiring today:"] + [f"{i}. {j['company']} – {j['role']}" for i, j in enumerate(jobs[1:], 2)]
    else:
        lines = [f"{len(jobs)} companies {'still hiring' if still else 'hiring today'}. Which one are you applying to?", ""]
        lines += [f"{i}. {j['company']} – {j['role']} ({j['location']})" for i, j in enumerate(jobs, 1)]
    lines += ["", "💬 Comment JOB and we'll DM you the apply links" if comment_dm_on() else "🔗 Apply link: link in bio 👆",
              "📤 Send this to the friend who needs a job", "🔔 Follow @offcampusjob for new jobs every day", "",
              "Checked on the official career page. We never ask for money.", "", JOB_TAGS]
    return "\n".join(lines)


def pick_mode(jobs, now):
    return "countdown" if len(jobs) > 1 and now.hour >= 15 else "spotlight"


def daily_seed(now):
    return now.toordinal() * 2 + (now.hour >= 15)


# ------------------------------------------------------------------ media (downloaded once, cached)
def fetch(url, path, minimum=50000):
    if os.path.exists(path):
        return path
    os.makedirs(CACHE, exist_ok=True)
    try:
        r = requests.get(url, headers=UA, timeout=120)
        if r.status_code == 200 and len(r.content) > minimum:
            with open(path + ".part", "wb") as f:
                f.write(r.content)
            os.replace(path + ".part", path)
            return path
        print(f"[MEDIA] {url}: {r.status_code}, {len(r.content)} bytes")
    except Exception as e:
        print(f"[MEDIA] {url}: {str(e)[:150]}")
    return None


def clip(cid):
    """6 s of the clip as 1080x1920, 30 fps."""
    out = os.path.join(CACHE, f"{cid}.mp4")
    if os.path.exists(out):
        return out
    raw = fetch(f"https://www.pexels.com/download/video/{cid}/", os.path.join(CACHE, f"{cid}.src"))
    if not raw:
        return None
    tmp = os.path.join(CACHE, f"{cid}.tmp.mp4")
    p = subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", raw, "-t", "6", "-an", "-vf",
                        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}",
                        "-c:v", "libx264", "-crf", "22", "-preset", "veryfast", tmp])
    os.remove(raw)
    if p.returncode:
        return None
    os.replace(tmp, out)
    return out


def shots(cuts, moods, seed):
    """One clip per cut. Same mood never repeats a clip inside a Reel until the list is used up."""
    used, out = {}, []
    for i, (a, b) in enumerate(cuts):
        pool = CLIPS[moods[i]]
        for _ in range(len(pool)):
            k = used.get(moods[i], 0)
            used[moods[i]] = k + 1
            path = clip(pool[(seed + k) % len(pool)])
            if path:
                break
        out.append((a, b, path))
    return out


class Footage:
    """Streams the shots frame by frame: slow push-in, a quick punch at every cut, darker top and bottom for the text."""

    def __init__(self, plan):
        self.plan, self.i, self.proc, self.last = plan, -1, None, None
        ramp = np.interp(np.arange(H), [0, 300, 900, 1300, H], [85, 50, 25, 65, 115]).astype(np.uint8)
        self.shade = Image.fromarray(np.repeat(ramp[:, None], W, 1))
        self.black = Image.new("RGB", (W, H), BLACK)
        g = np.linspace(0, 1, H)[:, None, None] * np.array([18, 38, 92]) + np.array([12, 18, 44])
        self.plain = Image.fromarray(np.repeat(g.astype(np.uint8), W, 1))

    def frame(self, t):
        i = max(k for k, s in enumerate(self.plan) if s[0] <= t + 1e-6)
        a, b, path = self.plan[i]
        if i != self.i:
            self.close()
            self.i = i
            if path:
                self.proc = subprocess.Popen([ffmpeg_bin(), "-v", "error", "-stream_loop", "-1", "-i", path, "-vf",
                                              "eq=saturation=1.18:contrast=1.06", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        im = self.plain
        if self.proc:
            raw = self.proc.stdout.read(W * H * 3)
            if len(raw) == W * H * 3:
                self.last = Image.frombuffer("RGB", (W, H), raw, "raw", "RGB", 0, 1)
            im = self.last or self.plain
        lt = t - a
        z = 1.03 + 0.05 * lt / max(0.5, b - a) + 0.22 * (1 - out_cubic(lt / 0.28))
        w, h = W / z, H / z
        im = im.resize((W, H), Image.BILINEAR, box=((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2))
        im.paste(self.black, (0, 0), self.shade)
        if i and lt < 0.1:
            im = Image.blend(im, Image.new("RGB", (W, H), WHITE), 0.45 * (1 - lt / 0.1))
        return im

    def close(self):
        if self.proc:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
            self.proc = None


# ------------------------------------------------------------------ sprites
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u23F0\u2705\u2764]\ufe0f?")


def emoji(ch, size):
    p = os.path.join(EMOJI, f"{ord(ch[0]):x}.png")
    if not os.path.exists(p):
        return None
    return Image.open(p).convert("RGBA").resize((size, size), Image.LANCZOS)


def rich(text, fnt, fill):
    """One line of text where emojis are drawn as pictures."""
    parts, pos = [], 0
    for m in EMOJI_RE.finditer(text):
        parts += [text[pos:m.start()], m]
        pos = m.end()
    parts.append(text[pos:])
    ims = []
    for p in parts:
        if isinstance(p, str):
            if p.strip():
                ims.append(sprite(p.strip(), fnt, fill))
        else:
            e = emoji(p.group(0), int(fnt.size * 1.08))
            if e:
                ims.append(e)
    gap, h = int(fnt.size * 0.24), max(i.height for i in ims)
    out = Image.new("RGBA", (sum(i.width for i in ims) + gap * (len(ims) - 1), h), (0, 0, 0, 0))
    x = 0
    for i in ims:
        y = (h - i.height) // 2 - (int(fnt.size * 0.02) if i.width == i.height else 0)
        out.alpha_composite(i, (x, max(0, y)))
        x += i.width + gap
    return out


def boxed(lines, pad_x=34, pad_y=18, bg=WHITE, radius=26, gap=0, align="c", shadow=True):
    w, h = max(l.width for l in lines) + 2 * pad_x, sum(l.height for l in lines) + gap * (len(lines) - 1) + 2 * pad_y
    m = 26 if shadow else 0
    im = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
    if shadow:
        ImageDraw.Draw(im).rounded_rectangle((m, m + 8, m + w, m + h + 8), radius=radius, fill=(0, 0, 0, 120))
        im = im.filter(ImageFilter.GaussianBlur(11))
    ImageDraw.Draw(im).rounded_rectangle((m, m, m + w - 1, m + h - 1), radius=radius, fill=bg)
    y = m + pad_y
    for l in lines:
        im.alpha_composite(l, (m + pad_x if align == "l" else m + (w - l.width) // 2, y))
        y += l.height + gap
    return im


def hook_sprite(text, sub=None):
    f, ls = fit_lines(text, "InterDisplay-Black.otf", 104, 860, 3, 64)
    ls = [sprite(l, f, INK) for l in ls]
    if sub:
        ls.append(rich(sub, F("InterDisplay-ExtraBold.otf", 56), (190, 24, 60)))
    return boxed(ls, 44, 26, radius=34, gap=-int(f.size * 0.14))


def message_sprite(sender, text):
    """A chat pop-up, clearly generic (no app logo)."""
    a = rich(sender, F("Inter-Bold.otf", 36), INK)
    b = rich(text, F("Inter-Medium.otf", 40), (55, 65, 81))
    now = sprite("now", F("Inter-Medium.otf", 28), (120, 130, 145))
    w = max(a.width + now.width + 60, b.width) + 170
    w = max(w, 720)
    im = Image.new("RGBA", (w, 158), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, 157), radius=40, fill=(250, 250, 252, 244))
    d.ellipse((28, 32, 122, 126), fill=(37, 99, 235))
    d.text((75, 79), sender[0].upper(), font=F("Inter-Bold.otf", 48), fill=WHITE, anchor="mm")
    im.alpha_composite(a, (146, 22))
    im.alpha_composite(b, (146, 80))
    im.alpha_composite(now, (w - now.width - 30, 26))
    return im


def company_sprite(name, seed, top=None):
    colour = CARD_COLOURS[zlib.crc32(name.encode()) % len(CARD_COLOURS)]
    f, ls = fit_lines(name, "InterDisplay-Black.otf", 180, 820, 2, 72)
    lines = [sprite(l, f, colour) for l in ls]
    if top:
        lines.append(sprite(top, F("InterDisplay-ExtraBold.otf", 50), INK))
    return boxed(lines, 54, 26, radius=36, gap=-6)


def chip_sprite(icon, text, size=52):
    f = F("InterDisplay-ExtraBold.otf", size)
    while size > 36 and rich(f"{icon} {text}", f, INK).width > 850:
        size -= 4
        f = F("InterDisplay-ExtraBold.otf", size)
    if rich(f"{icon} {text}", f, INK).width > 850:
        text = wrap(text, f, 740)[0] + "…"
    return boxed([rich(f"{icon} {text}", f, INK)], 30, 14, radius=22)


def rank_sprite(n, colour):
    im = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((12, 18, 252, 258), fill=(0, 0, 0, 110))
    d.ellipse((6, 6, 246, 246), fill=colour)
    d.text((126, 128), f"#{n}", font=F("InterDisplay-Black.otf", 124), fill=INK, anchor="mm")
    return im


def put(canvas, spr, cx, y, scale=1.0, alpha=1.0, angle=0.0):
    """Paste centred on cx with its top at y; scales around the centre."""
    if alpha <= 0.02 or scale <= 0.02:
        return
    s = spr
    if abs(scale - 1) > 0.004:
        s = s.resize((max(1, int(s.width * scale)), max(1, int(s.height * scale))), Image.BILINEAR)
    if abs(angle) > 0.2:
        s = s.rotate(angle, Image.BICUBIC, expand=True)
    m = s.getchannel("A")
    if alpha < 0.99:
        m = m.point(lambda v: int(v * alpha))
    canvas.paste(s, (int(cx - s.width / 2), int(y + (spr.height - s.height) / 2)), m)


# ------------------------------------------------------------------ captions
class Captions:
    """2-4 words at a time in the middle of the lower half; the word being spoken is coloured."""

    def __init__(self, words, breaks, accent):
        self.accent, self.chunks, cur = accent, [], []
        self.f = F("InterDisplay-Black.otf", 78)
        for i, w in enumerate(words):
            if cur and (i in breaks or len(cur) == 4 or re.search(r"[.?!]$", cur[-1][0])
                        or sum(len(c[0]) + 1 for c in cur) + len(w[0]) > 17):
                self.chunks.append(cur)
                cur = []
            cur.append(w)
        if cur:
            self.chunks.append(cur)
        self.cache = {}

    def word(self, text, colour):
        k = (text, colour)
        if k not in self.cache:
            l, _, r, _ = self.f.getbbox(text)
            im = Image.new("RGBA", (r - l + 28, 122), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((14 - l, 92), text, font=self.f, fill=colour, anchor="ls", stroke_width=9, stroke_fill=BLACK)
            self.cache[k] = im
        return self.cache[k]

    def draw(self, canvas, t):
        i = max([k for k, c in enumerate(self.chunks) if c[0][1] <= t + 0.04] or [0])
        c = self.chunks[i]
        if t > c[-1][2] + 0.6:
            return
        texts = [re.sub(r"[.,]$", "", w[0]) for w in c]
        on = max([k for k, w in enumerate(c) if w[1] <= t + 0.04] or [0])
        ims = [self.word(x, self.accent if k == on else WHITE) for k, x in enumerate(texts)]
        total = sum(im.width for im in ims) - 6 * (len(ims) - 1)
        s = min(1.0, 960 / total) * (0.86 + 0.14 * out_back((t - c[0][1] + 0.04) / 0.16))
        x = W / 2 - total * s / 2
        for k, im in enumerate(ims):
            z = s * (1.07 if k == on else 1.0)
            put(canvas, im, x + im.width * s / 2, 1300, scale=z)
            x += (im.width - 6) * s


# ------------------------------------------------------------------ sound effects (made here, no samples)
def fx(kind):
    rng = np.random.default_rng(7)
    if kind == "whoosh":
        n = int(SR * 0.34)
        x = rng.standard_normal(n)
        x = np.convolve(x, np.ones(14) / 14, "same") - np.convolve(x, np.ones(120) / 120, "same")
        return 0.55 * x * np.sin(np.linspace(0, math.pi, n)) ** 2
    if kind == "pop":
        n = int(SR * 0.07)
        t = np.arange(n) / SR
        return 0.5 * np.sin(2 * math.pi * (900 * t - 3800 * t ** 2)) * np.exp(-t * 55)
    if kind == "ding":
        n = int(SR * 0.6)
        t = np.arange(n) / SR
        x = np.sin(2 * math.pi * 1318 * t) * np.exp(-t * 9)
        k = int(SR * 0.11)
        x[k:] += np.sin(2 * math.pi * 1760 * t[:-k]) * np.exp(-t[:-k] * 7)
        return 0.32 * x
    n = int(SR * 0.45)  # boom
    t = np.arange(n) / SR
    return 0.8 * np.sin(2 * math.pi * (95 * t - 70 * t ** 2)) * np.exp(-t * 9)


def fx_track(events, total, path):
    a = np.zeros(int(SR * (total + 1)), np.float32)
    for t, kind in events:
        s = fx(kind)
        i = max(0, int(t * SR))
        a[i:i + len(s)] += s[:len(a) - i]
    from wave import open as wopen
    with wopen(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ the Reel
def make_job_reel(jobs, mode, out="job_reel.mp4", now=None, voice_path="reel_voice.wav", still=False):
    """jobs: enriched (job_facts.enrich), best-known company first. Returns (path, cover time in ms, Instagram caption).
    still=True: not new today, but checked again and still open (recent_jobs.py)."""
    now = now or datetime.now(timezone(timedelta(hours=5, minutes=30)))
    jobs = jobs[:5]
    if len(jobs) == 1:
        mode = "spotlight"
    seed = daily_seed(now)
    accent = ACCENTS[seed % len(ACCENTS)]
    beats = write_script(jobs, mode, seed, still)
    text = " ".join(b[1] for b in beats)
    print(f"[REEL] {mode}: {text}")
    words = speak(text, voice_path)
    starts, k = [], 0
    for b in beats:
        starts.append(k)
        k += len(b[1].split())
    at = [0.0] + [max(0.0, words[i][1] - 0.08) for i in starts[1:]]
    total = duration(voice_path) + 0.55
    t_cta = at[-1]

    # shots: a new one at every important beat, never longer than ~2.6 s
    cuts, moods = [], []
    for i, (name, _, data) in enumerate(beats):
        a, b = at[i], at[i + 1] if i + 1 < len(beats) else total
        mood = {"hook": "struggle", "who": "city", "chip": "office", "cta": "win"}.get(name) or ("building" if data[0] % 2 else "city")
        if name == "chip" and cuts and moods[-1] == "office" and b - cuts[-1][0] < 2.7:
            cuts[-1] = (cuts[-1][0], b)
            continue
        n = max(1, math.ceil((b - a) / 3.4))
        for s in range(n):
            cuts.append((a + (b - a) * s / n, a + (b - a) * (s + 1) / n))
            moods.append("building" if name == "who" and s else "office" if name == "rank" and s else mood)
    film = Footage(shots(cuts, moods, seed))

    # things on screen
    hook = beats[0][2]
    big = hook_sprite(hook[1]) if mode == "spotlight" else hook_sprite(f"{len(jobs)} companies {'still hiring' if still else 'hiring today'}", "#1 last mein hai 👀")
    msg = message_sprite(hook[2], hook[3])
    brand = boxed([rich("✅ MegaNaukri", F("Inter-Bold.otf", 32), WHITE)], 20, 8, bg=(0, 0, 0, 130), radius=20, shadow=False)
    note = sprite("Checked on the official career page  •  Representative visuals", F("Inter-Medium.otf", 25), (225, 230, 240))
    follow = boxed([rich("🔗 Link in bio", F("InterDisplay-Black.otf", 66), INK)], 44, 22, bg=accent, radius=40)
    send = hook_sprite("Send this to that one friend")
    plane = Image.open(os.path.join(EMOJI, "1f4e9.png")).convert("RGBA").resize((210, 210), Image.LANCZOS)
    t_hook_end = at[1]
    events = [(0.0, "boom"), (0.45, "ding"), (t_cta, "whoosh"), (t_cta + 0.55, "pop")] + [(a, "whoosh") for a, _ in cuts[1:]]
    chips, ranks, card = [], [], None
    if mode == "spotlight":
        card = company_sprite(jobs[0]["company"], seed, "is hiring")
        y = 300 + card.height - 20
        for i, (name, _, data) in enumerate(beats):
            if name == "chip":
                s = chip_sprite(*data)
                chips.append((at[i], s, y))
                y += s.height - 36
                events.append((at[i], "pop"))
        events.append((at[1], "boom"))
        cover = min(t_cta - 0.15, (chips[-1][0] if chips else at[1]) + 0.6)
    else:
        for i, (name, _, data) in enumerate(beats):
            if name == "rank":
                rank, j = data
                c = company_sprite(j["company"], seed)
                info = [chip_sprite("💼", role_short(j["role"]))]
                if city_of(j):
                    info.append(chip_sprite("📍", city_of(j).replace(" aur ", " & ")))
                chip = who_line(j)[1]
                if chip:
                    info.append(chip_sprite("🎓", chip))
                ranks.append((at[i], at[i + 1], rank, rank_sprite(rank, (255, 205, 40) if rank == 1 else WHITE), c, info))
                events += [(at[i] + 0.3 + 0.16 * q, "pop") for q in range(len(info))]
                if rank == 1:
                    events.append((at[i], "boom"))
        cover = 1.2
    caps = Captions(words, set(starts), accent)

    fx_track(events, total, "reel_fx.wav")
    mid, offset = MUSIC[seed % len(MUSIC)]
    track = fetch(f"https://assets.mixkit.co/music/{mid}/{mid}.mp3", os.path.join(CACHE, f"music_{mid}.mp3"))
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", voice_path, "-i", "reel_fx.wav"]
    mix = f"[2:a]volume=0.5[f];[1:a]apad=whole_dur={total + 0.5:.2f}"
    if track:
        cmd += ["-ss", str(offset), "-i", track]
        mix += (f",asplit=2[v][key];[3:a]aresample={SR},loudnorm=I=-20:TP=-2,aresample={SR},volume=0.75[m0];"
                "[m0][key]sidechaincompress=threshold=0.03:ratio=5:attack=15:release=260[m];"
                "[v][f][m]amix=inputs=3:duration=first:normalize=0")
    else:
        mix += "[v];[v][f]amix=inputs=2:duration=first:normalize=0"
    mix += f",atrim=0:{total:.2f},afade=t=out:st={total - 0.35:.2f}:d=0.35,alimiter=limit=0.89:level=false[a]"
    cmd += ["-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.2f}", "-movflags", "+faststart", out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for n in range(int(total * FPS)):
            t = n / FPS
            c = film.frame(t)
            if t < t_hook_end:
                put(c, big, W / 2, 820, scale=1.0 + 0.10 * (1 - out_cubic(t / 0.25)), angle=-2)
                k = (t - 0.4) / 0.35
                put(c, msg, W / 2, 250 - 260 * (1 - out_back(k, 1.2)), alpha=min(1, max(0, k * 3)))
            elif t < t_cta:
                if card:
                    k = (t - at[1]) / 0.3
                    put(c, card, W / 2, 270, scale=1.5 - 0.5 * out_back(k), alpha=min(1, k * 3))
                    for t0, s, y in chips:
                        k = (t - t0) / 0.26
                        if k > 0:
                            put(c, s, W / 2, y, scale=0.5 + 0.5 * out_back(k), alpha=min(1, k * 3))
                for t0, t1, rank, badge, name, info in ranks:
                    if t0 <= t < t1:
                        k = (t - t0) / 0.3
                        slide = 700 * (1 - out_cubic(k))
                        put(c, name, W / 2 + slide, 440)
                        put(c, badge, W / 2, 222, scale=1.7 - 0.7 * out_back(k), alpha=min(1, k * 3), angle=8)
                        y = 440 + name.height - 20
                        for q, s in enumerate(info):
                            kk = (t - t0 - 0.3 - 0.16 * q) / 0.24
                            put(c, s, W / 2, y, scale=0.5 + 0.5 * out_back(kk), alpha=min(1, max(0, kk * 3)))
                            y += s.height - 36
            else:
                lt = t - t_cta
                put(c, follow, W / 2, 600, scale=out_back(lt / 0.3), alpha=min(1, lt * 8))
                k = (lt - 0.55) / 0.35
                put(c, send, W / 2, 775, scale=0.6 + 0.4 * out_back(k), alpha=min(1, max(0, k * 3)), angle=-2)
                put(c, plane, W / 2 + 14 * math.sin(lt * 7), 1055 + 10 * math.sin(lt * 9), scale=out_back(k), alpha=min(1, max(0, k * 3)),
                    angle=8 * math.sin(lt * 7))
            caps.draw(c, t)
            put(c, brand, W / 2, 168)
            put(c, note, W / 2, 1452, alpha=0.85)
            enc.stdin.write(c.tobytes())
    finally:
        film.close()
        enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg could not write the Reel")
    print(f"[REEL] {out} {total:.1f}s, {len(cuts)} shots, music {mid if track else 'none'}, cover at {cover:.1f}s")
    return out, int(cover * 1000), caption(jobs, mode, seed, still)


if __name__ == "__main__":
    from job_facts import enrich
    from post_to_telegram import big_first
    rows = json.load(open(sys.argv[1], encoding="utf-8"))
    print(make_job_reel(enrich(big_first(rows)), sys.argv[2], sys.argv[3])[2])
