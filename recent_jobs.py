"""Evening Reel when the 7 PM batch has no new job: jobs from the last days that are still open.
The rows come from the saved batches of earlier runs (artifact "batch"). Every official apply page is opened again with
the same check that is used before publishing; anything closed, unreachable or past its last date is dropped.
Jobs shown in such a Reel are remembered (artifact "recent-reel") so two quiet evenings do not post the same Reel.
"""
import io
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone

import requests

DAYS = 4
MINIMUM = 2     # one job is not a countdown, and it already had its own Reel
SHOWN = "recent_reel.json"


def artifacts(name, days):
    """Contents of the artifacts called `name` from the last `days` days, newest first."""
    head = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}
    base = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts"
    r = requests.get(base, params={"name": name, "per_page": 30}, headers=head, timeout=40)
    r.raise_for_status()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for a in sorted(r.json()["artifacts"], key=lambda a: a["created_at"], reverse=True):
        if a["expired"] or datetime.fromisoformat(a["created_at"].replace("Z", "+00:00")) < since:
            continue
        z = requests.get(a["archive_download_url"], headers=head, timeout=60)
        z.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(z.content)) as f:
            out.append(json.loads(f.read(f.namelist()[0])))
    return out


def last_date_over(text, today):
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(" ".join((text or "").replace(",", " ").split()), fmt).date() < today
        except ValueError:
            pass
    return False


def still_open(limit=5):
    """Batch rows (one per company, newest first) whose official apply page is open right now."""
    from publish_daily_jobs import verify_apply_url_code_level
    shown = {u for urls in artifacts("recent-reel", DAYS) for u in urls}
    rows, seen = [], set()
    for b in (row for batch in artifacts("batch", DAYS) for row in batch):
        if b["post_url"] in shown or b["company"].lower() in seen:
            continue
        page, why = verify_apply_url_code_level(b.get("official_apply_url"), b["company"], b["role"], b.get("source_url", ""))
        print(f"[RECENT] {b['company']} | {b['role']}: {'open' if page else 'dropped, ' + why}")
        if page:
            seen.add(b["company"].lower())
            rows.append(b)
        if len(rows) == limit:
            break
    return rows


def remember(jobs):
    with open(SHOWN, "w", encoding="utf-8") as f:
        json.dump([j["post_url"] for j in jobs], f)
