"""
MegaNaukri Hands-Free Daily IT Job Auto-Publisher (v2)
------------------------------------------------------
- Loads editable rules from instructions.txt into Gemini system prompt
- Finds latest jobs from job-portal RSS feeds (free), picks the official apply link with plain code
- Code-level verification of every official apply URL (HTTP 200 + company/title present + not closed)
- Checks last 30 days of WordPress posts via REST API to prevent duplicates (company + role or Job ID)
- Publishes clean WordPress Gutenberg blocks (visual-editor editable, zero H1 in body, 2x social blocks)
- Sets Rank Math SEO meta + JobPosting JSON-LD schema (datePosted + validThrough = deadline or today+30d)
- Retries Gemini API 429/errors up to 3 times; fails workflow on fatal error so GitHub emails you
- Writes published_today.json for the optional Telegram auto-post step
"""

import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Network blips on the runner ("Network is unreachable", DNS, connect timeouts) used to kill the
# whole batch (20 Dec 2026, 11 AM). Retry ONLY connection failures: the request never reached the
# server, so retrying is safe even for POSTs (no duplicate posts). Waits 10s, 20s, 40s, 80s, 160s.
_retry = Retry(total=None, connect=5, read=0, status=0, other=0, redirect=10,
               backoff_factor=10, allowed_methods=None, raise_on_status=False)
_session = requests.Session()
_session.mount("https://", HTTPAdapter(max_retries=_retry))
_session.mount("http://", HTTPAdapter(max_retries=_retry))
requests.get, requests.post, requests.put, requests.delete, requests.head, requests.request = (
    _session.get, _session.post, _session.put, _session.delete, _session.head, _session.request)
from google import genai
from google.genai import types

IST = timezone(timedelta(hours=5, minutes=30))
NOW_IST = datetime.now(IST)
TODAY_DISPLAY = NOW_IST.strftime("%-d %B %Y") if os.name != "nt" else NOW_IST.strftime("%d %B %Y").lstrip("0")
TODAY_ISO = NOW_IST.strftime("%Y-%m-%d")
DEFAULT_VALID_THROUGH = (NOW_IST + timedelta(days=30)).strftime("%Y-%m-%dT23:59:59+05:30")
THIRTY_DAYS_AGO_ISO = (NOW_IST - timedelta(days=30)).strftime("%Y-%m-%dT00:00:00+05:30")

WP_URL = os.environ.get("WP_URL", "https://meganaukri.in").rstrip("/")
WP_USER = os.environ["WP_USER"]  # WordPress Editor username (NOT email)
WP_APP_PASSWORD = os.environ["WP_APP_PASSWORD"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
POST_STATUS = os.environ.get("POST_STATUS", "publish").strip().lower()
# SEO fix 4: fewer, stronger posts. Cap per run (2 runs/day -> 10/day). Raise with repo variable SITE_MAX_POSTS.
MAX_POSTS = min(int(os.environ.get("MAX_POSTS", "5")), int(os.environ.get("SITE_MAX_POSTS", "") or "5"))
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
# Free-tier backups (AI Studio rate-limit page: Flash Lite = 15 RPM / 500 RPD). Used only if main model fails.
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",") if m.strip()]
# Free daily limits (AI Studio rate-limit page): 3.8 Flash 20, 3.6 Flash 20, 3.5/3.1 Flash Lite 500.
MODEL_DAILY_CAP = {"gemini-3.8-flash": 18, "gemini-3.6-flash": 18, "gemini-3.5-flash-lite": 200, "gemini-3.1-flash-lite": 200}
MAX_GEMINI_CALLS = int(os.environ.get("MAX_GEMINI_CALLS", "15"))  # successful post-writing calls per run
MAX_GEMINI_ATTEMPTS = 40  # all tries incl. failures (overload 503s etc.)
GEMINI_GAP_SECONDS = 13  # free tier = 5 requests/minute

# Job portals: latest jobs are read from their RSS feeds (free, no Google Search quota needed)
# Job portals (WordPress sites). Script reads their latest posts via the WordPress REST API
# (20-30 posts) and falls back to the RSS /feed/ (~10 posts) if REST is blocked.
# Tested 01-Dec-2026 (active + official company links): fresheroffcampus, freshershunt,
# findmyjobss, freshersvoice, freshersdunia, fresheroffcamp. Rejected: fresheropenings, apuzz
# (no posts for weeks), jobcore (very few posts), fresherslaunch (not WordPress), freshersworld (blocks GitHub).
FEED_URLS = [u.strip() for u in (os.environ.get("FEED_URLS", "").strip() or ",".join([
    "https://www.fresheroffcampus.com/feed/",
    "https://freshershunt.in/feed/",
    "https://findmyjobss.com/feed/",
    "https://www.freshersvoice.com/feed/",
    "https://freshersdunia.in/feed/",
    "https://fresheroffcamp.in/feed/",
    "https://jobsnet.in/feed/",
    "https://commonjobs.in/feed/",
    "https://offcampusjobs4u.com/feed/",
    "https://www.freshersnow.com/feed/",
])).split(",") if u.strip()]
FEED_MAX_AGE_DAYS = 4

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

CLOSED_PHRASES = [
    "job has been filled",
    "position is closed",
    "position closed",
    "no longer accepting applications",
    "this job is no longer available",
    "job posting has expired",
    "application window has closed",
    "this requisition is closed",
    "sorry, this job is closed",
    "the job you are trying to apply for has been filled",
    "page not found",
]

SOCIAL_URLS = {
    "whatsapp": "https://whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F",
    "telegram": "https://telegram.me/meganaukri",
    "instagram": "https://www.instagram.com/offcampusjob/",
}


def wp_auth():
    return (WP_USER, WP_APP_PASSWORD)


def load_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


_gemini_state = {"calls": 0, "attempts": 0, "last": 0.0, "dead_models": set(), "per_model": {}}


def call_gemini_with_retry(client, system_instruction, user_prompt, use_search=False, max_retries=2):
    """
    Free-tier safe Gemini call.
    - Only SUCCESSFUL answers count toward the per-run cap (old code counted every failed
      503 retry, so a busy model ate the cap and the run stopped at 3 posts).
    - Model overloaded (503/504): one quick retry, then jump to the next model for this job.
      The main model is tried again on the next job (overload is usually temporary).
    - 404 (model removed) or daily 429 -> model switched off for the rest of the run.
    """
    if _gemini_state["calls"] >= MAX_GEMINI_CALLS:
        raise RuntimeError(f"Daily Gemini call cap reached ({MAX_GEMINI_CALLS})")
    config = types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.2)

    last_err = None
    for model in [GEMINI_MODEL] + FALLBACK_MODELS:
        if model in _gemini_state["dead_models"]:
            continue
        if _gemini_state["per_model"].get(model, 0) >= MODEL_DAILY_CAP.get(model, 15):
            continue
        for attempt in range(1, max_retries + 1):
            if _gemini_state["attempts"] >= MAX_GEMINI_ATTEMPTS:
                raise RuntimeError("All Gemini models failed: too many failed attempts this run")
            gap = GEMINI_GAP_SECONDS - (time.time() - _gemini_state["last"])
            if gap > 0:
                time.sleep(gap)
            _gemini_state["last"] = time.time()
            _gemini_state["attempts"] += 1
            try:
                t0 = time.time()
                resp = client.models.generate_content(model=model, contents=user_prompt, config=config)
                if not resp or not resp.text:
                    raise RuntimeError("Empty response from Gemini API")
                _gemini_state["calls"] += 1
                _gemini_state["per_model"][model] = _gemini_state["per_model"].get(model, 0) + 1
                print(f"[GEMINI] {model} answered in {int(time.time() - t0)}s (post #{_gemini_state['calls']})")
                return resp.text
            except Exception as e:
                last_err = e
                msg = str(e)
                if "404" in msg or "NOT_FOUND" in msg:
                    print(f"[MODEL] {model} not available -> next model")
                    _gemini_state["dead_models"].add(model)
                    break
                if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) and ("PerDay" in msg or "per day" in msg.lower() or attempt == max_retries):
                    print(f"[MODEL] {model} quota exhausted -> next model")
                    _gemini_state["dead_models"].add(model)
                    break
                busy = any(x in msg for x in ("503", "UNAVAILABLE", "504", "DEADLINE", "timed out", "Timeout"))
                if busy and attempt == max_retries:
                    print(f"[MODEL] {model} busy -> next model for this job")
                    break
                wait_sec = 30 if "429" in msg else 8
                print(f"[RETRY {attempt}/{max_retries}] {model}: {msg[:160]} | waiting {wait_sec}s")
                time.sleep(wait_sec)
    raise RuntimeError(f"All Gemini models failed. Last error: {last_err}")


