"""7 PM Reel: the evening job batch with voice-over and real footage (job_reel.py), posted to Instagram (Reel + Story),
Facebook, Threads and YouTube Shorts. Runs after the daily workflow (workflow_run).
No new job in the batch: a countdown of recent jobs that are still open (recent_jobs.py).
Fallback: the old motion Reel. Never touches Telegram or the website posts.

Env: WP_URL, WP_USER, WP_APP_PASSWORD, META_PAGE_TOKEN, FB_PAGE_ID, IG_TOKEN, GEMINI_API_KEY,
     TELEGRAM_BOT_TOKEN + ADMIN_CHAT_ID (alerts), FORCE=1 (run outside the evening slot), DRY_RUN=1, REEL_MODE (dry runs),
     GH_TOKEN (earlier batches), REEL_RECENT=1 (ignore the new batch, for tests).
"""
import json
import os
from datetime import datetime, timedelta, timezone

import requests

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
RECENT = os.environ.get("REEL_RECENT") == "1"  # test: behave as if there was no new job


def admin(text):
    print(f"[ADMIN] {text}")
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("ADMIN_CHAT_ID")
    if tok and chat and not DRY:
        try:
            requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data={"chat_id": chat, "text": text[:3500]}, timeout=20)
        except Exception:
            pass


def batch():
    src = "published_today.json"
    if RECENT or not os.path.exists(src):  # the evening run failed before it published anything
        return []
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def main():
    if NOW.hour < 15 and not os.environ.get("FORCE"):
        print("[VOICE] not the evening batch, nothing to do")
        return
    import meta_post
    import recent_jobs
    from carousel import pick, story_frame
    from job_facts import enrich
    from job_reel import make_job_reel, pick_mode
    from post_to_telegram import big_first, wp_public_url, final_message, threads_start, threads_finish
    rows = batch()
    recent = not rows
    if recent:
        print("[VOICE] no new job in this batch, looking for recent jobs that are still open")
        rows = recent_jobs.still_open()
    jobs = enrich(big_first(rows), posts=50 if recent else 12)[:5]
    if recent:
        jobs = [j for j in jobs if not recent_jobs.last_date_over(j["last_date"], NOW.date())]
        if len(jobs) < recent_jobs.MINIMUM:
            print(f"[VOICE] only {len(jobs)} recent job(s) still open, no Reel this evening")
            return
    for j in jobs:
        print("[JOB]", " | ".join(str(j[k]) for k in ("company", "role", "location", "eligibility", "experience", "last_date", "salary")))
    theme, hook, seed = pick(NOW, len(jobs))
    stamp, day = NOW.strftime("%Y%m%d-%H%M"), NOW.strftime("%d %b")
    cap, cover = None, 1500
    try:
        out, cover, cap = make_job_reel(jobs, (DRY and os.environ.get("REEL_MODE")) or pick_mode(jobs, NOW), "voice_reel.mp4", NOW,
                                        still=recent)
    except Exception as e:
        print(f"[WARN] voice reel failed: {e}")
        if DRY:
            raise
        admin(f"⚠️ 7 PM voice reel failed ({str(e)[:200]}). Posting the old motion Reel instead.")
        from reel import make_reel
        out, _, _ = make_reel(jobs, hook, theme, "jobs_reel.mp4", seed=seed, date=day)
    story = story_frame(jobs, "voice_story.jpg", NOW)
    if DRY:
        print(f"[DRY RUN] rendered {out}\n{cap}")
        return
    vurl = wp_public_url(out, f"voice-reel-{stamp}.mp4")
    if not vurl:
        admin("⚠️ 7 PM Reel: video upload to the website failed, nothing was posted on Instagram/Facebook.")
        return
    surl = wp_public_url(story, f"voice-story-{stamp}.jpg")
    tcid, tcap = threads_start(vurl, jobs)
    line, link, _ = meta_post.post_jobs_reel(vurl, surl, jobs, hook, final_message(jobs), out, cap, cover)
    threads_finish(tcid, tcap)
    if recent:
        recent_jobs.remember(jobs)
    print(f"[VOICE] posted: {line} {link or ''}")
    if "FAILED" in line:
        admin(f"⚠️ 7 PM voice reel: {line}")
    import yt_post
    yt_post.share_voice_reel(out, jobs, day)


if __name__ == "__main__":
    main()
