# MegaNaukri – STATUS (read this first in every new chat)

Last updated: 24 Dec 2026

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
| 11 AM + 7 PM | 5 verified jobs (best-known company first) → meganaukri.in → IG Reel + IG Story + FB Reel + YouTube Short + Threads (job_reel.py: real footage + voiceover, see "Job Reels v3") → /jobs-today/ link-in-bio page updated → 25 Telegram channels (company + apply link; line linking the fresh IG Reel). Fallbacks: IG carousel, then single card. | post_to_telegram.py, reel.py, carousel.py, meta_post.py |
| 9 PM | Tue/Fri quiz also goes out as a Reel on IG + FB (answer at the end, dark Midnight theme). Mon/Thu Career Intelligence (orange), Tue/Fri quiz, Wed free resource (green), Sat weekend list (blue), Sun poll | night_post.py |
- Instagram daily carousel + image post (from 24 Dec 2026, switch config/insta_daily_on): 1:30 PM image post and 9 PM carousel; Tue/Fri carousel at 1:30 PM. 100 carousels + 73 posts ready in content/insta/ (see its README.md). Code: insta_daily.py, insta_render.py, insta-daily.yml (starts after the 11 AM jobs run and waits for 1:30 PM, and after the 9 PM run, because GitHub cron came 2+ hours late on 24 Dec). While the switch is on, the 9 PM night card goes to Facebook + Telegram only, not Instagram.
- Content banks: content/career.md (career posts), content/resources.md (res-001 Resume Kit 9 Dec, res-002 16 Dec, res-003 23 Dec, res-004 30 Dec). Overrides: content/override/YYYY-MM-DD.md.
- 8 Dec first live run: 7 PM IG Reel OK, IG Story OK, FB Reel FAILED (meganaukri.in returned 429 to Facebook's URL fetch) -> fixed: fb_reel uploads file bytes directly, text-post fallback. 9 PM quiz reel IG OK + FB OK. Plain-language summary doc for Jitendra/friends: https://claude.ai/artifact/Kx84RXJ57wRQ4tWWGYGBT9
- 7 PM Reel: voice-reel.yml runs after the daily workflow (workflow_run), only for the evening batch, which it gets via the 'batch' artifact (published_today.json). The 7 PM jobs run skips IG/FB (VOICE_REEL_PM=1); if the new Reel fails, voice_job.py posts the old motion reel. Dry test: dispatch voice-reel.yml with force=1 dry=1 (posts nothing, video goes to the lab-out branch).
- Job Reels v3 (24 Dec 2026, replaces the motion reel and Kunal's cloned voice). Kunal wanted a new format, a new voice and new music.
  - Research, 10+ accounts: the reels that travel show ONE company, real footage, a big name card, white fact chips, word captions, 12-20 s, and a send/comment trigger. Text-only motion graphics with 5 companies did not (our last 12: 135-261 views).
  - 11 AM = "spotlight" (best-known company of the batch, ~14 s; the other jobs are in the caption). 7 PM = "countdown" #5 to #1 (~21 s). A single-job batch is always a spotlight. Hook, footage and music rotate by date. Force with REEL_MODE.
  - 7 PM batch without a new job (24 Dec: 0 of 182): recent_jobs.py takes the jobs of the last 4 days from the saved batches, opens every official apply page again and makes a countdown ("N companies still hiring") of those still open, one per company. Fewer than 2 open = no Reel. Shown jobs are not repeated for 4 days. Test: voice-reel.yml with force=1 dry=1 recent=1.
  - Code: job_reel.py (script, footage, renderer), reel_voice.py (voice + word timing), job_facts.py (facts from the live post, never guessed), packages in requirements-reel.txt.
  - Voice, all free: gemini-3.8-flash-lite-tts (Puck), then gemini-3.1-flash-tts-preview, gemini-2.5-pro-preview-tts, then Supertonic 3 offline on the runner (no key, no limit). DO NOT add gemini-3.8-flash-tts or gemini-2.5-flash-preview-tts: the long videos need their daily quota. Whisper re-listens to every take; a cut-off take or a misheard batch year is thrown away. Other voice: REEL_VOICE, REEL_TTS_MODELS.
  - Footage = Pexels (free licence, note "Representative visuals" stays on screen; no clip may show another company's logo). Music = Mixkit (free licence). No film clips, no ripped songs.
  - 24 Dec 11 AM (also 20 and 22 Dec) failed before publishing: some GitHub runners cannot connect to meganaukri.in. Both job workflows now check the connection first, and retry-unreachable.yml starts them again on a new runner (max 5 tries, only when that check failed, so no double posts).
  - assets/voice/ (Kunal's recordings) is no longer used. assets/music/ is still used by the quiz reel, long videos and the fallback motion reel.
- Instagram rules: max 5 hashtags (enforced by meta_post.cap_tags), reach = watch time + DM sends + saves (Mosseri). Captions: hook line, list, comment prompt, send-to-friend, follow. Safe test without posting: push tests/reel_check.txt (reel-check.yml). 8 Dec check passed (WP mp4 upload, IG REELS container FINISHED, FB reel start OK).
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
3. Reels went live 8 Dec (jobs 11 AM/7 PM + quiz Tue/Fri). Next growth steps: 9 PM career/resource as IG carousel (saves) + teaser reel; 4-6 more music tracks; per-day animation styles; ManyChat 'comment JOB → DM apply links' (Kunal must sign up); check IG Insights after 2 weeks before adding more reels per day. Trending Instagram audio is impossible via API; never put ripped songs in videos. @offcampusjob is a CREATOR account (keep it).
3b. Growth plan agreed for after 15 Dec (Kunal: "abhi chlne do, 15 ke baad dekhte"): (1) face Reels 2x/week by Kunal/Jitendra, Claude writes 30-40 s scripts (insider hiring view); (2) 'Comment RESUME' lead-magnet automation in Meta Business Suite + weekly Reel using content/resources.md kits; (3) Collab posts with college/coding pages (Jitendra outreach; API `collaborators` field); weekly (not daily) Telegram promo for Instagram; Trial Reels for face content (manual). Comment-to-message automation 'JOB DM' exists in Business Suite (Instagram, keywords JOB/Job/job/JOBS/jobs/Link/link/apply, DM -> meganaukri.in/jobs-today/, 15-min Meta delay). Caption/reel switch: create config/comment_dm_on ONLY after Kunal confirms the test DM arrived.
4. After 15 Dec: HR outreach by Jitendra (doc "MegaNaukri HR Outreach Kit": paid posts Rs 1,999 / 3,499 / 7,999; checkpoints 20 Dec, 31 Dec = 3 paying companies, 28 Feb). Build /for-companies/ page.
5. Talent pool Google Form with consent (fields + consent line are in the Privacy Policy draft doc), then poll + waitlist post.
6. Later: Job-Match Telegram bot, Google Indexing API, January content batch (Gemini images need Kunal's PC on), real student feedback post.

## Repo is PUBLIC (since 19 Dec 2026)
- Made public so GitHub Actions minutes are free (private plan's 2,000 min/month ran out ~22 Dec at ~70-90 min/day).
- NEVER commit keys, tokens, passwords or personal emails. Everything secret stays in GitHub Secrets. Never print secrets or account owner lists in logs (Actions logs are public too).
- Pre-public scan 19 Dec: full history + all Actions logs clean; one old site-verify log with personal emails deleted.
- Index status check: index-status.yml (URL Inspection API, read-only). Baseline 19 Dec, latest 60 posts: 10 indexed, 22 discovered-not-indexed, 28 unknown.

## Watch-outs
- Page "Offcampus jobs India" sits in Jitendra's restricted business portfolio (ads blocked). Posting works; long-term move it to portfolio "kunal".
- WordPress texturize turns `&` into `&#038;` inside page scripts: build URLs with URLSearchParams.
- Theme fonts override page fonts: page CSS uses `html body .entry-content .mnx` selectors.

## Google Indexing API (live since 17 Dec 2026)
- Robot: indexing-bot@meganaukri-indexing.iam.gserviceaccount.com, key in GitHub secret GOOGLE_INDEXING_SA.
- Search Console "Add user" failed (Google bug "email not found"), so the robot verified itself as owner via Site Verification API (site_verify.py, META method).
- The meta tag lives in Rank Math > General Settings > Webmaster Tools > Custom Webmaster Tags. DO NOT delete it, or the robot loses owner access.
- Every 11 AM / 7 PM batch: post_to_telegram.py calls google_index.notify() for new job URLs (limit 200/day). Check access: index-check.yml (200/404 = OK, 403 = not owner).

## SEO fixes (17 Dec 2026)
- Fix 2 LIVE: expire_jobs.py + expire-jobs.yml (Sunday 02:47 IST, 120 posts/run). Adds a red "job closed / may be closed" notice (marker id="mn-closed") and sends URL_UPDATED to Google. First run: 120 marked, 334 left.
- Fix 4: tried 3/run on 17 Dec 7 PM; Kunal chose back to 5/run (10/day) from 18 Dec. Judge by Search Console in 3-4 weeks.
- Fix 3+5 LIVE from 18 Dec 11 AM (Kunal approved): POST_FORMAT=v2 (eligibility box, apply if / skip if, how we checked, selection rounds only if listed, earlier openings of same company, no repeated sections; titles "[Company] Recruitment 2026 for [Role] | City | Freshers", Internship 2026 for interns, "Off Campus Drive" only if the page says drive). Default v2 in daily workflow; repo variable POST_FORMAT=v1 goes back. Sample drafts trashed.
- Fix 6: homepage and /home/ NOT touched (Kunal's call). Pagination noindex = Rank Math > Titles & Meta > Misc Pages > Noindex Paginated Pages (manual toggle).

## Threads (LIVE from 19 Dec 2026 11 AM, switch ON)
- Meta app "MegaNaukri Threads" (id 1961193878097136, portfolio kunal), use case Access the Threads API, threads_basic + threads_content_publish, @offcampusjob = Threads Tester (invite accepted).
- threads_post.py: 11 AM motion Reel (post_to_telegram.py) and 7 PM voice Reel (voice_job.py) also go to Threads; container is started before IG posts so both process in parallel. Fallback: carousel images, then text post with link preview. Caption approved by Kunal: "N companies hiring today", list, one link /jobs-today/?utm_source=threads, topic tag "Fresher Jobs", <=490 bytes. Voice job never double-posts (threads_done flag).
- GO-LIVE SWITCH: file config/threads_on. Without it nothing is posted.
- Token: secret THREADS_TOKEN (60-day long-lived from app > Use cases > Settings > User Token Generator; Kunal pastes). threads.yml refreshes weekly (Thu 02:47 IST) and stores the new token ENCRYPTED in threads_token.enc (key = sha256 of IG_TOKEN); no PAT needed. A newly pasted THREADS_TOKEN wins automatically. Modes: check (posts nothing), test-post, refresh. Fails -> Telegram admin alert.
- Not yet: 9 PM quiz on Threads (phase 2).

## SEO check 18 Dec 2026
- Search Console Job Postings: 5 valid, 0 invalid (warnings only: streetAddress, postalCode, baseSalary, addressRegion). Google Jobs traffic already seen (utm_source=google_jobs_apply). Rich Results Test on a new v2 post: JobPosting + Article valid.
- addressRegion now filled from a fixed city->state map (publish_daily_jobs.add_region). Never invent street/postal/salary.
- Rank Math Instant Indexing (IndexNow) was already ON; History shows every new/updated post submitted with 200.

## YouTube Shorts (LIVE from 19 Dec 2026 7 PM, switch ON)
- yt_post.py copied from stockwalo-autoreels; OWN OAuth client "MegaNaukri YouTube" in GCP project meganaukri-indexing (consent app "MegaNaukri Uploader", External, In production, unverified). Secrets YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (channel MegaNaukri, account meganaukri19@gmail.com, scopes youtube.upload + youtube.readonly). youtube-check.yml OK 19 Dec 00:05. Unverified project: first upload may be forced PRIVATE; check the 19 Dec 7 PM Short.
- (Until 23 Dec) Only the 7 PM voice Reel (no music) is uploaded, from voice_job.py after IG posts; the fallback motion Reel is NOT (music licence unknown). Title "5 Jobs Today: X & More | date", description with list + /jobs-today/?utm_source=youtube + channels, containsSyntheticMedia=true (cloned voice).
- GO-LIVE SWITCH: config/youtube_on. Test: youtube-check.yml (shows channel name, uploads nothing).
- 19 Dec 7 PM first Short came out PUBLIC (https://youtube.com/shorts/yBEAxnvVLZI), so no API audit needed.
- From 20 Dec 11 AM the 11 AM motion Reel also goes to YouTube (post_to_telegram.post_social -> yt_post.share_voice_reel(morning=True), title "A is Hiring: Role | date" from 24 Dec). Old music = AI-generated with a Google tool (Kunal, 19 Dec); from 24 Dec both Shorts are Job Reels v3. 2 Shorts/day = 3,200 of 10,000 quota units.

## LinkedIn page (19 Dec 2026)
- Page linkedin.com/company/meganaukri (admin id 37778647). Kunal's personal profile = super admin. Tagline/About/website/industry updated 19 Dec. All LinkedIn content in English. No automation on the "offcampusjob" personal-style profile (LinkedIn ToS); it only posts migration posts by hand.
- Auto-posting via Buffer API (linkedin_post.py, called from post_to_telegram.py): ONE jobs post a day from the 11 AM batch, scheduled 5 PM IST; carousel slides as multi-image post; ~900-char English caption (hook with top companies, city + batch/exp per job, rotating tip, one question, 3 hashtags); apply link in the post text (Buffer free plan refuses first comments; set BUFFER_FIRST_COMMENT=1 on a paid plan). Based on 19 Dec research (multi-image 5+ imgs ~1.75x page reach; 4-6 PM local +17%; 900-1,300 chars +12%; links in body -18%; fully AI-generic posts lose reach; employee reshares in own words ~7.7x engagement). Needs secret BUFFER_API_KEY; go-live switch config/linkedin_on. Check: dispatch linkedin.yml (mode check / test-post).

## YouTube long-form (DAILY since 25 Dec 2026, public)
- Research doc (topics, search signals, plan check): https://claude.ai/artifact/XL6ejfihtByEPaydeH7Sqf. Strategy V2: https://claude.ai/artifact/1YfkpMKvp65R7RHMtD4xpJ.
- Language (Kunal): Hinglish but English-heavy, Indian Gen-Z style. Voice text "say" = Hindi words in Devanagari + English in English (Puck pronounces better); on-screen/captions "cap" = Roman.
- Voice: Gemini TTS, voice Puck (same as Stockwalo). Free tier is ~10 requests/day per Google project, so ONE request per chapter (max 8 chapters per video) and max 1 video a day. Wavs are cached (actions/cache) so a rerun spends no quota. Optional secret LONG_TTS_KEY = a Gemini key from a separate Google project (own quota). Plan B if quota hurts: Google Cloud TTS Chirp 3 HD has the same "Puck" voice, 1M chars/month free (~140 videos), needs billing on the GCP project; or paid Gemini TTS ~Rs 10-20 per video.
- Code: long_job.py (TTS -> render -> thumbnails -> upload), long_video.py (1920x1080 renderer: title/chapter/stat/list/steps/compare/email/quote/cta scenes, captions, progress bar, low music bed), scripts in content/long/*.json. Workflow long-video.yml (dispatch: script, dry=1 = render only, artifact "long-video").
- Daily (Kunal, 25 Dec 2026: "videos roz create krke upload krna shuru kr do"): long-video.yml runs after the 9 PM night post (workflow_run), backup cron 23:00 IST. Takes the first script in content/long/queue.txt not in long_state.json, uploads PUBLIC with thumbnail A, records it. Skips if one already went out today (IST). Keep queue.txt ahead with new scripts (final topic list: https://claude.ai/artifact/PMJ2DJgCv3Aj2dXzt9s2CN).
- Manual: dispatch with dry=1 (render to lab-long branch), dry=0 + public=1/0 to upload; revoice=N re-voices chapter N (when it fell back to gemini-2.5 TTS on a limit).
- v01 fake offer letter: dropped (Kunal: weak topic; Shorts only). v02 resume published 25 Dec: https://youtu.be/fSbUDRT_AF4
