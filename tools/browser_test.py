"""Optional Playwright smoke test for a local build or the deployed site."""
import sys
from playwright.sync_api import sync_playwright


def smoke(browser, url, width):
    page = browser.new_page(viewport={"width": width, "height": 820})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    page.locator(".decision").first.wait_for(timeout=15000)
    assert page.locator(".decision").count() == 4
    assert "excluded folder" in page.locator("#detail").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.wait_for_function("document.querySelector('#status').textContent.includes('running locally')", timeout=95000)

    def settled():
        page.wait_for_function("!document.querySelector('#map').hasAttribute('aria-busy')")

    def edit(text):
        page.click("#edit")
        page.fill("#paths", text)
        page.click("#apply")

    settled()
    page.click("#replay")
    page.wait_for_selector('[data-phase="2"]')
    assert "stops here" in page.inner_text("#detail")
    page.click("#replay")
    page.click("#fix")
    settled()
    assert page.locator(".decision").first.locator(".kept").count() == 1
    assert "1 changed" in page.inner_text("#summary")
    assert not page.locator(".gate").count()
    page.click("#fix")
    settled()
    assert page.locator(".gate").count() == 1
    page.locator(".decision").last.click()
    assert "README.md" in page.inner_text("#detail")
    for index in range(1, 5):
        page.locator("#samples button").nth(index).click()
        settled()
        page.click("#fix")
        settled()
        assert "0 changed" not in page.inner_text("#summary")
        assert "Matches Git" in page.inner_text("#receipt")
    page.fill("#rules", "*.tmp")
    edit("one.tmp\ntwo.md")
    page.locator('.decision[title="one.tmp"] .ignored').wait_for()
    page.locator('.decision[title="two.md"] .kept').wait_for()
    settled()
    assert page.locator(".ignored").count() == 1
    assert "Custom input" in page.inner_text("#receipt")
    edit("../bad")
    page.wait_for_function("document.querySelector('#loading').textContent.includes('relative paths')")
    edit("")
    assert "between" in page.inner_text("#loading")
    edit("\n".join("nested/sub/file" + str(i) for i in range(40)))
    settled()
    assert page.locator(".decision").count() == 40
    page.click("#reset")
    settled()
    assert not errors, errors
    print(width, "passed", url)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        engine = p.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        for size in (1440, 1024, 375):
            smoke(engine, sys.argv[1], size)
        engine.close()
