"""
MegaNaukri 9 PM Night Post (Telegram, all channels) — ONE post per night
------------------------------------------------------------------------
Mon  🔥 Career Intelligence  (topic = winner of Sunday's poll)
Tue  🧠 Placement Quiz       (Gemini writes it)
Wed  🎁 Free Resource        (from content/resources.md; if none ready -> Career Intelligence)
Thu  🔥 Career Intelligence  (next unused post)
Fri  🧠 Placement Quiz
Sat  ✅ Weekend Apply List   (this week's jobs, apply links re-checked) + next-week preview to Kunal
Sun  🗳️ "Tum Decide Karo" poll (decides Monday's topic)

Your own post always wins: put content/override/YYYY-MM-DD.md (+ optional .png/.jpg with the same
name) in the repo and that text is posted that night instead.

Memory (which posts were used, numbering, poll message ids) is kept in state.json, which the
workflow commits back to the repo after each run.

Secrets: WP_URL, WP_USER, WP_APP_PASSWORD, GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS,
         ADMIN_CHAT_ID (optional: Kunal's personal chat id for previews / alerts)
Variables: GEMINI_MODEL. Workflow input FORCE_TYPE (career/quiz/resource/weekend/poll) for testing.
"""

import html
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from post_to_telegram import (BOT_TOKEN, GAP_SECONDS, INSTAGRAM_URL, MAIN_TELEGRAM, SEP, WHATSAPP_URL,
                              bold, chat_ids, send, utf16_len)

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
CAREER_FILE = os.path.join(HERE, "content", "career.md")
RESOURCE_FILE = os.path.join(HERE, "content", "resources.md")
OVERRIDE_DIR = os.path.join(HERE, "content", "override")
CARD_PATH = os.path.join(HERE, "tonight_card.png")

