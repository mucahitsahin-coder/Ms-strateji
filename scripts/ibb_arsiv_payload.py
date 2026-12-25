"""52/B preparation: deterministic, offline conversion of validated public hits.

No HTTP, credentials or database writes. Only validated, complete windows may
produce RPC payloads; agenda PDF URLs must be fetched from public detail pages.
"""
import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from scripts.ibb_tarih_filtre import BASE, SOURCES, ZONE, midnight_ms, month_window

SOURCE_CODES = {"meclis-karar": "IBB-KARAR", "meclis-gundem": "IBB-GUNDEM"}


class DocumentText(HTMLParser):
    BLOCK = {"p", "div", "li", "br", "tr", "td", "th", "h1", "h2", "h3", "h4"}
    IGNORE = {"script", "style"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORE:
            self.ignored.append(tag)
        elif not self.ignored and tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.ignored:
            if self.ignored[-1] == tag:
                self.ignored.pop()
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def clean_html(value):
    if not isinstance(value, str):
        raise ValueError("Belge metni yok")
    parser = DocumentText()
    parser.feed(value)
    parser.close()
    return "\n".join(line for line in (
        " ".join(part.split()) for part in "".join(parser.parts).splitlines()
    ) if line)


def utc_timestamp(value):
    if value is None:
        return None
    if type(value) is int:
        return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat()
    if isinstance(value, str):
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is not None:
            return stamp.astimezone(timezone.utc).isoformat()
    raise ValueError("Geçersiz kaynak zaman damgası")


def optional_text(value):
    if value is None:
        return None
    if type(value) not in (str, int):
        raise ValueError("Geçersiz metaveri")
    return str(value).strip() or None


def payload(index, hit, year, month):
    path, field = SOURCES[index]
    first, after = month_window(year, month)
    stamp = hit.get(field)
    if type(stamp) is not int or not midnight_ms(first) <= stamp < midnight_ms(after):
        raise ValueError("Hedef ay dışında belge")
    identifier = optional_text(hit.get("id"))
    slug = hit.get("slug")
    if not identifier or not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError("Eksik kaynak kimliği veya slug")
    if hit.get("_meilisearch_id") not in (None, f"{index}-{identifier}"):
        raise ValueError("Kaynak kimliği çakışması")
    title_key = "ozet" if index == "meclis-karar" else "aciklama"
    title = optional_text(hit.get(title_key))
    if not title:
        raise ValueError("Belge başlığı yok")
    metadata = {"index": index, "source_record_id": identifier, "source_stamp_ms": stamp}
    result = {
        "p_kaynak": SOURCE_CODES[index], "p_kimlik": identifier,
        "p_baslik": title, "p_url": BASE + path + slug + "/",
        "p_tarih": datetime.fromtimestamp(stamp / 1000, ZONE).date().isoformat(),
        "p_yayin_tarihi": utc_timestamp(hit.get("publishedAt")),
        "p_guncelleme_tarihi": utc_timestamp(hit.get("updatedAt")),
        "p_metadata": metadata,
    }
    if index == "meclis-karar":
        content = clean_html(hit.get("detay"))
        if len(content) < 50:
            raise ValueError("Karar metni eksik; ayrıntı sayfası kontrolü gerekli")
        result.update(p_karar_no=optional_text(hit.get("kararNo")),
                      p_dosya_no=optional_text(hit.get("dosyaNo")),
                      p_metin=content)
    else:
        files = hit.get("files") or []
        if not isinstance(files, list) or any(not isinstance(f, dict) for f in files):
            raise ValueError("Gündem dosya metaverisi geçersiz")
        metadata["file_refs"] = [
            {"id": optional_text(f.get("id")), "title": optional_text(f.get("title"))}
            for f in files
        ]
        result.update(p_donem=optional_text(hit.get("donem")),
                      p_birlesim=optional_text(hit.get("birlesim")),
                      p_toplanti_turu=optional_text(hit.get("tur")))
    return result
