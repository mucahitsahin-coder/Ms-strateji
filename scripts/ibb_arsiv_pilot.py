"""52/A: bounded read-only inventory using the verified public website UI."""
import argparse
import csv
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from scripts.ibb_tarih_filtre import (
    SOURCES, diagnose, filter_window, midnight_ms, month_window, validate_result,
    run_with_retry, wait_search_response,
)

WINDOWS = ((2019, 6), (2026, 6))
OUTPUT = Path("pilot-rapor")
CAP = 1000
SOURCE_CODES = {"meclis-karar": "IBB-KARAR", "meclis-gundem": "IBB-GUNDEM"}


def same_query(q, original, field, bounds, page_no):
    """Accept only the same observed search with a new page number."""
    if q.get("page") != page_no:
        return False
    try:
        if filter_window(q.get("filter"), field) != bounds:
            return False
    except ValueError:
        return False
    # Highlight and facet-output settings may differ during pagination.
    # Do not accept unknown query constraints or any changed search/sort/page size.
    presentation = {"facets", "attributesToHighlight", "highlightPreTag", "highlightPostTag"}
    omit = {"page", "filter"} | presentation
    return {k: v for k, v in q.items() if k not in omit} == {
        k: v for k, v in original.items() if k not in omit
    }


class WindowCapacityError(ValueError):
    """Too many pages for a verified public UI window."""


class Window:
    def __init__(self, index, field, year, month, bounds, first_result, *, target=None, max_pages=49):
        self.index, self.field, self.year, self.month = index, field, year, month
        self.bounds = bounds
        first, after = target or month_window(year, month)
        self.target = midnight_ms(first), midnight_ms(after)
        self.total = first_result["totalHits"]
        self.pages = first_result["totalPages"]
        self.per_page = first_result["hitsPerPage"]
        self.next_page = 1
        self.ids = {}
        self.records = {}
        if self.total >= CAP or self.pages > max_pages:
            raise WindowCapacityError("Kapasite siniri: alt pencere ile kontrol gerekli")
        self.add(first_result)

    def add(self, result):
        if (result.get("totalHits"), result.get("totalPages"), result.get("hitsPerPage")) != (
            self.total, self.pages, self.per_page
        ):
            raise ValueError("Sayfalama sirasinda toplam veya sayfa boyutu degisti")
        hits = validate_result(result, self.index, self.field, self.bounds, self.next_page)
        new_ids = {str(h["id"]): h[self.field] for h in hits}
        if self.ids.keys() & new_ids.keys():
            raise ValueError("Sayfalar arasinda yinelenen belge ID")
        self.ids.update(new_ids)
        self.records.update({str(h['id']): h for h in hits})
        self.next_page += 1

    def target_records(self):
        self.finish()  # Never export a partially collected window.
        lo, hi = self.target
        return [self.records[key] for key, stamp in self.ids.items() if lo <= stamp < hi]

    def finish(self):
        if len(self.ids) != self.total or self.next_page != max(1, self.pages) + 1:
            raise ValueError("Tum sayfalar veya benzersiz belgeler tamamlanmadi")
        lo, hi = self.target
        in_month = sum(lo <= stamp < hi for stamp in self.ids.values())
        return {
            "kaynak": SOURCE_CODES[self.index], "ay": f"{self.year}-{self.month:02d}",
            "arayuz_toplami": self.total, "sayfa": self.pages,
            "benzersiz_belge": len(self.ids), "hedef_ay": in_month,
            "tampon_dislanan": self.total - in_month,
            "durum": "TAMAMLANDI" if in_month else "BOS_DOGRULANDI",
            "hata": "",
        }


def wait_visible_result(page, result):
    # Network response can arrive before the search component has painted the new page.
    # Confirm a public detail link from that response is actually visible.
    if not result["hits"]:
        return
    slug = result["hits"][0].get("slug")
    if not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError("Sonuc baglantisi dogrulanamadi")
    page.locator(f'a[href$="/{slug}"]:visible, a[href$="/{slug}/"]:visible').first.wait_for(
        timeout=15000
    )


def page_button(page, page_no):
    return page.locator("a:visible, button:visible").filter(
        has_text=re.compile(rf"^\s*{page_no}\s*$")
    )


