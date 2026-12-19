"""Make the indexing service account a verified owner of https://meganaukri.in/
through the Google Site Verification API (META method).

Workaround for Search Console's "Failed to add user: email not found" bug.
  python site_verify.py token   -> prints the <meta> tag to put in the site <head>
  python site_verify.py verify  -> asks Google to check the tag; on success the
                                   service account becomes an Owner
  python site_verify.py list    -> shows what the service account owns
"""
import json, os, sys

from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

SITE = {"type": "SITE", "identifier": "https://meganaukri.in/"}
API = "https://www.googleapis.com/siteVerification/v1"


def session():
    info = json.loads(os.environ["GOOGLE_INDEXING_SA"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/siteverification"])
    return AuthorizedSession(creds)


def main(cmd):
    s = session()
    if cmd == "token":
        r = s.post(f"{API}/token", json={"site": SITE, "verificationMethod": "META"})
    elif cmd == "verify":
        r = s.post(f"{API}/webResource", params={"verificationMethod": "META"}, json={"site": SITE})
    else:
        r = s.get(f"{API}/webResource")
    print("HTTP", r.status_code)
    # Repo is public: never print owner emails (webResource lists them).
    import re
    print(re.sub(r"[\w.+-]+@(?!meganaukri-indexing\.iam)[\w-]+\.[\w.]+", "<email hidden>", r.text))
    if r.status_code >= 400:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "list")
