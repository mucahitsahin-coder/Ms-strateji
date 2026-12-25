import os
import io
import hashlib
import time

from datetime import datetime, timezone
from urllib.parse import urlparse, quote

import requests
from pypdf import PdfReader


# ========================================
# MS STRATEJI
# PDF ARSIV VE OKUMA MERKEZI
# ========================================

SUPABASE_URL = os.getenv(
    "SUPABASE_URL", ""
).strip().rstrip("/")

SUPABASE_KEY = os.getenv(
    "SUPABASE_SECRET_KEY", ""
).strip()

BUCKET = "pdf-archive"

LIMIT = 2

MAX_BYTES = 50 * 1024 * 1024

MAX_RETRY = 3

ALLOWED_HOSTS = {
    "uploads.ibb.istanbul",
    "webapi.ibb.istanbul",
    "www.ibb.istanbul",
    "ibb.istanbul",
    "iett.istanbul",
    "www.iett.istanbul",
    "cdn.iski.istanbul",
    "iski.istanbul",
    "www.iski.istanbul",
    "sayistay.gov.tr",
    "www.sayistay.gov.tr"
}


# ========================================
# BAGLANTI KONTROLLERI
# ========================================

if not SUPABASE_URL:
    raise SystemExit(
        "HATA: SUPABASE_URL bulunamadi."
    )

parsed_supabase = urlparse(SUPABASE_URL)

if (
    parsed_supabase.scheme != "https"
    or not parsed_supabase.hostname
    or not parsed_supabase.hostname.endswith(".supabase.co")
    or parsed_supabase.username
    or parsed_supabase.password
    or parsed_supabase.port not in (None, 443)
    or parsed_supabase.path
    or parsed_supabase.query
    or parsed_supabase.fragment
):
    raise SystemExit(
        "HATA: SUPABASE_URL gecersiz."
    )

if not SUPABASE_KEY.startswith("sb_secret_"):
    raise SystemExit(
        "HATA: SUPABASE_SECRET_KEY eksik veya gecersiz."
    )


HEADERS = {
    "apikey": SUPABASE_KEY,
    "Content-Type": "application/json"
}

TABLE_URL = (
    f"{SUPABASE_URL}/rest/v1/pdf_archive"
)

STORAGE_URL = (
    f"{SUPABASE_URL}/storage/v1/object"
)


# ========================================
# YARDIMCI FONKSIYONLAR
# ========================================

def now():
    return datetime.now(
        timezone.utc
    ).isoformat()


def check_response(response, operation):

    if not 200 <= response.status_code < 300:

        raise RuntimeError(
            f"{operation}: HTTP {response.status_code}"
        )


def update_record(record_id, data):

    response = requests.patch(
        TABLE_URL,
        headers={
            **HEADERS,
            "Prefer": "return=representation"
        },
        params={
            "id": f"eq.{record_id}",
            "select": "id"
        },
        json=data,
        timeout=45,
        allow_redirects=False
    )

    check_response(
        response,
        "Veritabani guncelleme"
    )

    if len(response.json()) != 1:

        raise RuntimeError(
            "Kayit guncellenemedi."
        )


# ========================================
# PDF KUYRUGUNU OKU
# ========================================

def get_pending():

    response = requests.get(
        TABLE_URL,
        headers=HEADERS,
        params={
            "select": (
                "id,document_id,source_code,"
                "pdf_url,retry_count,status"
            ),
            "status": "in.(pending,failed)",
            "retry_count": f"lt.{MAX_RETRY}",
            "order": "retry_count.asc,created_at.asc,id.asc",
            "limit": LIMIT
        },
        timeout=45,
        allow_redirects=False
    )

    check_response(
        response,
        "PDF kuyrugu okuma"
    )

    return response.json()


# ========================================
# PDF DOSYASINI INDIR
# ========================================

def download_pdf(url):

    parsed = urlparse(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):

        raise ValueError(
            "Izin verilmeyen PDF adresi."
        )

    for attempt in range(1, 3):

        try:

            with requests.get(
                url,
                headers={
                    "User-Agent":
                        "MS-STRATEJI-Arsiv/1.0",
                    "Accept": "application/pdf"
                },
                stream=True,
                timeout=(20, 90),
                allow_redirects=False
            ) as response:

                if response.status_code != 200:

                    raise RuntimeError(
                        f"PDF indirme HTTP "
                        f"{response.status_code}"
                    )

                data = bytearray()

                for chunk in response.iter_content(
                    chunk_size=65536
                ):

                    if chunk:
                        data.extend(chunk)

                    if len(data) > MAX_BYTES:

                        raise ValueError(
                            "PDF 50 MB sinirini asti."
                        )

                if not data.startswith(b"%PDF-"):

                    raise ValueError(
                        "Indirilen dosya PDF degil."
                    )

                return bytes(data)

        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError
        ):

            if attempt == 2:
                raise

            print(
                "Baglanti tekrar deneniyor."
            )

            time.sleep(5)


# ========================================
# SUPABASE STORAGE YUKLEME
# ========================================

def upload_pdf(path, data):

    encoded_path = quote(
        path,
        safe="/"
    )

    response = requests.post(
        f"{STORAGE_URL}/{BUCKET}/{encoded_path}",
        headers={
            "apikey": SUPABASE_KEY,
            "Content-Type": "application/pdf",
            "x-upsert": "true"
        },
        data=data,
        timeout=180,
        allow_redirects=False
    )

    check_response(
        response,
        "Storage yukleme"
    )


# ========================================
# PDF METIN OKUMA MOTORU
# ========================================

