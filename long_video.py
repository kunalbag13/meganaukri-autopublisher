"""Long-form YouTube video renderer (16:9, 1920x1080, 30 fps) for MegaNaukri.

Input: a script (content/long/*.json) whose chapters were voiced by long_job.py, so each chapter has a wav and a
duration. Every beat of a chapter has on-screen text ("cap", Roman Hinglish, also used for captions and timing) and
a visual ("show"). Beat timing = chapter duration split by caption length.

Visual types: title, chapter, stat, list, compare, email, quote, steps, cta.
Frames are drawn with Pillow and piped to ffmpeg. Frames whose animations have finished are cached, so a 7-minute
video renders in a few minutes on a GitHub runner.
"""
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFilter

from reel import F, ffmpeg_bin, rgb, wrap

W, H, FPS = 1920, 1080, 30
BG1, BG2 = rgb("#0A0F1F"), rgb("#121B36")
TXT, MUT = rgb("#FFFFFF"), rgb("#9AA7C7")
ACC = rgb("#FACC15")      # MegaNaukri yellow
RED, GRN = rgb("#F87171"), rgb("#4ADE80")
CARD = (255, 255, 255, 16)
ANIM = 0.45               # seconds an element takes to slide/fade in
BOLD, XB, SEMI, MED = "InterDisplay-ExtraBold.otf", "InterDisplay-Black.otf", "Inter-SemiBold.otf", "Inter-Medium.otf"


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def col(name):
    return {"red": RED, "green": GRN, "acc": ACC, "white": TXT, "muted": MUT}.get(name or "acc", ACC)


