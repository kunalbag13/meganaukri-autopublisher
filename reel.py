"""Reel (9:16, 1080x1920) from the carousel slides + royalty-free music in assets/music/.

Cover 2.6 s, each company 1.5 s, outro 2.4 s, quick slide/zoom transitions, music starts at the
track's first loud part and fades out. Needs ffmpeg (preinstalled on GitHub runners).
"""
import glob
import os
import random
import subprocess
import tempfile

from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
FPS = 30
T = 0.35  # transition length


def frame(slide, out):
    """Put the 4:5 slide on a 9:16 canvas: blurred copy of itself behind, slide centred."""
    im = Image.open(slide).convert("RGB")
    if im.size == (W, H):
        im.save(out, quality=95)
        return
    bg = im.resize((W, int(im.height * W / im.width * 1.45))).filter(ImageFilter.GaussianBlur(40))
    top = (bg.height - H) // 2
    bg = bg.crop((0, top, W, top + H))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.35)
    y = (H - im.height) // 2
    bg.paste(im, (0, y))
    bg.save(out, quality=95)


def loud_start(track):
    """Seconds where the track first gets loud (skip slow intros)."""
    try:
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", track, "-t", "60", "-ac", "1", "-ar", "8000",
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        win = 4000  # 0.5 s
        rms = np.array([np.sqrt(np.mean(a[i:i + win] ** 2)) for i in range(0, len(a) - win, win)])
        if not len(rms):
            return 0.0
        thr = 0.8 * np.percentile(rms, 95)
        idx = int(np.argmax(rms >= thr))
        return max(0.0, idx * 0.5 - 0.5)
    except Exception:
        return 0.0


def pick_track(seed):
    tracks = sorted(glob.glob(os.path.join(HERE, "assets", "music", "*.mp3")))
    if not tracks:
        return None
    return tracks[seed % len(tracks)]


def make_reel(slides, out="reel.mp4", seed=0):
    n = len(slides)
    durs = [2.6] + [1.5] * (n - 2) + [2.4] if n > 2 else [2.6] * n
    tmp = tempfile.mkdtemp()
    frames = []
    for i, s in enumerate(slides):
        f = os.path.join(tmp, f"f{i:02d}.jpg")
        frame(s, f)
        frames.append(f)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for f, d in zip(frames, durs):
        cmd += ["-loop", "1", "-t", f"{d + T:.2f}", "-i", f]
    track = pick_track(seed)
    if track:
        cmd += ["-ss", f"{loud_start(track):.2f}", "-i", track]
    trans = ["slideleft", "smoothleft", "slideleft", "circleopen", "slideleft", "smoothleft", "slideleft",
             "slideleft", "smoothleft", "slideleft"]
    parts = []
    for i, d in enumerate(durs):
        # gentle push-in on every slide
        z = f"[{i}:v]scale={W * 2}:{H * 2},zoompan=z='min(1+0.0009*on,1.06)':d={int((d + T) * FPS)}:" \
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},setsar=1,format=yuv420p[v{i}]"
        parts.append(z)
    last, off = "v0", 0.0
    for i in range(1, len(durs)):
        off += durs[i - 1]
        parts.append(f"[{last}][v{i}]xfade=transition={trans[(i - 1) % len(trans)]}:duration={T}:offset={off:.2f}[x{i}]")
        last = f"x{i}"
    total = sum(durs) + T
    if track:
        parts.append(f"[{len(durs)}:a]atrim=0:{total:.2f},afade=t=in:d=0.3,afade=t=out:st={total - 1.2:.2f}:d=1.2,"
                     f"volume=0.9[a]")
    cmd += ["-filter_complex", ";".join(parts), "-map", f"[{last}]"]
    if track:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-t", f"{total:.2f}", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    return out, (os.path.basename(track) if track else None)


if __name__ == "__main__":
    import sys
    from carousel import make_carousel
    from datetime import datetime
    demo = [{"company": "Infosys", "role": "Systems Engineer"}, {"company": "TCS", "role": "Graduate Trainee"},
            {"company": "Accenture", "role": "Associate Software Engineer"}, {"company": "Capgemini", "role": "Analyst"},
            {"company": "Wipro", "role": "Project Engineer"}]
    slides, hook, theme = make_carousel(demo, "/tmp/reelslides", datetime(2026, 12, 8, 19), height=1920)
    print(make_reel(slides, sys.argv[1] if len(sys.argv) > 1 else "/tmp/reel.mp4", int(sys.argv[2]) if len(sys.argv) > 2 else 0))
