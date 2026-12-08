"""
MegaNaukri -> Facebook Page + Instagram poster
----------------------------------------------
Used by night_post.py (9 PM) and post_to_telegram.py (11 AM / 7 PM jobs).

Secrets (GitHub -> Settings -> Secrets -> Actions):
  META_PAGE_TOKEN  -> never-expiring Page access token (Offcampus jobs India)
  FB_PAGE_ID       -> 107549224067615
Instagram needs NO extra secret: once @offcampusjob is linked to the Page, the IG account id is
found automatically from the Page. Until then Instagram is skipped quietly.

Every function returns (ok, info) and never raises, so Telegram posting is never affected.
"""

import os
import re
import time
import unicodedata

import requests

GRAPH = "https://graph.facebook.com/v21.0"
TOKEN = os.environ.get("META_PAGE_TOKEN", "").strip()
PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
IG_TOKEN = os.environ.get("IG_TOKEN", "").strip()  # system-user token (MegaNaukri Bot, never expires)
IG_ID = os.environ.get("IG_USER_ID", "").strip() or "17841431386472038"  # @offcampusjob
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")

URL_RE = re.compile(r"https?://\S+")


def fb_enabled():
    return bool(TOKEN and PAGE_ID)


def ig_enabled():
    return bool(IG_TOKEN and IG_ID)


def enabled():
    return fb_enabled() or ig_enabled()


def _call(method, path, token=None, **kw):
    kw.setdefault("timeout", 90)
    params = kw.pop("params", {})
    params["access_token"] = token or TOKEN
    last = ""
    for attempt in range(3):
        try:
            r = requests.request(method, f"{GRAPH}/{path}", params=params, **kw)
            js = r.json() if r.content else {}
        except Exception as e:
            last = str(e)
            time.sleep(5)
            continue
        if r.status_code == 200 and "error" not in js:
            return True, js
        err = js.get("error", {})
        last = f"{r.status_code} {err.get('message', r.text[:200])}"
        if err.get("is_transient") or r.status_code >= 500:
            time.sleep(8)
            continue
        break
    return False, last


# ---------------------------------------------------------------- captions
def fb_caption(text):
    """Telegram text -> Facebook caption (links stay clickable)."""
    t = text.replace("utm_source=telegram", "utm_source=facebook")
    t = t.replace("Share it with one friend who is job hunting", "Tag one friend who is job hunting")
    t = t.replace("Share this channel with one friend", "Tag one friend")
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def ig_caption(text):
    """Telegram text -> Instagram caption: links are not clickable on IG, so every URL line is dropped
    and one 'link in bio' line is added at the end."""
    out = []
    for line in text.splitlines():
        plain = unicodedata.normalize("NFKC", line)
        if URL_RE.search(line) or "Join our channels" in plain:
            continue
        out.append(line)
    t = "\n".join(out)
    t = t.replace("Share it with one friend who is job hunting", "Tag one friend who is job hunting")
    t = re.sub(r"(━+\n\n)+(?=━)", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t += "\n\n🔗 Apply links + full post: link in bio"
    if len(t) > 2150:
        t = t[:2050].rsplit("\n", 1)[0] + "\n\n🔗 Full list: link in bio"
    return t


# ---------------------------------------------------------------- Facebook
def fb_photo(photo_path, caption):
    if not fb_enabled():
        return False, "META secrets not set (skipped)"
    if DRY:
        print(f"[DRY RUN][FB] photo {photo_path}\n{caption}\n")
        return True, "dry"
    with open(photo_path, "rb") as f:
        return _call("POST", f"{PAGE_ID}/photos", data={"message": caption, "published": "true"},
                     files={"source": ("card.png", f, "image/png")})


def fb_text(message, link=None):
    if not fb_enabled():
        return False, "META secrets not set (skipped)"
    if DRY:
        print(f"[DRY RUN][FB] text\n{message}\n")
        return True, "dry"
    data = {"message": message}
    if link:
        data["link"] = link
    return _call("POST", f"{PAGE_ID}/feed", data=data)


# ---------------------------------------------------------------- Instagram
def ig_user_id():
    return IG_ID if ig_enabled() else None


def ig_photo(image_url, caption):
    """image_url must be public (we use the card already uploaded to meganaukri.in)."""
    igid = ig_user_id()
    if not igid:
        return False, "IG_TOKEN not set (skipped)"
    if not image_url:
        return False, "no public image URL (skipped)"
    if DRY:
        print(f"[DRY RUN][IG] {image_url}\n{caption}\n")
        return True, "dry"
    ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN, data={"image_url": image_url, "caption": caption})
    if not ok:
        return False, f"container: {js}"
    cid = js["id"]
    for _ in range(12):  # wait until Instagram has fetched the image
        ok, st = _call("GET", cid, token=IG_TOKEN, params={"fields": "status_code"})
        if ok and st.get("status_code") == "FINISHED":
            break
        if ok and st.get("status_code") == "ERROR":
            return False, "Instagram could not process the image"
        time.sleep(5)
    return _call("POST", f"{igid}/media_publish", token=IG_TOKEN, data={"creation_id": cid})


