"""
MegaNaukri -> Threads (@offcampusjob) poster
--------------------------------------------
Used by post_to_telegram.py (11 AM jobs Reel) and voice_job.py (7 PM voice Reel).
Meta app: "MegaNaukri Threads" (id 1961193878097136, portfolio "kunal"), use case "Access the Threads API",
permissions threads_basic + threads_content_publish, @offcampusjob = Threads Tester.

GO-LIVE SWITCH: posts only when the file config/threads_on exists. Without it everything is a no-op
(threads-check.yml still works for testing). Never raises: Telegram/Instagram are never affected.

TOKEN (60-day long-lived, from the app's "User Token Generator"):
  * Kunal pastes it once as GitHub secret THREADS_TOKEN.
  * threads-refresh.yml (weekly) refreshes it and saves the new one ENCRYPTED in threads_token.enc
    (Fernet key = sha256 of the IG_TOKEN secret), committed with the workflow's own GITHUB_TOKEN,
    so no personal access token is needed.
  * If Kunal pastes a NEW THREADS_TOKEN later, it wins automatically (the .enc remembers which
    secret it came from).
  * The token is never printed.

Threads rules used here (developers.facebook.com/documentation/threads, checked 18 Dec 2026):
  text <= 500 (emojis count as UTF-8 bytes), max 5 links, one topic tag (topic_tag param),
  wait ~30 s before publishing a container, 250 API posts per 24 h.
"""

import base64
import hashlib
import json
import os
import time

import requests

API = "https://graph.threads.net/v1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
SWITCH = os.path.join(HERE, "config", "threads_on")
ENC_FILE = os.path.join(HERE, "threads_token.enc")
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
TOPIC = "Fresher Jobs"
JOBS_TODAY = "https://meganaukri.in/jobs-today/?utm_source=threads"
MAX_BYTES = 490  # Threads limit is 500; keep a small margin


# ---------------------------------------------------------------- token
def _fernet():
    seed = os.environ.get("IG_TOKEN", "").strip()
    if not seed:
        return None
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(("threads-store:" + seed).encode()).digest())
    return Fernet(key)


def _secret_hash():
    s = os.environ.get("THREADS_TOKEN", "").strip()
    return hashlib.sha256(s.encode()).hexdigest()[:16] if s else ""


def token():
    """Newest working token: the refreshed one from threads_token.enc, unless THREADS_TOKEN was replaced."""
    secret = os.environ.get("THREADS_TOKEN", "").strip()
    try:
        f = _fernet()
        if f and os.path.exists(ENC_FILE):
            data = json.loads(f.decrypt(open(ENC_FILE, "rb").read()))
            if not secret or data.get("from") == _secret_hash():
                return data["token"]
    except Exception as e:
        print(f"[THREADS] stored token unreadable ({type(e).__name__}), using THREADS_TOKEN secret")
    return secret


def save_token(new_token, expires_in):
    f = _fernet()
    if not f:
        raise RuntimeError("IG_TOKEN secret missing, cannot encrypt")
    blob = {"token": new_token, "from": _secret_hash(), "saved": int(time.time()), "expires_in": int(expires_in or 0)}
    open(ENC_FILE, "wb").write(f.encrypt(json.dumps(blob).encode()))


def enabled():
    return os.path.exists(SWITCH) and bool(token())


# ---------------------------------------------------------------- api
def _call(method, path, **params):
    tok = token()
    if not tok:
        return False, {"error": "THREADS_TOKEN not set"}
    params["access_token"] = tok
    try:
        if method == "GET":
            r = requests.get(f"{API}/{path}", params=params, timeout=60)
        else:
            r = requests.post(f"{API}/{path}", data=params, timeout=90)
        js = r.json() if r.content else {}
        if r.status_code != 200 or "error" in js:
            err = js.get("error", {})
            return False, {"error": err.get("message", str(js))[:300] if isinstance(err, dict) else str(err)[:300]}
        return True, js
    except Exception as e:
        return False, {"error": f"{type(e).__name__}: {e}"[:300]}


def me():
    return _call("GET", "me", fields="id,username")


def refresh():
    """Extend the token by 60 days. Works only if it is >= 24 h old and not expired."""
    try:
        r = requests.get("https://graph.threads.net/refresh_access_token",
                         params={"grant_type": "th_refresh_token", "access_token": token()}, timeout=60)
        js = r.json()
    except Exception as e:
        return False, f"{type(e).__name__}"
    if "access_token" not in js:
        err = js.get("error", {})
        return False, (err.get("message") if isinstance(err, dict) else str(err))[:300]
    save_token(js["access_token"], js.get("expires_in"))
    return True, int(js.get("expires_in", 0)) // 86400


# ---------------------------------------------------------------- caption
def jobs_caption(posts):
    """Approved by Kunal 18 Dec 2026. 'hiring today' (not 'freshers'): some jobs ask for 1+ years."""
    def build(with_city):
        lines = [f"{len(posts)} companies hiring today 👇" if len(posts) > 1 else "Hiring today 👇", ""]
        for i, p in enumerate(posts, 1):
            city = p.get("city") or p.get("city_short") or ""
            if not city and p.get("location"):
                city = str(p["location"]).split(",")[0].strip()
            row = f"{i}. {p.get('company', '')}" + (f" – {p['role']}" if p.get("role") else "")
            if with_city and city:
                row += f" ({city})"
            lines.append(row)
        lines += ["", "Checked on official career pages. Apply links:", JOBS_TODAY, "", "New jobs daily at 11 AM & 7 PM."]
        return "\n".join(lines)
    text = build(True)
    if len(text.encode()) > MAX_BYTES:
        text = build(False)
    while len(text.encode()) > MAX_BYTES and "\n" in text:  # last resort: trim long role names
        rows = text.split("\n")
        longest = max(range(len(rows)), key=lambda k: len(rows[k]) if rows[k][:1].isdigit() else 0)
        rows[longest] = rows[longest][:max(20, len(rows[longest]) - 15)].rstrip(" –") + "…"
        text = "\n".join(rows)
    return text


