# MegaNaukri – STATUS (read this first in every new chat)

Last updated: 8 Dec 2026

## Rules for working with Kunal
- Reply in Hinglish (Roman script). Kunal = co-founder (content + tech). Jitendra Dhage = founder/partner (HR outreach, grievance officer).
- Show a sample/preview BEFORE anything goes to the channels or the website. Ask before major website changes.
- Honest only: no fake reviews, numbers or services. Honest ratings when useful.
- Cheapest option first. Save Claude usage. Never type passwords/tokens; Kunal pastes secrets into GitHub himself.
- At the end of each chat: update this file ("status update karo").

## Real facts (only use these)
- Since 8 Dec 2019 (Telegram channel created; old website meganaukri.com). Rebuilt as meganaukri.in in 2025.
- 1 lakh+ community, 25 Telegram channels (e.g. 15,321 / 13,658 / 11,262 / 11,046 members on 5 Dec 2026). 200+ companies covered.
- Job seekers never pay. Emails: support@meganaukri.in, jitendra@meganaukri.in.

## Automation (this repo, triggered by cron-job.org, PC can be off)
| When | What | Code |
|---|---|---|
| 11 AM + 7 PM | 5 verified jobs → meganaukri.in + 25 Telegram channels (short format: company name + apply link only, since 8 Dec) + FB album + Instagram carousel | post_to_telegram.py + carousel.py |
| 9 PM | Mon/Thu Career Intelligence (orange), Tue/Fri quiz, Wed free resource (green), Sat weekend list (blue), Sun poll | night_post.py |
- Content banks: content/career.md (career posts), content/resources.md (res-001 Resume Kit 9 Dec, res-002 16 Dec, res-003 23 Dec, res-004 30 Dec). Overrides: content/override/YYYY-MM-DD.md.
- Carousel (since 8 Dec 7 PM): carousel.py, 1080x1350, theme changes by weekday (7 themes), 7 rotating true hooks, best-known company first (BIG list in post_to_telegram.py), slides uploaded to WP media for IG. Falls back to the single blue card if it fails.
- Cards: card_maker.py (dark 3D theme; raw Gemini images in content/cards/raw/).
- Facebook/Instagram: meta_post.py. Secrets: META_PAGE_TOKEN + FB_PAGE_ID (page "Offcampus jobs India", never expires), IG_TOKEN (system user "MegaNaukri Bot" in business portfolio "kunal", never expires), IG account @offcampusjob (17841431386472038). Quiz/poll days: FB text only.
- All links carry UTM tags (utm_source=telegram / facebook). Failures alert ADMIN_CHAT_ID on Telegram.
- Other workflows: meta-check.yml (token test, no posting), site-media.yml (uploads new files in content/site/ to WordPress media), site-page.yml (deploys site/home.final.html to WP page "home-v3").

## Website (WordPress + GeneratePress child + LiteSpeed Cache, Hostinger)
- Cache: "Cache Logged-in Users" OFF + auto-purge snippet (Code Snippets).
- Privacy Policy live at /privacy-policy/ and /privacy-policy-2/.
- Live homepage = customizer version (honest copy, Since 2019, 3 promises).
- New homepage v3: source site/home.html (11 sections, dark 3D, live jobs feed, channel proof, team photos, 4 student chats, FAQ, sticky mobile bar, filter chips). Preview of an OLDER build at /home-v3/ (page id 1576). Build: replace `IMG/site-` with `https://meganaukri.in/wp-content/uploads/2026/12/site-` → site/home.final.html → push deploys it.

## NEXT (in order)
1. Homepage "live karo": deploy latest site/home.html, set as front page, hide duplicate H1 title, Rank Math title "MegaNaukri – Verified Fresher & Off-Campus Jobs Daily | Since 2019" + description, OG share image, WebP images, click tracking on Telegram/WhatsApp/Talk-to-us buttons, resubmit sitemap, hide "Uncategorized" in footer. Header logo needs a transparent PNG from Kunal.
2. Kunal travels 9-14 Dec: automation runs alone. Check 9 Dec 9 PM Resume Kit post.
3. After 15 Dec, FIRST: Reels. Kunal wants carousel AND reel regularly. Plan: same slides → 10-12 s Reel (ffmpeg, transitions on beat) with royalty-free music (Pixabay Music, 8-10 tracks in assets/music/, or own tracks from his ElevenLabs plan if its terms allow commercial use). Trending Instagram audio is NOT possible via API (and putting copyrighted songs in the video gets it muted/struck), so jugaad: also send the silent reel to ADMIN_CHAT_ID so Kunal/Jitendra can post it from the phone with a trending song; otherwise the auto version goes out. @offcampusjob is a BUSINESS profile (limited music library). Only if Kunal will post reels manually with trending audio: switch to Creator after 15 Dec (not before the trip), then immediately run meta-check to confirm the IG token/connection still works. Never use ripped copyrighted songs (Kunal asked once; explained mute/strike risk). Show a sample reel first, then go live. Proposed: carousel 11 AM, reel 7 PM (+ FB Reel).
4. After 15 Dec: HR outreach by Jitendra (doc "MegaNaukri HR Outreach Kit": paid posts Rs 1,999 / 3,499 / 7,999; checkpoints 20 Dec, 31 Dec = 3 paying companies, 28 Feb). Build /for-companies/ page.
5. Talent pool Google Form with consent (fields + consent line are in the Privacy Policy draft doc), then poll + waitlist post.
6. Later: Job-Match Telegram bot, LinkedIn auto-posting (linkedin.com/company/meganaukri), Google Indexing API, January content batch (Gemini images need Kunal's PC on), real student feedback post.

## Watch-outs
- Page "Offcampus jobs India" sits in Jitendra's restricted business portfolio (ads blocked). Posting works; long-term move it to portfolio "kunal".
- WordPress texturize turns `&` into `&#038;` inside page scripts: build URLs with URLSearchParams.
- Theme fonts override page fonts: page CSS uses `html body .entry-content .mnx` selectors.
