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
TAG_RE = re.compile(r"(?<!\w)#[A-Za-z]\w*")
IG_MAX_TAGS = 5  # Instagram hard limit since Dec 2025


def cap_tags(caption, limit=IG_MAX_TAGS):
    """Keep only the first `limit` hashtags (Instagram suppresses/blocks posts with more)."""
    seen = 0

    def keep(m):
        nonlocal seen
        seen += 1
        return m.group(0) if seen <= limit else ""
    out = TAG_RE.sub(keep, caption)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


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
    caption = cap_tags(caption)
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


def post_all(photo_path, text, public_image_url=None, instagram=True):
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
    if instagram and photo_path and ig_enabled():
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


def ig_carousel(image_urls, caption, cover_video=None, publish=True):
    """cover_video: public mp4 shown as slide 1 instead of image_urls[0] (the still is used if the video fails).
    publish=False stops before publishing (safe check)."""
    igid = ig_user_id()
    if not igid:
        return False, "IG_TOKEN not set (skipped)"
    urls = [u for u in image_urls if u][:10]
    if len(urls) < 2:
        return False, "need 2+ public slide URLs (skipped)"
    if DRY:
        print(f"[DRY RUN][IG] carousel {len(urls)} slides\n{caption}\n")
        return True, "dry"
    kids, why = [], "no video"
    if cover_video:
        ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN,
                       data={"media_type": "VIDEO", "video_url": cover_video, "is_carousel_item": "true"})
        why = js
        if ok:
            ok, why = _ig_wait_video(js["id"])
        if ok:
            kids.append(js["id"])
        else:
            print(f"[WARN] cover video not usable ({why}), using the still cover")
    for u in urls[len(kids):]:
        ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN, data={"image_url": u, "is_carousel_item": "true"})
        if not ok:
            return False, f"slide container: {js}"
        if not _ig_wait(js["id"]):
            return False, "Instagram could not process a slide"
        kids.append(js["id"])
    ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN,
                   data={"media_type": "CAROUSEL", "children": ",".join(kids), "caption": cap_tags(caption)})
    if not ok:
        return False, f"carousel container: {js}"
    if not _ig_wait(js["id"]):
        return False, "carousel not ready"
    if not publish:
        return True, f"ready, not published (animated cover: {why == ''})"
    return _call("POST", f"{igid}/media_publish", token=IG_TOKEN, data={"creation_id": js["id"]})


JOB_TAGS = "#offcampusjobs #fresherjobs #jobsforfreshers #itjobs #meganaukri"


def comment_dm_on():
    """Switched on only after Kunal sets up Meta Business Suite 'Comment to message' (keyword JOB -> DM)."""
    return os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "comment_dm_on"))


def jobs_ig_caption(posts, hook, reel=False):
    """Hook line (keywords for IG search) -> list -> one clear action each for comment/send/save."""
    kicker, tail = hook
    top = posts[0].get("company", "")
    lines = [f"{kicker} {top} {tail}".replace("  ", " ").strip(),
             "Off-campus jobs for freshers, checked on official career pages.", "", "🏢 Hiring now:"]
    lines += [f"{i}. {p.get('company', '')}" + (f" – {p['role']}" if p.get("role") else "")
              for i, p in enumerate(posts, 1)]
    if comment_dm_on():
        lines += ["", "💬 Comment JOB and we'll DM you all apply links",
                  "🔗 Or tap the link in bio 👆 (same numbers as " + ("this Reel)" if reel else "these slides)")]
    else:
        lines += ["", "🔗 Apply links: link in bio 👆 (same numbers as " + ("this Reel)" if reel else "these slides)"),
                  "💬 Comment the company you're applying to"]
    lines += [
              "📤 Send this to a friend who needs a job",
              "🔔 Follow @offcampusjob: new jobs every day, 11 AM & 7 PM", "", JOB_TAGS]
    return cap_tags("\n".join(lines))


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


# ---------------------------------------------------------------- Reels + Stories (jobs)
def _ig_wait_video(cid, tries=40):
    for _ in range(tries):  # videos take 30-120 s to process
        ok, st = _call("GET", cid, token=IG_TOKEN, params={"fields": "status_code,status"})
        if ok and st.get("status_code") == "FINISHED":
            return True, ""
        if ok and st.get("status_code") == "ERROR":
            return False, st.get("status", "ERROR")
        time.sleep(6)
    return False, "timeout"


