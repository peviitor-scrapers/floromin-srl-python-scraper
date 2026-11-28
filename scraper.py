#!/usr/bin/env python3
"""Scraper pentru FLOROMIN SRL (CIF 4238804) - peviitor.ro.

Sursa: API-ul WordPress public al 9to5.ro:
`https://www.9to5.ro/wp-json/wp/v2/job-listings?search=FLOROMIN&per_page=100`.
Fiecare anunț e validat pe pagina publică prin JSON-LD `JobPosting`: angajatorul
trebuie să fie FLOROMIN SRL, iar data publicării să fie de cel mult 180 de zile.
`robots.txt` permite citirea paginilor (`Disallow: /wp-admin/`).

Înainte de scraper am verificat pe peviitor:
  - `/v1/search/?company=FLOROMIN&page=1&rows=100` -> 404 (0 joburi);
  - `/v1/firme/company/?cif=4238804` -> fără `scraperFile`.
Deci nu dublăm niciun scraper existent.

Reguli respectate:
  - numai GET public către sursă;
  - GDPR: nu citim și nu salvăm date de contact, CV-uri sau aplicări;
  - dry-run implicit, `--upload` explicit.

Rulare:
    python scraper.py            # dry run, nimic nu se trimite
    python scraper.py --upload   # trimite joburile către peviitor
"""

import html
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

CIF = "4238804"
COMPANY = "FLOROMIN SRL"
API_URL = "https://www.9to5.ro/wp-json/wp/v2/job-listings?search=FLOROMIN&per_page=100"
UPLOAD_URL = "https://api.peviitor.ro/v1/scraper/jobs/upload/"
USER_AGENT = "floromin-srl-python-scraper"
FRESH_DAYS = 180

ACCEPTED_EMPLOYERS = ("FLOROMIN SRL", "FLOROMIN", "SC FLOROMIN SRL")
LOCALITY_FIXES = {
    "Poiana Stampei": "Poiana Stampei",
    "POIANA STAMPEI": "Poiana Stampei",
}
JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
TAG_RE = re.compile(r"<[^>]+>")
DIACRITICS = str.maketrans({
    "Ă": "A", "ă": "A", "Â": "A", "â": "A", "Î": "I", "î": "I",
    "Ș": "S", "ș": "S", "Ş": "S", "ş": "S", "Ț": "T", "ț": "T",
    "Ţ": "T", "ţ": "T",
})


