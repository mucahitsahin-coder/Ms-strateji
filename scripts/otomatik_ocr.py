import os
import re
import hashlib
import subprocess
import tempfile

from pathlib import Path
from urllib.parse import quote

import requests


# =====================================
# MS STRATEJI
# OTOMATIK OCR MERKEZI
# =====================================

base = os.environ[
    "SUPABASE_URL"
].strip().rstrip("/")

key = os.environ[
    "SUPABASE_SECRET_KEY"
].strip()

LIMIT = 10

if not key or not re.fullmatch(
    r"https://[a-z0-9-]+\.supabase\.co",
    base
):
    raise ValueError(
        "Supabase ayarlarini kontrol et"
    )


# =====================================
# SUPABASE BAGLANTISI
# =====================================

def api(path, params=None, data=None):

    headers = {
        "apikey": key
    }

    if data is not None:

        headers["Prefer"] = (
            "resolution=ignore-duplicates,"
            "return=minimal"
        )

    response = requests.request(

        "GET" if data is None else "POST",

        base + path,

        headers=headers,

        params=params,

        json=data,

        timeout=120,

        allow_redirects=False
    )

    if not 200 <= response.status_code < 300:

        raise RuntimeError(
            f"Supabase HTTP {response.status_code}"
        )

    return response


def get(table, **params):

    return api(
        "/rest/v1/" + table,
        params
    ).json()


# =====================================
# EKSIK SAYFALARI BUL
# =====================================

def missing(doc):

    pages = doc["page_contents"] or []

    wanted = {

        int(p["page"])

        for p in pages

        if p.get("ocr_required")
    }

    valid = set(
        range(1, doc["page_count"] + 1)
    )

    if not wanted <= valid:

        raise ValueError(
            "Sayfa numarasi gecersiz"
        )

    done = set()

    offset = 0

    while True:

        rows = get(

            "pdf_ocr_pages",

            select="page_number",

            pdf_id="eq." + doc["id"],

            pdf_sha256="eq." + doc["sha256"],

            order="page_number.asc",

            limit=500,

            offset=offset
        )

        done.update(
            p["page_number"] for p in rows
        )

        if len(rows) < 500:
            break

        offset += len(rows)

    return sorted(
        (wanted or valid) - done
    )


# =====================================
# SAYFA OKUMA
# =====================================

def read_page(pdf, n):

    prefix = pdf.parent / "page"

    subprocess.run(

        [
            "pdftoppm",
            "-f", str(n),
            "-l", str(n),
            "-singlefile",
            "-scale-to", "3500",
            "-gray",
            "-png",
            str(pdf),
            str(prefix)
        ],

        check=True,

        timeout=90
    )

    image = prefix.with_suffix(".png")

    result = subprocess.run(

        [
            "tesseract",
            str(image),
            "stdout",
            "-l", "tur+eng",
            "--psm", "3"
        ],

        check=True,

        stdout=subprocess.PIPE,

        timeout=120
    )

    image.unlink()

    return result.stdout.decode(
        "utf-8"
    ).replace("\x00", "").strip()


# =====================================
# ISLEM KUYRUGU
# =====================================

print("MS STRATEJI OTOMATIK OCR")

queue = get(

    "ms_belge_islem_merkezi",

    select="belge_id,belge_hash",

    islem_durumu="eq.OCR_BEKLIYOR",

    order="created_at.asc,belge_id.asc",

    limit=20
)

print("OCR bekleyen belge:", len(queue))

count = 0
review = 0
errors = 0
attempts = 0


# =====================================
# BELGELERI ISLE
# =====================================

for item in queue:

    if attempts >= LIMIT:
        break

    try:

        docs = get(

            "pdf_archive",

            id="eq." + item["belge_id"],

            sha256="eq." + item["belge_hash"],

            status="eq.ocr_required",

            select=(
                "id,sha256,page_count,"
                "page_contents,storage_path"
            )
        )

        if not docs:
            continue

        doc = docs[0]

        todo = missing(doc)[:LIMIT-attempts]

        if not todo:
            continue

        path = doc["storage_path"]

        if not path or ".." in path.split("/"):

            raise ValueError(
                "Arsiv yolu hatali"
            )

        raw = api(

            "/storage/v1/object/authenticated/"
            "pdf-archive/"

            + quote(path, safe="/")

        ).content

        if len(raw) > 50 * 1024 * 1024:

            raise ValueError(
                "PDF boyutu limiti asildi"
            )

        if not raw.startswith(b"%PDF"):

            raise ValueError(
                "PDF formati gecersiz"
            )

        digest = hashlib.sha256(raw).hexdigest()

        if digest != doc["sha256"]:

            raise ValueError(
                "PDF butunluk hatasi"
            )

        print("PDF butunlugu dogrulandi")

        with tempfile.TemporaryDirectory() as tmp:

            pdf = Path(tmp) / "belge.pdf"

            pdf.write_bytes(raw)

            for n in todo:

                attempts += 1

                print(
                    "Okunan sayfa:",
                    n,
                    flush=True
                )

                try:

                    value = read_page(pdf, n)

                    short = len(value) < 30

                    api(

                        "/rest/v1/pdf_ocr_pages",

                        {
                            "on_conflict": (
                                "pdf_id,pdf_sha256,"
                                "page_number"
                            )
                        },

                        {

                            "pdf_id": doc["id"],

                            "pdf_sha256":
                                doc["sha256"],

                            "page_number": n,

                            "content_text": value,

                            "character_count":
                                len(value),

                            "language": "tur+eng",

                            "status": (
                                "review_required"
                                if short
                                else "completed"
                            )
                        }
                    )

                    count += 1

                    review += int(short)

                    print(
                        "Karakter:",
                        len(value),
                        flush=True
                    )

                except Exception as exc:

                    errors += 1

                    print(
                        "Sayfa hatasi:",
                        n,
                        type(exc).__name__
                    )

    except Exception as exc:

        errors += 1

        print(
            "Belge hatasi:",
            item["belge_id"],
            type(exc).__name__
        )


# =====================================
# CALISMA RAPORU
# =====================================

print("OCR islenen:", count)
print("Kontrol gereken:", review)
print("Hata:", errors)

summary = os.getenv("GITHUB_STEP_SUMMARY")

if summary:

    with open(
        summary,
        "a",
        encoding="utf-8"
    ) as f:

        f.write(
            "# MS STRATEJI OTOMATIK OCR\n\n"
        )

        f.write(
            f"- Bekleyen belge: {len(queue)}\n"
        )

        f.write(
            f"- Islenen sayfa: {count}\n"
        )

        f.write(
            f"- Kontrol gereken: {review}\n"
        )

        f.write(
            f"- Hata: {errors}\n"
        )

if errors:

    raise RuntimeError(
        "Bazi OCR islemleri tamamlanamadi"
    )

print("OTOMATIK OCR TAMAMLANDI")
