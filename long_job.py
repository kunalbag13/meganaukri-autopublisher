"""Make one long-form YouTube video from a script in content/long/.

  python long_job.py content/long/v01-fake-offer-letter.json

Steps: voice each chapter with Gemini TTS (voice Puck, one request per chapter, so a video with 8 chapters uses
8 of the free tier's ~10 requests a day) -> render 1920x1080 with long_video.py -> 2 thumbnails -> upload to YouTube
as PRIVATE (Kunal watches it and makes it public himself). DRY_RUN=1 renders only.

Voice text: "say" (Hindi words in Devanagari, English words in English, so Puck pronounces both well);
on-screen captions use "cap" (Roman Hinglish). If "say" is missing, "cap" is voiced.
Each chapter's wav is cached in long_out/<id>/, so a rerun after a failure does not spend the quota again.
Env: GEMINI_API_KEY (or LONG_TTS_KEY to use a separate Google project's quota), LONG_TTS_MODELS (comma list).
"""
import glob
import json
import os
import subprocess
import sys
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
MODELS = [m.strip() for m in (os.environ.get("LONG_TTS_MODELS") or "gemini-3.8-flash-tts,gemini-2.5-flash-preview-tts").split(",") if m.strip()]
# No style instruction in the prompt: the TTS model sometimes read it out loud at the start of a chapter
# (Kunal, 29 Dec 2026). Only the words to be spoken go to the model.


def pcm_to_wav(pcm, path, rate=24000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def wav_dur(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def tts(text, voice, path):
    """One Gemini TTS request (REST, v1beta); tries each model in MODELS. Raises on total failure."""
    import base64
    import requests
    key = os.environ.get("LONG_TTS_KEY") or os.environ["GEMINI_API_KEY"]
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    errs = []
    for model in MODELS:
        for attempt in range(2):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                                  json=body, timeout=300)
                if r.status_code != 200:
                    raise RuntimeError(f"{r.status_code} {r.text[:200]}")
                part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
                pcm_to_wav(base64.b64decode(part["data"]), path)
                return model
            except Exception as e:
                msg = str(e)
                errs.append(f"{model}: {msg[:200]}")
                print(f"[TTS] {model} attempt {attempt + 1}: {msg[:160]}")
                if msg[:3] == "429" and attempt == 0 and "PerDay" not in msg:
                    time.sleep(40)  # per-minute limit (3 RPM on the free tier): wait, then retry the same model
                    continue
                if msg[:3] in ("429", "404", "400", "403"):
                    break  # daily quota, unknown model or bad request: next model
                time.sleep(8)
    raise RuntimeError("TTS failed: " + " | ".join(errs))


def voice_chapters(script, outdir):
    voice = script.get("voice", "Puck")
    paths, durs = [], []
    redo = {int(x) for x in os.environ.get("LONG_REVOICE", "").replace(" ", "").split(",") if x.isdigit()}
    for i, ch in enumerate(script["chapters"]):
        p = os.path.join(outdir, f"ch{i:02d}.wav")
        if i in redo and os.path.exists(p):
            os.remove(p)  # re-voice this chapter (e.g. it fell back to another model and sounds different)
        if not os.path.exists(p):
            text = " ".join(b.get("say") or b["cap"] for b in ch["beats"])
            if DRY and not os.environ.get("GEMINI_API_KEY"):
                n = int(24000 * max(3, len(text) / 15))  # silent stand-in so the renderer can be tested offline
                pcm_to_wav(b"\x00\x00" * n, p)
            else:
                m = tts(text, voice, p)
                print(f"[TTS] chapter {i} {m} {wav_dur(p):.1f}s")
                if m != MODELS[0]:
                    print(f"::warning::chapter {i} voiced with fallback model {m}; re-run with revoice={i} later")
        paths.append(p)
        durs.append(wav_dur(p))
    return paths, durs


def join_audio(paths, out, gap=0.35):
    import imageio_ffmpeg
    lst = out + ".txt"
    sil = os.path.join(os.path.dirname(out), "gap.wav")
    pcm_to_wav(b"\x00\x00" * int(24000 * gap), sil)
    with open(lst, "w") as f:
        for p in paths:
            f.write(f"file '{os.path.abspath(p)}'\nfile '{os.path.abspath(sil)}'\n")
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-af", "loudnorm=I=-15:TP=-1.5:LRA=9", "-ar", "48000", out], check=True)
    return out


def stamp(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}" if sec < 3600 else f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def description(script, chapters):
    lines = [script.get("summary", ""), ""]
    lines += [f"{stamp(t)} {name}" for name, t in chapters if name]
    lines += ["", *script.get("description_extra", []), "",
              "Verified fresher jobs daily: https://meganaukri.in/jobs-today/?utm_source=youtube&utm_medium=video"
              f"&utm_campaign={script.get('pillar', 'long')}&utm_content={script['id']}",
              "Telegram: https://telegram.me/meganaukri",
              "WhatsApp: https://whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F", "",
              "MegaNaukri kabhi bhi job ke liye paise nahi maangta. Job seekers never pay.", ""]
    if script.get("sources"):
        lines += ["Sources (checked " + script.get("checked", "") + "):", *script["sources"]]
    return "\n".join(lines)[:4900]


STATE = os.path.join(HERE, "long_state.json")


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {"published": {}}


def today_ist():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 5.5 * 3600))


