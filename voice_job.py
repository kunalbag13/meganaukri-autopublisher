"""7 PM voice-over Reel: the evening job batch read out in Kunal's cloned voice (Chatterbox, MIT, CPU),
posted to Instagram (Reel + Story) and Facebook (Reel). Runs after the daily workflow (workflow_run).
Fallback: the normal motion Reel. Never touches Telegram or the website posts.

Env: WP_URL, WP_USER, WP_APP_PASSWORD, META_PAGE_TOKEN, FB_PAGE_ID, IG_TOKEN, GEMINI_API_KEY,
     TELEGRAM_BOT_TOKEN + ADMIN_CHAT_ID (alerts), FORCE=1 (run outside the evening slot), DRY_RUN=1.
"""
import html
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone

import requests

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
REF = "assets/voice/kunal_ref_en.wav"  # Kunal, English, energetic (9 Dec recording)  # Kunal's own voice sample (his consent, his account)
WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight"]


def admin(text):
    print(f"[ADMIN] {text}")
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("ADMIN_CHAT_ID")
    if tok and chat and not DRY:
        try:
            requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data={"chat_id": chat, "text": text[:3500]}, timeout=20)
        except Exception:
            pass


# ---------------------------------------------------------------- 1. the batch that was just published
def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", s or ""))).strip()


def section(content, hid):
    m = re.search(r'id="%s"[^>]*>.*?</h2>(.*?)(<h2|$)' % hid, content, re.S)
    return clean(m.group(1))[:600] if m else ""


def fetch_batch():
    """published_today.json (artifact of the daily run) + salary / last date from the live posts."""
    src = "published_today.json"
    if not os.path.exists(src) and DRY:
        src = "tests/batch_sample.json"  # dry-run test data (9 Dec 11 AM batch)
    batch = json.load(open(src, encoding="utf-8"))
    wp = os.environ["WP_URL"].rstrip("/")
    try:
        r = requests.get(f"{wp}/wp-json/wp/v2/posts", params={"per_page": 12, "orderby": "date", "order": "desc",
                         "_fields": "link,content"}, auth=(os.environ["WP_USER"], os.environ["WP_APP_PASSWORD"]), timeout=60)
        content = {p["link"].rstrip("/"): p["content"]["rendered"] for p in r.json()}
    except Exception as e:
        print(f"[WARN] could not read posts: {e}")
        content = {}
    jobs = []
    for b in batch:
        c = content.get(b["post_url"].rstrip("/"), "")
        text = clean(c)
        ld = re.search(r"(?:last date|apply by|deadline)[^0-9A-Za-z]{0,20}([0-9]{1,2}\s*[A-Za-z]{3,9},?\s*20[0-9]{2}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s*20[0-9]{2})",
                       text, re.I)
        parts = [x.strip() for x in b.get("post_title", "").split("|")]
        jobs.append({"company": b["company"], "role": b["role"],
                     "location": b.get("city") or (parts[1] if len(parts) > 1 else "") or b.get("location") or "India",
                     "experience": parts[2] if len(parts) > 2 else (b.get("job_type") or ""),
                     "elig_raw": b.get("eligibility") or section(c, "eligibility"), "salary_raw": section(c, "salary"),
                     "last_date": ld.group(1) if ld else None, "post_url": b["post_url"]})
    print(f"[VOICE] batch of {len(jobs)} from published_today.json")
    return jobs[:5]


# ---------------------------------------------------------------- 2. short facts (Gemini, validated; regex fallback)
DEG = [("B.E", r"\bB\.?\s?E\b"), ("B.Tech", r"\bB\.?\s?Tech"), ("M.Tech", r"\bM\.?\s?Tech"), ("MCA", r"\bMCA\b"),
       ("BCA", r"\bBCA\b"), ("B.Sc", r"\bB\.?\s?Sc"), ("M.Sc", r"\bM\.?\s?Sc"), ("MBA", r"\bMBA\b"), ("B.Com", r"\bB\.?\s?Com"),
       ("BBA", r"\bBBA\b"), ("Bachelor's", r"\bbachelor"), ("Master's", r"\bmaster"), ("Any graduate", r"\bany (graduate|degree)|\bgraduates?\b"), ("12th pass", r"\b12th|higher secondary|secondary school")]


