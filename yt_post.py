"""YouTube Shorts upload for MegaNaukri (copied from stockwalo-autoreels/yt_post.py, 18 Dec 2026).
Uses the SAME Google Cloud project/OAuth client as Stockwalo; YT_REFRESH_TOKEN is the MegaNaukri channel's.
The 7 PM voice Reel and (since 20 Dec 2026) the 11 AM motion Reel go to YouTube. Kunal confirmed the
assets/music tracks are AI-generated with a Google tool, and the first public Short (19 Dec) worked.
GO-LIVE SWITCH: config/youtube_on.
Secrets: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN. Upload costs 1600 of the 10,000 daily quota units.
Note: until the Google Cloud project passes YouTube's API audit, uploads from it are forced to private.
Every function returns (ok, info) and never raises.
"""
import json
import os
import sys

import requests

from job_facts import role_short

DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")


def access_token():
    try:
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
            "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=60)
        js = r.json()
        return js.get("access_token"), js
    except Exception as e:
        return None, str(e)


def upload(path, title, description, tags=None, privacy="public", publish=True, shorts=True, synthetic=True):
    """publish=False uploads as private (a safe test; delete it from YouTube Studio afterwards).
    shorts=False for long-form videos (no #Shorts in the title). synthetic=False when the voice imitates no real
    person (generic TTS voice such as Puck); the cloned Kunal voice needs True."""
    if DRY:
        return True, f"[DRY] YouTube {title}"
    tok, info = access_token()
    if not tok:
        return False, f"YouTube token: {info}"
    if shorts:
        title = title[:95] + ("" if "#shorts" in title.lower() else " #Shorts")
    # YouTube rejects titles/descriptions containing < or > (invalidDescription, e.g. "Close > Open")
    fix = lambda s: s.replace("<", "‹").replace(">", "›")
    title, description = fix(title), fix(description)
    meta = {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags or [], "categoryId": "27",
                        "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": {"privacyStatus": privacy if publish else "private", "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": synthetic}}
    try:
        r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                          headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8",
                                   "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(os.path.getsize(path))},
                          data=json.dumps(meta), timeout=60)
        if r.status_code != 200:
            return False, f"YouTube start {r.status_code}: {r.text[:300]}"
        with open(path, "rb") as f:
            u = requests.put(r.headers["Location"], headers={"Content-Type": "video/mp4"}, data=f, timeout=600)
        js = u.json()
    except Exception as e:
        return False, f"YouTube upload: {e}"
    if u.status_code not in (200, 201):
        return False, f"YouTube upload {u.status_code}: {str(js)[:300]}"
    st = js.get("status", {}).get("privacyStatus")
    if not shorts:
        return True, f"https://youtu.be/{js['id']} ({st})"
    return True, f"https://youtube.com/shorts/{js['id']} ({st})"


def set_thumbnail(video_id, jpg):
    """Custom thumbnails need a phone-verified channel; returns (ok, info) and never raises."""
    if DRY:
        return True, "[DRY] thumbnail"
    tok, info = access_token()
    if not tok:
        return False, f"YouTube token: {info}"
    try:
        with open(jpg, "rb") as f:
            r = requests.post(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}",
                              headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"}, data=f, timeout=120)
        return r.status_code == 200, f"thumbnail {r.status_code}: {r.text[:200]}"
    except Exception as e:
        return False, f"thumbnail: {e}"


HERE = os.path.dirname(os.path.abspath(__file__))


def enabled():
    return os.path.exists(os.path.join(HERE, "config", "youtube_on")) and bool(os.environ.get("YT_REFRESH_TOKEN"))


def jobs_meta(jobs, date, morning=False):
    top = jobs[0].get("company", "")
    if morning or len(jobs) == 1:  # the 11 AM Reel (and any one-job batch) is about one company
        title = f"{top} is Hiring: {role_short(jobs[0].get('role', ''))} | {date}"[:100]
    else:
        title = f"{len(jobs)} Jobs Today: {top} & More | {date}"
    lines = [f"{len(jobs)} companies hiring today, checked on official career pages:" if len(jobs) > 1 else
             f"{top} is hiring, checked on the official career page:", ""]
    for i, j in enumerate(jobs, 1):
        city = j.get("city") or str(j.get("location", "")).split(",")[0].strip()
        lines.append(f"{i}. {j.get('company', '')} – {j.get('role', '')}" + (f" ({city})" if city else ""))
    lines += ["", "Apply links for all jobs:", "https://meganaukri.in/jobs-today/?utm_source=youtube", "",
              "Telegram: https://telegram.me/meganaukri",
              "WhatsApp: https://whatsapp.com/channel/0029Vb7Aot5GJP8AAbFgKH3F",
              "Instagram: https://www.instagram.com/offcampusjob/", "",
              "New jobs daily on meganaukri.in. Job seekers never pay.", "#freshersjobs #offcampus #jobs"]
    tags = ["fresher jobs", "off campus jobs", "jobs for freshers", "meganaukri", top]
    return title, "\n".join(lines), tags


def share_voice_reel(path, jobs, date, morning=False):
    """Called by voice_job.py (7 PM voice Reel) and post_to_telegram.py (11 AM Reel, morning=True).
    Never raises."""
    if not enabled():
        return "YOUTUBE skipped"
    try:
        title, desc, tags = jobs_meta(jobs, date, morning)
        ok, info = upload(path, title, desc, tags)
        print(f"[YOUTUBE] {'OK ' if ok else 'FAILED: '}{info}")
        return "YOUTUBE OK" if ok else "YOUTUBE FAILED"
    except Exception as e:
        print(f"[YOUTUBE] FAILED: {e}")
        return "YOUTUBE FAILED"


def check():
    tok, info = access_token()
    if not tok:
        return f"YouTube token: {info}"
    r = requests.get("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                     headers={"Authorization": f"Bearer {tok}"}, timeout=60)
    items = r.json().get("items", [])
    return f"YouTube channel: {[i['snippet']['title'] for i in items]}"


if __name__ == "__main__":
    print(check())
    print(f"go-live switch config/youtube_on: {'ON' if os.path.exists(os.path.join(HERE, 'config', 'youtube_on')) else 'OFF'}")
    t, d, g = jobs_meta(json.load(open(os.path.join(HERE, "tests", "batch_sample.json")))[:5], "19 Dec")
    print(f"sample title: {t}\n--- description ---\n{d}\ntags: {g}")