def extract_json(raw_text):
    """Safely extract JSON object or array from Gemini response text."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        start_obj = text.find("{")
        start_arr = text.find("[")
        starts = [i for i in (start_obj, start_arr) if i != -1]
        if starts:
            s = min(starts)
            end = max(text.rfind("}"), text.rfind("]"))
            if end > s:
                text = text[s : end + 1]
    return json.loads(text)


def fetch_recent_wp_posts_30d():
    """Fetch all published/draft posts from the last 30 days via WordPress REST API."""
    posts = []
    page = 1
    while True:
        # FIX: params= dict so "+05:30" gets URL-encoded. Raw "+" became a space,
        # WordPress returned 400 and the old code silently disabled duplicate check.
        r = requests.get(
            f"{WP_URL}/wp-json/wp/v2/posts",
            params={
                "after": THIRTY_DAYS_AGO_ISO,
                "per_page": 100,
                "page": page,
                "status": "publish,draft,future,pending",
                "_fields": "id,slug,link,title,content,status",
            },
            auth=wp_auth(),
            timeout=25,
        )
        if r.status_code == 400 and page > 1 and "rest_post_invalid_page_number" in r.text:
            break  # genuinely past last page
        r.raise_for_status()  # any other error = stop run loudly (no silent duplicates)
        batch = r.json()
        if not batch:
            break
        for p in batch:
            title_clean = BeautifulSoup(p["title"]["rendered"], "html.parser").get_text(" ", strip=True)
            content_clean = BeautifulSoup(p["content"]["rendered"], "html.parser").get_text(" ", strip=True)
            posts.append({
                "id": p["id"],
                "slug": p["slug"].lower(),
                "title": title_clean,
                "url": p["link"],
                "content_lower": content_clean.lower() + " " + p["content"]["rendered"].lower(),
                "status": p.get("status", "publish"),
            })
        if len(batch) < 100:
            break
        page += 1
    return posts


CAT_PARENT = {}  # category id -> parent id (Off-Campus Jobs -> Jobs)


def fetch_wp_categories():
    """Map category names & slugs to WordPress category IDs."""
    url = f"{WP_URL}/wp-json/wp/v2/categories?per_page=100&_fields=id,name,slug,parent"
    r = requests.get(url, auth=wp_auth(), timeout=25)
    r.raise_for_status()
    cat_map = {}
    CAT_PARENT.clear()
    for c in r.json():
        CAT_PARENT[c["id"]] = c.get("parent", 0)
        # FIX: normalise ("Off-Campus Jobs" == "offcampus-jobs" == "Offcampus Jobs")
        cat_map[norm_cat(html.unescape(c["name"]))] = c["id"]
        cat_map[norm_cat(c["slug"])] = c["id"]
    return cat_map


def norm_cat(name):
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    return n[:-1] if n.endswith("s") else n  # "internships" == "internship"


def is_duplicate_post(company, role, job_id, existing_posts):
    """Check last 30 days of posts for same Job ID OR same company + role."""
    comp_low = company.strip().lower()
    role_tokens = set(re.findall(r"[a-z0-9]+", role.lower())) - {
        "trainee", "engineer", "developer", "analyst", "associate", "2025", "2026", "2027", "for", "and", "in", "of"
    }
    full_role_tokens = set(re.findall(r"[a-z0-9]+", role.lower())) - {"2025", "2026", "2027", "for", "and", "in", "of"}
    job_id_clean = (job_id or "").strip().lower()

    for ep in existing_posts:
        ep_title = ep["title"].lower()
        # 1. Exact Job ID match (ignore generic placeholders)
        if job_id_clean and len(job_id_clean) >= 4 and "not" not in job_id_clean:
            if job_id_clean in ep["content_lower"] or job_id_clean in ep_title:
                return True, f"Job ID '{job_id}' already in post #{ep['id']} ({ep['title']})"

        # 2. Same company + same role match
        if comp_low and comp_low in ep_title:
            ep_tokens = set(re.findall(r"[a-z0-9]+", ep_title))
            overlap = full_role_tokens.intersection(ep_tokens)
            if full_role_tokens and len(overlap) >= max(2, len(full_role_tokens) - 1):
                return True, f"Same company+role in post #{ep['id']} ({ep['title']})"
            if role_tokens and role_tokens.issubset(ep_tokens):
                return True, f"Same company+role keywords in post #{ep['id']} ({ep['title']})"
    return False, None


GENERIC_COMPANY_WORDS = {
    "india", "pvt", "private", "ltd", "limited", "inc", "llc", "llp", "corp", "corporation",
    "company", "technologies", "technology", "tech", "solutions", "services", "systems",
    "software", "global", "group", "the", "and", "consulting", "labs", "digital", "infotech",
}
GENERIC_ROLE_WORDS = {
    "senior", "junior", "fresher", "freshers", "trainee", "intern", "internship", "2025", "2026",
    "2027", "for", "and", "the", "with", "role", "job", "jobs", "level", "entry", "associate",
}
MIN_REAL_TEXT = 700  # below this the page is a JavaScript shell (Workday, SmartRecruiters etc.)


def fetch_page(url):
    """Return (final_url, status, visible_text, raw_html) or raise."""
    resp = requests.get(url, headers=HEADERS, timeout=25, allow_redirects=True)
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return resp.url, resp.status_code, text, resp.text


def company_core_tokens(company):
    toks = [t for t in re.findall(r"[a-z0-9]+", company.lower()) if len(t) >= 2]
    core = [t for t in toks if t not in GENERIC_COMPANY_WORDS]
    return core or toks


def role_core_tokens(role):
    return [t for t in re.findall(r"[a-z0-9]+", role.lower()) if len(t) >= 3 and t not in GENERIC_ROLE_WORDS]


def text_matches_job(text_low, company, role):
    """Company ka main naam + role ke kam se kam aadhe main words VISIBLE text me hone chahiye."""
    core = company_core_tokens(company)
    company_ok = bool(core) and core[0] in text_low
    r_toks = role_core_tokens(role)
    hits = sum(1 for t in r_toks if t in text_low)
    role_ok = (not r_toks) or hits >= max(1, (len(r_toks) + 1) // 2)
    return company_ok, role_ok


def find_closed_phrase(text_low):
    for phrase in CLOSED_PHRASES:
        if phrase in text_low:
            return phrase
    return None


def verify_apply_url_code_level(official_url, company, role, source_url=""):
    """
    Code-level verification BEFORE publishing (stricter than v2):
    1) Official apply URL must return HTTP 200 and must not be a homepage / search page.
    2) Closed/expired phrases rejected.
    3) If the official page has real text: company core name AND role words must be in
       VISIBLE text (old code matched any token like "india"/"software" anywhere in raw
       HTML, so almost every page passed).
    4) If the official page is a JavaScript shell (Workday, SmartRecruiters, Superset...),
       requests can't read it. Then the portal source_url must be live, mention the company
       + role, and not say closed. Content facts then come from that portal text, and
       the log marks it so you know.
    """
    if not official_url or not official_url.startswith("http"):
        return None, "Missing or invalid official_apply_url"

    path = urlparse(official_url).path.strip("/")
    if not path or path.lower() in {"careers", "jobs", "career", "en/careers", "join-us"}:
        return None, "Apply URL is a generic careers homepage, not a specific job"

    try:
        final_url, status, text, raw = fetch_page(official_url)
    except Exception as e:
        return None, f"Request failed: {e}"

    if status != 200:
        return None, f"HTTP {status} (expected 200)"

    low = text.lower()
    closed = find_closed_phrase(low)
    if closed:
        return None, f"Vacancy closed/expired ('{closed}')"

    if len(text) >= MIN_REAL_TEXT:
        company_ok, role_ok = text_matches_job(low, company, role)
        if not company_ok:
            return None, f"Official page text does not mention company '{company}'"
        if not role_ok:
            return None, f"Official page text does not match role '{role}'"
        return {"final_url": final_url, "page_text": text[:15000], "content_source": "official"}, None

    # JavaScript-rendered official page -> fall back to portal page for facts
    if not source_url:
        return None, "Official page is JavaScript-only and no source_url to cross-check"
    try:
        _, s_status, s_text, _ = fetch_page(source_url)
    except Exception as e:
        return None, f"Official page JS-only; source_url request failed: {e}"
    if s_status != 200 or len(s_text) < MIN_REAL_TEXT:
        return None, f"Official page JS-only; source_url HTTP {s_status} / too little text"
    s_low = s_text.lower()
    closed = find_closed_phrase(s_low) or ("expired" in s_low[:3000] and "expired")
    if closed:
        return None, f"Source portal says closed/expired ('{closed}')"
    company_ok, role_ok = text_matches_job(s_low, company, role)
    if not (company_ok and role_ok):
        return None, "Official page JS-only and source portal text does not match company+role"
    return {"final_url": final_url, "page_text": s_text[:15000], "content_source": "portal"}, None


def deadline_passed(valid_through):
    """True if the official last date is already over (old code would publish expired jobs)."""
    if not valid_through:
        return False
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(valid_through))
    if not m:
        return False
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").date() < NOW_IST.date()
    except ValueError:
        return False


IT_WORDS = [
    "software", "developer", "engineer", "analyst", "sde", "java", "python", "data", "cloud", "devops",
    "tester", "testing", "qa ", "full stack", "frontend", "front end", "backend", "web ", "it ",
    "graduate trainee", "technical", "tech ", "programmer", "cyber", "network", "sap", "salesforce",
    "machine learning", "ai ", "support engineer", "associate", "intern", "off campus", "freshers",
]
NON_IT_WORDS = [
    "govt", "government", "sarkari", "railway", "ssc", "upsc", "bank po", "police", "army", "navy",
    "nursing", "teacher", "admit card", "result", "answer key", "syllabus", "exam date", "recruitment notification",
]
ATS_HINTS = [
    "myworkdayjobs", "workday", "smartrecruiters", "lever.co", "greenhouse", "superset", "keka", "zoho",
    "icims", "taleo", "successfactors", "oraclecloud", "amazon.jobs", "careers", "career", "jobs.",
    "/jobs", "/job/", "apply", "hirist", "darwinbox", "freshteam", "ashbyhq", "eightfold", "phenom",
]
BLOCK_DOMAINS = [
    "whatsapp", "telegram", "t.me", "instagram", "facebook", "twitter", "x.com", "linkedin.com/company",
    "youtube", "google.com", "goo.gl", "play.google", "pinterest", "wa.me", "bit.ly/join",
    # job boards are not the company's official page
    "naukri.com", "indeed.", "foundit.", "monsterindia", "shine.com", "glassdoor", "linkedin.com/jobs",
    "timesjobs", "apna.co", "workindia", "hirist.", "instahyre", "cutshort",
    # link shorteners / ad links hide the real page
    "tinyurl.com", "bit.ly", "cutt.ly", "shorturl", "rb.gy", "is.gd", "linktr.ee",
]


BIG_COMPANIES = [
    "tcs", "infosys", "wipro", "hcl", "tech mahindra", "accenture", "cognizant", "capgemini", "ibm", "deloitte",
    "amazon", "microsoft", "google", "oracle", "sap", "cisco", "intel", "adobe", "salesforce", "dell", "hp ",
    "ey ", "kpmg", "pwc", "ltimindtree", "lti", "mphasis", "persistent", "zoho", "freshworks", "paypal", "jp morgan",
    "jpmorgan", "goldman", "morgan stanley", "walmart", "flipkart", "swiggy", "zomato", "paytm", "qualcomm",
    "nvidia", "samsung", "siemens", "bosch", "honeywell", "ntt data", "virtusa", "hexaware", "genpact",
    "barclays", "hsbc", "citi", "wells fargo", "american express", "visa", "mastercard", "uber", "atlassian",
]


def is_big_company(title):
    t = f" {title.lower()} "
    return any(f" {b.strip()} " in t or t.find(f" {b.strip()}") >= 0 for b in BIG_COMPANIES)


def fetch_wp_rest(feed_url):
    """Latest 30 posts via WordPress REST API (more than RSS). Returns None if not available."""
    from email.utils import parsedate_to_datetime  # noqa: F401 (keeps import style)
    base = feed_url.split("/feed")[0].rstrip("/")
    try:
        r = requests.get(f"{base}/wp-json/wp/v2/posts", headers=HEADERS, timeout=25,
                         params={"per_page": 30, "_fields": "date_gmt,link,title"})
        if r.status_code != 200:
            return None
        data = r.json()
        if not isinstance(data, list):
            return None
    except Exception:
        return None
    items = []
    for p in data:
        title = html.unescape(re.sub(r"<[^>]+>", "", (p.get("title") or {}).get("rendered", ""))).strip()
        try:
            pub = datetime.strptime(p.get("date_gmt", ""), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            pub = None
        if title and p.get("link"):
            items.append({"title": title, "link": p["link"], "published": pub})
    return items


def parse_feed(feed_url):
    """Return list of {title, link, published(datetime)} from an RSS feed."""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    r = requests.get(feed_url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    items = []
    try:
        root = ET.fromstring(r.content)
        raw_items = [(it.findtext("title"), it.findtext("link"), it.findtext("pubDate")) for it in root.iter("item")]
    except ET.ParseError:
        # Broken XML (plugin junk inside feed) -> read <item> blocks with regex instead
        txt = r.content.decode("utf-8", "ignore")
        def grab(tag, block):
            m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", block, re.S)
            return re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1)).strip() if m else ""
        raw_items = [(grab("title", b), grab("link", b), grab("pubDate", b))
                     for b in re.findall(r"<item\b.*?</item>", txt, re.S)]
    for title, link, pub_raw in raw_items:
        title = html.unescape((title or "").strip())
        link = (link or "").strip()
        try:
            pub = parsedate_to_datetime(pub_raw or "")
        except Exception:
            pub = None
        if title and link:
            items.append({"title": title, "link": link, "published": pub})
    return items


def looks_like_it_job(title):
    t = f" {title.lower()} "
    if any(w in t for w in NON_IT_WORDS):
        return False
    return any(w in t for w in IT_WORDS)


def find_apply_link(portal_url, raw_html):
    """Pick the official company apply link from a portal post (no AI, plain code)."""
    soup = BeautifulSoup(raw_html, "html.parser")
    portal_host = urlparse(portal_url).netloc.replace("www.", "")
    best, best_score = None, 0
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href.startswith("http"):
            continue
        host = urlparse(href).netloc.lower().replace("www.", "")
        if not host or portal_host in host or any(b in href.lower() for b in BLOCK_DOMAINS):
            continue
        text = a.get_text(" ", strip=True).lower()
        score = 0
        if "apply" in text or "click here" in text or "official" in text:
            score += 3
        if any(h in href.lower() for h in ATS_HINTS):
            score += 2
        if score > best_score:
            best, best_score = href, score
    return best if best_score >= 2 else None


def discover_jobs_from_feeds(existing_posts):
    """Collect latest IT fresher jobs from portal RSS feeds (newest first)."""
    cutoff = NOW_IST - timedelta(days=FEED_MAX_AGE_DAYS)
    seen_titles = set()
    found = []
    for feed in FEED_URLS:
        try:
            items = fetch_wp_rest(feed)
            how = "REST"
            if not items:
                items = parse_feed(feed)
                how = "RSS"
            print(f"[FEED] {feed} -> {len(items)} items ({how})")
        except Exception as e:
            print(f"[FEED] {feed} skipped: {e}")
            continue
        for it in items:
            if it["published"] and it["published"] < cutoff:
                continue
            key = re.sub(r"[^a-z0-9]", "", it["title"].lower())[:60]
            if key in seen_titles or not looks_like_it_job(it["title"]):
                continue
            seen_titles.add(key)
            found.append(it)
    # Rule: latest first, and big / well-known companies get preference
    found.sort(key=lambda x: (is_big_company(x["title"]), (x["published"] or NOW_IST).date()), reverse=True)
    return found


POST_FORMAT = os.environ.get("POST_FORMAT", "v1").strip().lower()
if POST_FORMAT == "v2":
    TITLE_RULES = """  "post_title": "[Company] Recruitment 2026 for [Role] | [City] | [Freshers / YYYY Batch Freshers / X-Y Years Exp]. For students/interns use: [Company] Internship 2026 for [Role] | [City] | [YYYY Batch]. Write 'Off Campus Drive' instead of 'Recruitment' ONLY if the page itself calls it a drive. Never repeat a word like Freshers. YEAR: use 2026, but if the role or programme names another year (e.g. 'Summer 2027 Intern'), use THAT year once and remove it from the role: 'Salesforce Internship 2027 for Software Engineer Intern'. Never show two different years in one title.",
  "seo_title": "Max 60 chars, starts with '[Company] Recruitment 2026' (or Internship 2026 / Off Campus Drive 2026) then the role",
  "meta_description": "140-155 chars with company, role, city, eligibility (batch/degree) and the last date if listed",
  "focus_keyword": "[Company] Recruitment 2026 (or [Company] Internship 2026 / [Company] Off Campus Drive 2026, same word as the title)",
  "slug": "company-recruitment-role-city (or company-internship-role-city / company-off-campus-drive-role-city), lowercase, no year","""
    EXTRA_FIELDS = """  "apply_if": ["2-3 short points: who SHOULD apply, only from the page (degree, batch, skills, location)"],
  "skip_if": ["1-2 short points: who should NOT apply, only from the page (wrong batch, needs X years, needs a skill or location). Empty list if the page gives nothing"],
  "selection_rounds": ["each round exactly as the page names it, in order. EMPTY list if the page does not list rounds; never guess"],
  "prep_note": "For prep_topics below: exactly 3 topics, each tied to a skill or round NAMED in the page text. For faqs: exactly 3, each answerable from the page (no generic questions).",
