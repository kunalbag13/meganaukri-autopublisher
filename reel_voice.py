"""Voice for the job Reels: one free TTS request per Reel, with an offline fallback, plus word timings.

Order (each Gemini TTS model has its own free daily quota, so the Reels never use the long videos' model):
  gemini-3.8-flash-lite-tts -> gemini-3.1-flash-tts-preview -> gemini-2.5-pro-preview-tts -> Supertonic 3 (offline, CPU).
gemini-3.8-flash-tts and gemini-2.5-flash-preview-tts are left alone on purpose: long_job.py needs them.

Scripts are written once in Roman Hinglish (that is what the captions show). to_speech() turns the Hindi words into
Devanagari word by word, because every engine pronounces them better that way. Both versions have the same number of
words, so word timings map straight back to the captions.
"""
import base64
import os
import re
import subprocess
import time
import wave

import requests

API = "https://generativelanguage.googleapis.com/v1beta"
VOICE = os.environ.get("REEL_VOICE", "Puck")
MODELS = [m.strip() for m in (os.environ.get("REEL_TTS_MODELS") or
          "gemini-3.8-flash-lite-tts,gemini-3.1-flash-tts-preview,gemini-2.5-pro-preview-tts").split(",") if m.strip()]
STYLE = ("young energetic Indian creator talking to a close friend in an Instagram reel, fast, warm, punchy, "
         "natural Indian accent")

HINDI = {k: v for k, v in (p.split("=") for p in """
aaj=आज aage=आगे aata=आता aati=आती aaya=आया aayi=आयी abhi=अभी apne=अपने apply=apply aur=और baad=बाद baaki=बाकी bas=बस
batayi=बतायी batao=बताओ bhai=भाई bhej=भेज bhi=भी chahiye=चाहिए chaiye=चाहिए chalu=चालू dekh=देख dhoondta=ढूंढता do=दो
dost=दोस्त din=दिन ek=एक ghar=घर ghoom=घूम haath=हाथ hai=है hain=हैं hi=ही ho=हो hua=हुआ isko=इसको jagah=जगह jisko=जिसको
jo=जो ka=का kar=कर karna=करना karte=करते ke=के ki=की ko=को koi=कोई kya=क्या kuch=कुछ lagi=लगी lena=लेना liye=लिए
maangte=मांगते mat=मत mein=में mil=मिल nahi=नहीं ne=ने pata=पता pe=पे par=पर phir=फिर pooch=पूछ rahe=रहे rahi=रही raha=रहा
rok=रोक roz=रोज़ ruk=रुक sab=सब sabse=सबसे sach=सच sakte=सकते sau=सौ se=से tak=तक tension=tension tera=तेरा tere=तेरे toh=तो
tu=तू tujhe=तुझे us=उस usko=उसको wo=वो woh=वो yahan=यहाँ yaar=यार ye=ये zaroor=ज़रूर
""".split())}


def to_speech(text):
    """'Campus placement nahi hua?' -> 'Campus placement नहीं हुआ?' (company names, roles and cities stay as they are)."""
    def one(w):
        m = re.match(r"^(\W*)([A-Za-z]+)(\W*)$", w)
        if not m or m.group(2) != m.group(2).lower() and m.group(2)[1:] != m.group(2)[1:].lower():
            return w
        return m.group(1) + HINDI.get(m.group(2).lower(), m.group(2)) + m.group(3)
    return " ".join(one(w) for w in text.split())


def ffmpeg_bin():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def save_audio(data, path):
    """3.8 models return a finished WAV, older ones raw 24 kHz PCM."""
    if data[:4] == b"RIFF":
        with open(path, "wb") as f:
            f.write(data)
        return
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(data)


def gemini(model, text, path):
    """3.8 models read the text word for word, so the style travels as metadata; older ones take it in the prompt."""
    head = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"}
    if "-3.8-" in model:
        r = requests.post(f"{API}/interactions", headers=head, timeout=180, json={
            "model": model, "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": VOICE}]}})
        if r.status_code != 200:
            raise RuntimeError(f"{r.status_code} {r.text[:160]}")
        parts = [c for s in r.json()["steps"] if s.get("type") == "model_output" for c in s["content"] if c.get("type") == "audio"]
        data = parts[-1]["data"]
    else:
        r = requests.post(f"{API}/models/{model}:generateContent", headers=head, timeout=180, json={
            "contents": [{"parts": [{"text": f"Read this like a {STYLE}:\n\n{text}"}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE}}}}})
        if r.status_code != 200:
            raise RuntimeError(f"{r.status_code} {r.text[:160]}")
        data = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
    save_audio(base64.b64decode(data), path)


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(text):
    """2026 -> twenty-twenty-six (one word, so the timings still line up). The offline voice garbles digits."""
    def two(n):
        return ONES[n] if n < 20 else TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")

    def one(m):
        n = int(m.group(0))
        if 2010 <= n <= 2099:
            return f"twenty-{two(n % 100)}"
        return two(n) if n < 100 else m.group(0)
    return re.sub(r"(?<![\d.,])\d+(?![\d,]|\.\d)", one, text)


def supertonic(text, path):
    text = number_words(text)
    from supertonic import TTS
    t = TTS(auto_download=True)
    wav, _ = t.synthesize(text, voice_style=t.get_voice_style(voice_name=os.environ.get("REEL_VOICE_OFFLINE", "M1")), lang="hi")
    t.save_audio(wav, path)


