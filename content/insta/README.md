# Instagram daily carousel + image post

- `carousels.txt`: 100 carousels, day 1 = 24 Dec 2026. `posts.txt`: 73 image posts (enough for the same 100 days). After the last one each bank starts again from the top. The format is explained at the top of each file.
- Slots (`insta_daily.py`, `.github/workflows/insta-daily.yml`): 1:30 PM image post, after the 9 PM night post the carousel. On Tue/Fri the carousel goes at 1:30 PM, because 9 PM has the quiz Reel. Facebook gets the same slides.
- Stop: delete `config/insta_daily_on`. The 9 PM card then goes to Instagram again.
- After an edit: `python insta_render.py check`, `python tests/test_insta_daily.py`. See one: `python insta_render.py carousel 12` (output in `insta_out/`).
- Test with real uploads but no publishing: change `tests/insta_check.txt` and push, or run the workflow with slot `check`.

## Why these looks (research, 23 Dec 2026)
20 accounts read on Instagram (10 for carousels, 10 for images), most with few posts for their size.
- The strong posts are plain: tweet cards, "mat bolo / ye bolo" pairs, cream pages with a serif headline, big 3-5 word Hinglish hooks. Not 3D cards.
- The hook is a feeling or a situation (papa ka sawaal, rejection, HR ka call), then one point per slide, then one ask: send, save or comment.
- Instagram can show a carousel again starting at slide 2, so slide 2 must work alone.
- The profile grid crops to 3:4, so slides are 1080x1350 with text away from the edges. The old square cards were cut there.
- Slide 1 is a 4 s silent video. Music cannot be added to a carousel through the API.
- Honesty: stories and chats are fiction and the caption says so. No invented numbers, reviews or comment-to-DM promises.
