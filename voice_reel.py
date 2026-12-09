"""Voice-over jobs Reel (1080x1920): Kunal's cloned voice + one scene per job with every key detail,
word-by-word karaoke captions synced to the voice. Scenes are timed by the voice segments.

Input: list of voice segments [{dur, words:[[w,s,e]...]}] (seg 0 = hook, 1..n = jobs, last = CTA) + jobs data.
"""
import math
import os
import subprocess

from PIL import Image, ImageDraw

from reel import (F, W, H, FPS, Background, ffmpeg_bin, fit_lines, out_back, out_cubic, pick_track, pill_sprite, put,
                  rgb, sprite)

GAP = 0.22  # silence between voice segments
SAFE_BOT = 420


def timeline(segs):
    t, out = 0.0, []
    for s in segs:
        out.append((t, t + s["dur"]))
        t += s["dur"] + GAP
    return out, t + 0.6


def info_row(label, value, fl, fv, lab_col, val_col):
    """'LOCATION' small label + value, as one sprite."""
    a = sprite(label, fl, lab_col)
    b = sprite(value, fv, val_col)
    im = Image.new("RGBA", (max(a.width, b.width), a.height + b.height - 4), (0, 0, 0, 0))
    im.alpha_composite(a, (0, 0))
    im.alpha_composite(b, (0, a.height - 4))
    return im


