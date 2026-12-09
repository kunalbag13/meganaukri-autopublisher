import json, os, subprocess, sys, time
import torch, torchaudio as ta
from chatterbox.tts import ChatterboxTTS
from faster_whisper import WhisperModel

os.makedirs("out", exist_ok=True)
# reference: 20 s of clean speech from sample 1 (and print what the samples say)
import imageio_ffmpeg
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", "tests/lab/ref/s1.mp3", "-t", "20", "-ac", "1", "-ar", "24000", "out/ref.wav"], check=True)
wm = WhisperModel("small", device="cpu", compute_type="int8")
for f in ["s1", "s2", "s3"]:
    segs, info = wm.transcribe(f"tests/lab/ref/{f}.mp3")
    print("SAMPLE", f, info.language, " ".join(s.text for s in segs)[:400])

model = ChatterboxTTS.from_pretrained(device="cpu")
lines = json.load(open("tests/lab/script.json"))
meta = []
for i, line in enumerate(lines):
    t0 = time.time()
    wav = model.generate(line, audio_prompt_path="out/ref.wav", exaggeration=0.55, cfg_weight=0.45, temperature=0.75)
    p = f"out/seg{i:02d}.wav"
    ta.save(p, wav, model.sr)
    segs, _ = wm.transcribe(p, word_timestamps=True, language="en")
    words = [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for s in segs for w in s.words]
    dur = wav.shape[-1] / model.sr
    meta.append({"i": i, "text": line, "dur": round(dur, 2), "words": words})
    print(f"seg {i} {dur:.1f}s in {time.time()-t0:.0f}s")
json.dump(meta, open("out/meta.json", "w"), indent=1)