def next_script():
    """First script in content/long/queue.txt that is not in long_state.json yet (None when the queue is used up,
    or when a video already went out today, so a late backup run never posts a second one)."""
    st = load_state()
    done = st["published"]
    if st.get("pause_until", "") >= today_ist():
        print("paused until " + st["pause_until"], file=sys.stderr)
        return None
    if any(v.get("date") == today_ist() for v in done.values()):
        print("already posted today", file=sys.stderr)
        return None
    for line in open(os.path.join(HERE, "content", "long", "queue.txt"), encoding="utf-8"):
        line = line.split("#")[0].strip()
        if line and os.path.splitext(os.path.basename(line))[0] not in done:
            return line
    return None


def main(path):
    from long_video import render, thumbnail
    script = json.load(open(path, encoding="utf-8"))
    outdir = os.path.join(HERE, "long_out", script["id"])
    os.makedirs(outdir, exist_ok=True)
    paths, durs = voice_chapters(script, outdir)
    audio = join_audio(paths, os.path.join(outdir, "voice.wav"))
    music = sorted(glob.glob(os.path.join(HERE, "assets", "music", "*.mp3")))
    music = music[sum(map(ord, script["id"])) % len(music)] if (music and script.get("music", True)) else None
    t0 = time.time()
    video, chapters, total = render(script, durs, audio, os.path.join(outdir, f"{script['id']}.mp4"), music)
    print(f"[RENDER] {video} {total / 60:.1f} min in {time.time() - t0:.0f}s")
    thumbs = [thumbnail(th, os.path.join(outdir, f"thumb_{k}.jpg")) for k, th in enumerate(script.get("thumbnails", []))]
    desc = description(script, chapters)
    with open(os.path.join(outdir, "description.txt"), "w", encoding="utf-8") as f:
        f.write(script["title"] + "\n\n" + desc)
    print(desc)
    if DRY:
        print("[DRY] not uploaded")
        return
    import yt_post
    public = os.environ.get("LONG_PUBLIC") == "1"
    ok, info = yt_post.upload(video, script["title"], desc, script.get("tags", []), publish=public, shorts=False,
                              synthetic=False)
    print(f"[YOUTUBE] {'OK' if ok else 'FAILED'} {info}")
    if ok:
        st = load_state()
        st["published"][script["id"]] = {"url": info, "date": today_ist(), "title": script["title"]}
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    if ok and thumbs:
        vid = info.split("youtu.be/")[1].split()[0]
        print("[YOUTUBE]", yt_post.set_thumbnail(vid, thumbs[0]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    if sys.argv[1] == "--next":  # prints the next queued script path (empty when the queue is used up)
        print(next_script() or "")
    else:
        main(sys.argv[1])
