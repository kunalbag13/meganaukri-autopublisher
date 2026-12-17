"""Google Indexing API (job pages only): tell Google a job page is new/updated, or removed.

Secret GOOGLE_INDEXING_SA = the service account JSON (indexing-bot@meganaukri-indexing...), which must be
an Owner of the meganaukri.in Search Console property. Free quota: 200 publish requests per day.
Silently skipped when the secret is missing, so the daily run never breaks because of it.
"""
import json
import os
import sys

ENDPOINT = "https://indexing.googleapis.com/v3/urlNotifications:publish"
SCOPE = "https://www.googleapis.com/auth/indexing"


def _session():
    raw = os.environ.get("GOOGLE_INDEXING_SA", "").strip()
    if not raw:
        return None
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    creds = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=[SCOPE])
    return AuthorizedSession(creds)


def notify(urls, kind="URL_UPDATED"):
    """Returns list of (url, status, short message). Never raises."""
    out = []
    try:
        s = _session()
    except Exception as e:
        print(f"[INDEX] bad GOOGLE_INDEXING_SA secret: {e}")
        return out
    if not s:
        print("[INDEX] GOOGLE_INDEXING_SA not set, skipped")
        return out
    for u in urls:
        try:
            r = s.post(ENDPOINT, json={"url": u, "type": kind}, timeout=30)
            msg = "ok" if r.status_code == 200 else r.text[:160].replace("\n", " ")
            out.append((u, r.status_code, msg))
            print(f"[INDEX] {kind} {r.status_code} {u} {'' if r.status_code == 200 else msg}")
        except Exception as e:
            out.append((u, 0, str(e)[:160]))
            print(f"[INDEX] {kind} error {u}: {e}")
    return out


def check(url):
    """Permission test without sending anything: 200/404 = access OK, 403 = not an Owner yet."""
    s = _session()
    if not s:
        print("[INDEX] GOOGLE_INDEXING_SA not set")
        return None
    from urllib.parse import quote
    r = s.get("https://indexing.googleapis.com/v3/urlNotifications/metadata?url=" + quote(url, safe=""), timeout=30)
    print(f"[INDEX] check {r.status_code}: {r.text[:300]}")
    return r.status_code


if __name__ == "__main__":
    # python google_index.py URL [URL ...]           -> URL_UPDATED
    # python google_index.py --delete URL [URL ...]  -> URL_DELETED
    args = sys.argv[1:]
    if args and args[0] == "--check":
        code = check(args[1] if len(args) > 1 else "https://meganaukri.in/")
        sys.exit(0 if code in (200, 404) else 1)
    kind = "URL_UPDATED"
    if args and args[0] == "--delete":
        kind, args = "URL_DELETED", args[1:]
    notify(args, kind)