def build_scenes(jobs, theme, segs, date):
    txt, acc, mut = rgb(theme[3]), rgb(theme[2]), rgb(theme[4])
    dark = (15, 23, 42) if sum(acc) > 450 else (255, 255, 255)
    times, total = timeline(segs)
    scenes = []

    # hook
    top = jobs[0]
    pill = pill_sprite(f"{date}  •  Off-Campus Jobs", F("Inter-Bold.otf", 34), dark, bg=acc)
    fb, bl = fit_lines(top["company"], "InterDisplay-Black.otf", 230, W - 160, 2, 110)
    big = [sprite(l, fb, acc) for l in bl]
    k1 = sprite("is hiring", F("InterDisplay-ExtraBold.otf", 84), txt)
    k2f, k2l = fit_lines(top.get("hook_line", ""), "Poppins-Bold.ttf", 58, W - 160, 2, 40)
    k2 = [sprite(l, k2f, txt) for l in k2l]
    chips = []
    cf = F("Poppins-Bold.ttf", 46)
    x, y = 80, 0
    for j in jobs[1:]:
        s = pill_sprite(j["company"], cf, txt, outline=mut, h=84)
        if x + s.width > W - 80:
            x, y = 80, y + 104
        chips.append((s, x, y))
        x += s.width + 16
    plus = sprite(f"+ {len(jobs) - 1} more companies", F("InterDisplay-ExtraBold.otf", 56), txt)

    def hook(c, t, lt):
        put(c, pill, 80, 270, alpha=out_cubic(lt / 0.3))
        yy = 420
        for s in big:
            put(c, s, 80, yy, scale=1.5 - 0.5 * out_back(lt / 0.4, 1.4), alpha=out_cubic(lt * 3))
            yy += int(fb.size * 1.0)
        put(c, k1, 80, yy + 10, alpha=out_cubic((lt - 0.35) / 0.3))
        yy += 120
        for s in k2:
            put(c, s, 80, yy, alpha=out_cubic((lt - 0.7) / 0.3))
            yy += int(k2f.size * 1.3)
        yy += 50
        put(c, plus, 80, yy, alpha=out_cubic((lt - 2.6) / 0.3))
        yy += 100
        for i, (s, x, cy) in enumerate(chips):
            k = (lt - 2.8 - i * 0.18) / 0.25
            put(c, s, x, yy + cy, scale=out_back(k), alpha=out_cubic(k * 2))
    scenes.append(hook)

    # one scene per job
    fl, fv = F("Inter-Bold.otf", 25), F("Poppins-Bold.ttf", 40)
    for n, j in enumerate(jobs, 1):
        num = sprite(f"{n:02d}", F("InterDisplay-Black.otf", 170), acc)
        fc, cl = fit_lines(j["company"], "InterDisplay-Black.otf", 140, W - 160, 1, 92)
        if len(cl) > 1 or ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(cl[0], font=fc) > W - 160:
            fc, cl = fit_lines(j["company"], "InterDisplay-Black.otf", 100, W - 160, 2, 70)
        comp = [sprite(l, fc, txt) for l in cl]
        fr, rl = fit_lines(j["role"], "Poppins-Medium.ttf", 50, W - 160, 1, 34)
        role = [sprite(l, fr, mut) for l in rl]
        rows = [("LOCATION", j["location"]), ("ELIGIBILITY", j["eligibility"]), ("EXPERIENCE", j["experience"]),
                ("LAST DATE", j.get("last_date") or "Not mentioned – apply early"), ("SALARY", j.get("salary") or "Not disclosed")]
        cards = []
        for lab, val in rows:
            fvv, vl = fit_lines(val, "Poppins-Bold.ttf", 40, W - 240, 1, 28)
            cards.append((lab, info_row(lab, vl[0], fl, fvv, acc, txt)))

        def job_scene(c, t, lt, num=num, comp=comp, role=role, cards=cards, fc=fc, fr=fr):
            put(c, num, 80 - 100 * (1 - out_cubic(lt / 0.3)), 262, alpha=out_cubic(lt / 0.3))
            yy = 452
            for i, s in enumerate(comp):
                put(c, s, 80 + 200 * (1 - out_cubic((lt - 0.05 - i * 0.06) / 0.3)), yy,
                    alpha=out_cubic((lt - 0.05) / 0.25))
                yy += int(fc.size * 1.02)
            for s in role:
                put(c, s, 80, yy + 6, alpha=out_cubic((lt - 0.3) / 0.3))
                yy += int(fr.size * 1.3)
            yy += 30
            d = ImageDraw.Draw(c)
            for i, (lab, s) in enumerate(cards):
                k = (lt - 0.6 - i * 0.28) / 0.3
                if k <= 0:
                    continue
                a = out_cubic(k)
                box = Image.new("RGBA", (W - 160, s.height + 26), (0, 0, 0, 0))
                bd = ImageDraw.Draw(box)
                bd.rounded_rectangle((0, 0, box.width - 1, box.height - 1), radius=22,
                                     fill=(255, 255, 255, int(20 * a)), outline=mut + (int(110 * a),), width=2)
                bd.rectangle((0, 14, 6, box.height - 14), fill=acc + (int(255 * a),))
                put(c, box, 80 + 60 * (1 - a), yy, alpha=a)
                put(c, s, 112 + 60 * (1 - a), yy + 11, alpha=a)
                yy += box.height + 10
        scenes.append(job_scene)

    # CTA
    l1 = sprite("Salary not disclosed?", F("InterDisplay-Black.otf", 84), txt)
    l2 = sprite("Apply early.", F("InterDisplay-Black.otf", 110), acc)
    ap = pill_sprite("All apply links in bio  ↑", F("InterDisplay-ExtraBold.otf", 54), dark, bg=acc, pad=56, h=126)
    sends = [sprite("Send this to a friend who needs a job", F("Poppins-Medium.ttf", 46), txt),
             sprite("Follow @offcampusjob  •  11 AM & 7 PM", F("Poppins-Bold.ttf", 46), txt)]

    def cta(c, t, lt):
        put(c, l1, 80, 420, alpha=out_cubic(lt / 0.3))
        put(c, l2, 80, 530, scale=1.3 - 0.3 * out_back((lt - 0.4) / 0.35), alpha=out_cubic((lt - 0.4) / 0.3))
        k = (lt - 2.0) / 0.3
        pulse = 1 + 0.03 * math.sin(max(0, lt - 2.4) * 8)
        put(c, ap, W // 2, 760, scale=out_back(k) * pulse, alpha=out_cubic(k * 2), anchor="c")
        for i, s in enumerate(sends):
            kk = (lt - 3.6 - i * 1.0) / 0.3
            put(c, s, 80, 960 + i * 90, alpha=out_cubic(kk))
    scenes.append(cta)
    return scenes, times, total


def captions(c, t, segs, times, theme):
    acc, txt = rgb(theme[2]), rgb(theme[3])
    dark = (15, 23, 42) if sum(acc) > 450 else (255, 255, 255)
    idx = None
    for i, (a, b) in enumerate(times):
        if a <= t <= b + GAP:
            idx = i
    if idx is None:
        return
    a, _ = times[idx]
    words = [(w, a + s, a + e) for w, s, e in segs[idx]["words"]]
    if not words:
        return
    # show the current 3-6 word phrase (short chunks read better on Reels)
    cur = max([i for i, w in enumerate(words) if w[1] <= t] or [0])
    start = (cur // 5) * 5
    chunk = words[start:start + 5]
    f = F("InterDisplay-ExtraBold.otf", 62)
    d = ImageDraw.Draw(c)
    sp = d.textlength(" ", font=f) * 1.6
    widths = [d.textlength(w[0], font=f) for w in chunk]
    total = sum(widths) + sp * (len(chunk) - 1)
    scale = min(1.0, (W - 140) / total)
    if scale < 1:
        f = F("InterDisplay-ExtraBold.otf", int(62 * scale))
        sp *= scale
        widths = [d.textlength(w[0], font=f) for w in chunk]
        total = sum(widths) + sp * (len(chunk) - 1)
    y = H - SAFE_BOT - 20
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle(((W - total) / 2 - 34, y - 52, (W + total) / 2 + 34, y + 52), radius=26, fill=(0, 0, 0, 165))
    said = [w for w in chunk if w[1] <= t]
    chunk_active = said[-1] if said and t < said[-1][2] + 0.3 else None
    x = (W - total) / 2
    for (w, s, e), ww in zip(chunk, widths):
        if (w, s, e) == chunk_active:
            ld.rounded_rectangle((x - 10, y - 40, x + ww + 10, y + 40), radius=14, fill=acc + (255,))
            col = dark
        else:
            col = txt if t >= s else (150, 160, 180)
        ld.text((x, y), w, font=f, fill=col, anchor="lm")
        x += ww + sp
    c.alpha_composite(layer)


def make_voice_reel(jobs, segs, seg_wavs, theme, out, date, seed=0):
    scenes, times, total = build_scenes(jobs, theme, segs, date)
    bg = Background(theme)
    acc = rgb(theme[2])
    brand = sprite("MegaNaukri", F("InterDisplay-ExtraBold.otf", 36), rgb(theme[3]))
    since = sprite("· Since 2019", F("Inter-Medium.otf", 30), rgb(theme[4]))
    # voice track: segments joined with gaps
    concat = "voice_concat.wav"
    parts, filt = [], []
    for i, p in enumerate(seg_wavs):
        parts += ["-i", p]
        filt.append(f"[{i}:a]aresample=44100,apad=pad_dur={GAP}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(seg_wavs))) + f"concat=n={len(seg_wavs)}:v=0:a=1[v]")
    subprocess.run([ffmpeg_bin(), "-y", "-v", "error", *parts, "-filter_complex", ";".join(filt), "-map", "[v]", concat], check=True)
    track = pick_track(seed)
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", concat]
    if track:
        cmd += ["-ss", "5", "-i", track, "-filter_complex",
                f"[2:a]volume=0.09,afade=t=in:d=1,afade=t=out:st={total - 1.5:.2f}:d=1.5[m];"
                f"[1:a]volume=1.5,apad[v];[v][m]amix=inputs=2:duration=first:normalize=0,atrim=0:{total:.2f}[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total:.2f}", "-movflags", "+faststart", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = len(scenes)
    for fi in range(int(total * FPS)):
        t = fi / FPS
        idx = max([i for i, (a, _) in enumerate(times) if a <= t] or [0])
        a, b = times[idx]
        c = bg.frame(t)
        scenes[idx](c, t, t - a)
        nxt = times[idx + 1][0] if idx + 1 < n else total
        if idx < n - 1 and nxt - t < 0.12:
            c = Image.blend(bg.frame(t), c, max(0.0, (nxt - t) / 0.12))
        dr = ImageDraw.Draw(c)
        gap, x0 = 10, 60
        wseg = (W - 120 - gap * (n - 1)) / n
        for i in range(n):
            x = x0 + i * (wseg + gap)
            dr.rounded_rectangle((x, 150, x + wseg, 158), radius=4, fill=(255, 255, 255, 70))
            s0 = times[i][0]
            s1 = times[i + 1][0] if i + 1 < n else total
            frac = max(0.0, min(1.0, (t - s0) / (s1 - s0)))
            if frac > 0:
                dr.rounded_rectangle((x, 150, x + wseg * frac, 158), radius=4, fill=acc)
        c.alpha_composite(brand, (80, 190))
        c.alpha_composite(since, (80 + brand.width + 10, 196))
        captions(c, t, segs, times, theme)
        p.stdin.write(c.convert("RGB").tobytes())
    p.stdin.close()
    p.wait()
    return out
