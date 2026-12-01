"""
MegaNaukri 9 PM Night Post (Telegram)
-------------------------------------
Mon-Sat : "Closing Soon" list (jobs whose REAL last date is in the next 3 days) + Quiz of the Day
Sunday  : "Top Jobs of the Week" recap + Quiz of the Day

- Job data comes from MegaNaukri's own published posts (no new research, no extra risk).
- Posts without an official last date (auto "+30 days" schema date / "Not mentioned") are ignored,
  so no fake deadlines are ever shown.
- Quiz is a real Telegram quiz poll written by Gemini (free tier, 1-2 calls per night).

Uses the same secrets as the daily workflow:
WP_URL, WP_USER, WP_APP_PASSWORD, GEMINI_API_KEY, GEMINI_MODEL (variable),
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS
"""

import json
import os
import re
import sys
import time
import html
from datetime import datetime, timedelta, timezone

import requests

from post_to_telegram import (BOT_TOKEN, GAP_SECONDS, INSTAGRAM_URL, MAIN_TELEGRAM, SEP, WHATSAPP_URL,
                              bold, chat_ids, send, utf16_len)

WP_URL = os.environ.get("WP_URL", "https://meganaukri.in").rstrip("/")
WP_USER = os.environ.get("WP_USER", "")
WP_APP_PASSWORD = os.environ.get("WP_APP_PASSWORD", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
FALLBACK_MODELS = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
TODAY = NOW.date()
CLOSING_DAYS = 3

QUIZ_TOPICS = [  # rotates by day of year, so topics keep changing
    "Quantitative aptitude: percentages", "Logical reasoning: blood relations", "Python output prediction",
    "SQL query basics", "Quantitative aptitude: time and work", "Verbal ability: synonyms in context",
    "Data structures: arrays and strings", "Logical reasoning: number series", "HR interview situation",
    "Quantitative aptitude: profit and loss", "Java basics (OOP)", "Operating system basics",
    "Logical reasoning: coding-decoding", "Computer networks basics", "Quantitative aptitude: averages",
    "C programming output prediction", "DBMS normalization and keys", "Logical reasoning: seating arrangement (short)",
    "Quantitative aptitude: ratio and proportion", "Git and software basics", "Verbal ability: error spotting",
    "Data structures: stacks and queues", "Quantitative aptitude: speed, time and distance", "Cloud and AI basics",
    "Logical reasoning: direction sense", "Excel and MS Office basics (for non-IT roles)", "Time complexity (Big O)",
    "Quantitative aptitude: simple and compound interest", "Email and workplace etiquette", "Probability basics",
]


def wp_get(path, params=None):
    r = requests.get(f"{WP_URL}/wp-json/wp/v2/{path}", params=params or {},
                     auth=(WP_USER, WP_APP_PASSWORD) if WP_USER else None, timeout=30)
    r.raise_for_status()
    return r.json()


def recent_posts(days):
    after = (NOW - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    out, page = [], 1
    while True:
        try:
            batch = wp_get("posts", {"after": after, "per_page": 100, "page": page, "status": "publish",
                                     "_fields": "id,date,link,title,content,meta"})
        except requests.HTTPError as e:
            if page > 1:
                break
            raise e
        out += batch
        if len(batch) < 100:
            break
        page += 1
    return out


def text_of(htm):
    return html.unescape(re.sub(r"<[^>]+>", " ", htm or ""))


def real_deadline(post):
    """Official last date from the JobPosting schema, or None when it was only the auto +30 days."""
    content = (post.get("content") or {}).get("rendered", "")
    if "Not mentioned (apply early)" in content or "not mentioned" in text_of(content).lower().split("last date", 1)[-1][:80]:
        return None
    meta = post.get("meta") or {}
    raw = meta.get("meganaukri_job_schema") if isinstance(meta, dict) else None
    try:
        vt = json.loads(raw).get("validThrough", "") if raw else ""
        d = datetime.strptime(vt[:10], "%Y-%m-%d").date()
    except Exception:
        return None
    posted = datetime.strptime(post["date"][:10], "%Y-%m-%d").date()
    if 28 <= (d - posted).days <= 31:  # auto "+30 days" default (company gave no last date)
        return None
    return d


def short_title(post):
    t = html.unescape(re.sub(r"<[^>]+>", "", post["title"]["rendered"]))
    parts = [p.strip() for p in t.split("|")]
    return " | ".join(parts[:2]) if len(parts) > 1 else t


def footer():
    return ["", f"🌐 {bold('More Jobs:')} https://meganaukri.in", "",
            f"💬 {bold('WhatsApp:')} {WHATSAPP_URL}",
            f"✈️ {bold('Telegram:')} {MAIN_TELEGRAM}",
            f"📸 {bold('Instagram:')} {INSTAGRAM_URL}", "",
            "#meganaukri #JobSearch #offcampusjobs #FresherJobs"]


def closing_soon_message():
    posts = recent_posts(45)
    rows = []
    for p in posts:
        d = real_deadline(p)
        if d and TODAY <= d <= TODAY + timedelta(days=CLOSING_DAYS):
            rows.append((d, p))
    rows.sort(key=lambda x: x[0])
    if not rows:
        print("[INFO] No jobs with a real last date in the next 3 days.")
        return None
    lines = [f"⏰ {bold('Last Chance to Apply!')} | {NOW.strftime('%d %b %Y')}", "",
             f"{bold('These jobs close soon. Apply today:')} 👇", "", SEP, ""]
    for i, (d, p) in enumerate(rows[:10], 1):
        left = (d - TODAY).days
        when = "Today" if left == 0 else ("Tomorrow" if left == 1 else d.strftime("%d %b"))
        lines += [f"{i}️⃣ 🏢 {bold(short_title(p))}", f"📅 {bold('Last date:')} {when}", f"🔗 {p['link']}", ""]
    lines += [SEP] + footer()
    return "\n".join(lines)


def weekly_message():
    posts = recent_posts(7)
    if not posts:
        return None

    def build(n):
        lines = [f"🏆 {bold('Top Jobs of the Week')} | {(TODAY - timedelta(days=6)).strftime('%d %b')} – {TODAY.strftime('%d %b %Y')}", "",
                 f"{bold('Missed any? Here are this week’s verified jobs')} 👇", "", SEP, ""]
        for i, p in enumerate(posts[:n], 1):
            num = f"{i}️⃣" if i < 10 else "🔟"
            lines += [f"{num} {bold(short_title(p))}", f"🔗 {p['link']}", ""]
        return "\n".join(lines + [SEP] + footer())

    n = min(10, len(posts))
    msg = build(n)
    while utf16_len(msg) > 4000 and n > 3:  # Telegram limit 4096
        n -= 1
        msg = build(n)
    return msg


def gemini_quiz():
    from google import genai
    from google.genai import types
    topic = QUIZ_TOPICS[TODAY.timetuple().tm_yday % len(QUIZ_TOPICS)]
    prompt = f"""Create ONE multiple-choice quiz question for Indian freshers preparing for placements.
Topic: {topic}. Difficulty: easy-to-medium (campus placement level).
Rules:
- Exactly 4 options, only ONE correct. Options must be short (max 80 characters) and all different.
- Question max 250 characters. Plain text, no markdown, no code fences (for code questions put short code inline).
- First solve it yourself step by step in "working", then make sure correct_index matches your working.
- explanation: max 180 characters, says why the answer is right.
Return ONLY JSON:
{{"working": "...", "question": "...", "options": ["...","...","...","..."], "correct_index": 0, "explanation": "..."}}"""
    client = genai.Client(api_key=GEMINI_API_KEY)
    config = types.GenerateContentConfig(temperature=0.4)
    last = None
    for model in [GEMINI_MODEL] + FALLBACK_MODELS:
        for _ in range(2):
            try:
                txt = client.models.generate_content(model=model, contents=prompt, config=config).text or ""
                m = re.search(r"\{.*\}", txt, re.S)
                q = json.loads(m.group(0))
                opts = [str(o).strip()[:100] for o in q["options"]]
                ci = int(q["correct_index"])
                if len(opts) != 4 or len(set(o.lower() for o in opts)) != 4 or not 0 <= ci <= 3 or not q["question"].strip():
                    raise ValueError("invalid quiz shape")
                print(f"[GEMINI] quiz by {model} | topic: {topic}")
                return {"question": str(q["question"]).strip()[:300], "options": opts, "correct": ci,
                        "explanation": str(q.get("explanation", "")).strip()[:200], "topic": topic}
            except Exception as e:
                last = e
                time.sleep(8)
    print(f"[WARN] Quiz skipped, Gemini failed: {last}")
    return None


def send_quiz(chat_id, quiz):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPoll"
    body = {"chat_id": chat_id, "question": f"🧠 Quiz of the Day: {quiz['question']}"[:300],
            "options": json.dumps(quiz["options"]), "type": "quiz", "correct_option_id": quiz["correct"],
            "is_anonymous": True, "explanation": quiz["explanation"] or None}
    for _ in range(3):
        r = requests.post(url, data={k: v for k, v in body.items() if v is not None}, timeout=20)
        if r.status_code == 200:
            return True, ""
        if r.status_code == 429:
            time.sleep(min(int(r.json().get("parameters", {}).get("retry_after", 10)) + 1, 60))
            continue
        return False, f"{r.status_code} {r.text[:150]}"
    return False, "failed after 3 tries"


def main():
    ids = chat_ids()
    if not BOT_TOKEN or not ids:
        print("[INFO] Telegram secrets not set. Nothing to do.")
        return
    is_sunday = TODAY.weekday() == 6
    try:
        text = weekly_message() if is_sunday else closing_soon_message()
    except Exception as e:
        print(f"[WARN] Could not build job message: {e}")
        text = None
    quiz = gemini_quiz()
    if not text and not quiz:
        print("[FATAL] Nothing to post (no message, quiz failed).")
        sys.exit(1)

    sent, failed = 0, []
    for i, cid in enumerate(ids):
        if i:
            time.sleep(GAP_SECONDS)
        ok_all = True
        if text:
            ok, err = send(cid, text)
            if not ok:
                ok_all = False
                failed.append((cid, "text: " + err))
            time.sleep(1)
        if quiz:
            ok, err = send_quiz(cid, quiz)
            if not ok:
                ok_all = False
                failed.append((cid, "quiz: " + err))
        sent += ok_all
        print(f"[{'SENT' if ok_all else 'PARTIAL'}] {cid}")

    print("\n========== NIGHT POST SUMMARY ==========")
    print(f"Type: {'Weekly recap' if is_sunday else 'Closing soon'} {'(posted)' if text else '(none today)'} | "
          f"Quiz: {quiz['topic'] if quiz else 'skipped'}")
    print(f"Channels: {len(ids)} | Fully sent: {sent} | Problems: {len(failed)}")
    for cid, err in failed:
        print(f"- {cid}: {err}")
    print("========================================")
    if sent == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
