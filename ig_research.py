"""Read-only Instagram research with Meta's official Business Discovery API (no scraping, no posting).

research/accounts.txt  one username per line -> followers, posts, first post date, likes per post by format.
research/deep.txt      usernames whose best posts are also saved as small preview images.
Output goes to research_out/. The workflow encrypts it (this repo is public) before committing it to the working branch.
"""
import io
import json
import os
import statistics as stat
import sys
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image

import meta_post as m

OUT = "research_out"
MEDIA = ("id,caption,media_type,media_product_type,like_count,comments_count,timestamp,permalink,"
         "media_url,thumbnail_url")


def names(path):
    if not os.path.exists(path):
        return []
    lines = (x.split("#")[0].strip().lstrip("@") for x in open(path, encoding="utf-8"))
    return list(dict.fromkeys(x for x in lines if x))


def discover(user, inner):
    ok, js = m._call("GET", m.IG_ID, token=m.IG_TOKEN,
                     params={"fields": f"business_discovery.username({user}){{{inner}}}"})
    return (js.get("business_discovery"), "") if ok else (None, str(js)[:140])


def kind(p):
    if p.get("media_type") == "CAROUSEL_ALBUM":
        return "carousel"
    return "reel" if p.get("media_type") == "VIDEO" else "image"


def first_post(user, page, pages=7):
    """Walk back through the timeline (100 per page) to find when the account began posting."""
    last = None
    for _ in range(pages):
        data = page.get("data", [])
        if data:
            last = data[-1]["timestamp"][:10]
        cur = page.get("paging", {}).get("cursors", {}).get("after")
        if not cur:
            return last, True
        d, _ = discover(user, f"media.after({cur}).limit(100){{timestamp}}")
        if not d or not d.get("media"):
            return last, True
        page = d["media"]
    return last, False


def account(user):
    d, err = discover(user, f"username,name,biography,followers_count,media_count,media.limit(50){{{MEDIA}}}")
    if not d:
        return {"username": user, "error": err}
    posts = d.get("media", {}).get("data", [])
    out = {k: d.get(k) for k in ("username", "name", "biography", "followers_count", "media_count")}
    if (d.get("media_count") or 0) <= 700 and posts:
        out["first_post"], out["first_exact"] = first_post(user, d["media"])
    fol = d.get("followers_count") or 1
    out["formats"] = {}
    for k in ("carousel", "image", "reel"):
        likes = [p.get("like_count", 0) for p in posts if kind(p) == k and p.get("like_count") is not None]
        if likes:
            out["formats"][k] = {"n": len(likes), "median_likes": int(stat.median(likes)), "max_likes": max(likes),
                                 "median_like_rate": round(100 * stat.median(likes) / fol, 2)}
    out["posts"] = [dict(p, kind=kind(p)) for p in posts]
    return out


def thumb(url, w=360):
    try:
        r = requests.get(url, timeout=40)
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        return im.resize((w, int(im.height * w / im.width)))
    except Exception as e:
        print("thumb failed", type(e).__name__)
        return None


def previews(acc, n=3):
    """Best carousels (first 8 slides in a strip) and best single images of one account."""
    ranked = sorted((p for p in acc["posts"] if p["kind"] != "reel"), key=lambda p: -(p.get("like_count") or 0))
    for k in ("carousel", "image"):
        for i, p in enumerate([p for p in ranked if p["kind"] == k][:n], 1):
            urls = [p.get("media_url") or p.get("thumbnail_url")]
            if k == "carousel":
                ok, js = discover_children(acc["username"], p["id"])
                urls = ok or urls
            ims = [t for t in (thumb(u) for u in urls[:8] if u) if t]
            if not ims:
                continue
            sheet = Image.new("RGB", (366 * len(ims), max(i.height for i in ims)), "white")
            for j, im in enumerate(ims):
                sheet.paste(im, (366 * j, 0))
            sheet.save(f"{OUT}/{acc['username']}-{k}{i}-{p.get('like_count')}.jpg", quality=80)


_children = {}


def discover_children(user, media_id):
    if user not in _children:
        d, err = discover(user, "media.limit(50){id,children{media_type,media_url,thumbnail_url}}")
        if err:
            print("children", user, err)
        _children[user] = {p["id"]: p.get("children", {}).get("data", []) for p in (d or {}).get("media", {}).get("data", [])}
    kids = _children[user].get(media_id, [])
    return [k.get("thumbnail_url") or k.get("media_url") for k in kids if k.get("media_type") != "VIDEO"], None


def own_insights():
    """How our own last 60 posts did (reach, saves, shares)."""
    ok, js = m._call("GET", f"{m.IG_ID}/media", token=m.IG_TOKEN, params={
        "fields": "id,caption,media_type,media_product_type,like_count,comments_count,timestamp,permalink", "limit": 60})
    rows = js.get("data", []) if ok else []
    for p in rows:
        ok, ins = m._call("GET", f"{p['id']}/insights", token=m.IG_TOKEN,
                          params={"metric": "reach,saved,shares,views,follows" if p["media_type"] != "VIDEO"
                                  else "reach,saved,shares,views,ig_reels_avg_watch_time"})
        p["insights"] = {x["name"]: x["values"][0]["value"] for x in ins.get("data", [])} if ok else str(ins)[:150]
    ok, me = m._call("GET", m.IG_ID, token=m.IG_TOKEN, params={"fields": "username,followers_count,media_count"})
    return {"me": me, "posts": rows}


def main():
    os.makedirs(OUT, exist_ok=True)
    deep = names("research/deep.txt")

    def one(u):
        a = account(u)
        if u in deep and not a.get("error"):
            previews(a)
        return a
    with ThreadPoolExecutor(5) as ex:
        rows = list(ex.map(one, dict.fromkeys(names("research/accounts.txt") + deep)))
    json.dump(rows, open(f"{OUT}/accounts.json", "w"), ensure_ascii=False)
    if "--own" in sys.argv:
        json.dump(own_insights(), open(f"{OUT}/own.json", "w"), ensure_ascii=False)
    print(f"accounts read: {sum(1 for r in rows if not r.get('error'))} of {len(rows)}")


if __name__ == "__main__":
    main()
