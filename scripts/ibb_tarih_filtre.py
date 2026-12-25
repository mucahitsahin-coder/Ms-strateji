"""İBB meclis listelerini yalnızca halka açık arama üzerinden sınar."""
from playwright.sync_api import sync_playwright

BASE = "https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/"
SEARCH = "https://search.ibb.istanbul/multi-search"
SOURCES = {
    "meclis-karar": ("meclis-kararlari-ve-karar-ozetleri/", "tarih"),
    "meclis-gundem": ("meclis-gundemi-ve-komisyon-raporlari/", "baslama"),
}


def main():
    failed = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for index, (path, field) in SOURCES.items():
            page = browser.new_page(locale="tr-TR", timezone_id="Europe/Istanbul")
            try:
                diagnose(page, index, path, field)
            except Exception as exc:
                failed.append(index)
                print(f"::error::{index} {type(exc).__name__}: {str(exc).splitlines()[:2]}")
            finally:
                page.close()
        browser.close()
    if failed:
        raise SystemExit("Başarısız: " + ", ".join(failed))


def diagnose(page, index, path, field):
    def matches(response):
        return (response.url == SEARCH and response.request.method == "POST"
                and any(q.get("indexUid") == index and q.get("sort")
                        for q in response.request.post_data_json["queries"]))

    with page.expect_response(matches, timeout=60000) as pending:
        page.goto(BASE + path, wait_until="domcontentloaded", timeout=90000)
    response = pending.value
    result = next(r for r in response.json()["results"] if r["indexUid"] == index)
    print("::notice::", index, result["hits"][0][field])
    page.get_by_text("DETAY", exact=True).first.wait_for()
    panel = page.get_by_role("button", name="Filtreleri Göster", exact=True)
    if panel.is_visible():
        panel.click()
    toggle = page.get_by_role("button", name="Filtreleme için tarih aralığı seçin", exact=True)
    toggle.click(timeout=8000)
    page.wait_for_timeout(800)
    print("::notice::", index, toggle.evaluate("e=>e.parentElement.innerHTML.slice(0,2600)"))
    print("::notice::", index, page.get_by_text("15", exact=True).first.evaluate("e=>e.parentElement.outerHTML.slice(0,550)"))


if __name__ == "__main__":
    main()
