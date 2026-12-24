"""Daily Instagram carousel + image post, from the ready banks in content/insta/ (no AI call at run time).

    noon  1:30 PM IST  image post; on Tue/Fri the carousel, because the 9 PM slot has the quiz Reel
    night 9 PM IST     carousel (every day except Tue/Fri), after the night post

Switch: config/insta_daily_on. Delete that file to stop; night_post.py then posts its own card on Instagram again.
Runs from .github/workflows/insta-daily.yml. Backup runs are safe: a post that is already up is not posted twice.

    python insta_daily.py noon|night              post it (needs the switch)
    python insta_daily.py check                   upload + Instagram processing only, nothing is published
    DRY_RUN=1 python insta_daily.py noon 2026-12-30   render and print the caption for a date
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

import insta_render
import meta_post

HERE = os.path.dirname(os.path.abspath(__file__))
SWITCH = os.path.join(HERE, "config", "insta_daily_on")
START = date(2026, 12, 24)                      # day 1 of both banks
QUIZ_DAYS = (1, 4)                              # Tue, Fri
HOURS = {"noon": range(12, 20), "night": range(20, 24)}   # a late backup run must not post at a wrong time
IST = timezone(timedelta(hours=5, minutes=30))
TAGS = {"story": "#jobsearch #fresherlife #offcampusjobs #relatable #meganaukri",
        "chat": "#fresherjobs #hr #jobsearch #offcampusjobs #meganaukri",
        "say": "#interviewtips #fresherjobs #jobinterview #offcampusjobs #meganaukri",
        "tweet": "#careertips #fresherjobs #jobsearch #offcampusjobs #meganaukri",
        "guide": "#careertips #resumetips #fresherjobs #offcampusjobs #meganaukri",
        "post": "#fresherlife #jobsearch #relatable #offcampusjobs #meganaukri"}


def on():
    return os.path.exists(SWITCH)


def plan(slot, day):
    """(kind, number in the bank) for a slot on a date, or None when that slot is free."""
    n = (day - START).days
    if n < 0:
        return None
    quiz = day.weekday() in QUIZ_DAYS
    if quiz or slot == "night":
        return ("carousel", n + 1) if (slot == "noon") == quiz else None
    return "post", sum((START + timedelta(i)).weekday() not in QUIZ_DAYS for i in range(n + 1))


def caption(item, kind):
    if kind == "post":
        lines = [item["cap"], "", "📤 Us dost ko bhejo jo abhi yahi jhel raha hai",
                 "🔔 Follow @offcampusjob: roz naye fresher jobs, 11 AM & 7 PM", "", TAGS["post"]]
    else:
        lines = [item["cap"], "", f"💬 {item['ask']}", "📤 Ek dost ko bhejo jo job dhoondh raha hai",
                 "🔖 Save karo, kaam aayega", "🔔 Follow @offcampusjob: roz naye fresher jobs, 11 AM & 7 PM",
                 "🔗 Apply links: link in bio"]
        if item["kind"] in ("story", "chat"):
            lines += ["", "(Kahani kalpanik hai, feeling asli.)"]
        lines += ["", TAGS[item["kind"]]]
    return meta_post.cap_tags("\n".join(lines))


def already_up(cap_line, today):
    """True/False from our own recent posts; None when Instagram could not be read."""
    ok, js = meta_post._call("GET", f"{meta_post.IG_ID}/media", token=meta_post.IG_TOKEN,
                             params={"fields": "caption,timestamp", "limit": 20})
    if not ok:
        print(f"[WARN] cannot read recent posts: {js}")
        return None
    for m in js.get("data", []):
        when = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(IST).date()
        if (today - when).days < 7 and (m.get("caption") or "").splitlines()[:1] == [cap_line]:
            return True
    return False


def build(kind, no):
    """(item, slide paths, cover video or None). The still cover is used if the animation fails."""
    if kind == "post":
        item, path, warn = insta_render.post(no)
        paths, vid = [path], None
    else:
        try:
            item, paths, vid, warn = insta_render.carousel(no)
        except Exception as e:
            print(f"[WARN] animated cover failed ({e}), using the still cover")
            item, paths, vid, warn = insta_render.carousel(no, video=False)
    for w in warn:
        print(f"[WARN] text too long for the slide: {w}")
    return item, paths, vid


def upload(paths, vid):
    from post_to_telegram import wp_public_url
    stamp = datetime.now(IST).strftime("%Y%m%d-%H%M")
    urls = [wp_public_url(p, f"insta-{stamp}-{i:02d}.jpg") for i, p in enumerate(paths, 1)]
    if not all(urls):
        raise RuntimeError("slide upload to meganaukri.in failed")
    return urls, (wp_public_url(vid, f"insta-{stamp}-cover.mp4") if vid else None)


def run(slot, day, now=None):
    todo = plan(slot, day)
    if not todo:
        print(f"[INFO] nothing planned for {slot} on {day}")
        return True
    kind, no = todo
    if meta_post.DRY:
        item, paths, vid = build(kind, no)
        print(f"[DRY RUN] {day} {slot}: {kind} {no}, {len(paths)} slides, cover video: {vid}\n{caption(item, kind)}")
        return True
    if not on():
        print("[INFO] config/insta_daily_on is missing, nothing posted")
        return True
    if now and now.hour not in HOURS[slot]:
        print(f"[INFO] {now:%H:%M} IST is outside the {slot} slot, nothing posted")
        return True
    bank = insta_render.parse(insta_render.POSTS if kind == "post" else insta_render.BANK)
    up = already_up(bank[(no - 1) % len(bank)]["cap"], day)
    if up:
        print("[INFO] already posted")
        return True
    if up is None:
        raise RuntimeError("could not check Instagram for a double post, so nothing was posted")
    item, paths, vid = build(kind, no)
    urls, vurl = upload(paths, vid)
    text = caption(item, kind)
    if kind == "post":
        ok, info = meta_post.ig_photo(urls[0], text)
    else:
        ok, info = meta_post.ig_carousel(urls, text, cover_video=vurl)
    print(f"[IG] {kind} {no}: {'OK' if ok else info}")
    if not ok:
        raise RuntimeError(f"Instagram: {info}")
    if meta_post.fb_enabled():
        fok, finfo = meta_post.fb_photo(paths[0], text) if kind == "post" else meta_post.fb_album(paths, text)
        print(f"[FB] {'OK' if fok else finfo}")
        if not fok:
            alert(f"Facebook: {finfo}")
    return True


def check():
    """Everything except publishing: render, upload, and Instagram must finish processing the carousel and the photo."""
    recent = already_up("-", datetime.now(IST).date())
    _, paths, vid = build("carousel", 1)
    urls, vurl = upload(paths, vid)
    ok, info = meta_post.ig_carousel(urls, "test (not published)", cover_video=vurl, publish=False)
    _, ppaths, _ = build("post", 1)
    print(f"own posts readable: {recent is not None} | cover video uploaded: {bool(vurl)} | carousel: {ok} {info} | post: {ppaths}")
    return bool(ok and vurl and recent is not None)


def alert(text):
    from night_post import admin_note
    admin_note(f"⚠️ MegaNaukri Instagram daily: {text}")


def main():
    slot = sys.argv[1]
    if slot == "check":
        return check()
    now = datetime.now(IST)
    given = sys.argv[2:3]
    try:
        return run(slot, date.fromisoformat(given[0]) if given else now.date(), None if given else now)
    except Exception as e:
        alert(str(e)[:500])
        print(f"[ERROR] {e}")
        return False


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
