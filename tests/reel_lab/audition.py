"""Voice audition: same two lines (Hinglish + Indian English) with every free candidate, then a Whisper round trip."""
import base64, glob, json, os, sys, time, traceback, wave
import urllib.request
O = "lab_out"
HI = "यार, campus placement नहीं हुआ? Tension मत ले! Infosys freshers को hire कर रहा है, Pune में। 2025 और 2026 batch, दोनों apply कर सकते हैं। Last date thirty first December है। Link bio में है, और ये reel उस दोस्त को भेज जिसे job चाहिए।"
EN = "No campus placement? Relax, watch this. Infosys is hiring freshers in Pune. 2025 and 2026 batch, both can apply. Last date is thirty first December. Link is in our bio, and send this to the friend who really needs a job."
STYLE = ("Read this like a young, energetic Indian creator talking to a friend in an Instagram reel. Fast, warm, punchy, "
         "natural Indian accent, a tiny pause after the first question, no announcer voice:\n\n")
def save(pcm, p, sr=24000):
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
def step(name, fn):
    t = time.time()
    try:
        fn(); print(f"[OK] {name} {time.time()-t:.1f}s", flush=True)
    except Exception as e:
        print(f"[FAIL] {name} {str(e)[:300]}", flush=True)
def gemini():
    import requests
    H = {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}
    b = "https://generativelanguage.googleapis.com/v1beta/models"
    ms = [m["name"].split("/")[1] for m in requests.get(b + "?pageSize=200", headers=H, timeout=60).json().get("models", [])]
    print("TTS models:", [m for m in ms if "tts" in m], "| music:", [m for m in ms if "lyria" in m])
    def g(model, voice, text, out):
        r = requests.post(f"{b}/{model}:generateContent", headers=H, timeout=200, json={"contents": [{"parts": [{"text": STYLE + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}})
        if r.status_code != 200: raise RuntimeError(f"{r.status_code} {r.text[:900]}")
        save(base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]), out)
    for m, v in [("gemini-3.8-flash-lite-tts", "Puck"), ("gemini-3.8-flash-lite-tts", "Kore"), ("gemini-2.5-flash-preview-tts", "Puck")]:
        for l, t in (("hi", HI), ("en", EN)):
            step(f"{m} {v} {l}", lambda: g(m, v, t, f"{O}/{m}_{v}_{l}.wav"))
def gem2():
    """3.8 models: style goes in metadata, never in the text (Interactions API)."""
    import requests
    def g(model, voice, text, out):
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/interactions", timeout=200,
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json={"model": model,
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [{"type": "speech_metadata",
             "style": "young energetic Indian creator talking to a friend in an Instagram reel, fast, warm, punchy, natural Indian accent"}]}]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}})
        if r.status_code != 200: raise RuntimeError(f"{r.status_code} {r.text[:700]}")
        a = [c for st in r.json()["steps"] if st["type"] == "model_output" for c in st["content"] if c["type"] == "audio"][-1]
        d = base64.b64decode(a["data"])
        if d[:4] == b"RIFF": open(out, "wb").write(d)
        else: save(d, out)
    m = "gemini-3.8-flash-lite-tts"
    for v, l, t in (("Puck", "hi", HI), ("Puck", "en", EN), ("Sadachbia", "hi", HI)):
        step(f"{m} {v} {l} (style in metadata)", lambda: g(m, v, t, f"{O}/{m}_{v}_meta_{l}.wav"))
def kokoro():
    import soundfile as sf
    from kokoro_onnx import Kokoro
    rel = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        if not os.path.exists("/tmp/" + f): urllib.request.urlretrieve(rel + f, "/tmp/" + f)
    k = Kokoro("/tmp/kokoro-v1.0.onnx", "/tmp/voices-v1.0.bin")
    def g(v, lang, t, out):
        a, sr = k.create(t, voice=v, speed=1.1, lang=lang); sf.write(out, a, sr)
    for v in ("hm_omega", "hm_psi", "hf_alpha"):
        step(f"kokoro {v} hi", lambda: g(v, "hi", HI, f"{O}/kokoro_{v}_hi.wav"))
        step(f"kokoro {v} en", lambda: g(v, "en-us", EN, f"{O}/kokoro_{v}_en.wav"))
    step("kokoro am_michael en", lambda: g("am_michael", "en-us", EN, f"{O}/kokoro_am_michael_en.wav"))
def supertonic():
    from supertonic import TTS
    t = TTS(auto_download=True)
    print("supertonic voices", getattr(t, "voice_style_names", None))
    def g(v, lang, text, out):
        w, d = t.synthesize(text, voice_style=t.get_voice_style(voice_name=v), lang=lang); t.save_audio(w, out)
    for v in ("M1", "M3", "F1"):
        step(f"supertonic {v} hi", lambda: g(v, "hi", HI, f"{O}/supertonic_{v}_hi.wav"))
        step(f"supertonic {v} en", lambda: g(v, "en", EN, f"{O}/supertonic_{v}_en.wav"))
def chatterbox():
    import torchaudio as ta
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    m = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    for l, t in (("hi", HI), ("en", EN)):
        step(f"chatterbox-ml {l}", lambda: ta.save(f"{O}/chatterbox_{l}.wav", m.generate(t, language_id=l), m.sr))
def score():
    import re, difflib
    from faster_whisper import WhisperModel
    w = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
    n = lambda s: re.sub(r"[^\w\s]", " ", s.lower()).split()
    for p in sorted(glob.glob(O + "/*.wav")):
        l = p[-6:-4]; ref = HI if l == "hi" else EN
        with wave.open(p) as f: d = f.getnframes() / f.getframerate()
        s, _ = w.transcribe(p, language=l); h = " ".join(x.text for x in s)
        print(f"{os.path.basename(p):50s} {d:5.1f}s match={difflib.SequenceMatcher(None, n(ref), n(h)).ratio():.2f} | {h[:260]}", flush=True)
for a in sys.argv[1:]:
    try: globals()[a]()
    except Exception: traceback.print_exc()
