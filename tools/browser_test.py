"""Optional Playwright smoke test for a local build or the deployed site."""
import sys
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exclusa.lab import verify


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
    page.locator("#samples button").first.click()
    settled()
    page.click('[data-mode="compare"]')
    page.wait_for_selector(".witness")
    assert page.inner_text(".witness code") == "a/config/a"
    assert "checked against Git" in page.inner_text("#proof")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#outcome .link")
    page.wait_for_selector(".patch")
    assert "**/config/*" in page.inner_text(".patch")
    assert page.locator(".target").count() == 5
    assert "Replay against" in page.inner_text("#proof")
    with page.expect_download() as saved:
        page.click("#download")
    record = json.loads(saved.value.path().read_text(encoding="utf-8"))
    assert "git version" in verify(record)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#labreset")
    page.wait_for_selector("#download")
    assert "a/config/a" in page.inner_text(".challenge")
    assert "Repaired" in page.inner_text(".challenge")
    page.click(".challenge summary")
    assert "config/*" in page.inner_text(".challenge pre")
    assert "checked against Git" in page.inner_text("#proof")
    page.click("#outcome .link")
    settled()
    assert page.input_value("#rules").startswith("**/config/*")
    page.click('[data-mode="compare"]')
    page.fill("#rightRules", page.input_value("#leftRules"))
    page.wait_for_function("document.querySelector('#outcome').textContent.includes('No difference')")
    assert not errors, errors
    print(width, "passed", url)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        engine = p.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        for size in (1440, 1024, 375):
            smoke(engine, sys.argv[1], size)
        engine.close()