# ---------------------------------------------------------------- static layers
def background():
    g = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / H
        g.putpixel((0, y), tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3)))
    im = g.resize((W, H)).convert("RGBA")
    glow = Image.new("RGBA", (W // 4, H // 4), (0, 0, 0, 0))  # glow drawn at quarter size, then scaled up
    d = ImageDraw.Draw(glow)
    d.ellipse((W // 4 - 170, -90, W // 4 + 60, 120), fill=ACC + (38,))
    d.ellipse((-80, H // 4 - 110, 150, H // 4 + 80), fill=(59, 130, 246, 40))
    glow = glow.filter(ImageFilter.GaussianBlur(40)).resize((W, H), Image.BILINEAR)
    im.alpha_composite(glow)
    return im


def chrome(base, chapter_label):
    """Brand mark top-left, chapter name top-right."""
    im = base.copy()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((70, 52, 118, 100), radius=12, fill=ACC)
    d.text((94, 76), "M", font=F(XB, 32), fill=BG1, anchor="mm")
    d.text((134, 76), "MegaNaukri", font=F(BOLD, 34), fill=TXT, anchor="lm")
    if chapter_label:
        d.text((W - 70, 76), chapter_label.upper(), font=F(SEMI, 24), fill=MUT, anchor="rm")
    return im


# ---------------------------------------------------------------- element helpers
class El:
    """One drawable element with an appear time (seconds from beat start)."""

    def __init__(self, img, x, y, at=0.0, dy=40):
        self.img, self.x, self.y, self.at, self.dy = img, x, y, at, dy

    def draw(self, canvas, t):
        p = (t - self.at) / ANIM
        if p <= 0:
            return
        e = ease(p)
        im = self.img
        if e < 0.999:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * e)))
        canvas.alpha_composite(im, (int(self.x), int(self.y + self.dy * (1 - e))))


def text_img(lines, fnt, fill, align="l", spacing=1.18, max_w=None):
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lh = int(fnt.size * spacing)
    w = max_w or max(int(d.textlength(l, font=fnt)) for l in lines) + 8
    im = Image.new("RGBA", (w + 8, lh * len(lines) + int(fnt.size * 0.35)), (0, 0, 0, 0))
    dd = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        x = {"l": 4, "c": w / 2 + 4}[align]
        dd.text((x, i * lh), l, font=fnt, fill=fill, anchor="la" if align == "l" else "ma")
    return im


def fit(text, name, start, max_w, max_lines, min_size=34):
    size = start
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while size >= min_size:
        f = F(name, size)
        ls = wrap(text, f, max_w)
        if len(ls) <= max_lines and all(d.textlength(l, font=f) <= max_w for l in ls):
            return f, ls
        size -= 4
    f = F(name, min_size)
    return f, wrap(text, f, max_w)[:max_lines]


def card(w, h, fill=CARD, outline=None, radius=26):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill,
                                         outline=outline, width=3 if outline else 0)
    return im


def mark(kind, size=54):
    """Red cross, green tick or yellow number badge drawn as shapes (fonts have no emoji)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = {"x": RED, "ok": GRN}.get(kind, ACC)
    d.ellipse((0, 0, size - 1, size - 1), fill=c + (40,), outline=c, width=3)
    s = size
    if kind == "x":
        d.line((s * .32, s * .32, s * .68, s * .68), fill=c, width=5)
        d.line((s * .68, s * .32, s * .32, s * .68), fill=c, width=5)
    elif kind == "ok":
        d.line((s * .28, s * .52, s * .44, s * .68, s * .72, s * .34), fill=c, width=5, joint="curve")
    else:
        d.text((s / 2, s / 2), str(kind), font=F(BOLD, int(s * .5)), fill=c, anchor="mm")
    return im


# ---------------------------------------------------------------- scenes
TOP, BOT = 150, 860  # content area (captions live below BOT)


def scene(show, dur):
    """Returns a list of El for one beat. Appear times are spread over the beat for lists/steps."""
    k = show.get("type")
    els = []
    cx = W // 2
    if k == "title":
        y = TOP + 60
        if show.get("kicker"):
            f = F(SEMI, 40)
            els.append(El(text_img([show["kicker"].upper()], f, col(show.get("color"))), 160, y, 0.0))
            y += 80
        f, ls = fit(show["text"], XB, 112, W - 320, 3, 60)
        els.append(El(text_img(ls, f, TXT), 160, y, 0.15))
        y += int(f.size * 1.18) * len(ls) + 30
        if show.get("sub"):
            f2, l2 = fit(show["sub"], MED, 44, W - 320, 2)
            els.append(El(text_img(l2, f2, MUT), 160, y, 0.35))
    elif k == "chapter":
        f = F(SEMI, 34)
        els.append(El(text_img([show.get("label", "").upper()], f, ACC, "c", max_w=W - 200), 100, 340, 0.0))
        f2, ls = fit(show["text"], XB, 104, W - 300, 2, 60)
        im = text_img(ls, f2, TXT, "c", max_w=W - 200)
        els.append(El(im, 100, 410, 0.12))
        bar = card(220, 10, fill=ACC + (255,), radius=5)
        els.append(El(bar, cx - 110, 410 + im.height + 30, 0.3, dy=0))
    elif k == "stat":
        c = col(show.get("color"))
        f = F(XB, 220)
        els.append(El(text_img([show["value"]], f, c, "c", max_w=W - 200), 100, TOP + 70, 0.0, dy=60))
        f2, ls = fit(show["label"], BOLD, 62, W - 360, 3, 40)
        els.append(El(text_img(ls, f2, TXT, "c", max_w=W - 200), 100, TOP + 360, 0.2))
        if show.get("source"):
            els.append(El(text_img(["Source: " + show["source"]], F(MED, 28), MUT, "c", max_w=W - 200), 100, BOT - 70, 0.4))
    elif k in ("list", "steps"):
        items = show["items"]
        n = len(items)
        y = TOP + 10
        if show.get("title"):
            f, ls = fit(show["title"], BOLD, 64, W - 320, 1, 44)
            els.append(El(text_img(ls, f, ACC if k == "steps" else TXT), 160, y, 0.0))
            y += 110
        fsz = 54 if n <= 4 else (46 if n <= 6 else 40)
        lead = 0.4
        for i, it in enumerate(items):
            at = lead + (dur - lead - 1.0) * i / max(n, 1) if show.get("reveal", True) else 0.1 * i
            kind = (i + 1) if k == "steps" else show.get("mark", "x")
            if isinstance(it, dict):
                kind, it = it.get("mark", kind), it["text"]
            f, ls = fit(it, SEMI, fsz, W - 440, 2, 30)
            ti = text_img(ls, f, TXT)
            ms = int(fsz * 1.25)
            els.append(El(mark(kind, ms), 160, y + max(0, (int(f.size * 1.18) - ms) // 2) + 4, at, dy=0))
            els.append(El(ti, 160 + ms + 34, y, at, dy=24))
            y += max(ti.height, ms) + (34 if n <= 4 else 22)
    elif k == "compare":
        rows = show["rows"]
        colw = (W - 360) // 2
        heads = [(show.get("left", "FAKE"), RED, "x"), (show.get("right", "REAL"), GRN, "ok")]
        for j, (hd, c, mk) in enumerate(heads):
            x = 160 + j * (colw + 40)
            hdr = card(colw, 84, fill=c + (40,), outline=c, radius=20)
            ImageDraw.Draw(hdr).text((colw // 2, 42), hd.upper(), font=F(BOLD, 40), fill=c, anchor="mm")
            els.append(El(hdr, x, TOP + 10, 0.05 * j, dy=20))
        n = len(rows)
        rh = min(130, (BOT - TOP - 130) // max(n, 1))
        for i, (a, b) in enumerate(rows):
            at = 0.4 + (dur - 1.4) * i / max(n, 1)
            for j, txt in enumerate((a, b)):
                x = 160 + j * (colw + 40)
                f, ls = fit(txt, SEMI, 46, colw - 120, 2, 30)
                box = card(colw, rh - 16)
                box.alpha_composite(mark("x" if j == 0 else "ok", 46), (22, (rh - 16 - 46) // 2))
                ti = text_img(ls, f, TXT)
                box.alpha_composite(ti, (86, max(4, (rh - 16 - ti.height) // 2)))
                els.append(El(box, x, TOP + 120 + i * rh, at + 0.12 * j, dy=20))
    elif k == "email":
        cw = 1500
        body_f = F(MED, 40)
        nb = sum(len(wrap(l, body_f, cw - 80)) for l in show.get("body", []))
        ch = 300 + nb * 56 + len(show.get("body", [])) * 10 + (130 if show.get("stamp") else 0)
        im = card(cw, ch, fill=(255, 255, 255, 240), radius=22)
        d = ImageDraw.Draw(im)
        dark, grey = (17, 24, 39), (100, 116, 139)
        d.rounded_rectangle((0, 0, cw - 1, 70), radius=22, fill=(226, 232, 240))
        d.rectangle((0, 40, cw - 1, 70), fill=(226, 232, 240))
        for i, c in enumerate(((239, 68, 68), (234, 179, 8), (34, 197, 94))):
            d.ellipse((26 + i * 34, 24, 48 + i * 34, 46), fill=c)
        y = 100
        d.text((40, y), "From:", font=F(SEMI, 36), fill=grey)
        name, addr = show.get("from_name", ""), show["from"]
        d.text((170, y), name, font=F(BOLD, 36), fill=dark)
        x2 = 170 + d.textlength(name + "  ", font=F(BOLD, 36))
        bad = show.get("bad", True)
        d.text((x2, y), f"<{addr}>", font=F(BOLD, 36), fill=(220, 38, 38) if bad else (22, 163, 74))
        y += 62
        d.text((40, y), "Subject:", font=F(SEMI, 36), fill=grey)
        d.text((210, y), show.get("subject", ""), font=F(BOLD, 36), fill=dark)
        y += 84
        d.line((40, y - 16, cw - 40, y - 16), fill=(226, 232, 240), width=2)
        for line in show.get("body", []):
            for l in wrap(line, body_f, cw - 80):
                d.text((40, y), l, font=body_f, fill=dark)
                y += 56
            y += 8
        els.append(El(im, (W - cw) // 2, TOP + 20, 0.0))
        if show.get("stamp"):
            sf = F(XB, 76)
            sw = int(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(show["stamp"], font=sf)) + 90
            st = Image.new("RGBA", (sw, 150), (0, 0, 0, 0))
            sd = ImageDraw.Draw(st)
            c = RED if bad else GRN
            sd.rounded_rectangle((6, 6, sw - 6, 144), radius=18, outline=c, width=10)
            sd.text((sw // 2, 75), show["stamp"], font=sf, fill=c, anchor="mm")
            st = st.rotate(-12, expand=True, resample=Image.BICUBIC)
            els.append(El(st, (W + cw) // 2 - st.width - 10, TOP + 20 + ch - st.height + 30, min(1.6, dur * 0.45), dy=0))
    elif k == "quote":
        cw = W - 360
        f, ls = fit("“" + show["text"] + "”", SEMI, 54, cw - 120, 5, 34)
        ti = text_img(ls, f, TXT)
        ch = ti.height + 200
        im = card(cw, ch, outline=ACC + (120,))
        im.alpha_composite(ti, (60, 60))
        ImageDraw.Draw(im).text((60, ch - 90), "— " + show.get("by", ""), font=F(BOLD, 36), fill=ACC)
        els.append(El(im, 180, max(TOP, (TOP + BOT - ch) // 2), 0.0))
        if show.get("source"):
            els.append(El(text_img([show["source"]], F(MED, 26), MUT), 180, BOT - 50, 0.3, dy=0))
    elif k == "cta":
        f, ls = fit(show["text"], XB, 96, W - 300, 2, 56)
        els.append(El(text_img(ls, f, TXT, "c", max_w=W - 200), 100, TOP + 90, 0.0))
        y = TOP + 120 + int(f.size * 1.2) * len(ls) + 40
        for i, line in enumerate(show.get("lines", [])):
            pill = card(1100, 92, fill=ACC + (34,), outline=ACC, radius=46)
            ImageDraw.Draw(pill).text((550, 46), line, font=F(BOLD, 40), fill=TXT, anchor="mm")
            els.append(El(pill, cx - 550, y + i * 116, 0.3 + 0.25 * i))
    return center(els)


def center(els):
    """Shift the whole block so it sits in the middle of the content area."""
    if not els:
        return els
    top = min(e.y for e in els)
    bot = max(e.y + e.img.height for e in els)
    shift = (TOP + BOT) // 2 - (top + bot) // 2
    if top + shift < TOP - 40:
        shift = TOP - 40 - top
    for e in els:
        e.y += shift
    return els


# ---------------------------------------------------------------- captions
def caption_chunks(words, max_chars=44):
    """words: [(word, start, end)] -> [(text, start, end)] in short readable chunks."""
    out, cur = [], []
    for w in words:
        cur.append(w)
        txt = " ".join(x[0] for x in cur)
        if len(txt) >= max_chars or re.search(r"[.?!:]$", w[0]):
            out.append((txt, cur[0][1], cur[-1][2]))
            cur = []
    if cur:
        out.append((" ".join(x[0] for x in cur), cur[0][1], cur[-1][2]))
    return out


def caption_img(text):
    f = F(BOLD, 44)
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = int(d.textlength(text, font=f))
    im = Image.new("RGBA", (tw + 64, 76), (0, 0, 0, 0))
    dd = ImageDraw.Draw(im)
    dd.rounded_rectangle((0, 0, tw + 63, 75), radius=18, fill=(0, 0, 0, 170))
    dd.text((32, 38), text, font=f, fill=TXT, anchor="lm")
    return im


# ---------------------------------------------------------------- timeline + render
def timeline(script, chapter_durs, gap=0.35):
    """Beat start/end times and caption words. Beat share of its chapter = caption length share."""
    beats, words, chapters, t = [], [], [], 0.0
    for ch, dur in zip(script["chapters"], chapter_durs):
        chapters.append((ch.get("title", ""), t))
        lens = [max(len(b.get("cap", "")), 8) for b in ch["beats"]]
        tot = sum(lens)
        bt = t
        for b, L in zip(ch["beats"], lens):
            d = dur * L / tot
            beats.append({"start": bt, "end": bt + d, "show": b["show"], "label": ch.get("title", "")})
            ws = b.get("cap", "").split()
            wl = [len(w) + 1 for w in ws]
            wt, acc_ = sum(wl) or 1, bt
            for w, l in zip(ws, wl):
                words.append((w, acc_, acc_ + d * l / wt))
                acc_ += d * l / wt
            bt += d
        t += dur + gap
    if beats:
        beats[-1]["end"] = t
    return beats, words, chapters, t


def render(script, chapter_durs, audio, out, music=None):
    beats, words, chapters, total = timeline(script, chapter_durs)
    base = background()
    chromes = {}
    caps = caption_chunks(words)
    cap_imgs = {}
    built = []
    for b in beats:
        dur = b["end"] - b["start"]
        els = scene(b["show"], dur)
        last = max([e.at for e in els] + [0]) + ANIM
        built.append((b, els, sorted(e.at for e in els), last))
    n = int(total * FPS) + 1
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", audio]
    if music:
        cmd += ["-stream_loop", "-1", "-i", music, "-filter_complex",
                "[2:a]volume=0.06,afade=t=in:d=2[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-shortest", "-movflags", "+faststart", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    bi, ci, cache = 0, 0, {}
    for fi in range(n):
        t = fi / FPS
        while bi < len(built) - 1 and t >= built[bi][0]["end"]:
            bi += 1
            cache.clear()
        b, els, ats, last = built[bi]
        lt = t - b["start"]
        visible = sum(1 for a in ats if a < lt)
        settled = all(lt <= a or lt >= a + ANIM for a in ats)
        key = visible if settled else None
        if key is not None and key in cache:
            frame = cache[key].copy()
        else:
            lab = b["label"]
            if lab not in chromes:
                chromes[lab] = chrome(base, lab)
            frame = chromes[lab].copy()
            for e in els:
                e.draw(frame, lt)
            if key is not None:
                cache[key] = frame.copy()
        while ci < len(caps) - 1 and t >= caps[ci][2]:
            ci += 1
        ct = caps[ci] if caps else None
        if ct and ct[1] - 0.05 <= t <= ct[2] + 0.25:
            if ct[0] not in cap_imgs:
                cap_imgs = {ct[0]: caption_img(ct[0])}
            ci_ = cap_imgs[ct[0]]
            frame.alpha_composite(ci_, ((W - ci_.width) // 2, 925))
        d = ImageDraw.Draw(frame)
        d.rectangle((0, H - 8, int(W * t / total), H), fill=ACC)
        p.stdin.write(frame.convert("RGB").tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return out, chapters, total


# ---------------------------------------------------------------- thumbnail
def _icon(kind, size=400):
    """Simple drawn icon for the red thumbnail (no photos of people)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    red, grey, dark = (220, 30, 40), (190, 196, 206), (120, 130, 145)
    if kind in ("resume_x", "checklist"):
        x0, y0, x1, y1 = 40, 10, size - 40, size - 10
        d.rounded_rectangle((x0 + 14, y0 + 16, x1 + 14, y1 + 16), radius=18, fill=(90, 0, 8, 160))
        d.rounded_rectangle((x0, y0, x1, y1), radius=18, fill=(244, 245, 248))
        if kind == "resume_x":
            d.ellipse((x0 + 34, y0 + 30, x0 + 104, y0 + 100), fill=grey)
        for i in range(8):
            y = y0 + 130 + i * 32
            w = (x1 - x0 - 80) * (0.95 if i % 2 == 0 else 0.7)
            lx = x0 + (90 if kind == "checklist" else 40)
            d.rounded_rectangle((lx, y, lx + w - (50 if kind == "checklist" else 0), y + 12), radius=6,
                                fill=dark if i % 3 == 0 else grey)
            if kind == "checklist":
                d.line((x0 + 38, y + 6, x0 + 50, y + 18, x0 + 72, y - 8), fill=(30, 170, 80), width=8)
        if kind == "resume_x":
            d.line((x0 + 30, y0 + 40, x1 - 30, y1 - 40), fill=red, width=26)
            d.line((x1 - 30, y0 + 40, x0 + 30, y1 - 40), fill=red, width=26)
    elif kind in ("chat", "question"):
        d.rounded_rectangle((44, 70, size - 30, size - 120), radius=40, fill=(90, 0, 8, 160))
        d.rounded_rectangle((30, 54, size - 44, size - 136), radius=40, fill=(244, 245, 248))
        d.polygon([(90, size - 140), (80, size - 50), (170, size - 140)], fill=(244, 245, 248))
        if kind == "question":
            d.text((size / 2 - 7, (size - 82) / 2), "?", font=F(XB, 230), fill=red, anchor="mm")
        else:
            for i, w in enumerate((0.8, 0.6, 0.7)):
                d.rounded_rectangle((80, 120 + i * 50, 80 + (size - 200) * w, 140 + i * 50), radius=10,
                                    fill=dark if i == 0 else grey)
    return im.rotate(-8, resample=Image.BICUBIC, expand=True)


def thumbnail(th, out):
    """1280x720 red style (Kunal OK'd, 29 Dec 2026): text left, drawn icon right, no photos of people.
    th: {"small": "...", "big": "...", "badge": "...", "icon": "resume_x|checklist|chat|question"}"""
    tw, h = 1280, 720
    g = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / h
        g.putpixel((0, y), (int(214 - 70 * t), int(28 - 14 * t), int(36 - 16 * t)))
    im = g.resize((tw, h)).convert("RGBA")
    glow = Image.new("RGBA", (tw // 4, h // 4), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-60, -60, 180, 120), fill=(255, 120, 90, 120))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(25)).resize((tw, h)))
    ic = _icon(th.get("icon", "resume_x"))
    im.alpha_composite(ic, (tw - ic.width + 30, (h - ic.height) // 2 - 10))
    d = ImageDraw.Draw(im)
    y = 64
    if th.get("small"):
        s = th["small"].upper()
        f, _ = fit(s, XB, 50, 760, 1, 30)
        w = d.textlength(s, font=f)
        d.rounded_rectangle((70, y - 8, 70 + w + 36, y + f.size + 12), radius=12, fill=(15, 15, 20))
        d.text((88, y), s, font=f, fill=ACC)
        y += 120
    f, ls = fit(th["big"], XB, 156, 700, 2 if th.get("badge") else 3, 64)
    for i, l in enumerate(ls):
        fill = ACC if i == len(ls) - 1 else (255, 255, 255)
        d.text((76 + 5, y + 6), l, font=f, fill=(60, 0, 0))
        d.text((76, y), l, font=f, fill=fill)
        y += int(f.size * 1.08)
    if th.get("badge"):
        bf = F(XB, 50)
        bw = int(d.textlength(th["badge"], font=bf)) + 64
        d.rounded_rectangle((80, h - 136, 80 + bw, h - 50), radius=18, fill=(255, 255, 255))
        d.text((80 + bw / 2, h - 93), th["badge"], font=bf, fill=(200, 20, 30), anchor="mm")
    d.rounded_rectangle((tw - 300, h - 110, tw - 254, h - 64), radius=10, fill=ACC)
    d.text((tw - 277, h - 87), "M", font=F(XB, 30), fill=(15, 15, 20), anchor="mm")
    d.text((tw - 240, h - 87), "MegaNaukri", font=F(BOLD, 34), fill=(255, 255, 255), anchor="lm")
    im.convert("RGB").save(out, quality=92)
    return out
