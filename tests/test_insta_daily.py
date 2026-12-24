"""python tests/test_insta_daily.py  (no network, nothing is posted)"""
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import insta_daily as d
import insta_render as r
import meta_post as m

assert r.check() == []
bank, posts = r.parse(r.BANK), r.parse(r.POSTS)

# every day of the 100: one carousel, in order; an image post on every day without the quiz Reel
seen, memes = [], []
for i in range(100):
    day = d.START + timedelta(i)
    noon, night = d.plan("noon", day), d.plan("night", day)
    if day.weekday() in d.QUIZ_DAYS:
        assert noon[0] == "carousel" and night is None
        seen.append(noon[1])
    else:
        assert noon[0] == "post" and night[0] == "carousel"
        seen.append(night[1])
        memes.append(noon[1])
assert seen == list(range(1, 101)) and memes == list(range(1, len(memes) + 1)) and len(memes) <= len(posts), len(memes)
assert d.plan("noon", d.START - timedelta(1)) is None

# dated posts land near their day
at = lambda word: next(d.START + timedelta(i) for i in range(100) for p in [d.plan("noon", d.START + timedelta(i))]
                       if p[0] == "post" and word in posts[p[1] - 1]["text"])
assert at("Santa ::") == date(2026, 12, 24) and at("Happy New Year") == date(2027, 1, 2)
assert at("Kal Republic Day") == date(2027, 1, 25) and at("Valentine") == date(2027, 2, 14)

for c in bank:
    assert len(c["slides"]) + 2 <= 10 and len(d.caption(c, "carousel")) < 2200 and d.caption(c, "carousel").splitlines()[0] == c["cap"]
assert len({c["cap"] for c in bank + posts}) == len(bank) + len(posts), "caption lines must be unique (double-post check)"

# no double post, no post outside the slot, no post when Instagram cannot be read
sent = []
now = datetime(2026, 12, 24, 13, 30, tzinfo=d.IST)
m.DRY, d.on = False, lambda: True
d.build = lambda k, n: (posts[n - 1], ["x.jpg"], None)
d.upload = lambda p, v: (["u"], None)
m.ig_photo = lambda u, c: (sent.append(c), (True, "id"))[1]
m.fb_enabled = lambda: False
feed = {"data": [{"caption": "other", "timestamp": "2026-12-24T08:00:00+0000"}]}
m._call = lambda *a, **k: (True, feed)
d.run("noon", now.date(), now)
assert len(sent) == 1
feed["data"].append({"caption": sent[0], "timestamp": "2026-12-24T08:05:00+0000"})
d.run("noon", now.date(), now)
d.run("noon", now.date(), now.replace(hour=21))
assert len(sent) == 1
m._call = lambda *a, **k: (False, "error")
try:
    d.run("noon", now.date(), now)
    raise SystemExit("should have stopped")
except RuntimeError:
    assert len(sent) == 1
print("OK")