"""
else:
    TITLE_RULES = """  "post_title": "[Company] [Role] 2026 | [City] | [Freshers / YYYY Batch Freshers / Internship / X-Y Years Exp] (never repeat a word like Freshers; batch goes ONLY in the last part)",
  "seo_title": "Max 60 chars Rank Math SEO title",
  "meta_description": "140-155 chars with company, role, city, eligibility",
  "focus_keyword": "[Company] [Role]",
  "slug": "company-role-city","""
    EXTRA_FIELDS = ""


def generate_structured_post(client, instructions, cand, verified_page, existing_posts):
    """Generate structured job post JSON strictly from the verified official page text."""
    live = [p for p in existing_posts if p.get("status") == "publish" and "?p=" not in p["url"]]
    similar_choices = "\n".join(f"- {p['title']} => {p['url']}" for p in live[:20])

    source_label = "OFFICIAL COMPANY PAGE TEXT" if verified_page.get("content_source") == "official" else "JOB PORTAL PAGE TEXT (official page was JavaScript-only)"
    prompt = f"""Create a complete, verified MegaNaukri job post STRICTLY from the {source_label} below.
If that text does not clearly describe this exact job, or shows the job is closed/expired, return {{"skip": true, "skip_reason": "..."}}.
Today's date (IST): {TODAY_DISPLAY} (ISO: {TODAY_ISO}).
Default validThrough if no last date is mentioned on the official page: {DEFAULT_VALID_THROUGH}.