def extract_pdf(data):

    reader = PdfReader(
        io.BytesIO(data),
        strict=False
    )

    if reader.is_encrypted:

        if not reader.decrypt(""):

            raise ValueError(
                "Parola korumali PDF."
            )

    pages = []

    total_pages = len(reader.pages)

    if total_pages == 0:

        raise ValueError(
            "PDF sayfasi bulunamadi."
        )

    print(
        f"Toplam sayfa: {total_pages}"
    )

    for number, page in enumerate(
        reader.pages, 1
    ):

        try:

            text = page.extract_text() or ""

            text = text.replace(
                "\x00", ""
            ).strip()

            pages.append({
                "page": number,
                "text": text,
                "characters": len(text),
                "ocr_required": len(text) < 30
            })

        except Exception:

            pages.append({
                "page": number,
                "text": "",
                "characters": 0,
                "ocr_required": True
            })

    full_text = "\n\n".join(
        f"SAYFA {page['page']}\n{page['text']}"
        for page in pages
    )

    ocr_pages = sum(
        1 for page in pages
        if page["ocr_required"]
    )

    return (
        pages,
        full_text,
        ocr_pages
    )


# ========================================
# BELGE ISLEME MERKEZI
# ========================================

def process_document(record):

    record_id = record["id"]

    stage = "baslangic"

    try:

        print(
            "Belge isleme basladi:",
            record_id
        )

        update_record(
            record_id,
            {
                "status": "processing",
                "error_message": None
            }
        )

        stage = "PDF indirme"

        data = download_pdf(
            record["pdf_url"]
        )

        print(
            "Indirilen boyut:",
            len(data),
            "bayt"
        )

        stage = "SHA256"

        sha256 = hashlib.sha256(
            data
        ).hexdigest()

        file_name = urlparse(
            record["pdf_url"]
        ).path.split("/")[-1]

        source_code = record["source_code"]

        if source_code not in {
            "IBB-GUNDEM",
            "IBB-KARAR",
            "IETT-RAPOR",
            "ISKI-RAPOR",
            "SAYISTAY",
            "DENETIM-KOMISYONU",
            "FAALIYET-RAPORLARI",
            "ISTIRAK-RAPORLARI"
        }:

            raise ValueError(
                "Taninmayan kaynak kodu."
            )

        path = (
            f"{source_code}/{sha256}.pdf"
        )

        stage = "Storage"

        upload_pdf(
            path,
            data
        )

        print(
            "PDF depolama basarili."
        )

        stage = "Indirme kaydi"

        update_record(
            record_id,
            {
                "file_name": file_name,
                "storage_path": path,
                "sha256": sha256,
                "byte_count": len(data),
                "downloaded_at": now(),
                "status": "downloaded"
            }
        )

        stage = "PDF okuma"

        pages, text, ocr_pages = extract_pdf(
            data
        )

        status = (
            "ocr_required"
            if ocr_pages > 0
            else "extracted"
        )

        stage = "Metin kaydi"

        update_record(
            record_id,
            {
                "page_count": len(pages),
                "content_text": text,
                "page_contents": pages,
                "status": status,
                "extracted_at": now(),
                "error_message": None
            }
        )

        print(
            "BELGE BASARILI"
        )

        print(
            "Sayfa:", len(pages)
        )

        print(
            "Karakter:", len(text)
        )

        print(
            "OCR ihtiyaci:", ocr_pages
        )

        print(
            "Durum:", status
        )

        return {
            "success": True,
            "status": status,
            "pages": len(pages),
            "characters": len(text),
            "bytes": len(data),
            "ocr_pages": ocr_pages
        }

    except Exception as error:

        message = (
            f"{stage} | "
            f"{type(error).__name__}"
        )

        if isinstance(
            error,
            RuntimeError
        ):

            message += (
                " | " + str(error)[:150]
            )

        print(
            "HATA:", message
        )

        try:

            update_record(
                record_id,
                {
                    "status": "failed",
                    "retry_count": (
                        record.get(
                            "retry_count", 0
                        ) + 1
                    ),
                    "error_message": message
                }
            )

        except Exception:

            print(
                "Hata kaydi veritabanina yazilamadi."
            )

        return {
            "success": False,
            "status": "failed",
            "error": message
        }


# ========================================
# ANA YONETIM MERKEZI
# ========================================

def main():

    print("=" * 50)
    print("MS STRATEJI")
    print("PDF ARSIV VE OKUMA MERKEZI")
    print("=" * 50)

    print(
        "Supabase ayarlari bulundu."
    )

    records = get_pending()

    print(
        "Veritabani baglantisi basarili."
    )

    print(
        "Islenecek PDF:",
        len(records)
    )

    success = 0
    failed = 0
    total_pages = 0
    total_characters = 0
    total_bytes = 0
    total_ocr = 0

    details = []

    for record in records:

        result = process_document(
            record
        )

        if result["success"]:

            success += 1

            total_pages += result["pages"]

            total_characters += result[
                "characters"
            ]

            total_bytes += result["bytes"]

            total_ocr += result["ocr_pages"]

            details.append(
                f"- {record['source_code']} | "
                f"{result['status']} | "
                f"{result['pages']} sayfa"
            )

        else:

            failed += 1

            details.append(
                f"- {record['source_code']} | "
                f"HATA: {result['error']}"
            )

    summary = (
        "# MS STRATEJI PDF Arsiv Raporu\n\n"
        f"- Islenen PDF: {len(records)}\n"
        f"- Basarili: {success}\n"
        f"- Hatali: {failed}\n"
        f"- Toplam sayfa: {total_pages}\n"
        f"- Toplam karakter: {total_characters}\n"
        f"- Toplam boyut: "
        f"{total_bytes / 1048576:.2f} MB\n"
        f"- OCR gereken sayfa: {total_ocr}\n\n"
        "## Belge sonuclari\n\n"
        + "\n".join(details)
        + "\n"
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
