"""Optional Playwright smoke test for a local build or the deployed site."""
import sys
from playwright.sync_api import sync_playwright


def smoke(browser, url, width):
    page = browser.new_page(viewport={"width": width, "height": 950})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    page.locator(".decision").first.wait_for(timeout=95000)
    assert page.locator(".decision").count() == 4
    assert "excluded folder" in page.locator("#detail").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#fix")
    page.wait_for_selector(".decision:first-child .kept")
    assert "1 changed" in page.locator("#summary").inner_text()
    for index in range(1, 5):
        page.locator("#samples button").nth(index).click()
        page.wait_for_selector(".decision")
        page.click("#fix")
        page.wait_for_selector(".decision")
        assert "0 changed" not in page.locator("#summary").inner_text()
        assert "All paths agree" in page.locator("#receipt").inner_text()
    page.fill("#rules", "*.tmp")
    page.fill("#paths", "one.tmp\ntwo.md")
    page.wait_for_selector(".decision:nth-child(2) .kept")
    assert page.locator(".ignored").count() == 1
    assert "Custom input" in page.locator("#receipt").inner_text()
    page.fill("#paths", "../bad")
    page.wait_for_function("document.querySelector('#detail').textContent.includes('relative paths')")
    page.fill("#paths", "")
    assert "between" in page.locator("#detail").inner_text()
    assert not errors, errors
    print(width, "passed", url)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        engine = p.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        for size in (1280, 375):
            smoke(engine, sys.argv[1], size)
        engine.close()