# ---------------------------------------------------------------- publish
def _create(**params):
    params.setdefault("topic_tag", TOPIC)
    ok, js = _call("POST", "me/threads", **params)
    return (js.get("id"), "") if ok else (None, js.get("error"))


def _wait(cid, tries=30):
    for _ in range(tries):
        ok, st = _call("GET", cid, fields="status,error_message")
        s = st.get("status") if ok else None
        if s == "FINISHED":
            return True, ""
        if s in ("ERROR", "EXPIRED"):
            return False, st.get("error_message") or s
        time.sleep(5)
    return False, "timeout"


def _publish(cid):
    ok, js = _call("POST", "me/threads_publish", creation_id=cid)
    if not ok:
        return False, js.get("error")
    ok2, p = _call("GET", js["id"], fields="permalink")
    return True, (p.get("permalink") if ok2 else js["id"])


def start_video(video_url, text):
    """Create the video container now so Threads processes it while Instagram is busy. Returns id or None."""
    if not enabled() or not video_url:
        return None
    if DRY:
        print(f"[DRY RUN][THREADS] VIDEO {video_url}\n{text}\n")
        return None
    cid, err = _create(media_type="VIDEO", video_url=video_url, text=text)
    if not cid:
        print(f"[THREADS] video container FAILED: {err}")
    return cid


def finish(cid, fallback_text=None):
    """Publish a container from start_video(). If it failed, post a text post with a link preview."""
    if not enabled() or DRY:
        return "THREADS skipped"
    if cid:
        ok, info = _wait(cid)
        if ok:
            time.sleep(2)
            ok, info = _publish(cid)
            if ok:
                print(f"[THREADS] VIDEO OK {info}")
                return "THREADS OK"
        print(f"[THREADS] video FAILED: {info}")
    if fallback_text:
        return post_text(fallback_text)
    return "THREADS FAILED"


def post_carousel(image_urls, text):
    if not enabled():
        return "THREADS skipped"
    if DRY:
        print(f"[DRY RUN][THREADS] CAROUSEL {len(image_urls)} images\n{text}\n")
        return "THREADS dry"
    kids = []
    for u in image_urls[:20]:
        cid, err = _create(media_type="IMAGE", image_url=u, is_carousel_item="true", topic_tag=None)
        if cid:
            kids.append(cid)
    if len(kids) < 2:
        return post_text(text)
    time.sleep(10)
    cid, err = _create(media_type="CAROUSEL", children=",".join(kids), text=text)
    if not cid:
        print(f"[THREADS] carousel FAILED: {err}")
        return post_text(text)
    ok, info = _wait(cid, tries=12)
    ok, info = _publish(cid) if ok else (False, info)
    print(f"[THREADS] CAROUSEL {'OK ' + str(info) if ok else 'FAILED: ' + str(info)}")
    return "THREADS OK" if ok else post_text(text)


def post_text(text):
    if not enabled():
        return "THREADS skipped"
    if DRY:
        print(f"[DRY RUN][THREADS] TEXT\n{text}\n")
        return "THREADS dry"
    cid, err = _create(media_type="TEXT", text=text, link_attachment=JOBS_TODAY)
    if not cid:
        print(f"[THREADS] text FAILED: {err}")
        return "THREADS FAILED"
    time.sleep(5)
    ok, info = _publish(cid)
    print(f"[THREADS] TEXT {'OK ' + str(info) if ok else 'FAILED: ' + str(info)}")
    return "THREADS OK" if ok else "THREADS FAILED"


# ---------------------------------------------------------------- CLI (threads-check.yml / threads-refresh.yml)
if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "refresh":
        ok, info = refresh()
        print(f"[THREADS] refresh {'OK, valid for ' + str(info) + ' more days' if ok else 'FAILED: ' + str(info)}")
        sys.exit(0 if ok else 1)
    ok, info = me()
    print(f"[THREADS] token {'OK, account @' + str(info.get('username')) if ok else 'FAILED: ' + str(info.get('error'))}")
    print(f"[THREADS] go-live switch config/threads_on: {'ON' if os.path.exists(SWITCH) else 'OFF (nothing will be posted)'}")
    sample = json.load(open(os.path.join(HERE, "tests", "batch_sample.json")))[:5]
    cap = jobs_caption(sample)
    print(f"[THREADS] sample caption ({len(cap.encode())}/500 bytes):\n{cap}")
    if cmd == "test-post" and ok:
        cid, err = _create(media_type="TEXT", text="Test post from MegaNaukri automation. Deleting soon.")
        if cid:
            time.sleep(5)
            print(f"[THREADS] test post: {_publish(cid)}")
        else:
            print(f"[THREADS] test post FAILED: {err}")
    sys.exit(0 if ok else 1)
