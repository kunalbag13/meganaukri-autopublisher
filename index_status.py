"""Ask Search Console (URL Inspection API) whether recent job posts are indexed.

Uses the same robot as google_index.py (GOOGLE_INDEXING_SA, Owner of the property).
Needs "Google Search Console API" enabled in GCP project meganaukri-indexing.
Usage: python index_status.py [N]   (N = how many latest posts to inspect, default 40)
"""
import json
import os
import sys
from collections import Counter

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

SITE = "https://meganaukri.in"
SCOPE = "https://www.googleapis.com/auth/webmasters"


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_INDEXING_SA"]), scopes=[SCOPE])
    s = AuthorizedSession(creds)

    r = s.get("https://www.googleapis.com/webmasters/v3/sites", timeout=30)
    print("[SITES]", r.status_code, r.text[:400].replace("\n", " "))
    sites = [x["siteUrl"] for x in r.json().get("siteEntry", [])] if r.ok else []
    prop = next((x for x in sites if "meganaukri" in x), None)
    if not prop:
        # Robot is a verified owner (site_verify.py, URL-prefix) but the property is not in its own
        # Search Console list yet: add it (harmless, only affects the robot's account).
        from urllib.parse import quote
        prop = SITE + "/"
        a = s.put("https://www.googleapis.com/webmasters/v3/sites/" + quote(prop, safe=""), timeout=30)
        print("[ADD]", a.status_code, a.text[:200].replace("\n", " "))
    print("[PROPERTY]", prop)

    posts = []
    page = 1
    while len(posts) < n:
        pr = requests.get(f"{SITE}/wp-json/wp/v2/posts", params={"per_page": min(100, n), "page": page,
                          "_fields": "link,date"}, timeout=30)
        if not pr.ok or not pr.json():
            break
        posts += pr.json()
        page += 1
    posts = posts[:n]

    stats = Counter()
    for p in posts:
        body = {"inspectionUrl": p["link"], "siteUrl": prop}
        ir = s.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", json=body, timeout=60)
        if not ir.ok:
            print("[ERR]", ir.status_code, ir.text[:300].replace("\n", " "))
            if ir.status_code in (403, 401):
                break
            continue
        res = ir.json().get("inspectionResult", {}).get("indexStatusResult", {})
        cov = res.get("coverageState", "?")
        stats[cov] += 1
        print(f"[URL] {p['date'][:10]} | {cov} | crawled {res.get('lastCrawlTime', '-')[:10]} | {p['link']}")

    print("\n[SUMMARY]")
    for k, v in stats.most_common():
        print(f"  {v:3d}  {k}")
    if posts:
        print(f"  oldest checked post: {posts[-1]['date'][:10]}")


if __name__ == "__main__":
    main()
