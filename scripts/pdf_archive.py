import os
import re
import time
import hashlib
import subprocess
import tempfile

from pathlib import Path
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlsplit

import requests
from pypdf import PdfReader


# =====================================
# MS STRATEJI
# PDF ARSIV MOTORU V3
# =====================================

BASE = os.environ[
    "SUPABASE_URL"
].strip().rstrip("/")

KEY = os.environ[
    "SUPABASE_SECRET_KEY"
].strip()

MAX = 50 * 1024 * 1024

TABLE = "/rest/v1/pdf_archive"

if not KEY or not re.fullmatch(
    r"https://[a-z0-9-]+\.supabase\.co",
    BASE
):
    raise ValueError(
        "Supabase ayarlarini kontrol et"
    )


# =====================================
# SUPABASE BAGLANTISI
# =====================================

def db(method, path, **kw):

    headers = {
        "apikey": KEY,
        **kw.pop("headers", {})
    }

    r = requests.request(

        method,

        BASE + path,

        headers=headers,

        timeout=(20, 120),

        allow_redirects=False,

        **kw
    )

    if not 200 <= r.status_code < 300:

        raise RuntimeError(
            f"Supabase HTTP {r.status_code}"
        )

    return r


# =====================================
# AKILLI BELGE KUYRUGU
# =====================================

def queue():

    rows = []

    for state in ("pending", "failed"):

        if len(rows) == 2:
            break

        q = {

            "select":
                "id,pdf_url,status,retry_count",

            "status": "eq." + state,

            "source_code": "eq.IBB-GUNDEM",

            "order": (
                "retry_count.asc,"
                "created_at.asc,id.asc"
            ),

            "limit": 2 - len(rows)
        }

        if state == "failed":

            q["retry_count"] = "lt.3"

        rows.extend(

            db(
                "GET",
                TABLE,
                params=q
            ).json()

        )

    return rows


# =====================================
# KAYIT GUNCELLEME
# =====================================

def save(row, values):

    n = row["retry_count"]

    q = {

        "id": "eq." + row["id"],

        "status": "eq." + row["status"],

        "retry_count": (
            "is.null"
            if n is None
            else f"eq.{n}"
        ),

        "select": "id"
    }

    r = db(

        "PATCH",

        TABLE,

        params=q,

        json=values,

        headers={
            "Prefer": "return=representation"
        }
    )

    if len(r.json()) != 1:

        raise RuntimeError(
            "Kayit baska islemde degisti"
        )


# =====================================
# PDF INDIRME
# =====================================

def download(url):

    if not re.fullmatch(

        r"https://uploads\.ibb\.istanbul/"
        r"uploads/[A-Za-z0-9_.%-]+\.pdf",

        url,

        re.I
    ):

        raise ValueError(
            "Beklenmeyen PDF adresi"
        )

    for i in range(2):

        try:

            print(
                "Indirme denemesi:",
                i + 1,
                flush=True
            )

            with requests.get(

                url,

                stream=True,

                timeout=(30, 90),

                allow_redirects=False

            ) as r:

                if (
                    r.status_code in
                    (500, 502, 503, 504)
                    and i == 0
                ):

                    print(
                        "Gecici HTTP hatasi",
                        r.status_code
                    )

                elif r.status_code != 200:

                    raise ValueError(
                        f"PDF HTTP {r.status_code}"
                    )

                else:

                    buf = bytearray()

                    for part in r.iter_content(
                        65536
                    ):

                        buf.extend(part)

                        if len(buf) > MAX:

                            raise ValueError(
                                "PDF 50 MB ustunde"
                            )

                    return bytes(buf)

        except (

            requests.Timeout,

            requests.ConnectionError,

            requests.exceptions.ChunkedEncodingError

        ) as exc:

            if isinstance(
                exc,
                requests.exceptions.SSLError
            ):
                raise

            print(

                "Baglanti hatasi:",

                type(exc).__name__,

                flush=True
            )

        time.sleep(5 * (i + 1))


    # ALTERNATIF INDIRME

    print(
        "Son deneme: cURL",
        flush=True
    )

    with tempfile.TemporaryDirectory() as tmp:

        f = Path(tmp) / "doc.pdf"

        r = subprocess.run(

            [
                "curl",

                "-q",

                "-sS",

                "--connect-timeout",
                "40",

                "--max-time",
                "150",

                "--max-filesize",
                str(MAX),

                "-o",
                str(f),

                "-w",
                "%{http_code}",

                url
            ],

            capture_output=True,

            text=True,

            timeout=160,

            env={
                "PATH": os.environ["PATH"]
            }
        )

        if r.returncode or r.stdout != "200":

            raise ValueError(

                f"curl {r.returncode}, "
                f"HTTP {r.stdout}"
            )

        if f.stat().st_size > MAX:

            raise ValueError(
                "PDF 50 MB ustunde"
            )

        return f.read_bytes()


