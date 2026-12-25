import os
import re
import json
import hashlib

from urllib.parse import urlsplit, urlunsplit

import requests

from playwright.sync_api import sync_playwright


URL = os.environ["SUPABASE_URL"].strip().rstrip("/")

KEY = os.environ["SUPABASE_SECRET_KEY"].strip()

if not KEY or not re.fullmatch(

    r"https://[a-z0-9-]+\.supabase\.co",

    URL

):

    raise ValueError("Supabase ayarlari gecersiz")


REST = URL + "/rest/v1"

HEADERS = {

    "apikey": KEY,

    "Content-Type": "application/json"

}

SOURCES = {

    "IBB-KARAR": (
        "https://www.ibb.istanbul/ibb/"
        "buyuksehir-belediye-meclisi/"
        "meclis-kararlari-ve-karar-ozetleri/"
    ),

    "IBB-GUNDEM": (
        "https://www.ibb.istanbul/ibb/"
        "buyuksehir-belediye-meclisi/"
        "meclis-gundemi-ve-komisyon-raporlari/"
    )

}


def api(method, path, **kwargs):

    response = requests.request(

        method,

        REST + "/" + path,

        headers=HEADERS,

        timeout=90,

        allow_redirects=False,

        **kwargs

    )

    if not 200 <= response.status_code < 300:

        raise RuntimeError(
            f"Supabase HTTP {response.status_code}"
        )

    return response.json()


def get_queue(source):

    return api(

        "GET",

        "ms_meclis_okuma_is_listesi",

        params={

            "select": (
                "belge_id,kaynak,belge_adi,"
                "belge_linki,liste_linki"
            ),

            "kaynak": "eq." + source,

            "order": (
                "deneme_sayisi.asc,"
                "kesif_tarihi.desc,"
                "belge_id.asc"
            ),

            "limit": 2

        }

    )


def normalize(url):

    u = urlsplit(url)

    return urlunsplit((

        u.scheme,

        u.netloc,

        u.path.rstrip("/"),

        "",

        ""

    ))


def pdf_link(url):

    u = urlsplit(url)

    if u.scheme != "https":

        return None

    if u.netloc != "uploads.ibb.istanbul":

        return None

    if not re.fullmatch(

        r"/uploads/[A-Za-z0-9_.%-]+\.pdf",

        u.path

    ):

        return None

    return urlunsplit((

        u.scheme,

        u.netloc,

        u.path,

        "",

        ""

    ))


def open_detail(page, row):

    listing = SOURCES[row["kaynak"]]

    target = normalize(row["belge_linki"])

    if not target.startswith(listing):

        raise ValueError(
            "Belge adresi gecersiz"
        )

    slug = target[len(listing):]

    if not re.fullmatch(

        r"[A-Za-z0-9_%-]+",

        slug

    ):

        raise ValueError(
            "Belge yolu gecersiz"
        )

    page.goto(

        listing,

        wait_until="domcontentloaded",

        timeout=60000

    )

    page.get_by_text(

        "DETAY",

        exact=True

    ).first.wait_for(

        state="attached",

        timeout=45000

    )

    links = page.locator(
        "a[href]"
    ).evaluate_all(

        """
        elements => elements.map(a => ({
            url: a.href,
            href: a.getAttribute("href")
        }))
        """

    )

    matched = [

        a for a in links

        if normalize(a["url"]) == target

    ]

    if matched:

        href = matched[0]["href"]

        page.locator(

            "a[href=" + json.dumps(href) + "]"

        ).first.click(timeout=30000)

        page.wait_for_url(

            re.compile(

                re.escape(target)
                + r"/?(?:[?#].*)?$"

            ),

            timeout=60000

        )

    else:

        page.goto(

            target,

            wait_until="domcontentloaded",

            timeout=60000

        )

    if normalize(page.url) != target:

        raise RuntimeError(
            "Yanlis detay sayfasi"
        )