def ig_permalink(media_id):
    ok, js = _call("GET", media_id, token=IG_TOKEN, params={"fields": "permalink"})
    return js.get("permalink") if ok else None


def ig_reel(video_url, caption, thumb_ms=1500):
    """Returns (ok, media_id or error). thumb_ms: which moment of the video is the cover."""
    igid = ig_user_id()
    if not igid:
        return False, "IG_TOKEN not set (skipped)"
    if not video_url:
        return False, "no public video URL (skipped)"
    if DRY:
        print(f"[DRY RUN][IG] REEL {video_url}\n{cap_tags(caption)}\n")
        return True, "dry"
    ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN,
                   data={"media_type": "REELS", "video_url": video_url, "caption": cap_tags(caption),
                         "share_to_feed": "true", "thumb_offset": str(thumb_ms)})
    if not ok:
        return False, f"reel container: {js}"
    ok, why = _ig_wait_video(js["id"])
    if not ok:
        return False, f"reel processing: {why}"
    ok, pub = _call("POST", f"{igid}/media_publish", token=IG_TOKEN, data={"creation_id": js["id"]})
    return (True, pub.get("id")) if ok else (False, f"reel publish: {pub}")


def ig_story(image_url):
    igid = ig_user_id()
    if not igid or not image_url:
        return False, "skipped"
    if DRY:
        print(f"[DRY RUN][IG] STORY {image_url}")
        return True, "dry"
    ok, js = _call("POST", f"{igid}/media", token=IG_TOKEN, data={"media_type": "STORIES", "image_url": image_url})
    if not ok:
        return False, f"story container: {js}"
    _ig_wait(js["id"])
    return _call("POST", f"{igid}/media_publish", token=IG_TOKEN, data={"creation_id": js["id"]})


def fb_reel(video_url, description, path=None):
    """Facebook Page Reel: start -> upload (file bytes when we have them, else by URL) -> finish/publish."""
    if not fb_enabled():
        return False, "META secrets not set (skipped)"
    if DRY:
        print(f"[DRY RUN][FB] REEL {video_url}\n{description}\n")
        return True, "dry"
    ok, js = _call("POST", f"{PAGE_ID}/video_reels", data={"upload_phase": "start"})
    if not ok:
        return False, f"fb reel start: {js}"
    vid = js.get("video_id")
    try:
        up = js.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{vid}"
        if path and os.path.exists(path):  # direct bytes: avoids our host rate-limiting Facebook's fetch (429)
            with open(path, "rb") as f:
                data = f.read()
            r = requests.post(up, headers={"Authorization": f"OAuth {TOKEN}", "offset": "0",
                                           "file_size": str(len(data))}, data=data, timeout=180)
        else:
            r = requests.post(up, headers={"Authorization": f"OAuth {TOKEN}", "file_url": video_url}, timeout=120)
        if r.status_code != 200:
            return False, f"fb reel upload {r.status_code}: {r.text[:150]}"
    except Exception as e:
        return False, f"fb reel upload: {e}"
    return _call("POST", f"{PAGE_ID}/video_reels",
                 data={"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                       "description": description})


def post_jobs_reel(video_url, story_url, posts, hook, fb_text_caption, video_path=None, caption=None, thumb_ms=1500):
    """Reel to IG + FB, then an IG story. caption: ready Instagram caption (else the standard list). Returns (report line, ig_permalink or None, ig_ok)."""
    report, link, ig_ok = [], None, False
    if ig_enabled():
        ok, info = ig_reel(video_url, caption or jobs_ig_caption(posts, hook, reel=True), thumb_ms)
        ig_ok = ok
        report.append(f"IG REEL {'OK' if ok else ('skipped' if 'skipped' in str(info) else 'FAILED: ' + str(info))}")
        if ok and info != "dry":
            link = ig_permalink(info)
        if ok:
            sok, sinfo = ig_story(story_url)
            report.append(f"IG STORY {'OK' if sok else 'FAILED: ' + str(sinfo)[:120]}")
    if fb_enabled():
        ok, info = fb_reel(video_url, fb_caption(fb_text_caption), video_path)
        if not ok:  # Facebook still gets the jobs as a text post with clickable links
            tok, _ = fb_text(fb_caption(fb_text_caption))
            info = f"{info} (text post fallback {'OK' if tok else 'FAILED'})"
        report.append(f"FB REEL {'OK' if ok else 'FAILED: ' + str(info)}")
    line = " | ".join(report) or "FB/IG: secrets not set, skipped"
    print(f"[META] {line}")
    return line, link, ig_ok
