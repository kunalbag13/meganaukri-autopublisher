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


def build_message(posts, fancy=True, reel_url=None):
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
        *([f"🎬 {B('Watch today’s jobs Reel & send it to a friend:')} {reel_url}", ""] if reel_url else []),
        f"🌐 {B('More Jobs:')} https://meganaukri.in", "",
        f"📢 {B('Join our channels for daily fresher jobs, internships & IT openings:')}", "",
        f"💬 {B('WhatsApp:')} {WHATSAPP_URL}",
        f"✈️ {B('Telegram:')} {MAIN_TELEGRAM}",
        f"📸 {B('Instagram (daily job Reels):')} {INSTAGRAM_URL}", "",
        hashtags(posts),
    ]
    return "\n".join(lines)


def final_message(posts, reel_url=None):
    """Fancy bold version; if Telegram's 4096 limit is crossed, fall back to plain letters, then fewer jobs."""
    for fancy in (True, False):
        msg = build_message(posts, fancy, reel_url=reel_url)
        if utf16_len(msg) <= 4096:
            return msg
    for n in range(len(posts) - 1, 0, -1):
        msg = build_message(posts[:n], False, reel_url=reel_url)
        if utf16_len(msg) <= 4096:
            return msg
    return build_message(posts[:1], False, reel_url=reel_url)[:3500]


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
            r = requests.post(f"{wp_url}/wp-json/wp/v2/media", auth=(user, pw), data=f.read(), timeout=120,
                              headers={"Content-Disposition": f'attachment; filename="{name}"',
                                       "Content-Type": {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".mp4": "video/mp4"}.get(ext, "image/png")})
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


def update_bio_page(posts):
    """meganaukri.in/jobs-today/ = Instagram 'link in bio': latest jobs, numbered like the Reel/slides."""
    wp_url = os.environ.get("WP_URL", "").rstrip("/")
    user, pw = os.environ.get("WP_USER", ""), os.environ.get("WP_APP_PASSWORD", "")
    from html import escape as E
    now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    rows = []
    for i, p in enumerate(posts, 1):
        link = track(p["post_url"], source="instagram", campaign="bio")
        role = f'<div style="color:#64748b;font-size:15px;margin-top:2px">{E(p.get("role", ""))}</div>' if p.get("role") else ""
        rows.append(
            f'<a href="{E(link)}" style="display:flex;align-items:center;gap:14px;text-decoration:none;'
            f'background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:16px 18px;margin:10px 0;'
            f'box-shadow:0 2px 8px rgba(15,23,42,.06)">'
            f'<span style="font:800 22px/1 Inter,system-ui,sans-serif;color:#2563eb;min-width:34px">{i:02d}</span>'
            f'<span style="flex:1"><span style="font:800 19px/1.25 Inter,system-ui,sans-serif;color:#0f172a">'
            f'{E(p.get("company", ""))}</span>{role}</span>'
            f'<span style="background:#2563eb;color:#fff;font:700 15px Inter,system-ui,sans-serif;'
            f'padding:10px 16px;border-radius:999px;white-space:nowrap">Apply →</span></a>')
    body = (
        '<div style="max-width:560px;margin:0 auto;font-family:Inter,system-ui,sans-serif">'
        f'<p style="color:#64748b;font-size:15px;margin:0 0 6px">Updated {now.strftime("%d %b %Y, %I:%M %p")} IST · '
        'same numbers as our latest Reel</p>' + "".join(rows) +
        '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:18px">'
        f'<a href="{MAIN_TELEGRAM}" style="flex:1;text-align:center;background:#229ED9;color:#fff;text-decoration:none;'
        'font-weight:700;padding:14px;border-radius:14px">Join Telegram (25 channels)</a>'
        f'<a href="{WHATSAPP_URL}" style="flex:1;text-align:center;background:#25D366;color:#fff;text-decoration:none;'
        'font-weight:700;padding:14px;border-radius:14px">WhatsApp Channel</a></div>'
        '<p style="text-align:center;margin-top:16px"><a href="https://meganaukri.in/?utm_source=instagram&amp;utm_medium=social'
        '&amp;utm_campaign=bio" style="color:#2563eb;font-weight:700">See all jobs on meganaukri.in →</a></p></div>')
    content = f"<!-- wp:html -->\n{body}\n<!-- /wp:html -->"
    if os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes") or not (wp_url and user and pw):
        with open("jobs_today_preview.html", "w", encoding="utf-8") as f:
            f.write(body)
        print("[BIO] preview written to jobs_today_preview.html (not uploaded)")
        return
    try:
        api = f"{wp_url}/wp-json/wp/v2/pages"
        r = requests.get(api, params={"slug": "jobs-today", "status": "publish,draft,private"}, auth=(user, pw), timeout=30)
        found = r.json() if r.status_code == 200 else []
        data = {"title": "Today's Jobs – Apply Links", "content": content, "status": "publish", "slug": "jobs-today"}
        if found:
            r = requests.post(f"{api}/{found[0]['id']}", json=data, auth=(user, pw), timeout=30)
        else:
            r = requests.post(api, json=data, auth=(user, pw), timeout=30)
        print(f"[BIO] jobs-today page {'updated' if r.status_code in (200, 201) else 'FAILED ' + str(r.status_code)}")
    except Exception as e:
        print(f"[WARN] bio page failed: {e}")


