"""
MegaNaukri -> LinkedIn company page (linkedin.com/company/meganaukri) via Buffer
--------------------------------------------------------------------------------
Why Buffer: LinkedIn's own page-posting API needs app approval; Buffer is an official LinkedIn
partner and its free plan includes the API (1 key, 600 requests/day). Kunal's personal profile
is super admin of the page; the page is connected to Buffer once by hand.

Called by post_to_telegram.py after every jobs batch (11 AM + 7 PM). One post per batch:
English caption + the jobs carousel slides as a multi-image post, apply link in the first comment.

GO-LIVE SWITCH: posts only when config/linkedin_on exists. Without it everything is a no-op.
Never raises: Telegram/Instagram/Facebook are never affected.

SECRETS (Kunal pastes them in GitHub himself):
  BUFFER_API_KEY            publish.buffer.com/settings/api (create AFTER 3 Dec 2026, needs assets scopes)
  BUFFER_LINKEDIN_CHANNEL   optional; found automatically (the LinkedIn channel named MegaNaukri)

Modes (python linkedin_post.py <mode>, run by linkedin.yml):
  check      key works? organization + channels, LinkedIn channel found, daily limit, sample caption,
             CreatePostInput fields (schema check). Posts NOTHING.
  test-post  posts ONE text-only test post to the page (only when Kunal asks).

Buffer API (developers.buffer.com, checked 19 Dec 2026): GraphQL at https://api.buffer.com,
Bearer key; images must be uploaded first (uploads.buffer.com/uploads/url) and attached by id;
createPost(input: {text, channelId, schedulingType: automatic, mode: shareNow, assets, metadata}).
"""

import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.buffer.com"
UPLOAD_URL = "https://uploads.buffer.com/uploads/url"
HERE = os.path.dirname(os.path.abspath(__file__))
SWITCH = os.path.join(HERE, "config", "linkedin_on")
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
JOBS_TODAY = "https://meganaukri.in/jobs-today/?utm_source=linkedin&utm_medium=social&utm_campaign=jobs"
MAX_IMAGES = 9  # LinkedIn multi-image limit is 20; keep it short
HASHTAGS = "#FresherJobs #OffCampusJobs #Hiring"
POST_HOUR_IST = 17  # one jobs post a day, from the 11 AM batch


def key():
    return os.environ.get("BUFFER_API_KEY", "").strip()


def enabled():
    return os.path.exists(SWITCH) and bool(key())


# ---------------------------------------------------------------- api
def gql(query, variables=None):
    """Returns (ok, data_or_error_text)."""
    if not key():
        return False, "BUFFER_API_KEY not set"
    try:
        r = requests.post(API, json={"query": query, "variables": variables or {}}, timeout=60,
                          headers={"Authorization": f"Bearer {key()}", "Content-Type": "application/json"})
        if r.status_code == 401:
            return False, "401 Unauthorized (wrong or revoked BUFFER_API_KEY)"
        js = r.json() if r.content else {}
        if js.get("errors"):
            return False, "; ".join(e.get("message", "") for e in js["errors"])[:400]
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}: {r.text[:300]}"
        return True, js.get("data") or {}
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:300]


def organizations():
    ok, d = gql("query { account { organizations { id name } } }")
    return (d["account"]["organizations"] if ok else []), (None if ok else d)


def channels(org_id):
    q = """query GetChannels($org: OrganizationId!) {
      channels(input: {organizationId: $org}) { id name displayName service isQueuePaused } }"""
    ok, d = gql(q, {"org": org_id})
    return (d.get("channels") or [] if ok else []), (None if ok else d)


def find_channel():
    """(org_id, channel_id, error). Picks the LinkedIn channel, preferring one named MegaNaukri."""
    orgs, err = organizations()
    if err or not orgs:
        return None, None, err or "no Buffer organization on this key"
    want = os.environ.get("BUFFER_LINKEDIN_CHANNEL", "").strip()
    best = None
    for o in orgs:
        chs, err = channels(o["id"])
        for c in chs:
            if want and c["id"] == want:
                return o["id"], c["id"], None
            if str(c.get("service", "")).lower().startswith("linkedin"):
                named = "meganaukri" in (str(c.get("name")) + str(c.get("displayName"))).lower()
                if best is None or named:
                    best = (o["id"], c["id"])
    if best:
        return best[0], best[1], None
    return None, None, "no LinkedIn channel in Buffer (connect the MegaNaukri page in Buffer first)"


# ---------------------------------------------------------------- caption
# Format from the 19 Dec 2026 research (see STATUS.md "LinkedIn page"): multi-image post, 900-1,300
# characters with real detail per job, hook naming the best-known companies, one honest question,
# 3 hashtags, link only in the first comment. One jobs post a day, published 5 PM IST.
TIPS = [
    "Tip: match 4-5 keywords from the job description in your resume before you apply.",
    "Tip: apply on the official career page, never pay anyone for a job.",
    "Tip: keep one resume per role type (developer, analyst, support), not one for all.",
    "Tip: after applying, search the role on LinkedIn and send one short referral request.",
    "Tip: read the eligibility line twice. Batch and degree rules are strict in mass hiring.",
    "Tip: a 1-page resume with 2 strong projects beats 2 pages of course names.",
    "Tip: track every application in a sheet: company, date, status, follow-up date.",
]