def fetch_text(url):
    """Download a public page/API response with a plain GET."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read().decode("utf-8", "replace")


def clean_text(value):
    """Strip HTML tags, decode entities and collapse whitespace."""
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(TAG_RE.sub(" ", value)).split())


def normalize_company(value):
    """'SC FLOROMIN SRL' -> 'FLOROMINSRL'."""
    text = clean_text(value).upper().translate(DIACRITICS)
    text = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    text = re.sub(r"^(SC|S C)\s+", "", text)
    text = re.sub(r"\s+(SRL|S R L|SR L)$", "", text)
    return re.sub(r"\s+", "", text)


def normalize_locality(raw):
    """Keep the ANAF spelling for the known locality."""
    locality = clean_text(raw).split(",")[0].strip()
    return LOCALITY_FIXES.get(locality, locality)


def wp_jobs():
    """Return the public WordPress job-listings collection for this company."""
    data = json.loads(fetch_text(API_URL))
    return data if isinstance(data, list) else []


def find_jobposting(page_html):
    """Return the first JobPosting JSON-LD object from a public job page."""
    for raw in JSONLD_RE.findall(page_html):
        try:
            block = json.loads(html.unescape(raw.strip()))
        except (ValueError, TypeError):
            continue
        candidates = block.get("@graph") if isinstance(block, dict) else None
        if isinstance(candidates, list):
            for item in candidates:
                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                    return item
        elif isinstance(block, dict) and block.get("@type") == "JobPosting":
            return block
    return {}


def named_value(value):
    """Accept both JSON-LD strings and objects with a `name` field."""
    if isinstance(value, dict):
        value = value.get("name", "")
    return clean_text(value)


def parse_job(posting, fallback_url=""):
    """Extract the peviitor-relevant fields from a JobPosting object."""
    location = posting.get("jobLocation") or {}
    if isinstance(location, list):
        location = location[0] if location else {}
    if not isinstance(location, dict):
        location = {}
    address = location.get("address") or {}
    if not isinstance(address, dict):
        address = {}
    return {
        "url": clean_text(posting.get("url") or fallback_url),
        "title": clean_text(posting.get("title", "")),
        "posted": clean_text(posting.get("datePosted", ""))[:10],
        "valid_through": clean_text(posting.get("validThrough", ""))[:10],
        "employer": named_value(posting.get("hiringOrganization")),
        "locality": normalize_locality(address.get("addressLocality")),
    }


def is_target_job(job):
    """Only accept postings whose hiring organization is FLOROMIN SRL."""
    accepted = {normalize_company(name) for name in ACCEPTED_EMPLOYERS}
    return normalize_company(job.get("employer", "")) in accepted


def is_fresh(job, today=None):
    """Only jobs posted in the last 180 days and not expired may be uploaded."""
    today = today or date.today()
    try:
        posted = date.fromisoformat(job.get("posted", ""))
    except ValueError:
        return False
    if not timedelta(days=0) <= today - posted <= timedelta(days=FRESH_DAYS):
        return False
    if job.get("valid_through"):
        try:
            if date.fromisoformat(job["valid_through"]) < today:
                return False
        except ValueError:
            return False
    return True


def build_job(job):
    """Convert one 9to5.ro job into the peviitor JSON format (no personal data)."""
    return {
        "url": job["url"],
        "title": job["title"],
        "company": COMPANY,
        "cif": CIF,
        "location": [job["locality"]],
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "scraped",
    }


def upload(jobs):
    """Send the jobs to peviitor and return the API's answer."""
    body = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        UPLOAD_URL,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def main():
    listings = wp_jobs()
    target = []
    broken = 0
    for listing in listings:
        link = clean_text(listing.get("link", ""))
        if not link:
            broken += 1
            continue
        try:
            page = fetch_text(link)
        except Exception as exc:  # pragma: no cover - retea
            print("EROARE la citirea jobului:", link, exc)
            broken += 1
            continue
        posting = find_jobposting(page)
        job = parse_job(posting, link)
        if not job["url"] or not job["title"]:
            broken += 1
            continue
        if is_target_job(job):
            target.append(job)

    today = date.today()
    fresh = [job for job in target if is_fresh(job, today)]
    stale = [job for job in target if not is_fresh(job, today)]
    peviitor_jobs = [build_job(job) for job in fresh]

    print(f"Sursa: {API_URL}")
    print(f"Anunțuri în colecția WordPress: {len(listings)}")
    print(f"Joburi ale entității {COMPANY} (CIF {CIF}): {len(target)}")
    print(f"Pagini cu structură necunoscută: {broken}")
    print(f"Proaspete (<= {FRESH_DAYS} zile): {len(fresh)} | Mai vechi: {len(stale)}")

    if stale:
        print("\nJoburi mai vechi de 180 de zile (nu se încarcă):")
        for job in stale:
            print(f"  - {job['title']} | {job['locality']} | publicat {job['posted']}")

    print("\nJSON pentru peviitor:")
    print(json.dumps(peviitor_jobs, indent=2, ensure_ascii=False))

    if "--upload" in sys.argv:
        if peviitor_jobs:
            print("Uploading...")
            print(upload(peviitor_jobs))
        else:
            print("No valid jobs - nothing to upload.")
    else:
        print("DRY RUN - nothing was sent. Run with --upload to send the jobs.")


if __name__ == "__main__":
    main()