def read_detail(page, row):

    open_detail(page, row)

    if row["kaynak"] == "IBB-KARAR":

        page.get_by_text(

            re.compile(
                r"Karar Metni",
                re.IGNORECASE
            )

        ).first.wait_for(

            state="visible",

            timeout=45000

        )

    else:

        page.wait_for_function(

            """
            () => {

                const root =
                    document.querySelector(
                        "main, [role=main], article"
                    ) || document.body;

                return Array.from(
                    root.querySelectorAll("a[href]")
                ).some(a =>

                    !a.closest(
                        "header, footer, nav, aside"
                    )

                    && a.href.startsWith(
                        "https://uploads.ibb.istanbul/uploads/"
                    )

                    && a.href.split("?")[0]
                        .endsWith(".pdf")

                );

            }
            """,

            timeout=45000

        )

    data = page.evaluate(

        """
        () => {

            const root =
                document.querySelector(
                    "main, [role=main], article"
                ) || document.body;

            return {

                text: root.innerText || "",

                links: Array.from(

                    root.querySelectorAll("a[href]")

                ).filter(a =>

                    !a.closest(
                        "header, footer, nav, aside"
                    )

                ).map(a => a.href)

            };

        }
        """

    )

    content = data["text"].replace(

        "\x00", ""

    ).strip()

    if len(content) < 50:

        raise ValueError(
            "Belge metni cok kisa"
        )

    pdfs = sorted({

        value

        for link in data["links"]

        if (value := pdf_link(link))

    })

    if row["kaynak"] == "IBB-GUNDEM" and not pdfs:

        raise ValueError(
            "Gundem PDF baglantisi bulunamadi"
        )

    if pdfs:

        content += (

            "\n\nBELGE EKLERI\n"

            + "\n".join(pdfs)

        )

    digest = hashlib.sha256(

        content.encode("utf-8")

    ).hexdigest()

    added = api(

        "POST",

        "rpc/ms_meclis_icerik_kaydet",

        json={

            "p_belge_id": row["belge_id"],

            "p_hash": digest,

            "p_metin": content,

            "p_pdf_urls": pdfs

        }

    )

    print(

        "OKUNDU:",

        len(content),

        "karakter; yeni PDF:",

        added,

        flush=True

    )

    return int(added)


def main():

    ok = 0

    errors = 0

    new_pdfs = 0

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=True
        )

        context = browser.new_context(
            locale="tr-TR"
        )

        try:

            for source in SOURCES:

                rows = get_queue(source)

                for row in rows:

                    print(

                        source,

                        row["belge_adi"],

                        flush=True

                    )

                    page = context.new_page()

                    try:

                        new_pdfs += read_detail(

                            page,

                            row

                        )

                        ok += 1

                    except Exception as exc:

                        errors += 1

                        error = type(exc).__name__

                        if type(exc) in (

                            ValueError,

                            RuntimeError

                        ):

                            error += ": " + str(exc)[:150]

                        print(

                            "HATA:",

                            error,

                            flush=True

                        )

                        api(

                            "POST",

                            "rpc/ms_meclis_okuma_hatasi",

                            json={

                                "p_belge_id":
                                    row["belge_id"],

                                "p_hata": error

                            }

                        )

                    finally:

                        page.close()

        finally:

            context.close()

            browser.close()

    report = (

        "# MS STRATEJI MECLIS OKUMA\n\n"

        f"- Okunan belge: {ok}\n"

        f"- Yeni PDF: {new_pdfs}\n"

        f"- Hatali belge: {errors}\n"

    )

    print(report)

    summary = os.getenv(
        "GITHUB_STEP_SUMMARY"
    )

    if summary:

        with open(

            summary,

            "a",

            encoding="utf-8"

        ) as f:

            f.write(report)

    if errors:

        raise SystemExit(1)


if __name__ == "__main__":

    main()
