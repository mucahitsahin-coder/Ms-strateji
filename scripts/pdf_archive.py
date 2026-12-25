import os
import re
import time
import hashlib
import subprocess
import tempfile

from pathlib import Path
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlsplit, unquote, quote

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
OVERSIZE_MESSAGE = "PDF 50 MB ustunde"
DB_SOFT_LIMIT = 350 * 1024 * 1024
STORAGE_SOFT_LIMIT = 650 * 1024 * 1024
SOURCE = os.getenv("PDF_SOURCE", "IBB-GUNDEM")
LIMIT = int(os.getenv("PDF_LIMIT", "2"))
if SOURCE not in ("IBB-GUNDEM", "IETT-RAPOR", "ISKI-RAPOR", "ISKI-SP-RAPOR", "SAYISTAY-RAPOR") or not 1 <= LIMIT <= 4:
    raise ValueError("Gecersiz arsiv kapsamı")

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

        if len(rows) == LIMIT:
            break

        q = {

            "select":
                "id,pdf_url,status,retry_count,source_code",

            "status": "eq." + state,

            "source_code": "eq." + SOURCE,

            "order": (
                "retry_count.asc,"
                "created_at.asc,id.asc"
            ),

            "limit": LIMIT - len(rows)
        }

        if state == "failed":

            q["retry_count"] = "lt.3"
            # Keep the failed row visible, but do not re-download a known oversized PDF.
            q["error_message"] = "isdistinct.PDF indirme | " + OVERSIZE_MESSAGE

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

class CapacityStop(RuntimeError):
    pass


def check_capacity(additional_bytes=0, text_bytes=0):
    try:
        usage = db("POST", "/rest/v1/rpc/ms_pdf_arsiv_kapasite", json={}).json()
    except Exception as exc:
        raise CapacityStop("Kapasite sorgusu basarisiz") from exc
    if (not isinstance(usage, dict) or type(usage.get("db_bytes")) is not int
            or type(usage.get("storage_bytes")) is not int
            or min(usage["db_bytes"], usage["storage_bytes"]) < 0):
        raise CapacityStop("Kapasite dogrulanamadi")
    if (usage["db_bytes"] + 3 * text_bytes >= DB_SOFT_LIMIT
            or usage["storage_bytes"] + additional_bytes >= STORAGE_SOFT_LIMIT):
        raise CapacityStop("Ucretsiz kapasite korumasi")
    print(f"KAPASITE: db={usage['db_bytes']} storage={usage['storage_bytes']}", flush=True)


def approved_url(url, source):
    if source not in ("IBB-GUNDEM", "IETT-RAPOR", "ISKI-RAPOR", "ISKI-SP-RAPOR", "SAYISTAY-RAPOR") or not isinstance(url, str):
        raise ValueError("Beklenmeyen PDF kaynagi")
    if any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError("Beklenmeyen PDF adresi")
    if source == "SAYISTAY-RAPOR":
        # The public audit portal issues extensionless download URLs.
        if url not in {
            "https://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi",
            "https://www.sayistay.gov.tr/reports/download/47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski",
            "https://www.sayistay.gov.tr/reports/download/2Mgpb5XYjy-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/legKNe2ov2-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett",
        }:
            raise ValueError("Beklenmeyen Sayistay rapor adresi")
        return url
    if source == "ISKI-SP-RAPOR":
        if url not in {
            "https://www.sp.gov.tr/wp-content/uploads/2026/10/GrUqOstratejik_plan_2026_2030.pdf",
            "https://www.sp.gov.tr/wp-content/uploads/2026/11/iski_26_pp.pdf",
            "https://www.sp.gov.tr/wp-content/uploads/2026/11/iski_frr_25.pdf",
        }:
            raise ValueError("Beklenmeyen resmi rapor adresi")
        return url
    host, prefix = {
        "IBB-GUNDEM": ("uploads.ibb.istanbul", "/uploads/"),
        "IETT-RAPOR": ("iett.istanbul", "/BBImages/Slider/Image/"),
        "ISKI-RAPOR": ("cdn.iski.istanbul", "/uploads/"),
    }[source]
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc.lower() != host
            or parts.query or parts.fragment or not parts.path.startswith(prefix)):
        raise ValueError("Beklenmeyen PDF adresi")
    name = unquote(parts.path[len(prefix):], errors="strict")
    if (not name.lower().endswith(".pdf") or len(name) > 512
            or any(c in name for c in "/\\%?#") or name.startswith(".")
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ValueError("Beklenmeyen PDF dosya adi")
    return "https://" + host + prefix + quote(name, safe="-_.()")


def download(url, source=SOURCE):

    url = approved_url(url, source)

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

                    size = r.headers.get("Content-Length", "")
                    if size.isdigit() and int(size) > MAX:
                        raise ValueError(OVERSIZE_MESSAGE)

                    buf = bytearray()

                    for part in r.iter_content(
                        65536
                    ):

                        buf.extend(part)

                        if len(buf) > MAX:

                            raise ValueError(OVERSIZE_MESSAGE)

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

        if r.returncode == 63:
            raise ValueError(OVERSIZE_MESSAGE)

        if r.returncode or r.stdout != "200":

            raise ValueError(

                f"curl {r.returncode}, "
                f"HTTP {r.stdout}"
            )

        if f.stat().st_size > MAX:

            raise ValueError(OVERSIZE_MESSAGE)

        return f.read_bytes()


# =====================================
# PDF OKUMA VE ARSIVLEME
# =====================================

def process(row):

    step = "PDF indirme"

    try:

        if row.get("source_code") != SOURCE:
            raise ValueError("Kuyruk kaynagi uyumsuz")
        check_capacity(MAX)
        raw = download(row["pdf_url"], SOURCE)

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
            SOURCE + "/"
            + sha
            + ".pdf"
        )

        step = "Storage"
        # Conservative allowance for UTF-8 content plus duplicated JSON/text.
        text_bytes = sum(len(p["text"].encode("utf-8")) for p in pages)
        check_capacity(len(raw), text_bytes)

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
            ).name + (".pdf" if SOURCE == "SAYISTAY-RAPOR" else ""),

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

    except CapacityStop:
        # Do not consume an attempt or mark capacity-limited records failed.
        raise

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

    print("MS STRATEJI PDF ARSIV V4:", SOURCE)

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

        except CapacityStop as exc:
            print("KAPASITE DURDU:", str(exc), flush=True)
            raise SystemExit(1)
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