def duration(path):
    out = subprocess.run([ffmpeg_bin(), "-i", path, "-f", "null", "-"], capture_output=True, text=True).stderr
    h, m, s = re.findall(r"time=(\d+):(\d+):([\d.]+)", out)[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def speak(text, path, tempo=1.06):
    """Voice the whole script. Returns [(caption word, start, end)]. Raises only when every engine fails."""
    say, raw, errs = to_speech(text), path + ".raw.wav", []
    n = len(text.split())
    jobs = [(m, lambda m=m: gemini(m, say, raw)) for m in MODELS] if os.environ.get("GEMINI_API_KEY") else []
    for name, fn in jobs + [("supertonic-3", lambda: supertonic(say, raw))]:
        for attempt in range(2):
            try:
                fn()
                d = duration(raw)
                if not n * 0.17 < d < n * 0.75:  # cut off, or it read something that is not in the script
                    raise RuntimeError(f"odd length {d:.1f}s for {n} words")
                # trim silence at both ends, a touch faster, even loudness
                subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", raw, "-af",
                                "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08,areverse,"
                                "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
                                f"atempo={tempo},highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,"
                                "loudnorm=I=-15:TP=-1.5:LRA=7", "-ar", "48000", "-ac", "1", path], check=True)
                words, heard = timings(path, text)
                wrong = [x for x in re.findall(r"\b20\d\d\b", text) if heard and x not in heard]
                if wrong:  # a wrong batch year would mislead people: try the next engine
                    raise RuntimeError(f"years not heard clearly: {wrong}")
                print(f"[VOICE] {name} {duration(path):.1f}s for {n} words")
                return words
            except Exception as e:
                errs.append(f"{name}: {str(e)[:200]}")
                print(f"[VOICE] {errs[-1]}")
                if str(e)[:3] in ("400", "403", "404", "429"):
                    break
                time.sleep(6)
    raise RuntimeError("no voice: " + " | ".join(errs)[:600])


# ---------------------------------------------------------------- word timings
_DEV = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहक़ज़ड़ढ़फ़", "kkggncccjntttttttttnppbbmyrlvsssh"))
_DEV.update({"क": "k", "ख": "k", "ग": "g", "घ": "g", "च": "c", "छ": "c", "ज": "j", "झ": "j", "ट": "t", "ठ": "t", "ड": "d", "ढ": "d",
             "ण": "n", "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n", "प": "p", "फ": "p", "ब": "b", "भ": "b", "म": "m", "य": "y",
             "र": "r", "ल": "l", "व": "v", "श": "s", "ष": "s", "स": "s", "ह": "h", "ं": "n", "ँ": "n"})


def skeleton(w):
    """Rough consonant key, so 'पुणे' and 'Pune' or 'नहीं' and 'nahi' look alike."""
    w = "".join(_DEV.get(c, c if c.isascii() else "") for c in w.lower())
    w = re.sub(r"[^a-z0-9]", "", w)
    w = w.replace("ph", "p").replace("sh", "s").replace("ch", "c").replace("w", "v").replace("z", "j").replace("f", "p").replace("q", "k")
    head = w[:1] if w[:1] in "aeiou" else ""
    return head + re.sub(r"[aeiou]", "", w) or w


def align(words, heard, total):
    """words: script words; heard: [(text, start, end)]. Global alignment, gaps filled by word length."""
    from difflib import SequenceMatcher
    a, b = [skeleton(w) for w in words], [skeleton(h[0]) for h in heard]
    n, m = len(a), len(b)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    sim = [[(1.0 if x == y else SequenceMatcher(None, x, y).ratio()) - 0.45 for y in b] for x in a]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            S[i][j] = max(S[i + 1][j], S[i][j + 1], S[i + 1][j + 1] + sim[i][j])
    fixed, i, j = {}, 0, 0
    while i < n and j < m:
        if sim[i][j] > 0 and S[i][j] == S[i + 1][j + 1] + sim[i][j]:
            fixed[i] = (heard[j][1], heard[j][2])
            i, j = i + 1, j + 1
        elif S[i][j] == S[i + 1][j]:
            i += 1
        else:
            j += 1
    out, i, prev = [None] * n, 0, 0.0
    while i < n:
        if i in fixed:
            s, e = fixed[i]
            s = max(s, prev)
            e = max(e, s + 0.06)
            out[i], prev, i = (s, e), e, i + 1
            continue
        k = i
        while k < n and k not in fixed:
            k += 1
        end = max(fixed[k][0] if k < n else total, prev + 0.05 * (k - i))
        lens = [len(words[x]) + 2 for x in range(i, k)]
        t = prev
        for x, L in zip(range(i, k), lens):
            d = (end - prev) * L / sum(lens)
            out[x] = (t, t + d)
            t += d
        prev, i = end, k
    return out, len(fixed) / max(1, n)


def timings(path, text):
    """([(caption word, start, end)], what Whisper heard) for the finished voice track."""
    words, total, said = text.split(), duration(path), ""
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("REEL_ASR", "large-v3-turbo"), device="cpu", compute_type="int8")
        segs, _ = model.transcribe(path, language="hi", word_timestamps=True, beam_size=1,
                                   initial_prompt=to_speech(text)[:200])
        heard = [(w.word, w.start, w.end) for s in segs for w in s.words if skeleton(w.word)]
        spans, share = align(to_speech(text).split(), heard, total)
        said = " ".join(h[0].strip() for h in heard)
        print(f"[VOICE] matched {share:.0%} of the words | heard: {said[:400]}")
        if share < 0.5:
            raise RuntimeError("too few words matched")
    except Exception as e:
        print(f"[VOICE] timing by word length ({e})")
        spans, _ = align(words, [], total)
    return [(w, s, e) for w, (s, e) in zip(words, spans)], said
