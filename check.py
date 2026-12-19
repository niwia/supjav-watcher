#!/usr/bin/env python3
"""
Lightweight category page watcher -> seen.json + latest.json.

Supports reading either:
  - A saved HTML file:  python3 check.py --html-file page.html
  - An unblocked URL:   python3 check.py --url https://example.com/category

Never attempts to bypass Cloudflare or anti-bot challenges; leaves state files
untouched on HTTP errors, block pages, or when no new posts appear.
"""

import argparse
import datetime
import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

SCRIPT_DIR = Path(__file__).resolve().parent
SEEN_FILE = SCRIPT_DIR / "seen.json"
LATEST_FILE = SCRIPT_DIR / "latest.json"
MAX_SEEN = 500
REQUEST_TIMEOUT = 20

BLOCK_MARKERS = (
    "Attention Required! | Cloudflare",
    "Just a moment...",
    "cf-challenge",
)


def is_blocked_html(html: str) -> bool:
    return any(marker in html for marker in BLOCK_MARKERS)


def fetch_html(url: str) -> str:
    resp = requests.get(
        url,
        timeout=REQUEST_TIMEOUT,
        headers={"User-Agent": "LightweightWatcher/1.0"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code} fetching {url}")
    if is_blocked_html(resp.text):
        raise RuntimeError("Response appears to be a Cloudflare/anti-bot page.")
    return resp.text


def extract_posts(html: str, base_url: str | None = None) -> list[dict]:
    """
    Extract post links ({title, url}) from a listing HTML page.
    Checks common WordPress article/heading selectors first, then falls back
    to unique content anchors. Adjust selectors once you inspect a saved page.
    """
    soup = BeautifulSoup(html, "html.parser")
    selectors = [
        ".posts .post .con h3 a[href]",
        ".con h3 a[href]",
        "article h2 a[href]",
        "article h3 a[href]",
        ".post-title a[href]",
        ".entry-title a[href]",
        "h2 a[href]",
        "h3 a[href]",
    ]

    anchors = []
    for sel in selectors:
        found = soup.select(sel)
        if found:
            anchors = found
            break

    items = []
    seen_urls = set()
    for a in anchors:
        href = (a.get("href") or "").strip()
        title = (a.get("title") or a.get_text(" ", strip=True)).strip()
        if not href or not title:
            continue

        if base_url:
            href = urljoin(base_url, href)

        parsed = urlparse(href)
        if parsed.scheme not in ("http", "https"):
            continue

        canonical = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        if canonical in seen_urls:
            continue
        seen_urls.add(canonical)
        items.append({"title": title, "url": canonical})

    return items


def load_json(path: Path, default):
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def run_check(html_file: Path | None, url: str | None) -> int:
    if html_file:
        html = html_file.read_text(encoding="utf-8")
        if is_blocked_html(html):
            print("ABORT: Saved HTML is a Cloudflare/anti-bot page.", file=sys.stderr)
            return 1
    elif url:
        try:
            html = fetch_html(url)
        except Exception as e:
            print(f"ABORT: {e}", file=sys.stderr)
            return 1
    else:
        print("ERROR: Provide either --html-file or --url.", file=sys.stderr)
        return 2

    posts = extract_posts(html, base_url=url)
    if not posts:
        print("ABORT: No posts extracted (adjust selectors in extract_posts).", file=sys.stderr)
        return 1

    seen_data = load_json(SEEN_FILE, None)
    if seen_data is None:
        seen_urls = [p["url"] for p in posts][:MAX_SEEN]
        save_json(SEEN_FILE, seen_urls)
        save_json(
            LATEST_FILE,
            {
                "initialized": True,
                "version": 1,
                "updated_at": utc_now_iso(),
                "new_items": posts[:1],
            },
        )
        print(f"Seeded seen.json with {len(seen_urls)} entries; wrote initial latest.json.")
        return 0

    seen_list = list(seen_data) if isinstance(seen_data, list) else []
    seen_set = set(seen_list)
    new_items = [p for p in posts if p["url"] not in seen_set]

    if not new_items:
        print("No new posts. State files untouched.")
        return 0

    updated_seen = ([p["url"] for p in new_items] + seen_list)[:MAX_SEEN]
    latest_prev = load_json(LATEST_FILE, {"version": 0})
    next_version = int(latest_prev.get("version", 0)) + 1

    save_json(SEEN_FILE, updated_seen)
    save_json(
        LATEST_FILE,
        {
            "initialized": True,
            "version": next_version,
            "updated_at": utc_now_iso(),
            "new_items": new_items,
        },
    )
    print(f"Updated latest.json to version {next_version} with {len(new_items)} new item(s).")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Watch a listing page into seen.json + latest.json")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--html-file", type=Path, help="Path to a locally saved HTML page")
    group.add_argument("--url", type=str, help="Unblocked HTTP/HTTPS URL to fetch")
    args = parser.parse_args()
    sys.exit(run_check(args.html_file, args.url))


if __name__ == "__main__":
    main()
