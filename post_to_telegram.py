"""
MegaNaukri Telegram Auto-Poster (multi-channel)
-----------------------------------------------
Runs right after publish_daily_jobs.py. Reads published_today.json and sends ONE
combined post (all of today's jobs + links to meganaukri.in) to EVERY channel listed in
the TELEGRAM_CHAT_IDS secret.

Secrets needed:
  TELEGRAM_BOT_TOKEN  -> from @BotFather
  TELEGRAM_CHAT_IDS   -> all channels, one per line (or comma separated), e.g.
                           @meganaukri
                           @fresherjobs_xyz
                           -1001234567890      (private channel numeric ID)
  (old single TELEGRAM_CHAT_ID secret still works too)

The bot must be an ADMIN with "Post messages" permission in every channel.
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
RAW_IDS = os.environ.get("TELEGRAM_CHAT_IDS", "") + "\n" + os.environ.get("TELEGRAM_CHAT_ID", "")
POST_STATUS = os.environ.get("POST_STATUS", "publish").strip().lower()
GAP_SECONDS = 3  # pause between channels (Telegram anti-flood)

WHATSAPP_URL = "https://whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F"
INSTAGRAM_URL = "https://www.instagram.com/offcampusjob/"
MAIN_TELEGRAM = "https://telegram.me/meganaukri"
HASHTAGS = "#meganaukri #JobSearch #offcampusjobs"


def chat_ids():
    seen, out = set(), []
    for x in re.split(r"[\s,]+", RAW_IDS):
        x = x.strip()
        if x.startswith("https://t.me/") or x.startswith("https://telegram.me/"):
            x = "@" + x.rstrip("/").split("/")[-1]  # allow pasting channel links too
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def bold(text):
    """Telegram-style bold letters (𝗔𝗕𝗖) like the hand-made MegaNaukri posts. Parentheses part stays normal."""
    out = []
    for ch in str(text):
        o = ord(ch)
        if 65 <= o <= 90:
            out.append(chr(0x1D5D4 + o - 65))
        elif 97 <= o <= 122:
            out.append(chr(0x1D5EE + o - 97))
        elif 48 <= o <= 57:
            out.append(chr(0x1D7EC + o - 48))
        else:
            out.append(ch)
    return "".join(out)


def bold_main(text):
    """Bold everything except a trailing '(...)' note, e.g. 'B.Com Graduates (Night Shift)'."""
    t = str(text or "").strip()
    m = re.match(r"^(.*?)(\s*\(.*\))\s*$", t)
    return bold(m.group(1)) + m.group(2) if m else bold(t)


CITY_TAGS = {"bangalore": "#Bangalore", "bengaluru": "#Bangalore", "pune": "#Pune", "hyderabad": "#Hyderabad",
             "chennai": "#Chennai", "noida": "#Noida", "gurugram": "#Gurugram", "gurgaon": "#Gurugram",
             "mumbai": "#Mumbai", "delhi": "#Delhi", "kolkata": "#Kolkata", "nagpur": "#Nagpur",
             "remote": "#WorkFromHome", "work from home": "#WorkFromHome"}


def hashtags(posts):
    tags = HASHTAGS.split() + ["#FresherJobs"]
    blob = " ".join(f"{p.get('role','')} {p.get('job_type','')} {' '.join(p.get('categories', []))}" for p in posts).lower()
    if "intern" in blob:
        tags.append("#Internship")
    if "trainee" in blob or "apprentice" in blob:
        tags.append("#Trainee")
    for p in posts:
        loc = f"{p.get('location','')} {p.get('city','')}".lower()
        for k, t in CITY_TAGS.items():
            if k in loc and t not in tags:
                tags.append(t)
    return " ".join(tags[:12])


def track(url, source="telegram", campaign="jobs"):
    """Add UTM tags so Google Analytics (Site Kit) shows visits per channel and per post, which is proof for HRs."""
    if not url or "meganaukri.in" not in url or "utm_" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source={source}&utm_medium=social&utm_campaign={campaign}"


def utf16_len(s):
    return len(s.encode("utf-16-le")) // 2


SEP = "━━━━━━━━━━━━━━━"


def build_message(posts, fancy=True):
    B = bold if fancy else (lambda x: str(x))
    BM = bold_main if fancy else (lambda x: str(x))
    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d %b %Y")
    companies = ", ".join(dict.fromkeys(p.get("company", "") for p in posts))
    lines = [f"🔥 Off Campus Jobs & Internships {today[-4:]} | Fresher Jobs | {today}", "",
             f"💼 {B('Hiring Now:')} {B(companies)} 👇", "", SEP, ""]
    for idx, p in enumerate(posts, 1):
        # Short format (Kunal, 8 Dec): only company name, apply link below
        lines.append(f"{idx}️⃣ 🏢 {B(p.get('company', ''))}")
        lines.append(f"🔗 {B('Apply:')} {track(p['post_url'])}")
        lines += ["", SEP, ""]
    lines += [
        f"🌐 {B('More Jobs:')} https://meganaukri.in", "",
        f"📢 {B('Join our channels for daily fresher jobs, internships & IT openings:')}", "",
        f"💬 {B('WhatsApp:')} {WHATSAPP_URL}",
        f"✈️ {B('Telegram:')} {MAIN_TELEGRAM}",
        f"📸 {B('Instagram:')} {INSTAGRAM_URL}", "",
        hashtags(posts),
    ]
    return "\n".join(lines)


def final_message(posts):
    """Fancy bold version; if Telegram's 4096 limit is crossed, fall back to plain letters, then fewer jobs."""
    for fancy in (True, False):
        msg = build_message(posts, fancy)
        if utf16_len(msg) <= 4096:
            return msg
    for n in range(len(posts) - 1, 0, -1):
        msg = build_message(posts[:n], False)
        if utf16_len(msg) <= 4096:
            return msg
    return build_message(posts[:1], False)[:3500]


