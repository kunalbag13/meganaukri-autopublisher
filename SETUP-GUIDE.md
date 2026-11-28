# MegaNaukri Hands-Free WordPress Auto-Publisher (v2) — Complete Setup Guide

Ye setup 100% cloud me **GitHub Actions** par roz **2:00 PM IST** apne aap run hota hai — chahe aapka computer band ho.
> **Important Timing Note:** GitHub Actions ke scheduled cron runs peak hours me **10–30 minutes late** start ho sakte hain (e.g., 2:00 PM ki jagah 2:15–2:30 PM IST par). Ye GitHub ki normal behavior hai.

---

## Files Included in This Package
- `publish_daily_jobs.py` — Live Google Search grounded job discovery, code-level URL verification (HTTP 200 + company/title check), 30-day duplicate check, Gutenberg block rendering, Rank Math SEO + JobPosting JSON-LD meta, retry logic, aur detailed run logs.
- `instructions.txt` — Aapke saare MegaNaukri rules & writing guidelines (jab chahein is file ko edit karke rules update kar sakte hain).
- `meganaukri-template.html` — Standard WordPress **Gutenberg blocks** template (visual editor me editable, zero `<h1>` in body, 2× WhatsApp/Telegram/Instagram blocks).
- `post_to_telegram.py` — Optional step jo publish hone ke baad Telegram channel par ek combined post bhejta hai.
- `.github/workflows/daily-meganaukri.yml` — Daily 2:00 PM IST schedule + manual `post_status` (`draft`/`publish`) & `max_posts` trigger.
- `requirements.txt` — Python packages.

---

## Step 1: Alag "Editor" Role WordPress User & Application Password Banayein
Security ke liye Admin account use mat karein — ek dedicated **Editor** user banayein:
1. `https://meganaukri.in/wp-admin/` me login karein → **Users → Add New User**.
2. **Username:** e.g. `meganaukri_bot` (yahi username `WP_USER` secret me dalna hai — **email address nahi**).
3. **Email:** koi bhi apna secondary email dal dein.
4. **Role:** **Editor** select karein aur **Add New User** click karein.
5. Ab us naye `meganaukri_bot` user se ek baar WordPress me login karein → **Users → Profile** me niche **Application Passwords** section par jayein.
6. Name me `GitHub Auto Publisher` likhein → **Add New Application Password** click karein → jo 24-character password dikhe use copy kar lein (spaces ke saath ya bina spaces ke kaam karta hai).

---

## Step 2: Wordfence Setting Verify Karein
1. WordPress Admin me **Wordfence → Login Security → Settings** open karein.
2. Confirm karein ki **"Disable WordPress application passwords"** checkbox **UNCHECKED** hai.
3. **Save** click karein.

---

## Step 3: WPCode / Code Snippets me Rank Math + JobPosting Schema Snippet Lagayein
`functions.php` ko directly edit mat karein (theme update par delete ho jata hai). WordPress me **WPCode** (ya **Code Snippets**) plugin install/open karein → **Add Snippet → PHP Snippet** me ye exact code paste karke **Activate** kar dein:

```php
// 1. Enable Rank Math SEO & JobPosting Schema meta fields in WordPress REST API
add_action('init', function() {
    $fields = [
        'rank_math_title',
        'rank_math_description',
        'rank_math_focus_keyword',
        'meganaukri_job_schema',
    ];
    foreach ($fields as $field) {
        register_post_meta('post', $field, [
            'show_in_rest'  => true,
            'single'        => true,
            'type'          => 'string',
            'auth_callback' => function() {
                return current_user_can('edit_posts');
            },
        ]);
    }
});

// 2. Output valid JobPosting JSON-LD schema cleanly in <head> on single job posts
add_action('wp_head', function() {
    if (!is_singular('post')) {
        return;
    }
    $schema = get_post_meta(get_the_ID(), 'meganaukri_job_schema', true);
    if (empty($schema)) {
        return;
    }
    $data = json_decode($schema, true);
    if (!is_array($data)) {
        return; // invalid JSON: print nothing instead of broken schema
    }
    echo "\n<script type=\"application/ld+json\">" . wp_json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "</script>\n";
}, 20);
```

Isse:
- **Editor** role safely Rank Math Title, Meta Description, Focus Keyword, aur JobPosting JSON-LD save kar pata hai.
- Post body me koi raw `<script>` tag nahi aata, isliye Gutenberg Visual Editor 100% clean rehta hai.

---

## Step 4: Free Gemini API Key Lein
1. https://aistudio.google.com/apikey open karein.
2. **Create API key** click karke key copy kar lein (koi credit card zaroori nahi hai).