def short_elig(raw, extra=""):
    """'Educational qualification: B.E / B.Tech ...' -> 'B.E / B.Tech · 2025, 2026 batch' (only what the text says)."""
    t = re.sub(r"^\s*(educational )?qualifications?\s*:\s*", "", raw or "", flags=re.I)
    found = []
    for name, rx in DEG:
        if re.search(rx, t, re.I) and name not in found:
            found.append(name)
    if "B.E" in found and "B.Tech" in found:
        found[found.index("B.E")] = "B.E/B.Tech"
        found.remove("B.Tech")
    if "Any graduate" in found and any(x not in ("Any graduate", "12th pass") for x in found):
        found.remove("Any graduate")
    if found and re.search(r"(?i:computer science)|\bCSE?\b|\bIT\b", t):
        found[-1] += " (CS/IT)"
    years = sorted(set(re.findall(r"\b(202[3-9])\b", t + " " + extra)))
    out = " / ".join(found[:3]) or (re.split(r"[.;(]", t)[0].strip()[:30] if t else "Check full details")
    if years and "batch" in (t + extra).lower():
        out += " · " + ", ".join(years) + " batch"
    out = out.strip()
    if len(out) > 42:
        out = out[:42].rsplit(" ", 1)[0].rstrip(" ,/·")
    return out


def short_salary(raw):
    if not raw or re.search(r"not (officially |publicly )?(been )?(disclosed|mentioned|specified|shared|listed)|does not (mention|state|disclose|specify)",
                            raw, re.I):
        return "Not disclosed"
    m = re.search(r"(₹|rs\.?|inr)\s?[0-9][0-9,.]*\s*(lpa|lakh[s]?|per annum|/month|per month)?(\s*(-|to)\s*(₹|rs\.?|inr)?\s?[0-9][0-9,.]*\s*(lpa|lakh[s]?)?)?",
                  raw, re.I)
    return m.group(0).strip()[:30] if m else "Not disclosed"


def shorten(jobs):
    for j in jobs:
        j["eligibility"] = short_elig(j["elig_raw"], j["experience"])
        j["salary"] = short_salary(j["salary_raw"])
        j["experience"] = j["experience"] or "Freshers"
    return jobs


# ---------------------------------------------------------------- 3. script (deterministic, so nothing is made up)
SAY = {"Wipro": "Vipro", "Genpact": "Jen-pact", "Infosys": "Infosis", "TCS": "T.C.S", "HCL": "H.C.L", "HCLTech": "H.C.L Tech",
       "LTIMindtree": "L.T.I Mindtree", "EY": "E.Y", "KPMG": "K.P.M.G", "PwC": "P.W.C", "IBM": "I.B.M", "SAP": "S.A.P"}