def send(chat_id, text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    body = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    for attempt in range(3):
        try:
            r = requests.post(url, json=body, timeout=20)
        except Exception as e:
            err = str(e)
            time.sleep(5)
            continue
        if r.status_code == 200:
            return True, ""
        data = {}
        try:
            data = r.json()
        except Exception:
            pass
        if r.status_code == 429:  # flood control: Telegram tells how long to wait
            wait = int(data.get("parameters", {}).get("retry_after", 10)) + 1
            time.sleep(min(wait, 60))
            continue
        return False, f"{r.status_code} {data.get('description', r.text[:150])}"
    return False, "failed after 3 tries"


# ---------------------------------------------------------------- Facebook / Instagram
def jobs_card(posts, path="jobs_card.png"):
    """Blue 3D card: date + slot + first jobs (same style as the 9 PM cards)."""
    here = os.path.dirname(os.path.abspath(__file__))
    raw = os.path.join(here, "content", "cards", "raw", "jobs.jpg")
    if not os.path.exists(raw):
        raw = os.path.join(here, "content", "cards", "raw", "weekend.jpg")
    now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    slot = "11 AM" if now.hour < 15 else "7 PM"
    n = len(posts)
    pts = [f"{p.get('company', '')} - {p.get('role', '')}"[:34] for p in posts[:2]]
    if n > 2:
        pts.append(f"+ {n - 2} more opening{'s' if n - 2 > 1 else ''}")
    elif n == 2:
        pts = pts[:2]
    word = "job" if n == 1 else "jobs"
    try:
        from card_maker import make
        return make(raw, path, f"Verified Jobs  •  {slot}", f"*{n} new {word}* checked on official sites today.",
                    "All jobs + apply links in the caption.", now.strftime("%d %b"), "Hiring today", pts, theme="blue")
    except Exception as e:
        print(f"[WARN] jobs card failed: {e}")
        return None


def wp_public_url(path, name=None):
    """Upload an image to meganaukri.in media so Instagram can fetch it. Returns URL or None."""
    wp_url = os.environ.get("WP_URL", "").rstrip("/")
    user, pw = os.environ.get("WP_USER", ""), os.environ.get("WP_APP_PASSWORD", "")
    if not (wp_url and user and pw and path):
        return None
    ext = os.path.splitext(path)[1].lower() or ".png"
    name = name or ("jobs-card-" + (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y%m%d-%H%M") + ext)
    try:
        with open(path, "rb") as f:
            r = requests.post(f"{wp_url}/wp-json/wp/v2/media", auth=(user, pw), data=f.read(), timeout=60,
                              headers={"Content-Disposition": f'attachment; filename="{name}"',
                                       "Content-Type": "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"})
        if r.status_code in (200, 201):
            return r.json().get("source_url")
        print(f"[WARN] card upload {r.status_code}: {r.text[:150]}")
    except Exception as e:
        print(f"[WARN] card upload failed: {e}")
    return None


BIG = ["tcs", "tata", "infosys", "wipro", "accenture", "cognizant", "capgemini", "hcl", "tech mahindra",
       "ibm", "deloitte", "amazon", "google", "microsoft", "oracle", "flipkart", "ey", "pwc", "kpmg",
       "jpmorgan", "goldman", "adobe", "cisco", "intel", "dell", "hp", "l&t", "lti", "mindtree", "genpact",
       "zoho", "paytm", "swiggy", "zomato", "byju", "salesforce", "sap", "samsung", "qualcomm", "nvidia",
       "walmart", "uber", "meta", "atlassian", "barclays", "hsbc", "citi", "morgan stanley", "reliance"]


def big_first(posts):
    """Best-known company first, so the cover hook stops the scroll."""
    def score(p):
        n = (p.get("company") or "").lower()
        for i, b in enumerate(BIG):
            if n == b or n.startswith(b + " ") or (" " + b + " ") in (" " + n + " "):
                return i
        return 999
    return sorted(posts, key=score)


def post_social(posts):
    try:
        import meta_post
        if not meta_post.enabled():
            print("[META] secrets not set, Facebook/Instagram skipped")
            return
        text = final_message(posts)
        try:
            from carousel import make_carousel
            ordered = big_first(posts)
            paths, hook, theme = make_carousel(ordered, "carousel_out")
            print(f"[CAROUSEL] {len(paths)} slides, theme {theme}, hook {hook}")
            urls = []
            if meta_post.ig_user_id() and POST_STATUS == "publish" and not meta_post.DRY:
                stamp = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y%m%d-%H%M")
                urls = [wp_public_url(p, f"jobs-{stamp}-{i:02d}.jpg") for i, p in enumerate(paths, 1)]
            elif meta_post.DRY:
                urls = [f"https://example/{os.path.basename(p)}" for p in paths]
            meta_post.post_jobs_carousel(paths, urls, ordered, hook, text)
            return
        except Exception as e:
            print(f"[WARN] carousel failed, falling back to single card: {e}")
        card = jobs_card(posts)
        url = None
        if card and meta_post.ig_user_id() and POST_STATUS == "publish":
            url = wp_public_url(card)
        meta_post.post_all(card, text, url)
    except Exception as e:
        print(f"[WARN] Facebook/Instagram step failed: {e}")


def main():
    ids = chat_ids()
    if not BOT_TOKEN or not ids:
        print("[INFO] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_IDS not set. Skipping Telegram post.")
        return
    if POST_STATUS != "publish":
        print(f"[INFO] POST_STATUS is '{POST_STATUS}' (draft run). Skipping Telegram broadcast.")
        return
    if not os.path.exists("published_today.json"):
        print("[INFO] published_today.json not found. Skipping Telegram post.")
        return
    with open("published_today.json", "r", encoding="utf-8") as f:
        posts = json.load(f)
    if not posts:
        print("[INFO] No posts published today. Skipping Telegram post.")
        return

    text = final_message(posts)
    if os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes"):
        print(text)
        post_social(posts)
        return
    ok, failed = [], []
    for i, cid in enumerate(ids):
        if i:
            time.sleep(GAP_SECONDS)
        success, err = send(cid, text)
        if success:
            ok.append(cid)
            print(f"[SENT] {cid}")
        else:
            failed.append((cid, err))
            print(f"[FAILED] {cid} -> {err}")

    print("\n========== TELEGRAM SUMMARY ==========")
    print(f"Channels: {len(ids)} | Sent: {len(ok)} | Failed: {len(failed)}")
    for cid, err in failed:
        hint = ""
        if "chat not found" in err.lower():
            hint = " (wrong @username/ID, or bot not added to this channel)"
        elif "not enough rights" in err.lower() or "forbidden" in err.lower():
            hint = " (make the bot ADMIN with 'Post messages' permission)"
        print(f"- {cid}: {err}{hint}")
    print("======================================")
    post_social(posts)
    if ids and not ok:
        sys.exit(1)  # all failed -> workflow fails -> GitHub emails you


if __name__ == "__main__":
    main()
