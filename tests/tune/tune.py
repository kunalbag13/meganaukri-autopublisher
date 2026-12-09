import json, glob
from faster_whisper import WhisperModel
wm = WhisperModel("small", device="cpu", compute_type="int8")
segs, _ = wm.transcribe("tests/tune/kunal_en_full.mp3", word_timestamps=True, language="en")
print("FULL_WORDS " + json.dumps([[w.word.strip(), round(w.start, 2), round(w.end, 2)] for s in segs for w in s.words]))
idx = json.load(open("assets/voice/cities/index.json"))
out = {}
for name, p in idx.items():
    out[name] = " ".join(s.text for s in wm.transcribe(p, language="en", initial_prompt="Indian city names.")[0]).strip()
print("CITY_JSON " + json.dumps(out))