---

## Step 5: Optional — Telegram Bot Banayein (Combined Daily Channel Post ke liye)
Agar aap chahte hain ki publish hone ke baad Telegram channel (`https://telegram.me/meganaukri`) par ek combined post apne aap jaye:
1. Telegram par **@BotFather** open karein → `/newbot` bhejein.
2. Bot ka naam (e.g. `MegaNaukri Job Bot`) aur username (e.g. `meganaukri_poster_bot`) set karein.
3. `@BotFather` aapko ek **Bot Token** dega — ye aapka `TELEGRAM_BOT_TOKEN` hai.
4. Apne Telegram channel (`@meganaukri`) ki **Settings → Administrators → Add Admin** me jakar apne naye bot ko add karein aur **Post Messages** permission ON kar dein.
5. `TELEGRAM_CHAT_ID` ke liye: public channel ka username `@meganaukri` seedha use kar sakte hain! (Private channel ho to `-100xxxxxxxxxx` numeric ID use karein.)

*(Agar Telegram auto-post abhi nahi chahiye, to in dono secrets ko blank chhod dein — script safely skip kar degi.)*

---

## Step 6: Private GitHub Repository & Secrets Setup
1. https://github.com/new par ek **Private** repository banayein (e.g. `meganaukri-autopublisher`).
2. Is ZIP ki saari files (exact folder structure `.github/workflows/daily-meganaukri.yml` ke saath) upload karein.
3. Repository me **Settings → Secrets and variables → Actions → New repository secret** me ye secrets add karein:
   - `WP_URL` → `https://meganaukri.in`
   - `WP_USER` → aapka Editor **username** (e.g. `meganaukri_bot` — **email nahi**)
   - `WP_APP_PASSWORD` → Step 1 ka Application Password
   - `GEMINI_API_KEY` → Step 4 ki Gemini API key
   - `TELEGRAM_BOT_TOKEN` *(optional)* → Step 5 ka BotFather token
   - `TELEGRAM_CHAT_ID` *(optional)* → `@meganaukri`

---

## Step 7: First Test Run (Draft Mode) & Failure Email Alerts
1. GitHub repo → **Actions** tab → **MegaNaukri Daily 5 IT Job Auto-Publisher** → **Run workflow** click karein.
2. Pehle test ke liye `post_status` = `draft` aur `max_posts` = `2` select karke run karein.
3. Run log me dekhein: kitni jobs mili, kitni verify hui, kitni skip hui aur kyun, aur draft URLs kya bane.
4. WordPress visual editor me draft open karke headings, lists, 2× social buttons, Rank Math SEO aur Page Source me `JobPosting` JSON-LD check kar lein.
5. GitHub by default workflow fail hone par aapke GitHub email par alert bhejta hai (check **GitHub Settings → Notifications → Actions → Send notifications for failed workflows only** ON hona chahiye).

---

## Step 8: Error aaye to kya karein (Run log me dekhein)
- **401** → `WP_USER` (username, email nahi) ya `WP_APP_PASSWORD` galat hai.
- **403** → Hosting firewall / Wordfence GitHub ke server ko block kar raha hai. Hosting support ko bolein: "REST API (`/wp-json/`) ko Application Password ke saath allow karo."
- **404 on /wp-json/** → WordPress **Settings → Permalinks** me ek baar **Save** dabayein.
- **Gemini 429 / quota** → Free limit khatam. AI Studio me **Rate limits** page check karein.
- **"0 verified posts published"** → Log ke *Skipped Jobs & Reasons* padhein. Bahut saari "JS-only" ya "HTTP 403" wajah ho to normal hai, agle din retry hoga.
- Log me har job ke saath `facts from: official` ya `facts from: portal` likha aayega. `portal` matlab company ka page JavaScript wala tha, isliye details job portal se li gayi — aise posts ek baar khud dekh lena.

## Honest notes
- **Gemini free limit:** Google free-tier limits badalte rehte hain. Exact current limit **AI Studio → Rate limits** me dekhein. Ye script roz sirf ~1 Google-Search call (job dhundhne ke liye) + har job ka 1 normal call use karti hai, to 5 posts/day ke liye kaafi kam usage hai.
- **Model:** Agar Google `gemini-2.5-flash` band kar de, to repo **Settings → Secrets and variables → Actions → Variables** me `GEMINI_MODEL` naam ka variable bana ke naya model naam daal dein. Code change ki zaroorat nahi.
- **Featured image:** script abhi featured image nahi lagati. Har post ka banner text log me `Banner Text` me milega.
