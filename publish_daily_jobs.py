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
MAX_POSTS = int(os.environ.get("MAX_POSTS", "5"))
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
# Free-tier backups (AI Studio rate-limit page: Flash Lite = 15 RPM / 500 RPD). Used only if main model fails.
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",") if m.strip()]
MAX_GEMINI_CALLS = int(os.environ.get("MAX_GEMINI_CALLS", "12"))  # 3.8 Flash free = 20/day
GEMINI_GAP_SECONDS = 13  # free tier = 5 requests/minute

# Job portals: latest jobs are read from their RSS feeds (free, no Google Search quota needed)
FEED_URLS = [u.strip() for u in os.environ.get("FEED_URLS", ",".join([
    "https://jobsnet.in/feed/",
    "https://commonjobs.in/feed/",
    "https://offcampusjobs4u.com/feed/",
    "https://www.freshersnow.com/feed/",
    "https://www.freshersworld.com/feed/",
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


_gemini_state = {"calls": 0, "last": 0.0, "dead_models": set()}


def call_gemini_with_retry(client, system_instruction, user_prompt, use_search=False, max_retries=3):
    """
    Gemini call with free-tier safety:
    - no Google Search (search grounding quota is 0 on this account for Gemini 3+)
    - 13s gap between calls (5 RPM limit), daily cap MAX_GEMINI_CALLS
    - 404 (model gone) / daily 429 -> automatically tries the next fallback model
    """
    if _gemini_state["calls"] >= MAX_GEMINI_CALLS:
        raise RuntimeError(f"Daily Gemini call cap reached ({MAX_GEMINI_CALLS})")
    config = types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.2)

    last_err = None
    for model in [GEMINI_MODEL] + FALLBACK_MODELS:
        if model in _gemini_state["dead_models"]:
            continue
        for attempt in range(1, max_retries + 1):
            gap = GEMINI_GAP_SECONDS - (time.time() - _gemini_state["last"])
            if gap > 0:
                time.sleep(gap)
            _gemini_state["last"] = time.time()
            _gemini_state["calls"] += 1
            try:
                t0 = time.time()
                resp = client.models.generate_content(model=model, contents=user_prompt, config=config)
                print(f"[GEMINI] {model} answered in {int(time.time() - t0)}s (call #{_gemini_state['calls']})")
                if not resp or not resp.text:
                    raise RuntimeError("Empty response from Gemini API")
                return resp.text
            except Exception as e:
                last_err = e
                msg = str(e)
                if "404" in msg or "NOT_FOUND" in msg:
                    print(f"[MODEL] {model} not available -> trying next model")
                    _gemini_state["dead_models"].add(model)
                    break
                if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) and ("PerDay" in msg or "per day" in msg.lower() or attempt == max_retries):
                    print(f"[MODEL] {model} quota exhausted -> trying next model")
                    _gemini_state["dead_models"].add(model)
                    break
                wait_sec = 30 * attempt if "429" in msg else 5 * attempt
                print(f"[RETRY {attempt}/{max_retries}] {model}: {msg[:200]} | waiting {wait_sec}s")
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
                "_fields": "id,slug,link,title,content",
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
                "content_lower": content_clean.lower(),
            })
        if len(batch) < 100:
            break
        page += 1
    return posts


def fetch_wp_categories():
    """Map category names & slugs to WordPress category IDs."""
    url = f"{WP_URL}/wp-json/wp/v2/categories?per_page=100&_fields=id,name,slug"
    r = requests.get(url, auth=wp_auth(), timeout=25)
    r.raise_for_status()
    cat_map = {}
    for c in r.json():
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
            items = parse_feed(feed)
            print(f"[FEED] {feed} -> {len(items)} items")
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


