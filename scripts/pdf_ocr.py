import os
import re
import hashlib
import tempfile
import subprocess
from pathlib import Path
from urllib.parse import quote

import requests


# ===================================
# MS STRATEJI OCR MERKEZI
# ===================================

URL = os.environ["SUPABASE_URL"].strip().rstrip("/")
KEY = os.environ["SUPABASE_SECRET_KEY"].strip()

if not re.fullmatch(
    r"https://[a-z0-9]+\.supabase\.co",
    URL
):
    raise SystemExit("Supabase adresi gecersiz")

if not KEY.startswith("sb_secret_"):
    raise SystemExit("Supabase anahtari gecersiz")

HEADERS = {
    "apikey": KEY
}

LIMIT = int(os.getenv("OCR_PAGE_LIMIT", "3"))
SOURCE = os.getenv("OCR_SOURCE", "ALL")
if SOURCE not in ("ALL", "IBB-GUNDEM", "IETT-RAPOR", "ISKI-RAPOR", "ISKI-SP-RAPOR", "SAYISTAY-RAPOR"):
    raise SystemExit("OCR kaynagi gecersiz")

if not 1 <= LIMIT <= 100:
    raise SystemExit("Sayfa siniri gecersiz")

BUCKET = "pdf-archive"

REST = f"{URL}/rest/v1"

STORAGE = f"{URL}/storage/v1/object/authenticated"

MAX_SIZE = 50 * 1024 * 1024


def check(response, stage):

    if not 200 <= response.status_code < 300:

        raise RuntimeError(
            f"{stage} HTTP {response.status_code}"
        )


def expected_pages(record):
    pages = record["page_contents"] or []
    expected = {page["page"] for page in pages if page.get("ocr_required", False)}
    return expected or set(range(1, record["page_count"] + 1))


def get_pdf():
    # A finished OCR document must not block later documents.
    offset = 0
    while True:
        params = {
            "select": "id,storage_path,sha256,page_count,file_name,page_contents,source_code",
            "status": "eq.ocr_required",
            "order": "created_at.asc,id.asc",
            "limit": 1,
            "offset": offset
        }
        if SOURCE != "ALL":
            params["source_code"] = "eq." + SOURCE
        response = requests.get(
            f"{REST}/pdf_archive",
            headers=HEADERS,
            params=params,
            timeout=60,
            allow_redirects=False
        )
        check(response, "PDF listesi")
        records = response.json()
        if not records:
            return None
        record = records[0]
        expected = expected_pages(record)
        completed = get_completed_pages(record)
        if expected - completed:
            return record, expected, completed
        offset += 1


def get_completed_pages(record):

    response = requests.get(
        f"{REST}/pdf_ocr_pages",
        headers=HEADERS,
        params={
            "select": "page_number",
            "pdf_id": f"eq.{record['id']}",
            "pdf_sha256": f"eq.{record['sha256']}",
            "limit": 1000
        },
        timeout=45,
        allow_redirects=False
    )

    check(response, "OCR kayitlari")

    return {
        row["page_number"]
        for row in response.json()
    }


def download_pdf(record, destination):

    path = record["storage_path"]

    if not re.fullmatch(
        r"[A-Z0-9_-]+/[a-f0-9]{64}\.pdf",
        path
    ):
        raise ValueError("Dosya yolu gecersiz")

    encoded = quote(path, safe="/")

    address = (
        f"{STORAGE}/{BUCKET}/{encoded}"
    )

    with requests.get(
        address,
        headers=HEADERS,
        stream=True,
        timeout=(20, 120),
        allow_redirects=False
    ) as response:

        check(response, "Storage indirme")

        size = 0

        digest = hashlib.sha256()

        with open(destination, "wb") as file:

            for chunk in response.iter_content(
                chunk_size=65536
            ):

                if not chunk:
                    continue

                size += len(chunk)

                if size > MAX_SIZE:
                    raise ValueError(
                        "Dosya boyutu siniri"
                    )

                file.write(chunk)

                digest.update(chunk)

    if digest.hexdigest() != record["sha256"]:

        raise ValueError(
            "PDF butunluk kontrolu basarisiz"
        )

    print("PDF dogrulandi")


