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
    from playwright.sync_api import expect
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.wait_for_timeout(500)
    print("::notice::", index, repr(toggle.evaluate("e=>e.parentElement.innerHTML.slice(350,3000)")))
    print("::notice::", index, repr(page.locator("body").inner_text()[:800]))
    check_month(page, response.request, index, field, 2019, 6)
    check_month(page, response.request, index, field, 2026, 6)


def check_month(page, request, index, field, year, month):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    zone = ZoneInfo("Europe/Istanbul")
    start = int(datetime(year, month, 1, tzinfo=zone).timestamp() * 1000)
    end = int(datetime(year + month // 12, month % 12 + 1, 1, tzinfo=zone).timestamp() * 1000)
    query = next(q.copy() for q in request.post_data_json["queries"] if q["indexUid"] == index)
    query["filter"] = f"{field} >= {start} AND {field} < {end}"
    reply = page.request.fetch(request, data={"queries": [query]}, max_redirects=0)
    if not reply.ok:
        raise RuntimeError(f"{year}-{month}: HTTP {reply.status} {reply.json().get('code')}")
    result = reply.json()["results"][0]
    hits = result["hits"]
    if result["indexUid"] != index or not hits or not all(start <= h[field] < end for h in hits):
        raise ValueError(f"{year}-{month}: geçersiz sonuç, {len(hits)} kayıt")
    print(f"::notice::{index} {year}-{month}: {result['totalHits']} kayıt, {len(hits)} tarih doğrulandı")


if __name__ == "__main__":
    main()