def generate_structured_post(client, instructions, cand, verified_page, existing_posts):
    """Generate structured job post JSON strictly from the verified official page text."""
    similar_choices = "\n".join(f"- {p['title']} => {p['url']}" for p in existing_posts[:20])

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
  "post_title": "[Company] [Role] 2026 | [City] | [Freshers/Experience]",
  "seo_title": "Max 60 chars Rank Math SEO title",
  "meta_description": "140-155 chars with company, role, city, eligibility",
  "focus_keyword": "[Company] [Role]",
  "slug": "company-role-city",
  "categories": ["Off-Campus Jobs"],
  "featured_image_text": "Company | Role | City",
  "apply_button_text": "Apply Now",
  "intro": "2-3 short simple sentences (40-60 words) strictly from official listing.",
  "overview_rows": [
    ["Company", "..."],
    ["Job role", "..."],
    ["Location", "..."],
    ["Job ID", "..."],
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
  "salary_selection": "2-3 short sentences covering salary, last date, and selection rounds from official page.",
  "key_skills_summary": "comma-separated key skills",
  "prep_intro": "1-2 short sentences.",
  "prep_topics": [
    {{"title": "Topic 1", "points": ["point 1", "point 2", "point 3"]}},
    {{"title": "Topic 2", "points": ["point 1", "point 2", "point 3"]}},
    {{"title": "Topic 3", "points": ["point 1", "point 2", "point 3"]}}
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


def render_gutenberg_post(template_str, data, apply_url):
    """Fill the clean Gutenberg block template (zero H1 in body, visual-editor friendly)."""
    # Overview table rows
    ov_rows = []
    for k, v in data.get("overview_rows", []):
        ov_rows.append(f"<tr><td><strong>{esc(k)}</strong></td><td>{esc(v)}</td></tr>")
    ov_rows.append(
        f'<tr><td><strong>Official listing</strong></td><td><a href="{esc(apply_url)}" target="_blank" rel="noopener noreferrer">{esc(data["company"])} Careers</a></td></tr>'
    )

    resp_li = "\n".join(f"<!-- wp:list-item --><li>{esc(x)}</li><!-- /wp:list-item -->" for x in data.get("responsibilities", []))
    skill_li = "\n".join(f"<!-- wp:list-item --><li>{esc(x)}</li><!-- /wp:list-item -->" for x in data.get("required_skills", []))
    elig_li = "\n".join(
        f"<!-- wp:list-item --><li><strong>{esc(k)}</strong> {esc(v)}</li><!-- /wp:list-item -->"
        for k, v in data.get("eligibility_items", [])
    )
    check_li = "\n".join(f"<!-- wp:list-item --><li>{esc(x)}</li><!-- /wp:list-item -->" for x in data.get("self_check", []))

    prep_blocks = []
    for idx, topic in enumerate(data.get("prep_topics", []), 1):
        pts = "\n".join(f"<!-- wp:list-item --><li>{esc(p)}</li><!-- /wp:list-item -->" for p in topic.get("points", []))
        prep_blocks.append(
            f'<!-- wp:heading {{"level":3}} -->\n<h3 class="wp-block-heading">{idx}. {esc(topic.get("title", ""))}</h3>\n<!-- /wp:heading -->\n'
            f'<!-- wp:list -->\n<ul class="wp-block-list">\n{pts}\n</ul>\n<!-- /wp:list -->'
        )

    faq_blocks = []
    for fq in data.get("faqs", []):
        faq_blocks.append(
            f'<!-- wp:heading {{"level":3}} -->\n<h3 class="wp-block-heading">{esc(fq.get("q", ""))}</h3>\n<!-- /wp:heading -->\n'
            f'<!-- wp:paragraph -->\n<p>{esc(fq.get("a", ""))}</p>\n<!-- /wp:paragraph -->'
        )
    faq_blocks.append(
        f'<!-- wp:heading {{"level":3}} -->\n<h3 class="wp-block-heading">How do I apply?</h3>\n<!-- /wp:heading -->\n'
        f'<!-- wp:paragraph -->\n<p>Click the Apply button on this page to open the official {esc(data["company"])} listing (Job ID {esc(data["job_id"])}), then follow the steps on the careers site to submit your resume and details.</p>\n<!-- /wp:paragraph -->'
    )

    sim_items = []
    for sj in data.get("similar_jobs", [])[:4]:
        u = sj.get("url", "")
        if u.startswith("https://meganaukri.in/"):
            sim_items.append(f'<!-- wp:list-item --><li><a href="{esc(u)}">{esc(sj.get("title", u))}</a></li><!-- /wp:list-item -->')
    if not sim_items:
        sim_items.append('<!-- wp:list-item --><li><a href="https://meganaukri.in/category/jobs/offcampus-jobs/">Latest Off-Campus Jobs on MegaNaukri</a></li><!-- /wp:list-item -->')

    replacements = {
        "[[COMPANY]]": esc(data["company"]),
        "[[ROLE]]": esc(data["role"]),
        "[[LOCATION]]": esc(data["location"]),
        "[[CITY]]": esc(data.get("city_short", data["location"])),
        "[[JOB_ID]]": esc(data.get("job_id", "Not listed")),
        "[[INTRO]]": esc(data["intro"]),
        "[[PUBLISH_DATE]]": esc(TODAY_DISPLAY),
        "[[APPLY_URL]]": esc(apply_url),
        "[[APPLY_BUTTON_TEXT]]": esc(data.get("apply_button_text", "Apply Now")),
        "[[OVERVIEW_TABLE_ROWS]]": "\n".join(ov_rows),
        "[[ROLE_SUMMARY]]": esc(data["role_summary"]),
        "[[RESPONSIBILITY_ITEMS]]": resp_li,
        "[[SKILL_ITEMS]]": skill_li,
        "[[WHO_SUITS]]": esc(data["who_suits"]),
        "[[ELIGIBILITY_ITEMS]]": elig_li,
        "[[SELF_CHECK_ITEMS]]": check_li,
        "[[SALARY_SELECTION]]": esc(data["salary_selection"]),
        "[[KEY_SKILLS]]": esc(data.get("key_skills_summary", "relevant technical skills")),
        "[[PREP_INTRO]]": esc(data.get("prep_intro", "")),
        "[[PREP_SECTIONS]]": "\n\n".join(prep_blocks),
        "[[FAQ_BLOCKS]]": "\n\n".join(faq_blocks),
        "[[SIMILAR_JOB_ITEMS]]": "\n".join(sim_items),
    }

    output = template_str
    for k, v in replacements.items():
        output = output.replace(k, v)

    # Guarantee zero <h1> tags inside post body
    output = re.sub(r"<h1\b[^>]*>.*?</h1>", "", output, flags=re.IGNORECASE | re.DOTALL)
    return output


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

    r = requests.post(f"{WP_URL}/wp-json/wp/v2/posts", auth=wp_auth(), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def main():
    print(f"============================================================")
    print(f"MegaNaukri Auto-Publisher Run | {TODAY_DISPLAY} (IST)")
    print(f"Target: {MAX_POSTS} posts | Status: {POST_STATUS}")
    print(f"============================================================")

    instructions = load_file("instructions.txt")
    template_str = load_file("meganaukri-template.html")
    try:
        client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=180000))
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
            "final_url": final_url,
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

            gutenberg_html = render_gutenberg_post(template_str, post_data, verified_page["final_url"])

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

    # Fail workflow only if 0 posts could be published (so GitHub emails you)
    if len(published) == 0:
        print("[FATAL] 0 verified posts published. Failing workflow to alert owner.")
        sys.exit(1)


if __name__ == "__main__":
    main()