def threads_start(video_url, posts):
    """Start the Threads video container (no-op unless config/threads_on exists). Never raises."""
    try:
        import threads_post
        cap = threads_post.jobs_caption(posts)
        return threads_post.start_video(video_url, cap), cap
    except Exception as e:
        print(f"[WARN] threads start failed: {e}")
        return None, None


def threads_finish(cid, cap):
    try:
        import threads_post
        if threads_post.enabled():
            res = threads_post.finish(cid, fallback_text=cap)
            print(f"[META] {res}")
            return res == "THREADS OK"
    except Exception as e:
        print(f"[WARN] threads post failed: {e}")
    return False


def post_social(posts):
    """Reel (IG + FB) + IG story. Falls back to carousel, then single card. Returns IG reel link or None."""
    try:
        import meta_post
        if not meta_post.enabled():
            print("[META] secrets not set, Facebook/Instagram skipped")
            return None
        text = final_message(posts)
        ordered = big_first(posts)
        dry = meta_post.DRY
        live = POST_STATUS == "publish" and not dry
        now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        stamp = now.strftime("%Y%m%d-%H%M")
        update_bio_page(ordered)
        if os.environ.get("VOICE_REEL_PM") == "1" and now.hour >= 15:
            print("[META] evening slot: Instagram/Facebook get the voice-over Reel from voice-reel.yml (~20 min later)")
            return None
        # 1) Reel
        try:
            from carousel import pick, story_frame
            from reel import make_reel
            theme, hook, seed = pick(now, len(ordered))
            cap, cover = None, 1500
            try:  # voice-over Reel with real footage (job_reel.py)
                from job_facts import enrich
                from job_reel import make_job_reel
                out, cover, cap = make_job_reel(enrich(ordered), "spotlight", "job_reel.mp4", now)
            except Exception as e:
                print(f"[WARN] new reel failed, using the old motion Reel: {e}")
                out, track, beat = make_reel(ordered, hook, theme, "jobs_reel.mp4", seed=seed, date=now.strftime("%d %b"))
            story = story_frame(ordered, "jobs_story.jpg", now)
            vurl = wp_public_url(out, f"jobs-reel-{stamp}.mp4") if live else ("https://example/reel.mp4" if dry else None)
            surl = wp_public_url(story, f"jobs-story-{stamp}.jpg") if live else ("https://example/story.jpg" if dry else None)
            if vurl:
                tcid, tcap = threads_start(vurl, ordered)  # Threads processes the video while IG posts
                line, link, ig_ok = meta_post.post_jobs_reel(vurl, surl, ordered, hook, text, out, cap, cover)
                threads_finish(tcid, tcap)
                if live:  # 11 AM motion Reel -> YouTube Shorts (7 PM voice Reel goes from voice_job.py)
                    try:
                        import yt_post
                        yt_post.share_voice_reel(out, ordered, now.strftime("%d %b"), morning=True)
                    except Exception as e:
                        print(f"[YOUTUBE] FAILED: {e}")
                if ig_ok:
                    return link
                print("[WARN] IG reel failed, trying carousel for Instagram")
                urls = []
                if live:
                    from carousel import make_carousel
                    paths, hook2, _ = make_carousel(ordered, "carousel_out")
                    urls = [wp_public_url(p, f"jobs-{stamp}-{i:02d}.jpg") for i, p in enumerate(paths, 1)]
                    ok, info = meta_post.ig_carousel(urls, meta_post.jobs_ig_caption(ordered, hook2))
                    print(f"[META] IG CAROUSEL fallback {'OK' if ok else 'FAILED: ' + str(info)}")
                return None
            print("[WARN] reel upload failed, falling back to carousel")
        except Exception as e:
            print(f"[WARN] reel failed, falling back to carousel: {e}")
        # 2) Carousel
        try:
            from carousel import make_carousel
            paths, hook, theme = make_carousel(ordered, "carousel_out")
            urls = []
            if meta_post.ig_user_id() and live:
                urls = [wp_public_url(p, f"jobs-{stamp}-{i:02d}.jpg") for i, p in enumerate(paths, 1)]
            elif dry:
                urls = [f"https://example/{os.path.basename(p)}" for p in paths]
            meta_post.post_jobs_carousel(paths, urls, ordered, hook, text)
            try:
                import threads_post
                if urls:
                    threads_post.post_carousel(urls, threads_post.jobs_caption(ordered))
            except Exception as e:
                print(f"[WARN] threads carousel failed: {e}")
            return None
        except Exception as e:
            print(f"[WARN] carousel failed, falling back to single card: {e}")
        # 3) Single card
        card = jobs_card(posts)
        url = wp_public_url(card) if card and meta_post.ig_user_id() and live else None
        meta_post.post_all(card, text, url)
    except Exception as e:
        print(f"[WARN] Facebook/Instagram step failed: {e}")
    return None