def read_page(page, index, field, query, bounds, page_no):
    # Click the public pagination control; never replay the request/credentials.
    locator = page_button(page, page_no)
    expect(locator).to_have_count(1, timeout=15000)
    response = wait_search_response(
        page, index, lambda q: same_query(q, query, field, bounds, page_no),
        locator.click, f"Sayfa {page_no}",
    )
    results = [r for r in response.json()["results"] if r.get("indexUid") == index]
    if len(results) != 1:
        raise ValueError("Beklenen tek kaynak yaniti alinamadi")
    return results[0]


def navigate_page(page, index, field, query, bounds, page_no, window):
    """Reach a distant visible page by validated forward UI hops."""
    current = 1
    while current < page_no:
        reachable = next((n for n in range(page_no,current,-1)
                          if page_button(page,n).count()==1), None)
        if reachable is None:
            raise ValueError("Hedef sayfaya ilerleme kontrolu bulunamadi")
        result = read_page(page,index,field,query,bounds,reachable)
        if (result.get("totalHits"),result.get("totalPages"),result.get("hitsPerPage")) != (
                window.total,window.pages,window.per_page):
            raise ValueError("Ileri sayfalama toplami degisti")
        validate_result(result,index,field,bounds,reachable)
        wait_visible_result(page,result)
        current = reachable
    return result


def pilot(page, index, path, field, year, month, *, collect=False, target=None, max_pages=49):
    options = {"target": target} if target else {}
    query, result, bounds = diagnose(page, index, path, field, year, month, **options)
    window = Window(index, field, year, month, bounds, result, target=target, max_pages=max_pages)
    first_ids = dict(window.ids)
    # The UI was observed to drop the filter after a pagination click.
    # Reopen the ordinary public form for each target page, validate its
    # fresh first page, and click the target page directly with the filter set.
    for page_no in range(2, window.pages + 1):
        next_page = page.context.new_page()
        try:
            fresh_q, fresh_result, fresh_bounds = diagnose(next_page,index,path,field,year,month, **options)
            if (fresh_bounds != bounds or
                not same_query(fresh_q, query, field, bounds, 1) or
                (fresh_result["totalHits"],fresh_result["totalPages"],fresh_result["hitsPerPage"])
                != (window.total,window.pages,window.per_page) or
                {str(h["id"]):h[field] for h in fresh_result["hits"]} != first_ids):
                raise ValueError("Sayfalar arasinda ilk sayfa veya filtre degisti")
            wait_visible_result(next_page, fresh_result)
            result = navigate_page(next_page,index,field,fresh_q,bounds,page_no,window)
            window.add(result)
            print(f"SAYFA_OK: {index} {year}-{month:02d} {page_no}/{window.pages}", flush=True)
        finally:
            next_page.close()
    row = window.finish()
    return (row, window.target_records()) if collect else row


def run_window(browser, index, path, field, year, month):
    """Restart the entire window on a verified transient read failure."""
    return run_with_retry(browser, pilot, index, path, field, year, month)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", nargs=2, metavar=("KAYNAK", "YYYY-MM"),
                        help="Yalnızca belirtilen pilot penceresini teşhis et")
    args = parser.parse_args(argv)
    cases = [(index, year, month) for index in SOURCES for year, month in WINDOWS]
    if args.case:
        cases = [c for c in cases if (c[0], f"{c[1]}-{c[2]:02d}") == tuple(args.case)]
        if not cases:
            parser.error("Geçersiz pilot penceresi")
    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for index, year, month in cases:
            path, field = SOURCES[index]
            try:
                row = run_window(browser, index, path, field, year, month)
            except Exception as exc:
                row = {"kaynak": SOURCE_CODES[index], "ay": f"{year}-{month:02d}",
                       "arayuz_toplami": None, "sayfa": None, "benzersiz_belge": None,
                       "hedef_ay": None, "tampon_dislanan": None,
                       "durum": "KONTROL_GEREKIYOR",
                       "hata": f"{type(exc).__name__}: {str(exc).splitlines()[0]}"}
            rows.append(row)
            print("PILOT:", json.dumps(row, ensure_ascii=False), flush=True)
        browser.close()
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / "envanter.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    if any(r["durum"] == "KONTROL_GEREKIYOR" for r in rows):
        raise SystemExit("Pilot eksik; arşiv yazımı yapılmadı.")
    print("PILOT_TAMAMLANDI:", sum(r["hedef_ay"] for r in rows), "belge")


if __name__ == "__main__":
    main()
