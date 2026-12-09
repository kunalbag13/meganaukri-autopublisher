import json, re, subprocess, time
import imageio_ffmpeg, torchaudio as ta
from chatterbox.tts import ChatterboxTTS
from faster_whisper import WhisperModel
wm = WhisperModel("small", device="cpu", compute_type="int8")
segs, _ = wm.transcribe("tests/tune/kunal_en_full.mp3", word_timestamps=True, language="en")
words = [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for s in segs for w in s.words]
print("FULL_WORDS " + json.dumps(words))
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", "assets/voice/kunal_ref_en.wav", "-ac", "1", "-ar", "24000", "ref.wav"], check=True)
model = ChatterboxTTS.from_pretrained(device="cpu")
CANDS = {
 "Gurgaon": ["Gurgaon", "Gur-gaon", "Gurugram", "Goor-gaon"],
 "Pune": ["Pune", "Poona", "Poo-nay"],
 "Bengaluru": ["Bengaluru", "Bengal-uru", "Bangalore"],
 "Hyderabad": ["Hyderabad", "Hy-der-abad"],
 "Chennai": ["Chennai", "Chen-nai"],
 "Noida": ["Noida", "Noy-da"],
 "Mumbai": ["Mumbai", "Mum-bai"],
 "Kolkata": ["Kolkata", "Kol-kata"],
 "Delhi": ["Delhi", "New Delhi"],
 "freshers": ["freshers", "fresh-ers", "fresh grads"],
}
res = {}
for target, vs in CANDS.items():
    for v in vs:
        t0 = time.time()
        wav = model.generate(f"Next, this company is hiring {v} right now.", audio_prompt_path="ref.wav",
                             exaggeration=0.6, cfg_weight=0.4, temperature=0.7)
        ta.save("t.wav", wav, model.sr)
        heard = " ".join(s.text for s in wm.transcribe("t.wav", language="en")[0]).strip()
        res.setdefault(target, []).append([v, heard])
        print(f"TUNE {target} | {v} | heard: {heard} ({time.time()-t0:.0f}s)")
print("TUNE_JSON " + json.dumps(res))
