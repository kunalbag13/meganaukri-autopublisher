"""Short, true facts about each published job (batch, eligibility, last date, salary) for the Reels.
Everything comes from the batch file or the live post; nothing is guessed."""
import html
import os
import re

import requests

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", s or ""))).strip()


def section(content, hid):
    m = re.search(r'id="%s"[^>]*>.*?</h2>(.*?)(<h2|$)' % hid, content, re.S)
    return clean(m.group(1))[:600] if m else ""


def enrich(batch, posts=12):
    """published_today.json rows -> job dicts with city, experience, eligibility, last date and salary."""
    content = {}
    try:
        r = requests.get(f"{os.environ['WP_URL'].rstrip('/')}/wp-json/wp/v2/posts",
                         params={"per_page": posts, "orderby": "date", "order": "desc", "_fields": "link,content"},
                         auth=(os.environ["WP_USER"], os.environ["WP_APP_PASSWORD"]), timeout=60)
        content = {p["link"].rstrip("/"): p["content"]["rendered"] for p in r.json()}
    except Exception as e:
        print(f"[WARN] could not read posts: {e}")
    jobs = []
    for b in batch:
        c = content.get(b["post_url"].rstrip("/"), "")
        ld = re.search(r"(?:last date|apply by|deadline)[^0-9A-Za-z]{0,20}([0-9]{1,2}\s*[A-Za-z]{3,9},?\s*20[0-9]{2}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s*20[0-9]{2})",
                       clean(c), re.I)
        parts = [x.strip() for x in b.get("post_title", "").split("|")]
        exp = parts[2] if len(parts) > 2 else (b.get("job_type") or "")
        jobs.append({"company": b["company"], "role": b["role"],
                     "location": b.get("city") or (parts[1] if len(parts) > 1 else "") or b.get("location") or "India",
                     "experience": exp or "Freshers",
                     "eligibility": short_elig(b.get("eligibility") or section(c, "eligibility"), exp),
                     "salary": short_salary(section(c, "salary")),
                     "last_date": ld.group(1) if ld else None, "post_url": b["post_url"]})
    return jobs


DEG = [("B.E", r"\bB\.?\s?E\b"), ("B.Tech", r"\bB\.?\s?Tech"), ("M.Tech", r"\bM\.?\s?Tech"), ("MCA", r"\bMCA\b"),
       ("BCA", r"\bBCA\b"), ("B.Sc", r"\bB\.?\s?Sc"), ("M.Sc", r"\bM\.?\s?Sc"), ("MBA", r"\bMBA\b"), ("B.Com", r"\bB\.?\s?Com"),
       ("BBA", r"\bBBA\b"), ("Bachelor's", r"\bbachelor"), ("Master's", r"\bmaster"), ("Any graduate", r"\bany (graduate|degree)|\bgraduates?\b"), ("12th pass", r"\b12th|higher secondary|secondary school")]


def short_elig(raw, extra=""):
    """'Educational qualification: B.E / B.Tech ...' -> 'B.E / B.Tech · 2025, 2026 batch' (only what the text says)."""
    t = re.sub(r"^\s*(educational )?qualifications?\s*:\s*", "", raw or "", flags=re.I)
    found = []
    for name, rx in DEG:
        if re.search(rx, t, re.I) and name not in found:
            found.append(name)
    if "B.E" in found and "B.Tech" in found:
        found[found.index("B.E")] = "B.E/B.Tech"
        found.remove("B.Tech")
    if "Any graduate" in found and any(x not in ("Any graduate", "12th pass") for x in found):
        found.remove("Any graduate")
    if found and re.search(r"(?i:computer science)|\bCSE?\b|\bIT\b", t):
        found[-1] += " (CS/IT)"
    years = sorted(set(re.findall(r"\b(202[3-9])\b", t + " " + extra)))
    out = " / ".join(found[:3]) or (re.split(r"[.;(]", t)[0].strip()[:30] if t else "Check full details")
    if years and "batch" in (t + extra).lower():
        out += " · " + ", ".join(years) + " batch"
    out = out.strip()
    if len(out) > 42:
        out = out[:42].rsplit(" ", 1)[0].rstrip(" ,/·")
    return out


def short_salary(raw):
    if not raw or re.search(r"not (officially |publicly )?(been )?(disclosed|mentioned|specified|shared|listed)|does not (mention|state|disclose|specify)",
                            raw, re.I):
        return "Not disclosed"
    m = re.search(r"(₹|rs\.?|inr)\s?[0-9][0-9,.]*\s*(lpa|lakh[s]?|per annum|/month|per month)?(\s*(-|to)\s*(₹|rs\.?|inr)?\s?[0-9][0-9,.]*\s*(lpa|lakh[s]?)?)?",
                  raw, re.I)
    return m.group(0).strip()[:30] if m else "Not disclosed"


def fresher(j):
    if re.search(r"return(ship|er|ing)|return[- ]to[- ]work|career (break|comeback)", j["role"], re.I):
        return False  # for people coming back to work, not for freshers
    return bool(re.search(r"fresher|\b0\s*[-–to]+\s*\d|up to \d+ months|new grad|20(2[5-9])", j["experience"] + " " + j["role"]
                          + " " + j.get("eligibility", ""), re.I))


def role_short(r):
    r = re.sub(r"\s*(\s[–—\-]\s|[|(]).*$", "", r).strip() or r
    return " ".join(r.split()[:5])
