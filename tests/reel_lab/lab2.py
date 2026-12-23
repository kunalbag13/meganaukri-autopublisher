import glob, json, os, re, subprocess, sys, html, requests, numpy as np
import imageio_ffmpeg
from concurrent.futures import ThreadPoolExecutor
FF = imageio_ffmpeg.get_ffmpeg_exe(); O = "lab_out"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"}
def pcm(p, sr=16000, t=120):
    return np.frombuffer(subprocess.run([FF, "-v", "error", "-i", p, "-t", str(t), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True).stdout, np.int16).astype(np.float32) / 32768
def score():
    import difflib
    sys.path.insert(0, "tests/reel_lab")
    from audition import HI, EN
    from faster_whisper import WhisperModel
    w = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
    n = lambda s: re.sub(r"[^\w\s]", " ", s.lower()).split()
    for p in sorted(glob.glob("prev/lab_out/*.wav")):
        l = p[-6:-4]; ref = HI if l == "hi" else EN; a = pcm(p)
        s, _ = w.transcribe(a, language=l); h = " ".join(x.text for x in s)
        f0 = []
        for i in range(0, len(a) - 800, 320):
            x = a[i:i + 800] - a[i:i + 800].mean()
            if np.sqrt((x ** 2).mean()) < 0.02: continue
            c = np.correlate(x, x, "full")[799:]; k = 40 + int(np.argmax(c[40:230]))
            if c[k] > 0.45 * c[0]: f0.append(16000 / k)
        st = 12 * np.log2(np.array(f0) / np.median(f0)) if f0 else np.zeros(1)
        print(f"{os.path.basename(p):46s} {len(a)/16000:5.1f}s match={difflib.SequenceMatcher(None, n(ref), n(h)).ratio():.2f} pitch={np.median(f0) if f0 else 0:.0f}Hz var={np.percentile(st,90)-np.percentile(st,10):.1f}st | {h[:230]}", flush=True)
def music():
    names = {}
    for cat in ("hip-hop", "mood/upbeat", "mood/confident", "mood/energetic", "funk"):
        t = html.unescape(requests.get(f"https://mixkit.co/free-stock-music/{cat}/", headers=UA, timeout=40).text)
        for m in re.finditer(r'\{[^{}]*?"(?:title|name)":"([^"]+)"[^{}]*?https://assets\.mixkit\.co/music/(\d+)/', t): names[m.group(2)] = m.group(1)
        if not names:
            i = t.find("assets.mixkit.co/music/"); print(cat, "ctx:", t[max(0, i - 500):i + 200].replace("\n", " "))
    ids = "738 369 349 431 101 301 282 400 699 32 839 288 31 1140 158 1001 1091 1183 935 173 200 77 131 1012 1048".split()
    def one(i):
        p = f"/tmp/{i}.mp3"; r = requests.get(f"https://assets.mixkit.co/music/{i}/{i}.mp3", headers=UA, timeout=60)
        open(p, "wb").write(r.content); a = pcm(p, 8000)
        env = np.sqrt((a[:len(a) // 80 * 80].reshape(-1, 80) ** 2).mean(1)); on = np.maximum(0, np.diff(env)); x = on - on.mean()
        n = len(x); ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * n)) ** 2)[:n]; lag = 38 + int(np.argmax(ac[38:86]))
        sm = np.convolve(env, np.ones(100) / 100, "same"); st = int(np.argmax(sm > 0.8 * np.percentile(sm, 95)))
        sp = np.abs(np.fft.rfft(a[st * 80:st * 80 + 80000])) ** 2; fr = np.fft.rfftfreq(len(a[st * 80:st * 80 + 80000]), 1 / 8000)
        mid = sp[(fr > 300) & (fr < 3400)].sum() / sp.sum()
        return f"{i:5s} {names.get(i,'?'):28s} bpm={6000/lag:.0f} pulse={ac[lag]/ac[0]:.2f} loudstart={st/100:.1f}s mid_share={mid:.2f} dur={len(a)/8000:.0f}"
    with ThreadPoolExecutor(6) as ex:
        for l in ex.map(one, ids): print(l, flush=True)
def clips():
    ids = "7581268 32244980 32244983 7581228 9346266 36092620 37222615 36302349 13885687 37349569 7065832 36064039 5483082 19063512 7652205 7581331 7581233 7581173 7581267 7581329 7581327 7581340".split()
    def one(i):
        r = requests.get(f"https://www.pexels.com/download/video/{i}/", headers=UA, timeout=120); p = f"/tmp/{i}.mp4"; open(p, "wb").write(r.content)
        subprocess.run([FF, "-y", "-v", "error", "-i", p, "-t", "6", "-an", "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30", "-c:v", "libx264", "-crf", "25", "-preset", "veryfast", f"{O}/{i}.mp4"])
        return i, r.status_code, len(r.content)
    with ThreadPoolExecutor(4) as ex:
        for l in ex.map(one, ids): print(*l)
def batch():
    H = {"Authorization": "Bearer " + os.environ["GH_TOKEN"]}; import io, zipfile
    b = "https://api.github.com/repos/kunalbag13/meganaukri-autopublisher/actions/artifacts"
    for a in requests.get(b + "?name=batch&per_page=6", headers=H).json()["artifacts"]:
        if a["expired"]: continue
        z = requests.get(a["archive_download_url"], headers=H)
        d = json.loads(zipfile.ZipFile(io.BytesIO(z.content)).read("published_today.json")); json.dump(d, open(f"{O}/batch_{a['created_at'][:13]}.json", "w"), indent=1)
        print(a["created_at"], [(j["company"], j["role"]) for j in d])
    import sys as s; s.path.insert(0, ".")
{"score": score, "music": music, "clips": clips, "batch": batch}[sys.argv[1]]()
