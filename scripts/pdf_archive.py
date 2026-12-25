
import os
import io
import hashlib
from datetime import datetime, timezone
from urllib.parse import urlparse, quote

import requests
from pypdf import PdfReader

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

BUCKET = "pdf-archive"
LIMIT = 2
MAX_BYTES = 50 * 1024 * 1024

ALLOWED_HOSTS = {
    "uploads.ibb.istanbul",
    "webapi.ibb.istanbul",
}

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
}

TABLE_URL = f"{SUPABASE_URL}/rest/v1/pdf_archive"


def now():
    return datetime.now(timezone.utc).isoformat()


def update_record(record_id, data):
    response = requests.patch(
        TABLE_URL,
        headers=HEADERS,
        params={"id": f"eq.{record_id}"},
        json=data,
        timeout=30,
    )
    response.raise_for_status()


def get_pending():
    response = requests.get(
        TABLE_URL,
        headers=HEADERS,
        params={
            "select": "*",
            "status": "eq.pending",
            "order": "created_at.asc",
            "limit": LIMIT,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def download_pdf(url):
    parsed = urlparse(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Gecersiz PDF kaynak adresi")

    with requests.get(
        url,
        headers={
            "User-Agent": "MS-STRATEJI-Arsiv/1.0",
            "Accept": "application/pdf",
        },
        stream=True,
        timeout=(15, 60),
        allow_redirects=False,
    ) as response:

        if response.status_code != 200:
            raise RuntimeError(
                f"PDF HTTP {response.status_code}"
            )

        data = bytearray()

        for chunk in response.iter_content(65536):
            data.extend(chunk)

            if len(data) > MAX_BYTES:
                raise ValueError("PDF 50 MB sinirini asti")

    if not data.startswith(b"%PDF-"):
        raise ValueError("Dosya gecerli PDF degil")

    return bytes(data)


def upload_pdf(path, data):
    encoded_path = quote(path, safe="/")

    response = requests.post(
        f"{SUPABASE_URL}/storage/v1/object/"
        f"{BUCKET}/{encoded_path}",
        headers={
            **HEADERS,
            "Content-Type": "application/pdf",
            "x-upsert": "true",
        },
        data=data,
        timeout=120,
    )
    response.raise_for_status()


def extract_pdf(data):
    reader = PdfReader(io.BytesIO(data))

    pages = []

    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""

        pages.append({
            "page": number,
            "text": text,
        })

    full_text = "\n\n".join(
        f"SAYFA {p['page']}\n{p['text']}"
        for p in pages
    )

    ocr_required = any(
        len(p["text"].strip()) < 30
        for p in pages
    )

    return pages, full_text, ocr_required


def process_document(record):
    record_id = record["id"]

    update_record(record_id, {
        "status": "processing",
        "error_message": None,
    })

    try:
        data = download_pdf(record["pdf_url"])

        sha256 = hashlib.sha256(data).hexdigest()

        file_name = (
            urlparse(record["pdf_url"])
            .path.split("/")[-1]
        )

        path = (
            f"{record['source_code']}/"
            f"{sha256}.pdf"
        )

        upload_pdf(path, data)

        update_record(record_id, {
            "file_name": file_name,
            "storage_path": path,
            "sha256": sha256,
            "byte_count": len(data),
            "downloaded_at": now(),
            "status": "downloaded",
        })

        pages, text, ocr_required = extract_pdf(data)

        status = (
            "ocr_required"
            if ocr_required
            else "extracted"
        )

        update_record(record_id, {
            "page_count": len(pages),
            "content_text": text,
            "page_contents": pages,
            "status": status,
            "extracted_at": now(),
        })

        print(
            f"{record['source_code']} | "
            f"{file_name} | "
            f"{len(pages)} sayfa | "
            f"{len(text)} karakter | "
            f"{status}"
        )

        return True

    except Exception as error:
        update_record(record_id, {
            "status": "failed",
            "retry_count": (
                record.get("retry_count", 0) + 1
            ),
            "error_message": str(error)[:2000],
        })

        print(
            f"HATA | {record_id} | "
            f"{type(error).__name__}"
        )

        return False


def main():
    records = get_pending()

    print("MS STRATEJI PDF ARSIV MOTORU")
    print(f"Islenecek PDF: {len(records)}")

    success = 0
    failed = 0

    for record in records:
        if process_document(record):
            success += 1
        else:
            failed += 1

    summary = (
        "# MS STRATEJI PDF Arsiv Raporu\n\n"
        f"- Islenen PDF: {len(records)}\n"
        f"- Basarili: {success}\n"
        f"- Hatali: {failed}\n"
    )

    print(summary)

    summary_path = os.getenv("GITHUB_STEP_SUMMARY")

    if summary_path:
        with open(
            summary_path, "a", encoding="utf-8"
        ) as file:
            file.write(summary)

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