def read_page(pdf_path, page_number, folder):

    output = folder / "ocr_page"

    subprocess.run(
        [
            "pdftoppm",
            "-f", str(page_number),
            "-l", str(page_number),
            "-r", "300",
            "-scale-to", "3500",
            "-gray",
            "-png",
            "-singlefile",
            str(pdf_path),
            str(output)
        ],
        check=True,
        timeout=120,
        capture_output=True
    )

    image = folder / "ocr_page.png"

    if not image.exists():
        raise RuntimeError(
            "Sayfa goruntusu olusturulamadi"
        )

    result = subprocess.run(
        [
            "tesseract",
            str(image),
            "stdout",
            "-l", "tur+eng",
            "--psm", "3"
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=180
    )

    image.unlink(missing_ok=True)

    return result.stdout.replace(
        "\x00", ""
    ).strip()


def save_page(record, number, text):

    status = (
        "completed"
        if len(text) >= 30
        else "review_required"
    )

    response = requests.post(
        f"{REST}/pdf_ocr_pages",
        headers={
            **HEADERS,
            "Content-Type": "application/json",
            "Prefer": (
                "resolution=ignore-duplicates,"
                "return=minimal"
            )
        },
        params={
            "on_conflict":
                "pdf_id,pdf_sha256,page_number"
        },
        json={
            "pdf_id": record["id"],
            "pdf_sha256": record["sha256"],
            "page_number": number,
            "content_text": text,
            "character_count": len(text),
            "language": "tur+eng",
            "status": status
        },
        timeout=60,
        allow_redirects=False
    )

    check(response, "OCR kaydetme")

    return status


def main():

    print("MS STRATEJI OCR MERKEZI")

    selection = get_pdf()

    if not selection:
        print("OCR bekleyen PDF bulunamadi")
        return

    record, expected, completed = selection
    print("Kaynak:", record["source_code"])
    remaining = sorted(
        expected - completed
    )

    selected = remaining[:LIMIT]

    print("Toplam sayfa:", record["page_count"])
    print("OCR gerekli:", len(expected))
    print("Daha once kaydedilen:", len(completed))
    print("Bu calismada:", len(selected))

    success = 0
    failed = 0
    review = 0
    characters = 0

    if selected:

        with tempfile.TemporaryDirectory() as tmp:

            folder = Path(tmp)

            pdf_path = folder / "document.pdf"

            download_pdf(
                record,
                pdf_path
            )

            for number in selected:

                try:

                    print(
                        "Okunan sayfa:",
                        number,
                        flush=True
                    )

                    text = read_page(
                        pdf_path,
                        number,
                        folder
                    )

                    status = save_page(
                        record,
                        number,
                        text
                    )

                    if status == "review_required":
                        review += 1
                    else:
                        success += 1

                    characters += len(text)

                    print(
                        f"Sayfa {number}: "
                        f"{len(text)} karakter "
                        f"| {status}"
                    )

                except Exception as error:

                    failed += 1

                    print(
                        f"Sayfa {number} HATA: "
                        f"{type(error).__name__}"
                    )

    summary = (
        "# MS STRATEJI OCR RAPORU\n\n"
        f"- Toplam sayfa: {record['page_count']}\n"
        f"- OCR gerekli: {len(expected)}\n"
        f"- Basarili: {success}\n"
        f"- Inceleme gerekli: {review}\n"
        f"- Hatali: {failed}\n"
        f"- Okunan karakter: {characters}\n"
        f"- Kalan: {len(remaining)-success-review}\n"
    )

    print(summary)

    summary_path = os.getenv(
        "GITHUB_STEP_SUMMARY"
    )

    if summary_path:

        with open(
            summary_path,
            "a",
            encoding="utf-8"
        ) as file:

            file.write(summary)

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