def _exp(p):
    """'2025 & 2026 Batch Freshers' / '0-2 Years Exp' from the post title, or eligibility."""
    t = str(p.get("post_title") or "")
    parts = [x.strip() for x in t.split("|")]
    if len(parts) >= 3 and parts[-1]:
        return parts[-1]
    return str(p.get("eligibility") or "").strip()[:60]


def _city(p):
    city = p.get("city") or p.get("city_short") or ""
    if not city and p.get("location"):
        city = str(p["location"]).split(",")[0].strip()
    return city


def jobs_caption(posts, day=None):
    names = [p.get("company", "") for p in posts if p.get("company")]
    n = len(posts)
    if n >= 4:
        hook = f"{names[0]}, {names[1]} and {names[2]} are hiring today, plus {n - 3} more."
    elif n >= 2:
        hook = f"{', '.join(names[:-1])} and {names[-1]} are hiring today."
    else:
        hook = f"{names[0] if names else 'A new company'} is hiring today."
    lines = [hook, "", "We checked every opening below on the company's official career page before posting it.", ""]
    for i, p in enumerate(posts, 1):
        lines.append(f"{i}. {p.get('company', '')}" + (f" – {p['role']}" if p.get("role") else ""))
        meta = " · ".join(x for x in (_city(p), _exp(p)) if x)
        if meta:
            lines.append(f"    {meta}")
    day = day if day is not None else int(time.time() // 86400)
    lines += ["", TIPS[day % len(TIPS)], "",
              "Which of these roles fits your profile? Tell us your batch in the comments.", "",
              f"Apply links for all {n} jobs are in the first comment.", "Follow MegaNaukri for verified jobs every day.",
              "", HASHTAGS]
    return "\n".join(lines)


def first_comment():
    return f"Apply links for all jobs: {JOBS_TODAY}"


# ---------------------------------------------------------------- media
def upload_image(url, org_id, name):
    """Buffer fetches the public image URL. Returns asset id or None."""
    try:
        r = requests.post(UPLOAD_URL, timeout=90,
                          headers={"Authorization": f"Bearer {key()}", "Content-Type": "application/json",
                                   "Prefer": "wait=30"},
                          json={"url": url, "metadata": {"name": name, "organizationId": org_id}})
        js = r.json() if r.content else {}
        if r.status_code in (200, 201, 202):
            aid = js.get("id") or (js.get("asset") or {}).get("id")
            if r.status_code == 202:
                time.sleep(8)  # still processing; createPost is retried below if it is not ready
            return aid
        print(f"[LINKEDIN] image upload {r.status_code}: {str(js)[:200]}")
    except Exception as e:
        print(f"[LINKEDIN] image upload failed: {type(e).__name__}")
    return None


# ---------------------------------------------------------------- publish
CREATE = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id } }
    ... on MutationError { message }
  } }"""


def create_post(channel_id, text, asset_ids=(), comment=None, due_at=None):
    base = {"text": text, "channelId": channel_id, "schedulingType": "automatic", "mode": "shareNow"}
    if due_at:
        base.update(mode="customScheduled", dueAt=due_at)
    if asset_ids:
        base["assets"] = [{"image": {"id": a}} for a in asset_ids]
    # Buffer's free plan refuses LinkedIn first comments (seen 19 Dec 2026), so the link goes in the text
    # unless BUFFER_FIRST_COMMENT=1 (paid plan). Data: first comment vs link in text ~no reach difference.
    use_fc = comment and os.environ.get("BUFFER_FIRST_COMMENT") == "1"
    tries = [dict(base, metadata={"linkedin": {"firstComment": comment}})] if use_fc else []
    tries.append(dict(base, text=re.sub(r"Apply links for all \d+ jobs are in the first comment\.",
                                        "Apply links: " + JOBS_TODAY, text)))
    last = ""
    for inp in tries:
        for attempt in range(3):
            ok, d = gql(CREATE, {"input": inp})
            if ok:
                res = d.get("createPost") or {}
                if res.get("post"):
                    return True, res["post"]["id"]
                last = res.get("message") or str(res)
            else:
                last = d
            if "process" in str(last).lower() and attempt < 2:  # image still processing
                time.sleep(15)
                continue
            break
        print(f"[LINKEDIN] createPost failed: {str(last)[:300]}")
    return False, last


def publish_time(now_utc=None):
    """Today 5 PM IST as ISO UTC (LinkedIn's best 2-hour slot is 4-6 PM local), or None = post now."""
    now = now_utc or datetime.now(timezone.utc)
    ist = now + timedelta(hours=5, minutes=30)
    target = ist.replace(hour=POST_HOUR_IST, minute=0, second=0, microsecond=0)
    if target - ist < timedelta(minutes=20):
        return None
    return (target - timedelta(hours=5, minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def slot_ok():
    """One jobs post a day: only the 11 AM batch (LINKEDIN_ANY_SLOT=1 overrides for tests)."""
    ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    return ist.hour < 15 or bool(os.environ.get("LINKEDIN_ANY_SLOT"))


def post_jobs(posts, image_urls=()):
    """Main entry from post_to_telegram.py. Returns 'LINKEDIN OK' / reason. Never raises."""
    try:
        if not enabled():
            return "LINKEDIN off (no config/linkedin_on or BUFFER_API_KEY)"
        if not slot_ok():
            return "LINKEDIN skipped (one jobs post a day, from the 11 AM batch)"
        text = jobs_caption(posts)
        if DRY:
            print("[LINKEDIN] DRY caption:\n" + text)
            return "LINKEDIN DRY"
        org, ch, err = find_channel()
        if err:
            return f"LINKEDIN FAILED: {err}"
        ids = []
        for i, u in enumerate(list(image_urls)[:MAX_IMAGES], 1):
            a = upload_image(u, org, f"linkedin-jobs-{i:02d}.jpg")
            if a:
                ids.append(a)
        due = publish_time()
        ok, info = create_post(ch, text, ids, first_comment(), due)
        return f"LINKEDIN OK ({len(ids)} images, {'5 PM IST' if due else 'now'})" if ok else f"LINKEDIN FAILED: {str(info)[:200]}"
    except Exception as e:
        return f"LINKEDIN FAILED: {type(e).__name__}: {e}"[:300]


# ---------------------------------------------------------------- modes
SAMPLE = [{"company": "TCS", "role": "Graduate Trainee", "city": "Pune"},
          {"company": "Infosys", "role": "Systems Engineer", "city": "Bengaluru"},
          {"company": "Zoho", "role": "Software Developer", "city": "Chennai"}]


def check():
    print(f"switch config/linkedin_on: {'ON' if os.path.exists(SWITCH) else 'off'}")
    orgs, err = organizations()
    if err:
        print(f"key: FAILED ({err})")
        return 1
    print(f"key: OK, organizations: {[o['name'] for o in orgs]}")
    for o in orgs:
        chs, _ = channels(o["id"])
        for c in chs:
            print(f"  channel: {c.get('service')} | {c.get('displayName') or c.get('name')} | id {c['id']}"
                  f"{' | QUEUE PAUSED' if c.get('isQueuePaused') else ''}")
    org, ch, err = find_channel()
    print(f"LinkedIn channel: {ch or 'NOT FOUND: ' + str(err)}")
    if ch:
        ok, d = gql("query L($c: [ChannelId!]!) { dailyPostingLimits(input: {channelIds: $c}) "
                    "{ limit scheduled sent isAtLimit } }", {"c": [ch]})
        print(f"daily limit: {d if ok else 'n/a (' + str(d)[:120] + ')'}")
    ok, d = gql('query { __type(name: "CreatePostInput") { inputFields { name type { name kind ofType { name } } } } }')
    if ok and d.get("__type"):
        print("CreatePostInput fields: " + ", ".join(f["name"] for f in d["__type"]["inputFields"]))
        for f in d["__type"]["inputFields"]:
            if f["name"] in ("assets", "metadata"):
                tn = f["type"]["name"] or (f["type"]["ofType"] or {}).get("name")
                ok2, d2 = gql('query T($n: String!) { __type(name: $n) { inputFields { name type { name ofType { name } } } } }', {"n": tn})
                if ok2 and d2.get("__type"):
                    print(f"  {f['name']} ({tn}): " + ", ".join(
                        x["name"] + ":" + str(x["type"]["name"] or (x["type"]["ofType"] or {}).get("name")) for x in d2["__type"]["inputFields"]))
    ok, d = gql('query { __type(name: "ShareMode") { enumValues { name } } }')
    if ok and d.get("__type"):
        print("ShareMode: " + ", ".join(v["name"] for v in d["__type"]["enumValues"]))
    print("\nsample caption:\n" + jobs_caption(SAMPLE) + "\n\nfirst comment: " + first_comment())
    return 0 if ch else 1


def test_post():
    org, ch, err = find_channel()
    if err:
        print(f"FAILED: {err}")
        return 1
    ok, info = create_post(ch, "MegaNaukri is now on LinkedIn. Follow this page for verified fresher and "
                               "off-campus jobs every day.\n\n" + HASHTAGS, (), first_comment())
    print("TEST POST OK: " + str(info) if ok else "TEST POST FAILED: " + str(info))
    return 0 if ok else 1


if __name__ == "__main__":
    mode = (sys.argv[1] if len(sys.argv) > 1 else "check").strip()
    sys.exit(test_post() if mode == "test-post" else check())
