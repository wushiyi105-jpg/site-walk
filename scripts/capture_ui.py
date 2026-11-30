"""生成本地 UI 证据：真实启动 Web 后截取页面，不依赖 mock 截图。"""

from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "shots"
BASE = "http://127.0.0.1:8014"

PAGES = [
    ("landing-1440.png", "/", 1440, 1000, False),
    ("workbench-1440.png", "/app", 1440, 1200, True),
    ("workbench-1280.png", "/app", 1280, 1000, True),
    ("workbench-768.png", "/app", 768, 900, True),
    ("workbench-390.png", "/app", 390, 844, True),
    ("workbench-360.png", "/app", 360, 844, True),
    ("items-1440.png", "/app/items", 1440, 1000, True),
    ("area-b-1440.png", "/app/areas/area-b", 1440, 1000, True),
    ("item-sw003-1440.png", "/app/items/SW-003", 1440, 1400, True),
    ("item-sw006-1440.png", "/app/items/SW-006", 1440, 1200, True),
    ("item-sw003-390.png", "/app/items/SW-003", 390, 844, True),
    ("item-sw003-360.png", "/app/items/SW-003", 360, 844, True),
    ("new-item-1440.png", "/app/items/new?area=area-b", 1440, 1200, True),
    ("new-item-390.png", "/app/items/new?area=area-b", 390, 844, True),
    ("assistant-1440.png", "/app/assistant", 1440, 1000, True),
    ("settings-1440.png", "/app/settings", 1440, 900, True),
    ("settings-390.png", "/app/settings", 390, 844, True),
    ("report-1440.png", "/app/report", 1440, 1100, True),
    ("not-found-1440.png", "/app/items/SW-999", 1440, 900, False),
]


def _response_screenshot(page, html: str, path: Path) -> None:
    html = html.replace("<head>", f'<head><base href="{BASE}/">', 1)
    page.set_content(html, wait_until="networkidle")
    page.screenshot(path=str(path), full_page=True)


def _capture_errors(page) -> None:
    stale = httpx.post(
        f"{BASE}/app/items/SW-001/fix",
        data={"note": "用旧页面重复提交，不应覆盖。", "base_revision": "99"},
        files={
            "after_photo": ("after.jpg", (ROOT / "assets/sample-photos/sw-003-after.jpg").read_bytes(), "image/jpeg")
        },
        follow_redirects=False,
        timeout=10,
    )
    assert stale.status_code == 409, stale.status_code
    _response_screenshot(page, stale.text, OUT / "error-409-1440.png")

    invalid = httpx.post(
        f"{BASE}/app/items/new",
        data={
            "title": "短",
            "description": "太短",
            "owner": "",
            "category": "finish",
            "severity": "low",
            "location_id": "area-a",
        },
        follow_redirects=False,
        timeout=10,
    )
    assert invalid.status_code == 200, invalid.status_code
    _response_screenshot(page, invalid.text, OUT / "error-validation-1440.png")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        for name, path, width, height, full_page in PAGES:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.goto(f"{BASE}{path}", wait_until="networkidle")
            page.screenshot(path=str(OUT / name), full_page=full_page)
            page.close()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        _capture_errors(page)
        page.close()
        browser.close()
    print(f"wrote {len(PAGES) + 2} screenshots to {OUT}")


if __name__ == "__main__":
    main()
