#!/usr/bin/env python3
"""
Fetch https://supjav.com/category/uncensored-jav with a real browser (camoufox),
save the rendered HTML, then run check.py against it.

Aborts cleanly (leaves seen.json / latest.json untouched) on a Cloudflare
challenge or when the post selector is missing.
"""

import asyncio
import subprocess
import sys
import tempfile
from pathlib import Path

from camoufox import AsyncCamoufox

SCRIPT_DIR = Path(__file__).resolve().parent
CHECK_PY = SCRIPT_DIR / "check.py"
TARGET_URL = "https://supjav.com/category/uncensored-jav"
POST_SELECTOR = ".posts .post .con h3 a[href]"


async def fetch_html() -> str:
    async with AsyncCamoufox(headless=True) as browser:
        page = await browser.new_page()
        await page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)
        # Give the page a moment to hydrate the post list.
        await page.wait_for_timeout(3000)
        # Fail fast if the expected post anchors never show up.
        count = await page.locator(POST_SELECTOR).count()
        if count == 0:
            raise RuntimeError(f"Selector {POST_SELECTOR!r} matched 0 elements (page may be blocked or changed).")
        return await page.content()


def main() -> int:
    try:
        html = asyncio.run(fetch_html())
    except Exception as e:
        print(f"ABORT: {e}", file=sys.stderr)
        return 1

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, dir=SCRIPT_DIR, encoding="utf-8") as f:
        f.write(html)
        page_file = Path(f.name)

    try:
        result = subprocess.run(
            ["python3", str(CHECK_PY), "--html-file", str(page_file)],
            # Run check.py under the system interpreter so it uses its own
            # requests/bs4; camoufox's venv may not have them.
        )
        return result.returncode
    finally:
        page_file.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