def speakable(s):
    def ordn(n):
        n = int(n)
        return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    s = re.sub(r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d\d\b",
               lambda m: f"the {ordn(m.group(1))} of {m.group(2)}", s)
    s = re.sub(r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+20\d\d\b",
               lambda m: f"the {ordn(m.group(1))} of {m.group(2)}", s)
    tens = {"2": "twenty", "3": "thirty"}
    ones = ["", "-one", "-two", "-three", "-four", "-five", "-six", "-seven", "-eight", "-nine"]
    s = re.sub(r"\b20([2-3])(\d)\b", lambda m: f"twenty {tens[m.group(1)]}{ones[int(m.group(2))]}", s)
    s = s.replace(" & ", " and ")
    s = re.sub(r"(\d+)\s*-\s*(\d+)", r"\1 to \2", s)
    s = re.sub(r"\bYrs?\b", "years", s, flags=re.I)
    s = re.sub(r"\bExp\b", "experience", s, flags=re.I)
    for a, b in [("Jan", "January"), ("Feb", "February"), ("Mar", "March"), ("Apr", "April"), ("Jun", "June"),
                 ("Jul", "July"), ("Aug", "August"), ("Sep", "September"), ("Sept", "September"), ("Oct", "October"),
                 ("Nov", "November"), ("Dec", "December")]:
        s = re.sub(rf"\b{a}\b", b, s)
    s = s.replace("·", ",").replace("/", " or ").replace("B.Tech", "B Tech").replace("M.Tech", "M Tech")
    s = re.sub(r"\b(ECE|EEE|CSE|IT|CS|MCA|BCA)\b", lambda m: ".".join(m.group(1)) if m.group(1) not in ("CS",) else "C.S", s)
    s = re.sub(r"\bfreshers\b", "fresh graduates", s, flags=re.I)  # the model mispronounces 'freshers'
    s = re.sub(r"\bGurgaon\b", "Gurugram", s)
    s = re.sub(r"\bPune\b", "Poona", s)
    s = re.sub(r"\bAMTS\b", "A.M.T.S", s)
    for k, v in SAY.items():
        s = re.sub(rf"\b{re.escape(k)}\b", v, s)
    return s


def fresher(j):
    return bool(re.search(r"fresher|\b0\s*[-–to]+\s*\d|up to \d+ months|new grad|20(2[5-9])", j["experience"] + " " + j["role"]
                          + " " + j.get("eligibility", ""), re.I))


def hook_line(j):
    return f"freshers in {j['location']}" if fresher(j) else f"in {j['location']}"


NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven", "8": "eight"}


def exp_spoken(e):
    e = e or ""
    m = re.search(r"(\d+)\s*[-–to]+\s*(\d+)\s*(year|yr)", e, re.I)
    if m:
        return f"{NUM.get(m.group(1), m.group(1))} to {NUM.get(m.group(2), m.group(2))} years of experience"
    m = re.search(r"(\d+)\s*\+\s*(year|yr)", e, re.I)
    if m:
        return f"at least {NUM.get(m.group(1), m.group(1))} year{'s' if m.group(1) != '1' else ''} of experience"
    m = re.search(r"up to (\d+) months", e, re.I)
    if m:
        return f"up to {m.group(1)} months of experience"
    return ""


def batch_spoken(j):
    ys = sorted(set(re.findall(r"\b(202[3-9])\b", j["experience"] + " " + j["eligibility"])))
    return " and ".join(ys) if ys else ""


def role_short(r):
    r = re.sub(r"\s*[–\-|(].*$", "", r).strip() or r
    return " ".join(r.split()[:5])


OPEN = ["First up,", "Next,", "Then,", "Also,", "And finally,"]
CITY_IDX = "assets/voice/cities/index.json"  # Kunal's own recordings of city names
ALIAS = {"bangalore": "Bangalore", "bengaluru": "Bengaluru", "gurgaon": "Gurgaon", "gurugram": "Gurugram", "mysore": "Mysuru",
         "mysuru": "Mysuru", "trivandrum": "Trivandrum", "thiruvananthapuram": "Trivandrum", "bombay": "Mumbai",
         "vizag": "Visakhapatnam", "baroda": "Vadodara", "cochin": "Kochi", "wfh": "Work from home",
         "work from home": "Work from home", "multiple locations": "Multiple locations", "pan india": "Pan India",
         "remote": "Remote", "hybrid": "Hybrid"}