WP_URL = os.environ.get("WP_URL", "https://meganaukri.in").rstrip("/")
WP_USER = os.environ.get("WP_USER", "")
WP_APP_PASSWORD = os.environ.get("WP_APP_PASSWORD", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
FALLBACK_MODELS = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
ADMIN_CHAT_ID = os.environ.get("ADMIN_CHAT_ID", "").strip()
FORCE_TYPE = os.environ.get("FORCE_TYPE", "").strip().lower()
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"   # build everything, send nothing (local tests)

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
TODAY = NOW.date()
LOW_BANK = 4  # warn Kunal when fewer unused career posts are left

# Sunday poll options -> career pillar used on Monday
POLL_OPTIONS = [
    ("📄 Resume shortlist kaise ho", "resume"),
    ("🤝 Referral & HR reply kaise aaye", "replies"),
    ("🎤 Interview answers", "interview"),
    ("🛡️ Fake job / offer letter check", "safety"),
]

DEFAULT_STATE = {"career_no": 1, "quiz_no": 0, "used_career": [], "used_resources": [],
                 "resource_urls": {}, "media": {}, "poll": {}, "log": []}


# ---------------------------------------------------------------- state & content
def load_state():
    st = dict(DEFAULT_STATE)
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            st.update(json.load(f))
    return st


def save_state(st):
    st["log"] = st.get("log", [])[-60:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, ensure_ascii=False)


def parse_bank(path):
    """Read career.md / resources.md blocks: '=== id | tag' then 'key: value' lines, blank line, body."""
    if not os.path.exists(path):
        return []
    items, cur = [], None
    for line in open(path, encoding="utf-8").read().splitlines():
        if line.startswith("=== "):
            if cur:
                items.append(cur)
            pid, _, tag = line[4:].partition("|")
            cur = {"id": pid.strip(), "tag": tag.strip(), "fields": {}, "body": [], "in_body": False}
            continue
        if cur is None or (line.startswith("#") and not cur["in_body"]):
            continue
        if not cur["in_body"]:
            m = re.match(r"^([a-z_]+):\s*(.*)$", line)
            if m:
                cur["fields"][m.group(1)] = m.group(2).strip()
                continue
            if not line.strip():
                cur["in_body"] = True
                continue
            cur["in_body"] = True
        cur["body"].append(line)
    if cur:
        items.append(cur)
    for it in items:
        it["body"] = "\n".join(it["body"]).strip()
        del it["in_body"]
    return items


def track(url, source="telegram", campaign="jobs"):
    """Add UTM tags so Google Analytics (Site Kit) shows visits per channel and per post, which is proof for HRs."""
    if not url or "meganaukri.in" not in url or "utm_" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source={source}&utm_medium=social&utm_campaign={campaign}"


def render_body(body):
    """'**text**' anywhere in a line -> Telegram unicode bold. Everything else as written."""
    return re.sub(r"\*\*(.+?)\*\*", lambda m: bold(m.group(1)), body)


def plain_hook(hook):
    return hook.replace("*", "")


def footer(short=False):
    lines = ["", SEP, f"🌐 {bold('Daily verified jobs (11 AM & 7 PM):')} https://meganaukri.in"]
    if not short:
        lines += [f"💬 {bold('WhatsApp:')} {WHATSAPP_URL}",
                  f"✈️ {bold('Telegram:')} {MAIN_TELEGRAM}",
                  f"📸 {bold('Instagram:')} {INSTAGRAM_URL}"]
    lines += ["", "#meganaukri #FresherJobs #PlacementPrep #CareerTips"]
    return lines


# ---------------------------------------------------------------- WordPress
def wp(method, path, **kw):
    r = requests.request(method, f"{WP_URL}/wp-json/wp/v2/{path}", timeout=40,
                         auth=(WP_USER, WP_APP_PASSWORD) if WP_USER else None, **kw)
    r.raise_for_status()
    return r.json()


def recent_posts(days):
    after = (NOW - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    out, page = [], 1
    while True:
        try:
            batch = wp("GET", "posts", params={"after": after, "per_page": 100, "page": page, "status": "publish",
                                               "_fields": "id,date,link,title,content,meta,categories"})
        except requests.HTTPError:
            if page > 1:
                break
            raise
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
    if "Not mentioned (apply early)" in content:
        return None
    meta = post.get("meta") or {}
    raw = meta.get("meganaukri_job_schema") if isinstance(meta, dict) else None
    try:
        vt = json.loads(raw).get("validThrough", "") if raw else ""
        d = datetime.strptime(vt[:10], "%Y-%m-%d").date()
    except Exception:
        return None
    posted = datetime.strptime(post["date"][:10], "%Y-%m-%d").date()
    if 28 <= (d - posted).days <= 31:
        return None
    return d


def short_title(post):
    t = html.unescape(re.sub(r"<[^>]+>", "", post["title"]["rendered"]))
    parts = [p.strip() for p in t.split("|")]
    return " | ".join(parts[:2]) if len(parts) > 1 else t


SKIP_HOSTS = ("meganaukri.in", "whatsapp.com", "telegram.me", "t.me/", "instagram.com", "wa.me")


def official_link(post):
    """The 'Apply on X Careers' button link inside our own post."""
    content = (post.get("content") or {}).get("rendered", "")
    for href, label in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', content, re.S):
        if href.startswith("http") and not any(h in href for h in SKIP_HOSTS) and "apply" in label.lower():
            return html.unescape(href)
    return None


def still_open(url):
    """True / False / None(unknown). Only a clear 404/410 or a 'closed' message counts as closed."""
    if not url:
        return None
    try:
        from publish_daily_jobs import CLOSED_PHRASES, HEADERS
    except Exception:
        CLOSED_PHRASES, HEADERS = ["no longer accepting", "position has been filled", "job has expired"], {}
    try:
        r = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
    except Exception:
        return None
    if r.status_code in (404, 410):
        return False
    low = re.sub(r"\s+", " ", text_of(r.text)).lower()
    if any(p in low for p in CLOSED_PHRASES):
        return False
    return True if r.status_code == 200 else None


def upload_media(path, key, st):
    """Put the card on meganaukri.in so Telegram can show it big above the text (uploaded once per key)."""
    try:
        return wp_upload(path, st, key=(key or f"card-{TODAY.isoformat()}") + ".png", ctype="image/png")
    except Exception as e:
        print(f"[WARN] card upload failed ({e}); will send photo + text as 2 messages")
        return None


# ---------------------------------------------------------------- Telegram helpers
def tg(method, **data):
    files = data.pop("files", None)
    for _ in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", data=data, files=files, timeout=60)
        except Exception as e:
            err = str(e)
            time.sleep(5)
            continue
        js = {}
        try:
            js = r.json()
        except Exception:
            pass
        if r.status_code == 200 and js.get("ok"):
            return True, js.get("result")
        if r.status_code == 429:
            time.sleep(min(int(js.get("parameters", {}).get("retry_after", 10)) + 1, 60))
            continue
        return False, f"{r.status_code} {js.get('description', r.text[:150])}"
    return False, "failed after 3 tries"


class Broadcaster:
    """Sends the same photo (uploaded once, then re-used by file_id) + text to every channel."""

    def __init__(self):
        self.photo_id = None

    def photo(self, cid, path, caption=""):
        if self.photo_id:
            return tg("sendPhoto", chat_id=cid, photo=self.photo_id, caption=caption)
        with open(path, "rb") as f:
            ok, res = tg("sendPhoto", chat_id=cid, caption=caption, files={"photo": f})
        if ok:
            self.photo_id = res["photo"][-1]["file_id"]
        return ok, res


def admin_note(text):
    print(f"[ADMIN] {text[:300]}")
    if ADMIN_CHAT_ID and not DRY_RUN:
        ok, res = tg("sendMessage", chat_id=ADMIN_CHAT_ID, text=text[:4000], disable_web_page_preview=True)
        if not ok:
            print(f"[WARN] admin message failed: {res}")


# ---------------------------------------------------------------- post builders
# Every builder returns a "plan": {"kind", "label", "card": (label, hook, theme) or image path,
#                                   "text": str, "poll"/"quiz": dict}


def ready_card(pid):
    """Premium card made in the monthly batch (content/cards/<id>.png), if it exists."""
    p = os.path.join(HERE, "content", "cards", pid + ".png")
    return p if os.path.exists(p) else None


def numbered_card(post, no, label="Career Intelligence", theme="orange"):
    """Premium card (3D illustration + text) built tonight, with the real number (#N) when given."""
    try:
        from card_maker import card_for
        return card_for(post, CARD_PATH, f"{label}  #{no}" if no else label, theme)
    except Exception as e:
        print(f"[WARN] numbered card failed ({e}), using the ready card")
        return None


def career_plan(st, pillar=None):
    bank = [p for p in parse_bank(CAREER_FILE) if p["id"] not in st["used_career"]]
    if not bank:
        return None
    pick = next((p for p in bank if pillar and p["tag"] == pillar), bank[0])
    no = st["career_no"]
    hook = pick["fields"].get("hook", "")
    text = "\n".join([f"🔥 {bold(f'Career Intelligence #{no}')}", "", bold(plain_hook(hook)), "",
                      render_body(pick["body"]), "",
                      "{{WEB}}",
                      "💾 Save this post. Share it with one friend who is job hunting."] + footer())

    def commit():
        st["used_career"].append(pick["id"])
        st["career_no"] = no + 1
    return {"kind": "career", "label": f"Career Intelligence #{no} ({pick['id']}, {pick['tag']})",
            "card": numbered_card(pick, no) or ready_card(pick["id"]) or (f"Career Intelligence #{no}", hook, "career"),
            "text": text, "commit": commit, "media_key": f"{pick['id']}-n{no}",
            "left": len(bank) - 1,
            "web": {"title": plain_hook(hook), "label": f"Career Intelligence #{no}", "body": pick["body"],
                    "slug": re.sub(r"[^a-z0-9]+", "-", plain_hook(hook).lower()).strip("-")[:70],
                    "categories": [54, 52], "key": pick["id"]}}


def body_to_html(label, body):
    """career.md body -> simple styled HTML for meganaukri.in."""
    E = html.escape
    out = [f'<p style="display:inline-block;background:#fff4ec;color:#e8590c;font-weight:800;padding:4px 12px;'
           f'border-radius:999px;font-size:14px;">🔥 {E(label)}</p>']
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]
    copy_next = False
    for b in blocks:
        lines = b.splitlines()
        m = re.match(r"^\*\*(.+)\*\*$", lines[0].strip())
        if m:
            title = re.sub(r"^[^A-Za-z0-9]+", "", m.group(1)).strip()
            out.append(f'<h2 style="color:#0f2a4a;border-left:5px solid #ff7a1a;padding-left:12px;">{E(title)}</h2>')
            copy_next = "copy" in title.lower()
            lines = lines[1:]
            if not lines:
                continue
        bul = [l for l in lines if l.strip().startswith("•")]
        if copy_next:
            txt = "<br>".join(E(l) for l in lines)
            out.append('<div style="background:#f8fafc;border:1px dashed #cbd5e1;border-radius:12px;padding:16px;'
                       f'font-family:Consolas,monospace;line-height:1.6;">{txt}</div>')
            copy_next = False
        elif bul and len(bul) == len(lines):
            out.append("<ul>" + "".join(f"<li>{E(l.strip().lstrip('•').strip())}</li>" for l in lines) + "</ul>")
        else:
            out.append("<p>" + "<br>".join(E(l) for l in lines) + "</p>")
    out.append('<div style="background:#fff7ed;border:1px solid #fed7aa;border-radius:14px;padding:16px;margin-top:20px;">'
               '<p style="margin:0 0 8px;font-weight:700;">Get daily verified fresher jobs + a new career post every Mon & Thu:</p>'
               '<a href="https://telegram.me/meganaukri" style="display:inline-block;background:#1778a8;color:#fff;padding:8px 14px;border-radius:9px;margin:4px;text-decoration:none;font-weight:700;">Telegram</a>'
               '<a href="https://www.whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F" style="display:inline-block;background:#0f7a3d;color:#fff;padding:8px 14px;border-radius:9px;margin:4px;text-decoration:none;font-weight:700;">WhatsApp</a>'
               '<a href="https://www.instagram.com/offcampusjob/" style="display:inline-block;background:#c13584;color:#fff;padding:8px 14px;border-radius:9px;margin:4px;text-decoration:none;font-weight:700;">Instagram</a></div>')
    out.append('<p>More: <a href="https://meganaukri.in/category/career-intelligence/">Career Intelligence</a> | '
               '<a href="https://meganaukri.in/category/jobs/offcampus-jobs/">Off-campus jobs</a> | '
               '<a href="https://meganaukri.in/category/placement-prep/">Placement prep</a></p>')
    return "\n".join(out)


def publish_web_post(web, card_path, st):
    """Career post -> meganaukri.in (Career Intelligence > Career Guides), card as featured image. Returns link."""
    if DRY_RUN or not WP_USER:
        return None
    try:
        media_id = None
        if card_path and upload_media(card_path, f"{web['key']}-web", st):
            media_id = st.get("media_ids", {}).get(f"{web['key']}-web.png")
        first = re.sub(r"\s+", " ", re.sub(r"\*\*.+?\*\*", "", web["body"])).strip()
        desc = (first[:150].rsplit(" ", 1)[0] + "...") if len(first) > 155 else first
        body = {"title": web["title"], "slug": web["slug"], "status": "publish",
                "content": body_to_html(web["label"], web["body"]), "categories": web["categories"],
                "meta": {"rank_math_title": web["title"][:60], "rank_math_description": desc,
                         "rank_math_focus_keyword": " ".join(web["title"].split()[:4])}}
        if media_id:
            body["featured_media"] = media_id
        if os.environ.get("WP_AUTHOR_ID"):
            body["author"] = int(os.environ["WP_AUTHOR_ID"])
        try:
            post = wp("POST", "posts", json=body)
        except requests.HTTPError:
            body.pop("meta", None)
            post = wp("POST", "posts", json=body)
        print(f"[WP] career post published: {post['link']}")
        return post["link"]
    except Exception as e:
        print(f"[WARN] website copy of career post failed: {e}")
        return None


def resource_plan(st):
    ready = [r for r in parse_bank(RESOURCE_FILE)
             if r["id"] not in st["used_resources"] and r["fields"].get("status", "").lower() == "ready"]
    if not ready:
        return None
    r = ready[0]  # strictly in file order
    if r["fields"].get("from", "") > TODAY.isoformat():  # optional "from: YYYY-MM-DD" = not before this date
        print(f"[INFO] next resource {r['id']} starts {r['fields']['from']}")
        return None
    f = r["fields"]
    url = f.get("url") or st["resource_urls"].get(r["id"])
    if not url and f.get("page"):  # publish the website page first, then link it
        url = publish_resource_page(r, st)
    if not url:
        return None
    text = "\n".join([f"🎁 {bold('Free Resource | MegaNaukri')}", "", bold(f.get("title", plain_hook(f.get('hook', '')))), "",
                      render_body(r["body"]), "",
                      f"👉 {bold('Get it free here:')} {url}", "",
                      "💾 Save this. Share it with your placement group."] + footer(short=True))

    def commit():
        st["used_resources"].append(r["id"])
    return {"kind": "resource", "label": f"Free Resource ({r['id']})",
            "card": numbered_card(r, None, "Free Resource", "green") or (f.get("card_label", "Free Resource"), f.get("hook", f.get("title", "")), "resource"),
            "text": text, "commit": commit, "media_key": r["id"]}


def wp_upload(path, st, key=None, ctype=None):
    """Upload a file to the WordPress media library once; returns its public URL (cached in state.json)."""
    cache = st.setdefault("media", {})
    key = key or os.path.basename(path)
    if key in cache:
        return cache[key]
    if not WP_USER or DRY_RUN:
        return None
    ext = os.path.splitext(path)[1].lower()
    ctype = ctype or {".png": "image/png", ".jpg": "image/jpeg", ".pdf": "application/pdf",
                      ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(ext, "application/octet-stream")
    with open(path, "rb") as f:
        r = requests.post(f"{WP_URL}/wp-json/wp/v2/media", auth=(WP_USER, WP_APP_PASSWORD), timeout=90,
                          headers={"Content-Disposition": f'attachment; filename="{os.path.basename(path)}"',
                                   "Content-Type": ctype}, data=f.read())
    r.raise_for_status()
    url = r.json().get("source_url")
    cache[key] = url
    st.setdefault("media_ids", {})[key] = r.json().get("id")
    print(f"[WP] uploaded {os.path.basename(path)} -> {url}")
    return url


def publish_resource_page(r, st):
    """content/resources/<page>.html -> WordPress post in 'Placement Materials'. Returns its link.
    {{file:NAME}} -> uploaded file URL, {{res:res-001}} -> link of an earlier resource page."""
    f = r["fields"]
    path = os.path.join(HERE, "content", "resources", f["page"])
    if DRY_RUN or not WP_USER or not os.path.exists(path):
        print(f"[INFO] resource page not published (dry run / no WP login / missing {path})")
        return None
    try:
        html_body = open(path, encoding="utf-8").read()
        for name in [x.strip() for x in f.get("files", "").split(",") if x.strip()]:
            url = wp_upload(os.path.join(HERE, "content", "resources", "files", name), st)
            html_body = html_body.replace("{{file:%s}}" % name, url)
        html_body = re.sub(r"\{\{res:([\w-]+)\}\}", lambda m: st["resource_urls"].get(
            m.group(1), "https://meganaukri.in/category/placement-materials/"), html_body)
        if "{{" in html_body:
            raise ValueError("unfilled {{...}} placeholder left in page")
        cat_ids = [int(x) for x in re.findall(r"\d+", f.get("categories", ""))]  # explicit IDs from resources.md
        if not cat_ids:
            cats = wp("GET", "categories", params={"slug": "placement-materials"})
            cat_ids = [c["id"] for c in cats][:1]
        body = {"title": f.get("title", r["id"]), "content": html_body, "status": "publish",
                "slug": f.get("slug", r["id"]),
                "meta": {"rank_math_title": f.get("seo_title", ""), "rank_math_description": f.get("seo_desc", ""),
                         "rank_math_focus_keyword": f.get("seo_title", "").split(":")[0].split("(")[0].strip()}}
        if cat_ids:
            body["categories"] = cat_ids
        if os.environ.get("WP_AUTHOR_ID"):
            body["author"] = int(os.environ["WP_AUTHOR_ID"])
        try:
            post = wp("POST", "posts", json=body)
        except requests.HTTPError:  # meta not accepted -> publish without it rather than skip the resource
            body.pop("meta", None)
            post = wp("POST", "posts", json=body)
        st["resource_urls"][r["id"]] = post["link"]
        print(f"[WP] resource page published: {post['link']}")
        return post["link"]
    except Exception as e:
        print(f"[WARN] resource page publish failed: {e}")
        return None


def weekend_card(n, companies):
    """Premium blue card on the fixed 3D background (content/cards/raw/weekend.jpg)."""
    raw = os.path.join(HERE, "content", "cards", "raw", "weekend.jpg")
    if not os.path.exists(raw):
        return None
    try:
        from card_maker import make
        return make(raw, CARD_PATH, "Weekend Apply List", f"*{n} jobs* from this week are still open.",
                    "Links re-checked today. Apply before Monday.", TODAY.strftime("%d %b"),
                    "Hiring this week", companies, theme="blue")
    except Exception as e:
        print(f"[WARN] weekend card failed ({e})")
        return None


def weekend_plan(st):
    posts = recent_posts(7)
    rows = []
    for p in posts:
        d = real_deadline(p)
        if d and d < TODAY:
            continue
        ok = still_open(official_link(p))
        print(f"[CHECK] {'OPEN ' if ok else ('CLOSED' if ok is False else 'UNSURE')} {short_title(p)}")
        if ok is False:
            continue
        rows.append((d, p))
        if len(rows) >= 10:
            break
    if len(rows) < 3:
        print(f"[INFO] Only {len(rows)} open jobs this week, Weekend list skipped.")
        return None
    rows.sort(key=lambda x: (x[0] is None, x[0] or TODAY))

    def build(n):
        lines = [f"✅ {bold('Weekend Apply List')} | {TODAY.strftime('%d %b %Y')}", "",
                 bold("This week's verified jobs that are still open. Use the weekend to apply") + " 👇", "", SEP, ""]
        for i, (d, p) in enumerate(rows[:n], 1):
            num = f"{i}️⃣" if i < 10 else "🔟"
            tag = ""
            if d:
                left = (d - TODAY).days
                tag = "  ⏰ " + ("Closes today" if left == 0 else "Closes tomorrow" if left == 1 else f"Closes {d.strftime('%d %b')}")
            lines += [f"{num} {bold(short_title(p))}{tag}", f"🔗 {p['link']}", ""]
        return "\n".join(lines + ["Apply links re-checked today. Apply early, many close without notice."] + footer())

    n = len(rows)
    msg = build(n)
    while utf16_len(msg) > 4000 and n > 3:
        n -= 1
        msg = build(n)
    companies = []
    for _, p in rows[:n]:
        c = short_title(p).split("|")[0].strip()
        c = re.split(r"\s+(?:Hiring|Off Campus|Recruitment)\b", c)[0]
        c = " ".join(c.split()[:3])
        if c and c not in companies:
            companies.append(c)
    return {"kind": "weekend", "label": f"Weekend Apply List ({n} jobs)",
            "card": weekend_card(n, companies[:3]) or ("Weekend Apply List", f"*{n} jobs* from this week are still open. Apply before Monday.", "weekend"),
            "media_key": f"weekend-{TODAY.isoformat()}",
            "text": msg, "commit": lambda: None}


def poll_plan(st):
    q = "🗳️ Tum Decide Karo: Monday ka Career Intelligence post kis topic pe chahiye?"
    text = "\n".join([f"🗳️ {bold('Tum Decide Karo!')}", "",
                      "Next Monday ka 9 PM post aap choose karoge. Jis topic ko sabse zyada votes milenge, "
                      "uspe detailed post + ready-to-copy template aayega.", "",
                      "👇 Vote karo (anonymous hai)"])

    def commit():
        pass
    return {"kind": "poll", "label": "Sunday poll", "card": None, "text": text, "commit": commit,
            "poll": {"question": q, "options": [o for o, _ in POLL_OPTIONS]}}


def poll_winner(st):
    """Close last Sunday's polls in every channel, add up the votes, return the winning pillar."""
    saved = st.get("poll") or {}
    msgs = saved.get("messages") or {}
    if not msgs or DRY_RUN:
        return None
    votes = [0] * len(POLL_OPTIONS)
    for cid, mid in msgs.items():
        ok, res = tg("stopPoll", chat_id=cid, message_id=mid)
        if ok:
            for i, o in enumerate(res.get("options", [])[:len(votes)]):
                votes[i] += o.get("voter_count", 0)
        time.sleep(0.5)
    st["poll"] = {"closed": TODAY.isoformat(), "votes": votes}
    print(f"[POLL] votes: {dict(zip([o for o, _ in POLL_OPTIONS], votes))}")
    if not any(votes):
        return None
    return POLL_OPTIONS[votes.index(max(votes))][1]


def quiz_plan(st):
    QUIZ_TOPICS = [
        ("TCS NQT Style | Aptitude", "percentages or profit & loss, numbers small enough to solve in 30 seconds"),
        ("Infosys Style | Reasoning", "number series or letter series"),
        ("Python Output", "predict the output of 2-3 lines of Python (lists, strings, loops)"),
        ("Accenture Style | Cognitive", "blood relations or direction sense, 2-3 short sentences"),
        ("SQL Interview", "what a short SQL query returns, or which clause to use"),
        ("Wipro Style | Aptitude", "time & work or pipes & cisterns"),
        ("HR Interview", "best way to answer a common fresher HR question (choose the most professional option)"),
        ("Capgemini Style | Pseudo-code", "output of a 3-4 line pseudo-code with a loop or condition"),
        ("Java Basics", "OOP concept: inheritance, overloading, static, or String immutability"),
        ("Cognizant GenC Style | Aptitude", "speed, time & distance or trains"),
        ("TCS NQT Style | Verbal", "pick the correct word to fill the blank in one sentence"),
        ("DBMS Interview", "keys, normalization, joins or ACID"),
        ("Infosys Style | Puzzle", "a short logical puzzle or coding-decoding"),
        ("C Programming Output", "output of 2-3 lines of C (operators, increment, printf)"),
        ("Accenture Style | Aptitude", "averages or ratio & proportion"),
        ("OS Interview", "process vs thread, deadlock, paging or scheduling"),
        ("DSA Basics", "stack, queue, array or linked list behaviour"),
        ("Capgemini Style | Aptitude", "simple / compound interest"),
        ("Networking Interview", "OSI layers, TCP vs UDP, IP or DNS basics"),
        ("Time Complexity", "Big-O of a short loop or common algorithm"),
    ]
    BANNED = ("highlight", "underline", "bold", "italic", "image", "figure", "diagram", "passage", "below", "graph")
    no = st["quiz_no"] + 1
    label, ask = QUIZ_TOPICS[(no - 1) % len(QUIZ_TOPICS)]
    prompt = f"""You write ONE placement quiz question for Indian freshers (Telegram quiz poll).
Category: {label}
Ask about: {ask}
Level: campus placement test, solvable in under 60 seconds.

STRICT RULES
- Telegram shows PLAIN TEXT only. Never write "highlighted", "underlined", "bold", "below", "figure", "passage".
  To point at a word, write it in CAPITALS or inside quotes.
- Question: max 160 characters, direct. For code, write it inline separated by ; e.g. x=[1,2,3]; print(x[-1]*2)
- Exactly 4 options, each max 40 characters, all different, only ONE correct. Wrong options = common mistakes.
- First solve it step by step in "working", then re-check the correct option matches the working.
- explanation: max 150 characters, shows the quick method.
- Write a fresh question, do not copy a real past paper.

Return ONLY JSON:
{{"working": "...", "question": "...", "options": ["...","...","...","..."], "correct_index": 0, "explanation": "..."}}"""
    if DRY_RUN and not GEMINI_API_KEY:
        q = {"question": "x=[1,2,3]; print(x[-1]*2)", "options": ["6", "2", "3", "Error"], "correct_index": 0,
             "explanation": "x[-1] is the last item 3, and 3*2 = 6."}
        model = "dry-run"
    else:
        q = model = None
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=GEMINI_API_KEY)
        last = None
        for m in [GEMINI_MODEL] + FALLBACK_MODELS:
            for _ in range(2):
                try:
                    txt = client.models.generate_content(model=m, contents=prompt,
                                                         config=types.GenerateContentConfig(temperature=0.5)).text or ""
                    cand = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
                    question = re.sub(r"\s+", " ", str(cand["question"])).strip()
                    opts = [re.sub(r"\s+", " ", str(o)).strip() for o in cand["options"]]
                    ci = int(cand["correct_index"])
                    if (len(opts) != 4 or len({o.lower() for o in opts}) != 4 or not 0 <= ci <= 3 or not question
                            or len(question) > 220 or any(not o or len(o) > 60 for o in opts)
                            or any(b in question.lower() for b in BANNED)):
                        raise ValueError("quiz rejected (shape/length/banned word)")
                    q, model = cand, m
                    break
                except Exception as e:
                    last = e
                    time.sleep(8)
            if q:
                break
        if not q:
            print(f"[WARN] Quiz failed: {last}")
            return None
    opts = [re.sub(r"\s+", " ", str(o)).strip() for o in q["options"]]
    correct = opts[int(q["correct_index"])]
    random.shuffle(opts)
    expl = str(q.get("explanation", "")).strip()[:170]
    print(f"[QUIZ] by {model} | #{no} | {label}")

    def commit():
        st["quiz_no"] = no
    return {"kind": "quiz", "label": f"Quiz #{no} ({label})", "card": None, "text": None, "commit": commit,
            "quiz": {"question": f"🧠 Placement Quiz #{no} | {label}\n\n{re.sub(chr(10), ' ', str(q['question']))}"[:300],
                     "options": opts, "correct": opts.index(correct),
                     "explanation": (expl + " | Daily jobs: meganaukri.in")[:200]}}


def override_plan(st):
    base = os.path.join(OVERRIDE_DIR, TODAY.isoformat())
    if not os.path.exists(base + ".md"):
        return None
    raw = open(base + ".md", encoding="utf-8").read().strip()
    hook = None
    m = re.match(r"^hook:\s*(.+)\n", raw)
    if m:
        hook, raw = m.group(1).strip(), raw[m.end():].strip()
    img = next((base + e for e in (".png", ".jpg", ".jpeg") if os.path.exists(base + e)), None)
    card = img or (("MegaNaukri", hook, "custom") if hook else None)
    return {"kind": "override", "label": f"Your own post ({TODAY.isoformat()}.md)", "card": card,
            "text": render_body(raw), "commit": lambda: None}


# ---------------------------------------------------------------- planning
WEEKDAY_TYPE = {0: "career", 1: "quiz", 2: "resource", 3: "career", 4: "quiz", 5: "weekend", 6: "poll"}


def make_plan(st):
    p = None if FORCE_TYPE else override_plan(st)
    if p:
        return p
    kind = FORCE_TYPE or WEEKDAY_TYPE[TODAY.weekday()]
    tries = {"career": ["career", "quiz"], "quiz": ["quiz", "career"], "resource": ["resource", "career", "quiz"],
             "weekend": ["weekend", "career", "quiz"], "poll": ["poll"]}[kind]
    pillar = poll_winner(st) if (kind == "career" and TODAY.weekday() == 0) else None
    for k in tries:
        try:
            p = {"career": lambda: career_plan(st, pillar), "quiz": lambda: quiz_plan(st),
                 "resource": lambda: resource_plan(st), "weekend": lambda: weekend_plan(st),
                 "poll": lambda: poll_plan(st)}[k]()
        except Exception as e:
            print(f"[WARN] {k} failed: {e}")
            p = None
        if p:
            if k != kind:
                print(f"[INFO] '{kind}' not possible today, posting '{k}' instead.")
            return p
    return None


def preview_next_week(st):
    """Saturday: tell Kunal what goes out next week (nothing is consumed)."""
    bank = [p for p in parse_bank(CAREER_FILE) if p["id"] not in st["used_career"]]
    res = [r for r in parse_bank(RESOURCE_FILE)
           if r["id"] not in st["used_resources"] and r["fields"].get("status", "").lower() == "ready"]
    no = st["career_no"]
    d = TODAY + timedelta(days=2)  # Monday
    lines = ["📅 MegaNaukri 9 PM plan for next week", "",
             f"Mon {d.strftime('%d %b')}: Career Intelligence #{no} (topic = Sunday poll winner)",
             f"Tue: Placement Quiz",
             f"Wed: " + (f"Free Resource: {res[0]['fields'].get('title', res[0]['id'])}" if res
                         else f"Career Intelligence (no resource marked ready)"),
             f"Thu: Career Intelligence #{no + 1}: " + (plain_hook(bank[1]['fields'].get('hook', '')) if len(bank) > 1 else "⚠️ bank empty"),
             "Fri: Placement Quiz", "Sat: Weekend Apply List", "Sun: Tum Decide Karo poll", "",
             f"Career posts left in bank: {len(bank)} | Resources ready: {len(res)}",
             "Want your own post on a day? Add content/override/YYYY-MM-DD.md in GitHub."]
    if len(bank) < LOW_BANK:
        lines += ["", "⚠️ Career bank is low. Ask Claude for next month's batch."]
    admin_note("\n".join(lines))


# ---------------------------------------------------------------- main
def social_text(plan, text):
    """Text for Facebook / Instagram. Quiz and poll days get a comment-style version (no Telegram polls there)."""
    if plan.get("quiz"):
        qz = plan["quiz"]
        letters = "ABCD"
        lines = [qz["question"], ""] + [f"{letters[i]}) {o}" for i, o in enumerate(qz["options"])]
        lines += ["", "👇 Comment your answer (A/B/C/D) first, then read the answer below.", "", ".", ".", ".",
                  f"✅ {bold('Answer:')} {letters[qz['correct']]}) {qz['options'][qz['correct']]}",
                  qz["explanation"].split(" | ")[0]] + footer(short=True)
        return "\n".join(lines)
    if plan.get("poll"):
        pl = plan["poll"]
        lines = [(text or pl["question"]).replace("👇 Vote karo (anonymous hai)", "").rstrip(), ""] + [f"{i}️⃣ {o}" for i, o in enumerate(pl["options"], 1)]
        lines += ["", "👇 Comment the number of the topic you want on Monday."] + footer(short=True)
        return "\n".join(lines)
    return text


def quiz_reel(plan, stext, st):
    """Tue/Fri quiz as a Reel on Instagram + Facebook (comment your answer, answer revealed at the end).
    Returns True when Instagram got the reel; otherwise the old text/photo path runs."""
    try:
        import meta_post
        from carousel import THEMES
        from post_to_telegram import wp_public_url
        from reel import make_quiz_reel, quiz_caption
        out, track = make_quiz_reel(plan["quiz"], THEMES[6], "quiz_reel.mp4", seed=TODAY.toordinal())
        print(f"[QUIZ REEL] {out} music={track}")
        if DRY_RUN:
            print(f"[DRY RUN][IG] QUIZ REEL\n{meta_post.cap_tags(quiz_caption(plan['quiz']))}")
            return True
        url = wp_public_url(out, f"quiz-reel-{TODAY.isoformat()}.mp4")
        if not url:
            return False
        ok, info = meta_post.ig_reel(url, quiz_caption(plan["quiz"]))
        fok, finfo = meta_post.fb_reel(url, stext, out)
        line = f"IG QUIZ REEL {'OK' if ok else 'FAILED: ' + str(info)} | FB QUIZ REEL {'OK' if fok else 'FAILED: ' + str(finfo)}"
        print(f"[META] {line}")
        st["log"].append(f"{TODAY} {line}")
        if not fok and meta_post.fb_enabled():
            meta_post.fb_text(meta_post.fb_caption(stext))
        if not ok:
            admin_note(f"⚠️ MegaNaukri 9 PM quiz reel: {line}")
        return ok
    except Exception as e:
        print(f"[WARN] quiz reel failed: {e}")
        return False


def post_social(plan, photo, text, preview_url, st):
    try:
        import meta_post
        if not meta_post.enabled():
            print("[META] secrets not set, Facebook/Instagram skipped")
            return
        stext = social_text(plan, text)
        if not stext:
            return
        if plan.get("quiz") and quiz_reel(plan, stext, st):
            return
        url = preview_url or (upload_media(photo, plan.get("media_key"), st) if photo and not DRY_RUN else None)
        from insta_daily import on as insta_daily_on  # then insta_daily.py fills the Instagram 9 PM slot
        line = meta_post.post_all(photo, stext, url, instagram=not insta_daily_on())
        st["log"].append(f"{TODAY} {line}")
        if "FAILED" in line:
            admin_note(f"⚠️ MegaNaukri 9 PM: {line}")
    except Exception as e:
        print(f"[WARN] Facebook/Instagram step failed: {e}")


def main():
    ids = chat_ids()
    if not BOT_TOKEN or not ids:
        print("[INFO] Telegram secrets not set. Nothing to do.")
        return
    st = load_state()
    plan = make_plan(st)
    if not plan:
        admin_note("⚠️ MegaNaukri 9 PM: nothing could be posted tonight (all options failed). Check GitHub Actions log.")
        save_state(st)
        sys.exit(1)
    print(f"[PLAN] {TODAY} {TODAY.strftime('%A')}: {plan['label']}")

    card = plan.get("card")
    photo = None
    if isinstance(card, str):
        photo = card
    elif card and card[1]:
        from cards import make_card
        photo = make_card(card[0], card[1], card[2], CARD_PATH)

    text = plan.get("text")
    if text and "{{WEB}}" in text:
        link = publish_web_post(plan["web"], photo, st) if plan.get("web") else None
        text = text.replace("{{WEB}}", f"📖 {bold('Full post + templates:')} {track(link, campaign='night')}\n" if link else "").replace("\n\n\n", "\n\n")
    if text and utf16_len(text) > 4096:
        text = text[:3900] + "\n\n🌐 https://meganaukri.in"
    caption_mode = bool(photo and text and utf16_len(text) <= 1024)
    # Best look: ONE message = big image on top (link preview of the card on meganaukri.in) + full text below.
    preview_url = None
    if photo and text and not caption_mode and os.environ.get("PREVIEW_MODE", "on") != "off":
        preview_url = upload_media(photo, plan.get("media_key"), st)

    if DRY_RUN:
        print("=" * 60)
        print(f"[DRY RUN] photo: {photo} | caption_mode: {caption_mode} | preview: {preview_url}")
        print(text or json.dumps(plan.get("quiz") or plan.get("poll"), ensure_ascii=False, indent=1))
        print("=" * 60)
        post_social(plan, photo, text, preview_url, st)
        plan["commit"]()
        print(f"[DRY RUN] state after: career_no={st['career_no']} quiz_no={st['quiz_no']} used={st['used_career'][-3:]}")
        return

    bc = Broadcaster()
    poll_msgs, ok_n, failed = {}, 0, []
    for i, cid in enumerate(ids):
        if i:
            time.sleep(GAP_SECONDS)
        errs = []
        if preview_url:
            ok, res = tg("sendMessage", chat_id=cid, text=text, link_preview_options=json.dumps(
                {"url": preview_url, "prefer_large_media": True, "show_above_text": True}))
            if not ok:
                errs.append(f"text+preview: {res}")
        elif photo:
            ok, res = bc.photo(cid, photo, text if caption_mode else "")
            if not ok:
                errs.append(f"photo: {res}")
        if text and not caption_mode and not preview_url:
            ok, err = send(cid, text)
            if not ok:
                errs.append(f"text: {err}")
        if plan.get("quiz"):
            qz = plan["quiz"]
            ok, res = tg("sendPoll", chat_id=cid, question=qz["question"], options=json.dumps(qz["options"]),
                         type="quiz", correct_option_id=qz["correct"], is_anonymous=True, explanation=qz["explanation"])
            if not ok:
                errs.append(f"quiz: {res}")
        if plan.get("poll"):
            pl = plan["poll"]
            ok, res = tg("sendPoll", chat_id=cid, question=pl["question"], options=json.dumps(pl["options"]),
                         is_anonymous=True)
            if ok:
                poll_msgs[cid] = res["message_id"]
            else:
                errs.append(f"poll: {res}")
        if errs:
            failed.append((cid, "; ".join(errs)))
            print(f"[FAILED] {cid} -> {'; '.join(errs)}")
        else:
            ok_n += 1
            print(f"[SENT] {cid}")

    if ok_n:
        plan["commit"]()
        if poll_msgs:
            st["poll"] = {"sent": TODAY.isoformat(), "messages": poll_msgs}
    st["log"].append(f"{TODAY} {plan['label']} -> {ok_n}/{len(ids)}")
    post_social(plan, photo, text, preview_url, st)

    if TODAY.weekday() == 5:
        preview_next_week(st)
    left = plan.get("left")
    if left is not None and left < LOW_BANK and TODAY.weekday() != 5:
        admin_note(f"⚠️ Only {left} Career Intelligence posts left in the bank. Ask Claude for next month's batch.")
    save_state(st)

    print("\n========== NIGHT POST SUMMARY ==========")
    print(f"Posted: {plan['label']} | Channels: {len(ids)} | OK: {ok_n} | Problems: {len(failed)}")
    for cid, err in failed:
        print(f"- {cid}: {err}")
    print("========================================")
    if ok_n == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
