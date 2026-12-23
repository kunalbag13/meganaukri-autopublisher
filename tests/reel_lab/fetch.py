"""Lab only: contact sheets of stock clips (Pexels licence) and music previews (Mixkit free licence)."""
import json, os, re, subprocess, sys, requests
from concurrent.futures import ThreadPoolExecutor
import imageio_ffmpeg
from PIL import Image, ImageDraw
FF = imageio_ffmpeg.get_ffmpeg_exe(); O = "lab_out"; os.makedirs(O, exist_ok=True); os.makedirs("/tmp/v", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"}
IDS = """7581231 7581268 7581340 7581233 7581173 7581228 7581266 7581239 7581327 7581267 7581329 7581331 7581175 7581274
37222622 37222615 36092620 28837593 41767791 29511419 36849360 36064039 10352459 37349569 7065832 36337226 36302349 13885687 4605494
7970395 32244980 32244983 28154735 6145947 6145960 9346266 5483082 5981604 19063512 7652205 7652109 38868673 8705291
5552320 6414243 5989758 13929582 8151971""".split()
def one(i):
    p = f"/tmp/v/{i}.mp4"
    try:
        r = requests.get(f"https://www.pexels.com/download/video/{i}/", headers=UA, timeout=90, allow_redirects=True)
        if r.status_code != 200 or len(r.content) < 50000: return i, None, f"{r.status_code} {len(r.content)}"
        open(p, "wb").write(r.content)
        info = subprocess.run([FF, "-i", p], capture_output=True, text=True).stderr
        m = re.search(r"Duration: ([\d:.]+)", info); s = re.search(r"(\d{3,4}x\d{3,4})[ ,]", info); f = re.search(r"([\d.]+) fps", info)
        ims = []
        for t in (0.5, 3):
            q = f"/tmp/v/{i}_{t}.jpg"
            subprocess.run([FF, "-y", "-v", "error", "-ss", str(t), "-i", p, "-frames:v", "1", "-vf", "scale=180:320:force_original_aspect_ratio=increase,crop=180:320", q])
            if os.path.exists(q): ims.append(q)
        return i, ims, f"{r.url.split('?')[0]} {m and m.group(1)} {s and s.group(1)} {f and f.group(1)} {len(r.content)//1024}KB"
    except Exception as e: return i, None, str(e)[:150]
def broll():
    with ThreadPoolExecutor(6) as ex: res = list(ex.map(one, IDS))
    ok = [r for r in res if r[1]]
    for r in res: print(*[r[0], r[2]])
    W = 8
    sh = Image.new("RGB", (W * 370, (len(ok) + W - 1) // W * 345), "white"); d = ImageDraw.Draw(sh)
    for n, (i, ims, _) in enumerate(ok):
        x, y = n % W * 370, n // W * 345
        for k, q in enumerate(ims): sh.paste(Image.open(q), (x + k * 182, y + 20))
        d.text((x + 4, y + 4), i, fill="red")
    if ok: sh.save(f"{O}/sheet.jpg", quality=80)
def music():
    import html
    seen = {}
    for cat in ("hip-hop", "mood/upbeat", "mood/confident", "mood/energetic", "mood/inspiring", "electronica", "funk"):
        r = requests.get(f"https://mixkit.co/free-stock-music/{cat}/", headers=UA, timeout=40)
        t = html.unescape(r.text); print(cat, r.status_code, len(t))
        for m in re.finditer(r"https://assets\.mixkit\.co/[^\"' ]+?\.mp3", t):
            if m.group(0) not in seen:
                ctx = re.sub(r"<[^>]+>", " ", t[m.start():m.start() + 2500]); seen[m.group(0)] = re.sub(r"\s+", " ", ctx)[:170]
    for u, c in seen.items(): print(u, "|", c)
{"broll": broll, "music": music}[sys.argv[1]]()
