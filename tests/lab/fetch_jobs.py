import os, re, json, html, requests
wp = os.environ["WP_URL"].rstrip("/")
r = requests.get(f"{wp}/wp-json/wp/v2/posts", params={"after": "2026-12-08T00:00:00", "before": "2026-12-09T00:00:00",
                 "per_page": 20, "_fields": "date,title,link,content"}, auth=(os.environ["WP_USER"], os.environ["WP_APP_PASSWORD"]), timeout=60)
out = []
for p in r.json():
    c = p["content"]["rendered"]
    def sec(hid):
        m = re.search(r'id="%s"[^>]*>.*?</h2>(.*?)<h2' % hid, c, re.S)
        return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", m.group(1)))).strip()[:700] if m else ""
    out.append({"date": p["date"], "title": html.unescape(p["title"]["rendered"]), "link": p["link"],
                "eligibility": sec("eligibility"), "salary": sec("salary")})
print("JOBS_JSON " + json.dumps(out, ensure_ascii=False))