def city_clips(location):
    """'Hyderabad & Bangalore' -> ['Hyderabad', 'Bangalore'] when Kunal recorded all of them, else None."""
    try:
        idx = json.load(open(CITY_IDX))
    except Exception:
        return None
    low = {k.lower(): k for k in idx}
    names = []
    for part in re.split(r"\s*(?:&|,|/|\band\b|\bor\b|\+)\s*", location or "", flags=re.I):
        p = part.strip().rstrip(".").lower()
        if not p:
            continue
        k = low.get(p) or (ALIAS.get(p) if ALIAS.get(p) in idx else None)
        if not k:
            return None
        names.append(k)
    return names[:3] or None


def script(jobs):
    """Conversational lines: the screen shows every detail, the voice says only what matters (like a creator, not a list)."""
    import random
    rnd = random.Random(NOW.toordinal())
    top, more = jobs[0], len(jobs) - 1
    who = "freshers " if fresher(top) else ""
    more_txt = f"{NUM.get(str(more), more)} more {'company is' if more == 1 else 'companies are'} hiring too"
    hooks = [f"Hey guys! {top['company']} is hiring {who}right now, and {more_txt}. Let's go!",
             f"Stop scrolling! {top['company']} just opened {who}jobs, and {more_txt}. Save this one.",
             f"Looking for a job? {top['company']} is hiring {who}right now, and {more_txt}. Here's the list."]
    lines = [hooks[rnd.randrange(len(hooks))] if more else f"Hey guys! {top['company']} is hiring {who}right now. Save this one."]
    for i, j in enumerate(jobs):
        op = OPEN[i] if i < len(jobs) - 1 or i == 0 else "And finally,"
        if i == len(jobs) - 1 and i != 0:
            op = "And finally,"
        co, role = j["company"], role_short(j["role"])
        art = "an" if role[:1].lower() in "aeiou" else "a"
        clips = city_clips(j["location"])
        city = "" if clips else j["location"]
        b, ex = batch_spoken(j), exp_spoken(j["experience"])
        inc = f", in {city}" if city else ""
        if b:
            body = rnd.choice([f"{co} is hiring {b} batch grads as {role}{inc}.",
                               f"{co} wants {b} graduates for {role}{inc}."])
        elif fresher(j):
            body = rnd.choice([f"{co} is looking for freshers as {role}{inc}.",
                               f"{co} has {art} {role} role for freshers{inc}."])
        elif ex:
            body = rnd.choice([f"{co} is hiring {art} {role}{inc}, with {ex}.",
                               f"{co} needs {art} {role}{inc}. You'll need {ex}."])
        else:
            body = f"{co} is hiring {art} {role}{inc}."
        extra = ""
        if j.get("last_date"):
            extra = f" Apply before {j['last_date']}, don't miss it."
        elif j["eligibility"] and j["eligibility"] not in ("Check full details",) and rnd.random() < 0.6:
            deg = re.split(r" \(| ·", j["eligibility"])[0].strip()
            deg = deg + " degree" if deg.endswith("'s") else deg
            if deg not in ("Any graduate", "12th pass"):
                extra = f" If you have a {deg}, this one's for you."
        lines.append({"cities": clips or [], "text": f"{op} {body}{extra}"})
    nd = all(j["salary"].lower().startswith("not") for j in jobs)
    tail = "" if os.path.exists(CTA_WAV) else (
        " All the links are in our bio. Send this to a friend who needs a job, and follow for new jobs every day!")
    lines.append(("Most of them haven't shared the salary yet, so apply early." if nd else "Salary details are on our website.") + tail)
    return lines


CTA_WAV, CTA_JSON = "assets/voice/kunal_cta.wav", "assets/voice/kunal_cta.json"  # Kunal's real voice, recorded 9 Dec