def post_all(photo_path, text, public_image_url=None):
    """Card + caption to FB Page and (if linked) Instagram. Returns a short report line."""
    report = []
    if not enabled():
        return "FB/IG: secrets not set, skipped"
    if fb_enabled():
        if photo_path:
            ok, info = fb_photo(photo_path, fb_caption(text))
        else:
            ok, info = fb_text(fb_caption(text))
        report.append(f"FB {'OK' if ok else 'FAILED: ' + str(info)}")
    if photo_path and ig_enabled():
        ok, info = ig_photo(public_image_url, ig_caption(text))
        report.append(f"IG {'OK' if ok else ('skipped' if 'skipped' in str(info) else 'FAILED: ' + str(info))}")
    line = " | ".join(report)
    print(f"[META] {line}")
    return line


# ---------------------------------------------------------------- carousel (11 AM / 7 PM jobs)
def fb_album(paths, caption):
    """Several photos in one FB post: upload unpublished, then one feed post with attached_media."""
    if not fb_enabled():
        return False, "META secrets not set (skipped)"
    if DRY:
        print(f"[DRY RUN][FB] album of {len(paths)} slides\n{caption}\n")
        return True, "dry"
    ids = []
    for p in paths:
        with open(p, "rb") as f:
            ok, js = _call("POST", f"{PAGE_ID}/photos", data={"published": "false"},
                           files={"source": (os.path.basename(p), f, "image/jpeg")})
        if not ok:
            return False, f"slide upload: {js}"
        ids.append(js["id"])
    data = {"message": caption}
    for i, mid in enumerate(ids):
        data[f"attached_media[{i}]"] = '{"media_fbid":"%s"}' % mid
    return _call("POST", f"{PAGE_ID}/feed", data=data)


def _ig_wait(cid):
    for _ in range(15):
        ok, st = _call("GET", cid, token=IG_TOKEN, params={"fields": "status_code"})
        if ok and st.get("status_code") == "FINISHED":
            return True
        if ok and st.get("status_code") == "ERROR":
            return False
        time.sleep(4)
    return False


def ig_carousel(image_urls, caption):
    igid = ig_user_id()
    if not igid:
        return False, "IG_TOKEN not set (skipped)"
    urls = [u for u in image_urls if u][:10]
    if len(urls) < 2:
        return False, "need 2+ public slide URLs (skipped)"
    if DRY:
        print(f"[DRY RUN][IG] carousel {len(urls)} slides\n{caption}\n")
        return True, "dry"
    kids = []
    for u in urls:
        ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN, data={"image_url": u, "is_carousel_item": "true"})
        if not ok:
            return False, f"slide container: {js}"
        if not _ig_wait(js["id"]):
            return False, "Instagram could not process a slide"
        kids.append(js["id"])
    ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN,
                   data={"media_type": "CAROUSEL", "children": ",".join(kids), "caption": caption})
    if not ok:
        return False, f"carousel container: {js}"
    if not _ig_wait(js["id"]):
        return False, "carousel not ready"
    return _call("POST", f"{igid}/media_publish", token=IG_TOKEN, data={"creation_id": js["id"]})


def jobs_ig_caption(posts, hook):
    kicker, tail = hook
    top = posts[0].get("company", "")
    lines = [f"{kicker} {top} {tail}".replace("  ", " ").strip(), "", "🏢 Hiring now:"]
    lines += [f"{i}. {p.get('company', '')}" for i, p in enumerate(posts, 1)]
    lines += ["", "🔗 Apply links: link in bio 👆 @offcampusjob",
              "💾 Save this post | 📤 Send it to a friend who needs a job",
              "🔔 New jobs every day at 11 AM & 7 PM", "",
              "#meganaukri #offcampusjobs #fresherjobs #freshers #jobsforfreshers #itjobs #hiring "
              "#jobsearch #internship #campusplacement #jobalert #careers"]
    return "\n".join(lines)


def post_jobs_carousel(paths, public_urls, posts, hook, fb_text_caption):
    report = []
    if fb_enabled():
        ok, info = fb_album(paths, fb_caption(fb_text_caption))
        report.append(f"FB {'OK' if ok else 'FAILED: ' + str(info)}")
    if ig_enabled():
        ok, info = ig_carousel(public_urls, jobs_ig_caption(posts, hook))
        report.append(f"IG {'OK' if ok else ('skipped' if 'skipped' in str(info) else 'FAILED: ' + str(info))}")
    line = " | ".join(report) or "FB/IG: secrets not set, skipped"
    print(f"[META] {line}")
    return line
