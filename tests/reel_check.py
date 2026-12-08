"""Safe end-to-end check: render demo reel -> upload to WP media -> IG REELS container must reach FINISHED.
Nothing is published (no media_publish call). FB: only checks the page token can start a reel upload."""
import os, sys, time
sys.path.insert(0, os.getcwd())
import meta_post as m
import post_to_telegram as p
from carousel import THEMES
from reel import make_reel

posts = [{"company": "TCS", "role": "Graduate Trainee"}, {"company": "Infosys", "role": "Systems Engineer"}]
out, track, beat = make_reel(posts, ("Stop scrolling.", "is hiring freshers right now"), THEMES[1], "check.mp4", seed=1, date="TEST")
print("reel rendered", out, track, beat, os.path.getsize(out))
url = p.wp_public_url(out, "reel-check-test.mp4")
print("WP upload:", url)
if not url:
    sys.exit(1)
ok, js = m._call("POST", f"{m.IG_ID}/media", token=m.IG_TOKEN,
                 data={"media_type": "REELS", "video_url": url, "caption": "test (not published)"})
print("IG container:", ok, js)
if ok:
    print("IG processing:", m._ig_wait_video(js["id"]))
ok2, js2 = m._call("POST", f"{m.PAGE_ID}/video_reels", data={"upload_phase": "start"})
print("FB reel start:", ok2, js2 if not ok2 else "video_id ok")
print("IG publishing limit:", m._call("GET", f"{m.IG_ID}/content_publishing_limit", token=m.IG_TOKEN,
                                      params={"fields": "config,quota_usage"}))