# =====================================
# PDF OKUMA VE ARSIVLEME
# =====================================

def process(row):

    step = "PDF indirme"

    try:

        raw = download(row["pdf_url"])

        if not raw.startswith(b"%PDF-"):

            raise ValueError(
                "PDF imzasi yok"
            )

        print(
            "PDF indirildi:",
            len(raw),
            "byte"
        )

        now = datetime.now(
            timezone.utc
        ).isoformat()

        step = "PDF okuma"

        pages = []

        reader = PdfReader(
            BytesIO(raw)
        )

        for i, page in enumerate(
            reader.pages, 1
        ):

            text = (
                page.extract_text() or ""
            ).replace("\x00", "").strip()

            pages.append({

                "page": i,

                "text": text,

                "characters": len(text),

                "ocr_required": len(text) < 30

            })

        if not pages:

            raise ValueError(
                "Sayfa bulunamadi"
            )

        print(
            "Toplam sayfa:",
            len(pages)
        )

        sha = hashlib.sha256(
            raw
        ).hexdigest()

        path = (
            "IBB-GUNDEM/"
            + sha
            + ".pdf"
        )

        step = "Storage"

        db(

            "POST",

            "/storage/v1/object/pdf-archive/"
            + path,

            data=raw,

            headers={

                "Content-Type":
                    "application/pdf",

                "x-upsert": "true"
            }
        )

        print("Arsiv kaydi basarili")

        values = {

            "file_name": Path(
                urlsplit(
                    row["pdf_url"]
                ).path
            ).name,

            "storage_path": path,

            "sha256": sha,

            "byte_count": len(raw),

            "page_count": len(pages),

            "page_contents": pages,

            "downloaded_at": now,

            "error_message": None,

            "extracted_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "content_text": "\n\n".join(

                f"SAYFA {p['page']}\n{p['text']}"

                for p in pages
            ),

            "status": (

                "ocr_required"

                if any(
                    p["ocr_required"]
                    for p in pages
                )

                else "extracted"
            )
        }

    except Exception as exc:

        reason = (

            str(exc)[:120]

            if type(exc) in (
                ValueError,
                RuntimeError
            )

            else type(exc).__name__
        )

        msg = step + " | " + reason

        print(row["id"], msg)

        save(row, {

            "status": "failed",

            "retry_count":
                (row["retry_count"] or 0) + 1,

            "error_message": msg

        })

        return False

    save(row, values)

    print(

        row["id"],

        values["status"],

        len(pages),

        "sayfa"
    )

    return True


# =====================================
# ANA CALISMA MOTORU
# =====================================

if __name__ == "__main__":

    print("MS STRATEJI PDF ARSIV V3")

    rows = queue()

    print(
        "Secilen belge:",
        len(rows)
    )

    ok = 0

    for row in rows:

        try:

            print(

                "Belge isleniyor:",

                row["id"],

                flush=True
            )

            ok += int(process(row))

        except Exception as exc:

            print(

                row["id"],

                "Kayit hatasi",

                type(exc).__name__
            )

    print("Secilen:", len(rows))

    print("Basarili:", ok)

    print("Hatali:", len(rows) - ok)

    summary = os.getenv(
        "GITHUB_STEP_SUMMARY"
    )

    if summary:

        with open(

            summary,

            "a",

            encoding="utf-8"

        ) as f:

            f.write(
                "# MS STRATEJI PDF ARSIV V3\n\n"
            )

            f.write(
                f"- Secilen belge: {len(rows)}\n"
            )

            f.write(
                f"- Basarili: {ok}\n"
            )

            f.write(
                f"- Hatali: {len(rows)-ok}\n"
            )

    if ok != len(rows):

        raise SystemExit(1)

    print("ISLEM TAMAMLANDI")
