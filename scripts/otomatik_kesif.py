import os
import re

from urllib.parse import urlsplit, unquote

import requests

from playwright.sync_api import sync_playwright


# MS STRATEJI OTOMATIK KESIF MERKEZI

URL = os.environ["SUPABASE_URL"].strip().rstrip("/")

KEY = os.environ["SUPABASE_SECRET_KEY"].strip()

if not KEY or not re.fullmatch(
    r"https://[a-z0-9-]+\.supabase\.co",
    URL
):
    raise ValueError("Supabase ayarlari gecersiz")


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


def normalize_link(url, listing):

    u = urlsplit(url)

    base = urlsplit(listing)

    if u.scheme != "https":
        return None

    if u.netloc != base.netloc:
        return None

    if not u.path.startswith(base.path):
        return None

    slug = u.path[len(base.path):].strip("/")

    if not re.fullmatch(
        r"[A-Za-z0-9_%-]+",
        slug
    ):
        return None

    return listing + slug


def save_document(source, url, title, listing):

    response = requests.post(

        URL + "/rest/v1/rpc/ms_yeni_meclis_belgesi",

        headers={

            "apikey": KEY,

            "Content-Type": "application/json"

        },

        json={

            "p_source": source,

            "p_url": url,

            "p_title": title,

            "p_listing": listing

        },

        timeout=60,

        allow_redirects=False

    )

    if response.status_code != 200:

        raise RuntimeError(
            f"Supabase HTTP {response.status_code}"
        )

    result = response.json()

    if type(result) is not bool:

        raise ValueError(
            "Kayit cevabi gecersiz"
        )

    return result


def scan_source(page, source, listing):

    print("\nKAYNAK:", source, flush=True)

    response = page.goto(

        listing,

        wait_until="domcontentloaded",

        timeout=60000

    )

    if response is None or response.status >= 400:

        raise RuntimeError(
            "Liste sayfasi acilamadi"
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
            href: a.href,
            text: (a.innerText || '').trim(),
            title: (
                a.getAttribute('title') || ''
            ).trim()
        }))
        """

    )

    candidates = {}

    for item in links:

        url = normalize_link(

            item["href"],

            listing

        )

        if not url:
            continue

        title = item["title"] or item["text"]

        if not title or title.upper() == "DETAY":

            title = unquote(

                url.rstrip("/").split("/")[-1]

            ).replace("-", " ")

        candidates[url] = title[:500]

    if not candidates:

        raise RuntimeError(
            "Belge baglantisi bulunamadi"
        )

    new_count = 0

    existing_count = 0

    for url, title in candidates.items():

        if save_document(
            source, url, title, listing
        ):

            new_count += 1

            print("YENI BELGE:", title)

        else:

            existing_count += 1

    result = {

        "source": source,

        "found": len(candidates),

        "new": new_count,

        "existing": existing_count

    }

    print(result, flush=True)

    return result


def main():

    results = []

    errors = []

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True
        )

        context = browser.new_context(
            locale="tr-TR"
        )

        try:

            for source, listing in SOURCES.items():

                page = context.new_page()

                try:

                    results.append(

                        scan_source(

                            page,

                            source,

                            listing

                        )

                    )

                except Exception as exc:

                    errors.append(source)

                    print(

                        "KAYNAK HATASI:",

                        source,

                        type(exc).__name__,

                        flush=True

                    )

                finally:

                    page.close()

        finally:

            context.close()

            browser.close()

    found = sum(
        x["found"] for x in results
    )

    new = sum(
        x["new"] for x in results
    )

    existing = sum(
        x["existing"] for x in results
    )

    report = (

        "# MS STRATEJI OTOMATIK KESIF\n\n"

        f"- Bulunan belge: {found}\n"

        f"- Yeni belge: {new}\n"

        f"- Mevcut belge: {existing}\n"

        f"- Hatali kaynak: {len(errors)}\n"

    )

    print(report)

    summary = os.getenv("GITHUB_STEP_SUMMARY")

    if summary:

        with open(
            summary, "a", encoding="utf-8"
        ) as f:

            f.write(report)

    if errors:
        raise SystemExit(1)


if __name__ == "__main__":

    main()
