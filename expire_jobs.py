"""Weekly clean-up of expired job posts (SEO fix 2).

  python expire_jobs.py report   -> counts only, changes nothing
  python expire_jobs.py apply    -> adds a "job closed" notice to expired job posts and
                                    tells Google (Indexing API) so they drop out of job search

What counts as expired (honest wording on the page for each case):
  * closed : the post's JobPosting schema has a validThrough date that has passed
  * old    : no schema date, but the post is older than OLD_DAYS -> "may be closed" notice
Only posts in job categories are touched (not placement materials, guides, pages).
The homepage and pages are never touched.
"""
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
WP_URL = os.environ.get("WP_URL", "https://meganaukri.in").rstrip("/")
AUTH = (os.environ["WP_USER"], os.environ["WP_APP_PASSWORD"])
OLD_DAYS = 45
MARK = 'id="mn-closed"'
JOB_CATS = ("jobs", "offcampus-jobs", "off-campus-jobs", "internship", "work-from-home-jobs", "trainee-jobs",
            "fresher-jobs", "it-jobs", "experienced-jobs")
MAX_EDITS = int(os.environ.get("MAX_EDITS", "120"))   # per run (Indexing API quota is 200/day, daily posts use ~10)


def get(path, **params):
    r = requests.get(f"{WP_URL}/wp-json/wp/v2/{path}", params=params, auth=AUTH, timeout=40)
    return r


def job_cat_ids():
    ids, page = {}, 1
    while True:
        r = get("categories", per_page=100, page=page, _fields="id,slug,parent")
        if r.status_code != 200 or not r.json():
            break
        for c in r.json():
            ids[c["id"]] = c["slug"]
        if len(r.json()) < 100:
            break
        page += 1
    return {i for i, s in ids.items() if s in JOB_CATS}


def all_posts():
    out, page = [], 1
    while True:
        r = get("posts", context="edit", per_page=50, page=page, status="publish",
                _fields="id,date,link,title,content,categories,meta")
        if r.status_code == 400:
            break
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        out += b
        if len(b) < 50:
            break
        page += 1
    return out


def valid_through(p):
    raw = (p.get("meta") or {}).get("meganaukri_job_schema") or ""
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    try:
        v = json.loads(raw).get("validThrough", "")
    except Exception:
        m = re.search(r'"validThrough"\s*:\s*"([^"]+)"', p["content"]["raw"])
        v = m.group(1) if m else ""
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=IST)
    except Exception:
        try:
            return datetime.strptime(v[:10], "%Y-%m-%d").replace(tzinfo=IST)
        except Exception:
            return None


def notice(kind, posted, vt):
    box = ("margin:0 0 20px;padding:16px 18px;background:#fff1f2;border:1px solid #fecdd3;border-radius:12px;"
           "color:#7f1d1d;font-size:1rem;")
    if kind == "closed":
        head = f"This job is closed. The last date ({vt.strftime('%-d %B %Y')}) has passed."
    else:
        head = (f"This job was posted on {posted.strftime('%-d %B %Y')} and may be closed now. "
                "Check the official link before applying.")
    return (f'<div {MARK} style="{box}"><strong>{head}</strong> '
            'See the <a href="https://meganaukri.in/category/jobs/offcampus-jobs/">latest off-campus jobs</a> '
            'or join the <a href="https://telegram.me/meganaukri">MegaNaukri Telegram channel</a> for new openings every day.</div>\n')


def main(mode):
    cats = job_cat_ids()
    posts = all_posts()
    print(f"[INFO] {len(posts)} published posts, job categories: {sorted(cats)}")
    if posts:
        print("[INFO] meta keys available:", sorted((posts[0].get("meta") or {}).keys()))
    todo, stats = [], {"closed": 0, "old": 0, "already": 0, "live": 0, "not_job": 0}
    for p in posts:
        if not set(p.get("categories") or []) & cats:
            stats["not_job"] += 1
            continue
        raw = p["content"]["raw"]
        posted = datetime.fromisoformat(p["date"]).replace(tzinfo=IST)
        vt = valid_through(p)
        if vt and vt < NOW:
            kind = "closed"
        elif not vt and (NOW - posted).days > OLD_DAYS:
            kind = "old"
        else:
            stats["live"] += 1
            continue
        if MARK in raw:
            stats["already"] += 1
            continue
        stats[kind] += 1
        todo.append((p, kind, posted, vt))
    print("[REPORT]", stats)
    for p, kind, posted, vt in todo[:15]:
        print(f"  {kind:6} {posted.date()} vt={vt} {html.unescape(p['title']['raw'])[:80]}")
    if mode != "apply":
        return
    todo.sort(key=lambda x: x[2], reverse=True)   # newest first: those still get search traffic
    done = []
    for p, kind, posted, vt in todo[:MAX_EDITS]:
        new = notice(kind, posted, vt) + p["content"]["raw"]
        r = requests.post(f"{WP_URL}/wp-json/wp/v2/posts/{p['id']}", auth=AUTH, json={"content": new}, timeout=40)
        ok = r.status_code == 200
        print(f"[EDIT] {r.status_code} {kind} {p['link']}")
        if ok:
            done.append(p["link"])
    print(f"[DONE] {len(done)} posts marked; {max(0, len(todo) - MAX_EDITS)} left for next run")
    try:
        from google_index import notify
        notify(done)
    except Exception as e:
        print(f"[WARN] indexing step failed: {e}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "report")