def add_real_cta(segs, wavs, outdir="voice_out"):
    """Append Kunal's real recorded CTA to the last (salary) segment: natural speed, his real voice."""
    if not os.path.exists(CTA_WAV):
        return segs, wavs
    import imageio_ffmpeg
    last = wavs[-1]
    out = f"{outdir}/cta_full.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", last, "-i", CTA_WAV, "-filter_complex",
                    "[0:a]aresample=24000,aformat=channel_layouts=mono,apad=pad_dur=0.3[a];[1:a]aresample=24000,"
                    "aformat=channel_layouts=mono,loudnorm=I=-18:TP=-2[b];[a][b]concat=n=2:v=0:a=1[c]", "-map", "[c]", out], check=True)
    off = segs[-1]["dur"] + 0.3
    real = json.load(open(CTA_JSON))
    segs[-1] = {"dur": round(off + real["dur"], 2), "words": segs[-1]["words"] + [[w, round(a + off, 2), round(b + off, 2)] for w, a, b in real["words"]]}
    wavs[-1] = out
    return segs, wavs


# ---------------------------------------------------------------- 4. voice
def voice(lines, outdir="voice_out"):
    import imageio_ffmpeg
    import torchaudio as ta
    from chatterbox.tts import ChatterboxTTS
    from faster_whisper import WhisperModel
    os.makedirs(outdir, exist_ok=True)
    ref = f"{outdir}/ref.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", REF, "-t", "18", "-ac", "1", "-ar", "24000", ref], check=True)
    model = ChatterboxTTS.from_pretrained(device="cpu")
    wm = WhisperModel("small", device="cpu", compute_type="int8")
    segs, wavs = [], []
    import torch
    idx = json.load(open(CITY_IDX)) if os.path.exists(CITY_IDX) else {}
    for i, item in enumerate(lines):
        t0 = time.time()
        line = item["text"] if isinstance(item, dict) else item
        cities = item.get("cities", []) if isinstance(item, dict) else []
        wav = model.generate(speakable(line), audio_prompt_path=ref, exaggeration=0.7, cfg_weight=0.35, temperature=0.8)
        tmp = f"{outdir}/tts{i:02d}.wav"
        ta.save(tmp, wav, model.sr)
        ws, _ = wm.transcribe(tmp, word_timestamps=True, language="en")
        heard = [w for s_ in ws for w in s_.words]
        sr = model.sr
        # split the script text into first sentence + rest; the city (Kunal's own voice) goes between them
        parts = re.split(r"(?<=[.!?])\s+", line, maxsplit=1)
        first, rest = parts[0], (parts[1] if len(parts) > 1 else "")
        cut = wav.shape[-1]
        if cities and rest:
            ends = [w for w in heard if w.word.strip().endswith((".", "!", "?"))]
            if ends:
                cut = min(wav.shape[-1], int((ends[0].end + 0.06) * sr))
        a1 = wav[:, :cut]
        a2 = wav[:, cut:]
        pieces, words = [a1], []
        span1 = [w for w in heard if w.end <= cut / sr + 0.02]
        s1, e1 = (span1[0].start, span1[-1].end) if span1 else (0.0, cut / sr)

        def spread(text, a, b, off):
            ws_ = text.split()
            L = [len(x) + 1 for x in ws_]
            tot, t, out = sum(L) or 1, a, []
            for x, k in zip(ws_, L):
                d = (b - a) * k / tot
                out.append([x, round(off + t, 2), round(off + t + d, 2)])
                t += d
            return out
        words += spread(first if (cities and rest) else line, s1, e1, 0.0)
        t = cut / sr
        if cities:
            gap = torch.zeros(1, int(sr * 0.25))
            pieces.append(gap)
            t += 0.25
            for c in cities:
                cw, csr = ta.load(idx[c])
                cw = ta.functional.resample(cw.mean(0, keepdim=True), csr, sr)
                words.append([c + ("," if c != cities[-1] else "!"), round(t, 2), round(t + cw.shape[-1] / sr, 2)])
                pieces += [cw, torch.zeros(1, int(sr * 0.25))]
                t += cw.shape[-1] / sr + 0.25
        if a2.shape[-1] > 0:
            span2 = [w for w in heard if w.start >= cut / sr - 0.02]
            s2, e2 = (span2[0].start - cut / sr, span2[-1].end - cut / sr) if span2 else (0.0, a2.shape[-1] / sr)
            words += spread(rest, s2, e2, t)
            pieces.append(a2)
        full = torch.cat(pieces, dim=-1)
        p = f"{outdir}/seg{i:02d}.wav"
        ta.save(p, full, sr)
        dur = full.shape[-1] / sr
        segs.append({"dur": round(dur, 2), "words": words})
        wavs.append(p)
        print(f"[VOICE] seg {i} {dur:.1f}s ({time.time() - t0:.0f}s) cities={cities} heard: {' '.join(w.word for w in heard)[:120]}")
    return segs, wavs