def post_linkedin(posts):
    """LinkedIn company page via Buffer (no-op unless config/linkedin_on + BUFFER_API_KEY). Never raises."""
    try:
        import linkedin_post
        if not linkedin_post.enabled() or not linkedin_post.slot_ok():
            print("[LINKEDIN] off or not the 11 AM batch, skipped")
            return
        urls = []
        live = POST_STATUS == "publish" and not linkedin_post.DRY
        if live:
            try:
                from carousel import make_carousel
                stamp = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y%m%d-%H%M")
                paths, _, _ = make_carousel(posts, "li_carousel_out")
                urls = [u for u in (wp_public_url(p, f"li-jobs-{stamp}-{i:02d}.jpg") for i, p in enumerate(paths, 1)) if u]
            except Exception as e:
                print(f"[WARN] linkedin slides failed, text-only post: {e}")
        if live or linkedin_post.DRY:
            print(f"[LINKEDIN] {linkedin_post.post_jobs(posts, urls)}")
    except Exception as e:
        print(f"[WARN] linkedin step failed: {e}")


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

    try:  # tell Google about the new job pages right away (Indexing API, job pages only)
        from google_index import notify
        if POST_STATUS == "publish" and os.environ.get("DRY_RUN", "").lower() not in ("1", "true", "yes"):
            notify([p["post_url"] for p in posts if p.get("post_url")])
    except Exception as e:
        print(f"[WARN] indexing step failed: {e}")
    posts = big_first(posts)  # best-known company first everywhere (same numbers on Telegram, Reel, bio page)
    # Instagram/Facebook first, so the Telegram post can send people to the fresh Reel (first-hour push)
    reel_url = post_social(posts)
    post_linkedin(posts)
    text = final_message(posts, reel_url=reel_url)
    if os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes"):
        print(text)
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
    if ids and not ok:
        sys.exit(1)  # all failed -> workflow fails -> GitHub emails you


if __name__ == "__main__":
    main()
