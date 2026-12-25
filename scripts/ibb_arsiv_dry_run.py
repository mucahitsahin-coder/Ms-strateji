"""52/B bounded archive preparation: no writes or Supabase credentials."""
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.ibb_arsiv_payload import payload
from scripts.ibb_arsiv_pilot import pilot
from scripts.ibb_tarih_filtre import SOURCES, run_with_retry

INDEX, YEAR, MONTH = "meclis-karar", 2019, 6
MAX_RECORDS = 5
OUTPUT = Path("arsiv-hazirlik")


def collect(page, index, path, field, year, month):
    return pilot(page, index, path, field, year, month, collect=True)


def prepare(rows, hits, index=INDEX, year=YEAR, month=MONTH):
    if rows["durum"] not in ("TAMAMLANDI", "BOS_DOGRULANDI"):
        raise ValueError("Pencere tamamlanmadı")
    if rows["hedef_ay"] != len(hits) or len(hits) > MAX_RECORDS:
        raise ValueError("Eksik kayıt veya pilot kayıt sınırı")
    records = [payload(index, h, year, month) for h in hits]
    ids = {(r["p_kaynak"], r["p_kimlik"]) for r in records}
    urls = {r["p_url"] for r in records}
    if len(ids) != len(records) or len(urls) != len(records):
        raise ValueError("Tekrarlanan kimlik veya adres")
    return records


def main():
    path, field = SOURCES[INDEX]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            row, hits = run_with_retry(browser, collect, INDEX, path, field, YEAR, MONTH)
        finally:
            browser.close()
    records = prepare(row, hits)
    if not records:
        raise SystemExit("Pilot aktarımı için belge bulunamadı")
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "rpc-payload.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    report = [{"source": r["p_kaynak"], "id": r["p_kimlik"], "url": r["p_url"],
               "date": r["p_tarih"], "sha256": hashlib.sha256(r["p_metin"].encode()).hexdigest()}
              for r in records]
    (OUTPUT / "rapor.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("52B_DRY_RUN_OK:", json.dumps(report, ensure_ascii=False), flush=True)
    print("VERITABANI_YAZIMI: 0", flush=True)


if __name__ == "__main__":
    main()