# ---------------------------------------------------------------- 5. post
def main():
    if NOW.hour < 15 and not os.environ.get("FORCE"):
        print("[VOICE] not the evening batch, nothing to do")
        return
    import meta_post
    from carousel import pick, story_frame
    from post_to_telegram import big_first, wp_public_url, final_message, threads_start, threads_finish
    jobs = fetch_batch()
    if len(jobs) < 2:
        print(f"[VOICE] only {len(jobs)} new posts in the last 4 h, skipping")
        return
    jobs = shorten(big_first(jobs))
    for j in jobs:
        print("[JOB]", j["company"], "|", j["role"], "|", j["location"], "|", j["eligibility"], "|", j["experience"], "|",
              j.get("last_date"), "|", j["salary"])
    theme, hook, seed = pick(NOW, len(jobs))
    stamp = NOW.strftime("%Y%m%d-%H%M")
    text = final_message(jobs)
    threads_done = False  # so the fallback reel never double-posts to Threads
    try:
        lines = script(jobs)
        segs, wavs = voice(lines)
        segs, wavs = add_real_cta(segs, wavs)
        from voice_reel import make_voice_reel
        jobs[0]["hook_line"] = hook_line(jobs[0])
        out = make_voice_reel(jobs, segs, wavs, theme, "voice_reel.mp4", NOW.strftime("%d %b"), seed=seed)
        story = story_frame(jobs, "voice_story.jpg", NOW)
        if DRY:
            print("[DRY RUN] rendered", out)
            return
        vurl = wp_public_url(out, f"voice-reel-{stamp}.mp4")
        surl = wp_public_url(story, f"voice-story-{stamp}.jpg")
        if not vurl:
            raise RuntimeError("video upload failed")
        tcid, tcap = threads_start(vurl, jobs)
        line, link, ig_ok = meta_post.post_jobs_reel(vurl, surl, jobs, hook, text, out)
        threads_done = threads_finish(tcid, tcap)
        if not ig_ok:
            raise RuntimeError(f"instagram: {line}")
        print(f"[VOICE] posted: {line} {link or ''}")
        import yt_post
        yt_post.share_voice_reel(out, jobs, NOW.strftime("%d %b"))
        if "FAILED" in line:
            admin(f"⚠️ 7 PM voice reel: {line}")
    except Exception as e:
        print(f"[WARN] voice reel failed: {e}; posting the normal motion reel instead")
        admin(f"⚠️ 7 PM voice reel failed ({str(e)[:200]}). Posting the normal Reel instead.")
        if DRY:
            return
        from reel import make_reel
        out, _, _ = make_reel(jobs, hook, theme, "jobs_reel.mp4", seed=seed, date=NOW.strftime("%d %b"))
        story = story_frame(jobs, "jobs_story.jpg", NOW)
        vurl = wp_public_url(out, f"jobs-reel-{stamp}.mp4")
        surl = wp_public_url(story, f"jobs-story-{stamp}.jpg")
        if vurl:
            tcid, tcap = (None, None) if threads_done else threads_start(vurl, jobs)
            meta_post.post_jobs_reel(vurl, surl, jobs, hook, text, out)
            if not threads_done:
                threads_finish(tcid, tcap)


if __name__ == "__main__":
    main()