CANDIDATE INFO:
- Job portal headline (hint only, may be clickbait; trust the page text): {cand['title']}
- Source Portal URL: {cand['link']}
- Official Apply URL: {verified_page['final_url']}
Read company name, exact role, Job ID and city from the page text yourself.

{source_label} (ONLY source of facts):
{verified_page['page_text']}

EXISTING MEGANAUKRI POSTS (pick up to 4 real matching URLs ONLY from this list for similar_jobs):
{similar_choices}

Return ONLY valid JSON with these exact keys:
{{
  "skip": false,
  "skip_reason": "",
  "company": "Exact Company Name",
  "role": "Exact Job Role",
  "location": "City, State",
  "city_short": "City",
  "job_id": "Exact Job ID or Not listed",
{TITLE_RULES}
  "categories": ["Off-Campus Jobs"],
  "featured_image_text": "Company | Role | City",
  "telegram_eligibility": "max 80 chars, who can apply, e.g. 'B.E/B.Tech CS/IT, 2025-2026 Batch' or '0-2 Years, Any Graduate (Night Shift)'",
  "telegram_job_type": "max 40 chars, e.g. 'Full-time', 'Full-time (Hybrid)', '6-Month Internship', 'Full-time (Remote)'",
  "apply_button_text": "Exact apply button text on the official page if visible (e.g. Apply Now, I'm interested), else Apply",
  "intro": "2-3 short simple sentences (40-60 words) strictly from official listing.",
  "overview_rows": [
    ["Company", "..."],
    ["Job role", "..."],
    ["Location", "..."],
    ["Job ID", "... (omit this row if not listed)"],
    ["Shifts", "... (only if the page mentions shifts)"],
    ["Eligible batch", "... (only if the page names a batch)"],
    ["Job type", "..."],
    ["Key skills", "..."],
    ["Salary", "Official salary or Not disclosed"],
    ["Last date", "Official last date or Not mentioned (apply early)"]
  ],
  "role_summary": "2 short sentences from official listing.",
  "responsibilities": ["bullet 1", "bullet 2", "bullet 3"],
  "required_skills": ["skill 1", "skill 2", "skill 3"],
  "who_suits": "1 clear sentence.",
  "eligibility_items": [
    ["Educational qualification:", "..."],
    ["Experience:", "..."]
  ],
  "self_check": ["check 1", "check 2", "check 3"],
{EXTRA_FIELDS}  "salary_selection": "2-3 short sentences covering salary, last date, and selection rounds from official page.",
  "key_skills_summary": "comma-separated key skills",
  "prep_intro": "1-2 short sentences.",
  "prep_topics": [
    {{"title": "Topic 1", "points": ["point 1", "point 2", "point 3"]}},
    {{"title": "Topic 2", "points": ["point 1", "point 2", "point 3"]}},
    {{"title": "Topic 3", "points": ["point 1", "point 2", "point 3"]}},
    {{"title": "HR & Readiness (or another topic)", "points": ["point 1", "point 2", "point 3"]}}
  ],
  "faqs": [
    {{"q": "What does a ... do at ...?", "a": "..."}},
    {{"q": "Can freshers apply?", "a": "Yes. ... or No. ..."}},
    {{"q": "Job-specific yes/no question?", "a": "Yes. ... or No. ..."}},
    {{"q": "What is the salary and the last date?", "a": "..."}}
  ],
  "similar_jobs": [
    {{"title": "Exact title from list", "url": "https://meganaukri.in/..."}}
  ],
  "job_posting_schema": {{
    "@context": "https://schema.org/",
    "@type": "JobPosting",
    "title": "Exact Role",
    "description": "Concise official summary",
    "datePosted": "{TODAY_ISO}",
    "validThrough": "{DEFAULT_VALID_THROUGH}",
    "employmentType": "FULL_TIME",
    "hiringOrganization": {{
      "@type": "Organization",
      "name": "Company Name",
      "sameAs": "https://company-official-site"
    }},
    "jobLocation": {{
      "@type": "Place",
      "address": {{
        "@type": "PostalAddress",
        "addressLocality": "City",
        "addressCountry": "IN"
      }}
    }}
  }}
}}
"""
    # FIX: no Google Search here. Facts must come ONLY from the verified page text;
    # search let Gemini mix in other sites' (possibly wrong) details and wasted grounding quota.
    raw = call_gemini_with_retry(client, instructions, prompt, use_search=False, max_retries=3)
    return extract_json(raw)


def esc(val):
    return html.escape(str(val or ""), quote=True)


C_DARK, C_MUTED, C_BLUE, C_LINE, C_SOFT = "#0b2447", "#566782", "#1d4ed8", "#d5e2f6", "#f2f7ff"
BTN = "display:inline-block;margin:0 10px 10px 0;padding:13px 24px;background:{bg};color:#ffffff;border-radius:10px;font-weight:700;text-decoration:none;text-align:center;"
H2 = f"margin:34px 0 14px;padding-left:12px;border-left:4px solid {C_BLUE};color:{C_DARK};font-size:1.45rem;line-height:1.3;scroll-margin-top:84px;"
H3 = f"margin:20px 0 8px;color:{C_DARK};font-size:1.15rem;line-height:1.3;"
PILL = f"display:inline-block;margin:0 8px 8px 0;padding:3px 12px;background:#ffffff;border:1px solid {C_LINE};border-radius:999px;color:{C_DARK};font-size:.9rem;"
JUMP = f"display:inline-block;margin:0 6px 8px 0;padding:6px 13px;background:{C_SOFT};border:1px solid {C_LINE};border-radius:999px;color:{C_DARK};font-size:.92rem;font-weight:600;text-decoration:none;"
SOCIAL_WA = "https://www.whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F"


def has_job_id(data):
    j = str(data.get("job_id") or "").strip().lower()
    return bool(j) and "not" not in j


def social_box(heading, sub):
    a = 'target="_blank" rel="noopener noreferrer"'
    return (
        f'<div style="margin:24px 0;padding:22px;background:#ffffff;border:2px solid {C_LINE};border-radius:16px;">\n'
        f'<p style="margin:0 0 6px;color:{C_DARK};font-size:1.3rem;font-weight:700;line-height:1.3;">{heading}</p>\n'
        f'<p style="margin:0 0 16px;color:{C_MUTED};">{sub}</p>\n'
        f'<div><a href="{SOCIAL_WA}" {a} style="{BTN.format(bg="#0f7a3d")}">Join WhatsApp Channel</a>'
        f'<a href="https://telegram.me/meganaukri" {a} style="{BTN.format(bg="#1778a8")}">Join Telegram Channel</a>'
        f'<a href="https://www.instagram.com/offcampusjob/" {a} style="{BTN.format(bg="#c13584")}">Follow on Instagram</a></div>\n'
        f'</div>'
    )


def quick_check_box(data, company, apply_u, source):
    """v2: eligibility at a glance + who should / should not apply + how MegaNaukri checked the listing."""
    rows = [(str(k).rstrip(":"), str(v)) for k, v in data.get("eligibility_items", []) if str(v).strip()]
    ov = {str(k).lower(): str(v) for k, v in data.get("overview_rows", []) if str(v).strip()}
    for key, label in (("eligible batch", "Batch"), ("last date", "Last date"), ("salary", "Salary")):
        if ov.get(key):
            rows.append((label, ov[key]))
    li = "".join(f"<li><strong>{esc(k)}:</strong> {esc(v)}</li>" for k, v in rows)
    yes = "".join(f"<li>{esc(x)}</li>" for x in data.get("apply_if") or [] if str(x).strip())
    no = "".join(f"<li>{esc(x)}</li>" for x in data.get("skip_if") or [] if str(x).strip())
    where = (f'the <a href="{apply_u}" target="_blank" rel="noopener noreferrer">official {company} careers listing</a>'
             if source == "official" else
             f'the <a href="{apply_u}" target="_blank" rel="noopener noreferrer">job listing</a> (the official page loads only with JavaScript, so we read the portal copy and checked the link opens)')
    out = [f'<div id="quick-check" style="margin:0 0 20px;padding:20px 22px;background:#ffffff;border:2px solid {C_BLUE};border-radius:16px;">',
           f'<p style="margin:0 0 10px;color:{C_DARK};font-size:1.2rem;font-weight:700;">Eligibility at a glance</p>',
           f'<ul style="margin:0 0 12px;">{li}</ul>']
    if yes:
        out.append(f'<p style="margin:0 0 4px;font-weight:700;color:#0f7a3d;">Apply if</p><ul style="margin:0 0 12px;">{yes}</ul>')
    if no:
        out.append(f'<p style="margin:0 0 4px;font-weight:700;color:#b91c1c;">Skip if</p><ul style="margin:0 0 12px;">{no}</ul>')
    out.append(f'<p style="margin:0;color:{C_MUTED};font-size:.92rem;">Checked by MegaNaukri on {esc(TODAY_DISPLAY)}: we opened {where} and confirmed it is live. Every fact on this page comes from that listing.</p>')
    out.append("</div>")
    return "\n".join(out)


def render_gutenberg_post(template_str, data, apply_url, source="official", past=None):
    """
    Builds the post in the SAME inline-styled HTML as the hand-made MegaNaukri posts
    (hero card + pills, jump-to links, accent H2s, card table, tap-to-open prep topics,
    orange safety box, two social boxes). Theme CSS can't override inline styles, so the
    look matches old posts. WordPress shows it as a Classic block = editable in visual editor.
    """
    a = 'target="_blank" rel="noopener noreferrer"'
    company, role = esc(data["company"]), esc(data["role"])
    city_raw = str(data.get("city_short") or data["location"])
    if city_raw.strip().lower() in GENERIC_PLACES and data.get("location"):
        city_raw = data["location"] if str(data["location"]).strip().lower() not in GENERIC_PLACES else city_raw
    city = esc(city_raw)
    jid = esc(data.get("job_id")) if has_job_id(data) else ""
    apply_u = esc(apply_url)
    apply_btn = f'<a href="{apply_u}" {a} style="{BTN.format(bg=C_BLUE)}">Apply on {company} Careers</a>'
    ul = lambda items: "<ul>\n" + "\n".join(f"<li>{esc(x)}</li>" for x in items) + "\n</ul>"

    # pills: company, city, role, job type (+ shift) from overview rows
    ov = [(str(k), str(v)) for k, v in data.get("overview_rows", []) if str(v).strip()]
    job_type = next((v for k, v in ov if k.lower() == "job type"), "")
    shift = next((v for k, v in ov if k.lower() in ("shift", "shifts")), "")
    tag4 = " · ".join(x for x in [job_type, shift] if x)
    pills = "".join(f'<span style="{PILL}">{esc(p)}</span>' for p in [data["company"], data.get("city_short") or data["location"], data["role"], tag4] if p)

    head_line = f"{company} | {esc(data['location'])}" + (f" | Job ID {jid}" if jid else "")
    parts = []
    parts.append(
        f'<div style="margin:0 0 20px;padding:24px;background:{C_SOFT};border:1px solid {C_LINE};border-radius:16px;">\n'
        f'<div style="margin:0 0 12px;"><span style="display:inline-block;padding:4px 12px;background:#ffffff;border:1px solid {C_LINE};border-radius:999px;color:{C_BLUE};font-size:.9rem;font-weight:600;">MegaNaukri Job Update</span></div>\n'
        f'<div style="margin:0 0 12px;color:{C_DARK};font-size:1.12rem;font-weight:700;">{head_line}</div>\n'
        f'<p style="margin:0 0 14px;">{esc(data["intro"])}</p>\n'
        f'<div style="margin:0 0 8px;">{pills}</div>\n'
        f'<div style="margin:8px 0 0;color:{C_MUTED};font-size:.92rem;">Last updated: {esc(TODAY_DISPLAY)}</div>\n</div>'
    )
    if POST_FORMAT == "v2":
        parts.append(quick_check_box(data, company, apply_u, source))
    parts.append(social_box("Get job alerts on WhatsApp, Telegram and Instagram",
                            "We post fresher jobs, off-campus drives and internship updates every day. Follow the channel you use most."))
    jumps = [("overview", "Overview"), ("eligibility", "Eligibility"), ("apply", "How to apply"), ("prepare", "Interview prep"),
             ("faqs", "FAQs"), ("resume-check", "Resume check"), ("more-jobs", "Similar jobs")]
    if POST_FORMAT != "v2":
      parts.append(
        f'<div style="margin:0 0 20px;padding:16px 18px;border:1px solid {C_LINE};border-radius:14px;">\n'
        f'<div style="margin:0 0 10px;color:{C_DARK};font-weight:700;">Jump to</div>\n<div>'
        + "".join(f'<a href="#{i}" style="{JUMP}">{t}</a>' for i, t in jumps) + "</div>\n</div>"
    )

    # overview card table
    rows = [(k, esc(v)) for k, v in ov if not (k.lower() == "job id" and not jid)]
    rows = [(k, esc(data.get("company_full") or v) if k.lower() == "company" else v) for k, v in rows]
    rows.append(("Official listing", f'<a href="{apply_u}" {a}>{company} Careers</a>'))
    trs = []
    for i, (k, v) in enumerate(rows):
        bb = f"border-bottom:1px solid {C_LINE};" if i < len(rows) - 1 else ""
        trs.append(
            f'<div style="display:flex;{bb}">\n'
            f'<div style="flex:0 0 38%;max-width:200px;padding:10px 12px;background:{C_SOFT};color:{C_DARK};font-weight:600;font-size:.95rem;">{esc(k)}</div>\n'
            f'<div style="flex:1 1 0;min-width:0;padding:10px 12px;font-size:.95rem;overflow-wrap:anywhere;">{v}</div>\n</div>'
        )
    parts.append(f'<h2 id="overview" style="{H2}">{company} {role}: job overview</h2>')
    parts.append(f'<div style="border:1px solid {C_LINE};border-radius:12px;overflow:hidden;margin:0 0 18px;">\n' + "\n".join(trs) + "\n</div>")
    parts.append(f'<p style="margin:0;">{apply_btn}</p>')
    parts.append(f'<p style="margin:0 0 8px;font-size:.95rem;color:{C_MUTED};">Not sure your profile fits? <a href="#resume-check" style="font-weight:600;">Check your free resume match score ↓</a></p>')

    parts.append(f'<h2 id="role" style="{H2}">What the {role} role involves</h2>')
    parts.append(f'<p>{esc(data["role_summary"])}</p>')
    parts.append(f'<h3 style="{H3}">Day-to-day work</h3>\n' + ul(data.get("responsibilities", [])))
    parts.append(f'<h3 style="{H3}">Required skills</h3>\n' + ul(data.get("required_skills", [])))
    parts.append(f'<p><strong>Who this role suits:</strong> {esc(data["who_suits"])}</p>')

    if POST_FORMAT != "v2":
      parts.append(f'<h2 id="eligibility" style="{H2}">Eligibility criteria</h2>')
      parts.append("<ul>\n" + "\n".join(
        f"<li><strong>{esc(str(k).rstrip(':'))}:</strong> {esc(v)}</li>" for k, v in data.get("eligibility_items", [])) + "\n</ul>")
    if data.get("self_check") and POST_FORMAT != "v2":
        parts.append(f'<h3 style="{H3}">Quick self-check before you apply</h3>\n' + ul(data["self_check"]))

    parts.append(f'<h2 id="salary" style="{H2}">Salary, last date and selection process</h2>')
    parts.append(f'<p>{esc(data["salary_selection"])}</p>')
    if POST_FORMAT == "v2":
        rounds = [r for r in data.get("selection_rounds") or [] if str(r).strip()]
        if rounds:
            parts.append(f'<h3 style="{H3}">Selection rounds listed by {company}</h3>\n<ol>\n'
                         + "\n".join(f"<li>{esc(r)}</li>" for r in rounds) + "\n</ol>")

    step2 = (f"Check that the title is {role}, the location shows {city}, and the Job ID is {jid}." if jid
             else f"Check that the title is {role} and the location shows {city}.")
    parts.append(f'<h2 id="apply" style="{H2}">How to apply for {company} {role}</h2>')
    if POST_FORMAT == "v2":
      parts.append(
        "<ol>\n"
        f'<li>Open the <a href="{apply_u}" {a}>official {company} listing</a>. {step2}</li>\n'
        f"<li>Click <strong>{esc(data.get('apply_button_text') or 'Apply')}</strong>, upload your resume and fill in your details.</li>\n"
        "<li>Save the confirmation email.</li>\n</ol>")
    else:
     parts.append(
        "<ol>\n"
        f'<li>Open the <a href="{apply_u}" {a}>official {company} careers listing</a>.</li>\n'
        f"<li>{step2}</li>\n<li>Read the eligibility and required skills once more.</li>\n"
        f"<li>Click <strong>{esc(data.get('apply_button_text') or 'Apply')}</strong>, upload your resume, and fill in your details carefully.</li>\n"
        "<li>Submit the form and save the confirmation email or message.</li>\n</ol>"
    )
    parts.append(f'<p style="margin:14px 0;">{apply_btn}</p>')
    parts.append(
        f'<p style="margin:0 0 14px;padding:12px 16px;background:#fff7ed;border:1px solid #fed7aa;border-radius:10px;font-size:.95rem;">'
        f"<strong>Stay safe:</strong> MegaNaukri never charges any fee. Apply only on {company}’s official careers site, and never pay money or send documents to anyone who calls or messages you claiming to offer this job.</p>"
    )

    if POST_FORMAT != "v2":
      parts.append(f'<h2 id="documents" style="{H2}">Documents to keep ready</h2>')
      parts.append(ul([
        f"Updated resume (PDF) highlighting {data.get('key_skills_summary') or 'your relevant skills and projects'}",
        "Marksheets of all academic levels",
        "Certifications, internship letters, or project links, if you have them",
      ]))
      parts.append(f"<p>Share ID proof or certificates only when {company}’s HR team asks for them during the official hiring process.</p>")

    parts.append(f'<h2 id="prepare" style="{H2}">How to prepare for this {role} role</h2>')
    prep_intro = esc(data.get("prep_intro") or "")
    parts.append(f"<p>{prep_intro} Tap each topic to see what to revise.</p>".replace("<p> ", "<p>"))
    for idx, t in enumerate(data.get("prep_topics", []), 1):
        pts = "\n".join(f"<li>{esc(p)}</li>" for p in t.get("points", []))
        parts.append(
            f'<details style="margin:0 0 10px;padding:12px 16px;border:1px solid {C_LINE};border-radius:10px;background:#ffffff;">\n'
            f'<summary style="cursor:pointer;font-weight:700;color:{C_DARK};">{idx}. {esc(t.get("title", ""))}</summary>\n'
            f'<ul style="margin:10px 0 0;padding-left:22px;">\n{pts}\n</ul>\n</details>'
        )
    parts.append('<p>Want more practice? Browse free <a href="https://meganaukri.in/category/placement-materials/">placement materials on MegaNaukri</a>.</p>')

    parts.append(f'<h2 id="faqs" style="{H2}">Frequently asked questions</h2>')
    for fq in data.get("faqs", []):
        if "how do i apply" in str(fq.get("q", "")).lower():
            continue
        parts.append(f'<h3 style="{H3}">{esc(fq.get("q", ""))}</h3>\n<p>{esc(fq.get("a", ""))}</p>')
    id_txt = f" (Job ID {jid})" if jid else ""
    if POST_FORMAT != "v2":
      parts.append(f'<h3 style="{H3}">How do I apply?</h3>\n<p>Click the Apply button on this page to open the official {company} listing{id_txt}, then follow the steps on the careers site to submit your resume and details.</p>')

    if POST_FORMAT == "v2" and past:
        parts.append(f'<h2 id="past-openings" style="{H2}">Earlier {company} openings on MegaNaukri</h2>')
        parts.append("<p>Companies often hire for similar roles again. These are the earlier " + company
                     + " jobs we posted, so you can see what they usually look for:</p>")
        parts.append("<ul>\n" + "\n".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for t, u in past[:5]) + "\n</ul>")
    sims = [sj for sj in data.get("similar_jobs", []) if str(sj.get("url", "")).startswith("https://meganaukri.in/") and "?p=" not in sj.get("url", "")][:4]
    parts.append(f'<h2 id="more-jobs" style="{H2}">Similar jobs you may like</h2>')
    if sims:
        parts.append("<ul>\n" + "\n".join(f'<li><a href="{esc(s["url"])}">{esc(s.get("title", s["url"]))}</a></li>' for s in sims) + "\n</ul>")
    parts.append('<p>Browse more: <a href="https://meganaukri.in/category/jobs/offcampus-jobs/">Off-campus jobs</a> | <a href="https://meganaukri.in/category/jobs/internship/">Internships</a> | <a href="https://meganaukri.in/category/placement-materials/">Placement materials</a></p>')
    parts.append(f'<p style="margin:16px 0;padding:14px 18px;background:{C_SOFT};border:1px solid {C_LINE};border-radius:12px;"><strong>Applied for this job?</strong> Tell other candidates in the comments which rounds you faced and how long {company} took to reply. Your update helps the next applicant.</p>')
    if POST_FORMAT != "v2":
      parts.append('<p>Spotted a mistake in this post? Tell us on the <a href="https://meganaukri.in/contact-us/">Contact Us</a> page.</p>')
    if POST_FORMAT != "v2":
        parts.append(social_box("Do not miss the next opening", "New jobs are posted on all three channels every day."))
    src_txt = f"{company} Careers, {role}" + (f", Job ID {jid}" if jid else "")
    parts.append(f'<p style="margin:0;padding:14px 18px;background:{C_SOFT};border:1px solid {C_LINE};border-radius:12px;font-size:.96rem;">Source: <a href="{apply_u}" {a}>{src_txt}</a></p>')
    parts.append('<div id="resume-check" style="scroll-margin-top:84px;"></div>')

    output = "\n".join(parts)
    output = re.sub(r"<h1\b[^>]*>.*?</h1>", "", output, flags=re.IGNORECASE | re.DOTALL)
    return output


TRACKING_PARAMS = re.compile(r"^(utm_[a-z]+|cmpid|ss|ref|refid|src|source|trk|gclid|fbclid|lipi|campaign)$", re.I)
LEGAL_SUFFIX = re.compile(r"\s*,?\s*\b(software\s+)?(private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|inc\.?|llc|llp)\s*$", re.I)
GENERIC_PLACES = {"multiple locations", "across india", "pan india", "various locations", "india", "multiple cities"}


def clean_apply_url(url):
    """Remove LinkedIn / ad tracking junk (utm_*, cmpid, ss=paid ...) from official links."""
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
    try:
        p = urlsplit(url)
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
        return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), p.fragment))
    except Exception:
        return url


def short_company(name):
    """'Razorpay Software Private Limited' -> 'Razorpay' for headings/buttons (full name stays in table)."""
    n = str(name or "").strip()
    short = LEGAL_SUFFIX.sub("", n).strip(" ,")
    return short or n


GUESS_WORDS = re.compile(r"\b(typically|usually|generally|normally|likely|may include|often)\b", re.I)
JUNK_SALARY = re.compile(r"(high in (the )?industry|best in (the )?industry|attractive|as per (company|industry) (norms|standards)|competitive|negotiable|good package)", re.I)
BAD_BUTTONS = {"click here", "here", "link", "apply link", "click", "apply here link", ""}
NO_ROUNDS = "Selection rounds are not listed in the official posting."


def is_remote(d):
    blob = " ".join([str(d.get("location", "")), str(d.get("city_short", "")), str(d.get("intro", "")), str(d.get("post_title", ""))]).lower()
    return any(w in blob for w in ["remote", "work from home", "wfh"])


def drop_guess_sentences(text):
    sents = re.split(r"(?<=[.!?])\s+", str(text or "").strip())
    kept = [s for s in sents if s and not GUESS_WORDS.search(s)]
    return " ".join(kept), len(kept) != len(sents)


def clean_post_data(d):
    """Code-level guard for rules Gemini sometimes ignores."""
    # junk salary phrases from portals ("High in Industry") are not official salary
    for row in d.get("overview_rows", []):
        if str(row[0]).lower() == "salary" and JUNK_SALARY.search(str(row[1])):
            row[1] = "Not disclosed"
    sal = str(d.get("salary_selection", ""))
    sents = [s for s in re.split(r"(?<=[.!?])\s+", sal) if s and not JUNK_SALARY.search(s)]
    sal, dropped = drop_guess_sentences(" ".join(sents))
    if dropped and "round" not in sal.lower():
        sal = (sal + " " + NO_ROUNDS).strip()
    d["salary_selection"] = sal or NO_ROUNDS
    for fq in d.get("faqs", []):
        a = str(fq.get("a", ""))
        if JUNK_SALARY.search(a):
            a = re.sub(r"[^.]*" + JUNK_SALARY.pattern + r"[^.]*\.?", " The salary is not disclosed in the official listing.", a, flags=re.I)
        a2, _ = drop_guess_sentences(a)
        fq["a"] = re.sub(r"\s+", " ", a2 or a).strip()
    # apply button text
    if str(d.get("apply_button_text", "")).strip().lower() in BAD_BUTTONS:
        d["apply_button_text"] = "Apply"
    # remote / work-from-home rule: only "Work From Home Jobs"
    if is_remote(d):
        d["categories"] = ["Work From Home Jobs"]
    # eligibility lines that only say "Not specified" -> drop (rule: no "Not mentioned" clutter)
    d["eligibility_items"] = [
        [k, re.sub(r"\s*\((not specified|not mentioned)[^)]*\)", "", str(v), flags=re.I).strip()]
        for k, v in d.get("eligibility_items", [])
        if not re.match(r"^\s*(not specified|not mentioned|n/?a)\b", str(v), re.I)
    ]
    # salary / package belongs in table + salary section + FAQ, not in the intro
    intro_s = [s for s in re.split(r"(?<=[.!?])\s+", str(d.get("intro", ""))) if s]
    if len(intro_s) > 1:
        d["intro"] = " ".join(s for s in intro_s if not re.search(r"(LPA|₹|INR|salary|stipend|package|CTC)", s, re.I)) or d["intro"]
    # short brand name for headings and buttons; full legal name stays in the overview table
    full = str(d.get("company", ""))
    d["company_full"] = full
    d["company"] = short_company(full)
    return d


# Search Console warning "Missing field addressRegion" (18 Dec 2026). Fixed facts only: a city we know
# gets its state; anything else is left empty. streetAddress/postalCode/baseSalary are NEVER invented.
CITY_STATE = {
    "bangalore": "Karnataka", "bengaluru": "Karnataka", "mysore": "Karnataka", "mysuru": "Karnataka",
    "mangalore": "Karnataka", "mangaluru": "Karnataka", "hubli": "Karnataka",
    "hyderabad": "Telangana", "secunderabad": "Telangana", "warangal": "Telangana",
    "chennai": "Tamil Nadu", "coimbatore": "Tamil Nadu", "madurai": "Tamil Nadu", "tirunelveli": "Tamil Nadu",
    "trichy": "Tamil Nadu", "tiruchirappalli": "Tamil Nadu", "hosur": "Tamil Nadu", "salem": "Tamil Nadu",
    "pune": "Maharashtra", "mumbai": "Maharashtra", "navi mumbai": "Maharashtra", "thane": "Maharashtra",
    "nagpur": "Maharashtra", "nashik": "Maharashtra", "aurangabad": "Maharashtra",
    "gurgaon": "Haryana", "gurugram": "Haryana", "faridabad": "Haryana",
    "noida": "Uttar Pradesh", "greater noida": "Uttar Pradesh", "lucknow": "Uttar Pradesh",
    "ghaziabad": "Uttar Pradesh", "kanpur": "Uttar Pradesh",
    "delhi": "Delhi", "new delhi": "Delhi",
    "kolkata": "West Bengal", "durgapur": "West Bengal",
    "ahmedabad": "Gujarat", "gandhinagar": "Gujarat", "vadodara": "Gujarat", "surat": "Gujarat",
    "jaipur": "Rajasthan", "udaipur": "Rajasthan", "indore": "Madhya Pradesh", "bhopal": "Madhya Pradesh",
    "kochi": "Kerala", "cochin": "Kerala", "trivandrum": "Kerala", "thiruvananthapuram": "Kerala",
    "bhubaneswar": "Odisha", "chandigarh": "Chandigarh", "mohali": "Punjab", "visakhapatnam": "Andhra Pradesh",
    "vizag": "Andhra Pradesh", "vijayawada": "Andhra Pradesh", "goa": "Goa", "patna": "Bihar",
    "dehradun": "Uttarakhand", "guwahati": "Assam", "ranchi": "Jharkhand", "raipur": "Chhattisgarh",
}


def add_region(schema_obj):
    locs = schema_obj.get("jobLocation")
    for loc in (locs if isinstance(locs, list) else [locs]):
        addr = loc.get("address") if isinstance(loc, dict) else None
        if not isinstance(addr, dict) or addr.get("addressRegion"):
            continue
        city = str(addr.get("addressLocality", "")).strip().lower()
        if city in CITY_STATE:
            addr["addressRegion"] = CITY_STATE[city]


def normalize_schema(schema_obj, data):
    """Guarantee datePosted and validThrough (today + 30d fallback) are always present."""
    if not isinstance(schema_obj, dict):
        schema_obj = {}
    schema_obj["@context"] = "https://schema.org/"
    schema_obj["@type"] = "JobPosting"
    schema_obj.setdefault("title", data["role"])
    schema_obj.setdefault("description", data["intro"])
    schema_obj["datePosted"] = TODAY_ISO
    if not schema_obj.get("validThrough"):
        schema_obj["validThrough"] = DEFAULT_VALID_THROUGH
    schema_obj.setdefault("employmentType", "FULL_TIME")
    if is_remote(data):
        schema_obj["jobLocationType"] = "TELECOMMUTE"
        schema_obj["applicantLocationRequirements"] = {"@type": "Country", "name": "India"}
    add_region(schema_obj)
    bs = json.dumps(schema_obj.get("baseSalary", "")).lower()
    if JUNK_SALARY.search(bs):
        schema_obj.pop("baseSalary", None)
    return schema_obj


def publish_wp_post(post_data, gutenberg_content, schema_obj, cat_map):
    """Publish Gutenberg post + Rank Math SEO + JobPosting Schema meta via WP REST API."""
    cat_ids = []
    for cname in post_data.get("categories", ["Off-Campus Jobs"]):
        cid = cat_map.get(norm_cat(cname))
        if cid and cid not in cat_ids:
            cat_ids.append(cid)
    if not cat_ids and norm_cat("offcampus jobs") in cat_map:
        cat_ids.append(cat_map[norm_cat("offcampus jobs")])
    # Rule: always tick the parent too (e.g. "Jobs" with "Off-Campus Jobs")
    for cid in list(cat_ids):
        parent = CAT_PARENT.get(cid, 0)
        while parent and parent not in cat_ids:
            cat_ids.append(parent)
            parent = CAT_PARENT.get(parent, 0)
    if not cat_ids:
        print(f"[WARN] No matching WordPress category for {post_data.get('categories')} -> post will be Uncategorized")

    schema_json_str = json.dumps(schema_obj, ensure_ascii=False)

    payload = {
        "title": post_data["post_title"],
        "slug": post_data["slug"],
        "status": POST_STATUS,
        "content": gutenberg_content,
        "categories": cat_ids,
        "meta": {
            "rank_math_title": post_data["seo_title"][:60],
            "rank_math_description": post_data["meta_description"][:160],
            "rank_math_focus_keyword": post_data["focus_keyword"],
            "meganaukri_job_schema": schema_json_str,
        },
    }
    # Show posts under a real person (e.g. Kunal Bagde) instead of the bot user.
    # Set repo variable WP_AUTHOR_ID = that user's numeric ID. Editors are allowed to set author.
    author_id = os.environ.get("WP_AUTHOR_ID", "").strip()
    if author_id.isdigit():
        payload["author"] = int(author_id)

    r = requests.post(f"{WP_URL}/wp-json/wp/v2/posts", auth=wp_auth(), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def main():
    print(f"============================================================")
    print(f"MegaNaukri Auto-Publisher Run | {TODAY_DISPLAY} (IST)")
    print(f"Target: {MAX_POSTS} posts | Status: {POST_STATUS}")
    print(f"============================================================")

    instructions = load_file("instructions.txt")
    if POST_FORMAT == "v2":
        instructions += ("\n\nFORMAT V2 OVERRIDES (these win over section 3 above): post_title, seo_title, focus_keyword and slug "
                         "follow the descriptions in the JSON keys of the request. Keep the post tight: no filler, no generic advice "
                         "that would fit any job; every sentence must say something about THIS job from the page text.")
    template_str = load_file("meganaukri-template.html")
    try:
        client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=100000))
    except Exception:
        client = genai.Client(api_key=GEMINI_API_KEY)
    run_start = time.time()

    existing_posts = fetch_recent_wp_posts_30d()
    cat_map = fetch_wp_categories()
    print(f"[INFO] Loaded {len(existing_posts)} posts from last 30 days & {len(cat_map)} categories.")

    candidates = discover_jobs_from_feeds(existing_posts)
    print(f"[INFO] Found {len(candidates)} recent IT/fresher jobs in portal feeds.")

    verified_count = 0
    skipped = []
    published = []
    existing_text = " ".join(p["content_lower"] for p in existing_posts)

    for cand in candidates:
        if len(published) >= MAX_POSTS:
            break
        if _gemini_state["calls"] >= MAX_GEMINI_CALLS:
            skipped.append(("(remaining jobs)", f"Gemini daily cap {MAX_GEMINI_CALLS} reached, stopping"))
            break
        label = cand["title"][:90]
        source_url = cand["link"]
        if time.time() - run_start > 32 * 60:
            skipped.append(("(remaining jobs)", "Stopped at 32 min to stay inside the GitHub time limit"))
            break
        print(f"[JOB] {label} | t={int(time.time() - run_start)}s")

        # 1. Portal page -> official apply link (plain code, no AI)
        try:
            _, p_status, p_text, p_raw = fetch_page(source_url)
        except Exception as e:
            skipped.append((label, f"Portal page failed: {e}"))
            continue
        if p_status != 200:
            skipped.append((label, f"Portal page HTTP {p_status}"))
            continue
        official_url = find_apply_link(source_url, p_raw)
        if not official_url:
            skipped.append((label, "No official apply link found on portal page"))
            continue

        # 2. Cheap duplicate check before spending a Gemini call: same apply link already posted?
        apply_key = official_url.lower().split("?")[0].rstrip("/")
        if len(apply_key) > 25 and apply_key in existing_text:
            skipped.append((label, "Duplicate: same apply link already on MegaNaukri"))
            continue

        # 3. Official link must be live and open
        try:
            final_url, o_status, o_text, _ = fetch_page(official_url)
        except Exception as e:
            skipped.append((label, f"Apply link request failed: {e}"))
            continue
        if o_status != 200:
            skipped.append((label, f"Apply link HTTP {o_status}"))
            continue
        path = urlparse(final_url).path.strip("/").lower()
        if not path or path in {"careers", "jobs", "career", "en/careers", "join-us"}:
            skipped.append((label, "Apply link is a generic careers homepage"))
            continue
        closed = find_closed_phrase(o_text.lower()) or find_closed_phrase(p_text.lower())
        if closed:
            skipped.append((label, f"Vacancy closed/expired ('{closed}')"))
            continue
        official_readable = len(o_text) >= MIN_REAL_TEXT
        verified_page = {
            "final_url": clean_apply_url(final_url),
            "page_text": (o_text if official_readable else p_text)[:15000],
            "content_source": "official" if official_readable else "portal",
        }

        # 4. Gemini writes the post ONLY from that page text
        try:
            post_data = generate_structured_post(client, instructions, cand, verified_page, existing_posts)
        except Exception as e:
            skipped.append((label, f"Gemini error: {e}"))
            if "All Gemini models failed" in str(e):
                break
            continue
        if post_data.get("skip"):
            skipped.append((label, f"Skipped by content check: {post_data.get('skip_reason')}"))
            continue
        company = (post_data.get("company") or "").strip()
        role = (post_data.get("role") or "").strip()
        t = post_data.get("post_title", "")
        segs = [s.strip() for s in t.split("|")]
        if len(segs) >= 3 and "freshers" in segs[0].lower():
            mb = re.search(r"(\d{4})\s*Batch", segs[0], re.I)
            if mb:
                segs[-1] = f"{mb.group(1)} Batch Freshers"
            segs[0] = re.sub(r"\s*(\d{4}\s*Batch\s*)?Freshers", "", segs[0], flags=re.I).strip()
            post_data["post_title"] = " | ".join(segs)
        segs = [s.strip() for s in post_data.get("post_title", "").split("|")]
        if segs and segs[0] and not re.search(r"20\d\d", segs[0]):
            segs[0] += f" {NOW_IST.year}"
            post_data["post_title"] = " | ".join(segs)
        clean_post_data(post_data)
        job_id = (post_data.get("job_id") or "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,}", job_id) or len(job_id) > 24:
            job_id = "Not listed"  # URL tracking code, not a real Job ID
            post_data["job_id"] = job_id
            post_data["overview_rows"] = [r for r in post_data.get("overview_rows", []) if str(r[0]).lower() != "job id"]

        # 5. Code check: company + role really present on the page text (anti-hallucination)
        c_ok, r_ok = text_matches_job(verified_page["page_text"].lower(), company, role)
        if official_readable and not (c_ok and r_ok):
            c_ok, r_ok = text_matches_job(p_text.lower(), company, role)
        if not (c_ok and r_ok):
            skipped.append((label, f"Page text does not match Gemini's company/role ({company} / {role})"))
            continue
        # Rule: Job ID must match the page (if Gemini gave one, it must really be on the page)
        if job_id and "not" not in job_id.lower():
            all_text = (verified_page["page_text"] + " " + p_text + " " + final_url).lower()
            if job_id.lower() not in all_text:
                skipped.append((label, f"Job ID '{job_id}' not found on official/portal page"))
                continue

        # 6. Duplicate check by company + role / Job ID (last 30 days)
        dup, dup_reason = is_duplicate_post(company, role, job_id, existing_posts)
        if dup:
            skipped.append((label, f"Duplicate: {dup_reason}"))
            continue

        verified_count += 1
        print(f"[VERIFIED #{verified_count}] {company} — {role} | {final_url} | facts from: {verified_page['content_source']}")

        try:
            missing = [k for k in ("company", "role", "location", "post_title", "seo_title",
                                   "meta_description", "focus_keyword", "slug", "intro",
                                   "role_summary", "who_suits", "salary_selection") if not post_data.get(k)]
            if missing:
                skipped.append((label, f"Gemini output missing fields: {missing}"))
                continue

            schema_obj = normalize_schema(post_data.get("job_posting_schema"), post_data)
            if deadline_passed(schema_obj.get("validThrough")):
                skipped.append((label, f"Last date already passed ({schema_obj.get('validThrough')})"))
                continue

            past = []
            if POST_FORMAT == "v2":
                ctoks = company_core_tokens(company)
                try:
                    rr = requests.get(f"{WP_URL}/wp-json/wp/v2/posts", params={"search": short_company(company), "per_page": 10,
                                      "_fields": "link,title"}, timeout=20)
                    for ep in rr.json() if rr.status_code == 200 else []:
                        tt = BeautifulSoup(ep["title"]["rendered"], "html.parser").get_text(" ", strip=True)
                        if ctoks and all(t in tt.lower() for t in ctoks):
                            past.append((tt, ep["link"]))
                except Exception as e:
                    print(f"[WARN] past openings lookup failed: {e}")
            gutenberg_html = render_gutenberg_post(template_str, post_data, verified_page["final_url"],
                                                   verified_page["content_source"], past)

            # 4. Publish via WordPress REST API
            created = publish_wp_post(post_data, gutenberg_html, schema_obj, cat_map)
            live_url = created.get("link", f"{WP_URL}/{post_data['slug']}/")

            published.append({
                "company": post_data["company"],
                "role": post_data["role"],
                "city": post_data.get("city_short", ""),
                "post_title": post_data["post_title"],
                "post_url": live_url,
                "official_apply_url": verified_page["final_url"],
                "source_url": source_url,
                "featured_image_text": post_data.get("featured_image_text", f"{post_data['company']} | {post_data['role']} | {post_data.get('city_short', '')}"),
                "location": post_data.get("location", ""),
                "eligibility": post_data.get("telegram_eligibility", ""),
                "job_type": post_data.get("telegram_job_type") or next(
                    (str(v) for k, v in post_data.get("overview_rows", []) if str(k).lower() == "job type"), ""),
                "categories": post_data.get("categories", []),
            })

            # Add to in-memory list to avoid duplicates within same run
            existing_posts.insert(0, {
                "id": created.get("id", 0),
                "slug": post_data["slug"].lower(),
                "title": post_data["post_title"],
                "url": live_url,
                "content_lower": gutenberg_html.lower(),
            })
            existing_text += " " + gutenberg_html.lower()
        except Exception as e:
            skipped.append((f"{company} - {role}", f"Generation/Publish error: {e}"))

    # Save published list for optional Telegram auto-post step
    with open("published_today.json", "w", encoding="utf-8") as f:
        json.dump(published, f, indent=2, ensure_ascii=False)

    # Structured Run Summary Log
    print("\n================ RUN SUMMARY ================")
    print(f"Total candidates found : {len(candidates)}")
    print(f"Verified LIVE/OPEN     : {verified_count}")
    print(f"Published ({POST_STATUS})     : {len(published)}")
    print(f"Skipped                : {len(skipped)}")

    if published:
        print("\n--- Published Posts ---")
        for i, p in enumerate(published, 1):
            print(f"{i}. {p['post_title']}")
            print(f"   Post URL   : {p['post_url']}")
            print(f"   Apply URL  : {p['official_apply_url']}")
            print(f"   Source URL : {p['source_url']}")
            print(f"   Banner Text: {p['featured_image_text']}")

    if skipped:
        print("\n--- Skipped Jobs & Reasons ---")
        for name, reason in skipped:
            print(f"- {name} => {reason}")
    print("=============================================")

    # Fail (-> GitHub email) only when something is really broken.
    # "0 posts because every job was already posted / closed" is a normal quiet day, not an error.
    if len(published) == 0:
        reasons = " ".join(r for _, r in skipped).lower()
        broken = (not candidates) or any(x in reasons for x in (
            "gemini error", "all gemini models failed", "generation/publish error", "401", "403 forbidden"))
        if broken:
            print("[FATAL] 0 posts published because of an error (see reasons above). Failing workflow to alert owner.")
            sys.exit(1)
        print("[INFO] No NEW verified jobs today (all were duplicates / closed / blocked). Nothing to publish. Run marked OK.")


if __name__ == "__main__":
    main()
