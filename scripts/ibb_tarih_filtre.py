"""Verify the public IBB date-filter UI without replaying network requests."""
import calendar
import json
import re
import time as clock
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout, expect, sync_playwright

BASE = "https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/"
SEARCH = "https://search.ibb.istanbul/multi-search"
SOURCES = {
    "meclis-karar": ("meclis-kararlari-ve-karar-ozetleri/", "tarih"),
    "meclis-gundem": ("meclis-gundemi-ve-komisyon-raporlari/", "baslama"),
}
ZONE = ZoneInfo("Europe/Istanbul")


def midnight_ms(day):
    return int(datetime.combine(day, time.min, ZONE).timestamp() * 1000)


def month_window(year, month):
    first = date(year, month, 1)
    after = date(year, month, calendar.monthrange(year, month)[1]) + timedelta(days=1)
    return first, after


def filter_window(value, field):
    """Parse only an unambiguous conjunction of numeric date bounds.

    Unknown conditions are rejected, rather than silently narrowing a search.
    Returns the effective half-open interval in integer milliseconds.
    """
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
        raise ValueError("Beklenmeyen tarih filtresi biçimi")
    terms = [t.strip() for v in values for t in re.split(r"\s+AND\s+", v)]
    lower, upper = [], []
    for term in terms:
        term = term.strip(" ()")
        match = re.fullmatch(rf"{re.escape(field)}\s*(>=|<=|>|<)\s*(\d+)", term)
        if match:
            op, raw = match.groups()
            n = int(raw)
            if op in (">", ">="):
                lower.append(n + (op == ">"))
            else:
                upper.append(n + (op == "<="))
            continue
        match = re.fullmatch(rf"{re.escape(field)}\s+(\d+)\s+TO\s+(\d+)", term)
        if not match:
            raise ValueError("Bilinmeyen veya ek filtre koşulu")
        lower.append(int(match[1]))
        upper.append(int(match[2]) + 1)
    if not lower or not upper or max(lower) >= min(upper):
        raise ValueError("Eksik veya ters tarih sınırı")
    return max(lower), min(upper)


def covers_month(query, index, field, first, after):
    if (query.get("indexUid") != index or query.get("page") != 1
            or query.get("q", "") or query.get("sort") != [f"{field}:desc"]):
        return False
    try:
        lo, hi = filter_window(query.get("filter"), field)
    except ValueError:
        return False
    # The public date picker may interpret dates at UTC midnight or include
    # the last day. A one-day buffer on either side avoids dropping edge hits;
    # refuse a broader or incomplete range and trim locally after pagination.
    return (midnight_ms(first - timedelta(days=2)) <= lo <= midnight_ms(first)
            and midnight_ms(after) <= hi <= midnight_ms(after + timedelta(days=2)))


def ui_date_bounds(start, end):
    """Observed date picker uses inclusive UTC-midnight bounds."""
    return (int(datetime.combine(start,time.min,timezone.utc).timestamp()*1000),
            int(datetime.combine(end,time.min,timezone.utc).timestamp()*1000)+1)


def exact_ui_query(query,index,field,start,end):
    if (query.get("indexUid") != index or query.get("page") != 1
            or query.get("q", "") or query.get("sort") != [f"{field}:desc"]):
        return False
    try:
        return filter_window(query.get("filter"),field) == ui_date_bounds(start,end)
    except ValueError:
        return False


def validate_result(result, index, field, bounds, expected_page=1):
    if result.get("indexUid") != index or result.get("page") != expected_page:
        raise ValueError("Yanlış kaynak veya sayfa")
    hits, total, per_page, pages = (result.get(k) for k in ("hits", "totalHits", "hitsPerPage", "totalPages"))
    if (not isinstance(hits, list) or any(type(v) is not int for v in (total, per_page, pages))
            or total < 0 or per_page <= 0 or pages < 0):
        raise ValueError("Eksik veya geçersiz sonuç sayacı")
    expected_pages = (total + per_page - 1) // per_page
    if (pages != expected_pages and not (total == 0 and pages == 1)):
        raise ValueError("Sayfa sayısı tutarsız")
    if expected_page > max(1, expected_pages) or len(hits) != max(0, min(per_page, total - (expected_page - 1) * per_page)):
        raise ValueError("Eksik veya fazla sonuç")
    ids = set()
    lo, hi = bounds
    for hit in hits:
        if not isinstance(hit, dict):
            raise ValueError("Geçersiz belge")
        stamp, identifier = hit.get(field), hit.get("id")
        if type(stamp) is not int or not lo <= stamp < hi:
            raise ValueError("Tarih aralığı dışında belge")
        if type(identifier) not in (int, str) or not str(identifier) or str(identifier) in ids:
            raise ValueError("Eksik veya yinelenen belge kimliği")
        ids.add(str(identifier))
    return hits


def is_search_request(request):
    return request.url == SEARCH and request.method == "POST"


def request_queries(request, index):
    if not is_search_request(request):
        return []
    try:
        payload = request.post_data_json
        return [q for q in payload["queries"] if isinstance(q, dict) and q.get("indexUid") == index]
    except (TypeError, KeyError, ValueError, AttributeError):
        return []


def queries(response, index):
    return request_queries(response.request, index) if response.url == SEARCH else []


class SearchTransientError(RuntimeError):
    """Temporary failure; safe to restart a read-only window."""


class InitialSearchTransientError(SearchTransientError):
    """A retryable failure of the initial public-page search, before filtering."""


TRANSIENT_STATUSES = {408, 500, 502, 503, 504}
BLOCKING_STATUSES = {401, 403, 429}


def require_response(response, phase, error_type=SearchTransientError):
    if response.ok:
        return
    if response.status in TRANSIENT_STATUSES:
        raise error_type(f"{phase} HTTP {response.status}")
    # Never retry authentication/authorization failures or rate limits.
    raise RuntimeError(f"{phase} HTTP {response.status}")


def wait_search_response(page, index, predicate, action, phase, timeout=30000):
    """Retry only when a matching request was sent but no matching response arrived.

    A missing or mismatching request indicates a possible UI/filter change and
    is not retried. No headers, credentials or request replay are used.
    """
    matching_requests = 0
    matching_responses = 0
    blocking_status = None

    def on_request(request):
        nonlocal matching_requests
        if any(predicate(q) for q in request_queries(request, index)):
            matching_requests += 1

    def on_response(response):
        nonlocal blocking_status
        if response.url == SEARCH and is_search_request(response.request):
            if response.status in BLOCKING_STATUSES:
                blocking_status = response.status

    def matches(response):
        nonlocal matching_responses
        if any(predicate(q) for q in queries(response, index)):
            matching_responses += 1
            return True
        return False

    listeners = (("request", on_request), ("response", on_response))
    for event, callback in listeners:
        page.on(event, callback)
    action_done = False
    try:
        with page.expect_response(matches, timeout=timeout) as pending:
            action()
            action_done = True
        response = pending.value
        if blocking_status is not None:
            raise RuntimeError(f"{phase} HTTP {blocking_status}")
        require_response(response, phase)
        return response
    except PlaywrightTimeout as exc:
        if blocking_status is not None:
            raise RuntimeError(f"{phase} HTTP {blocking_status}") from exc
        if action_done and matching_requests and not matching_responses:
            raise SearchTransientError(f"{phase}: eşleşen istek yanıtsız kaldı") from exc
        raise RuntimeError(f"{phase}: arayüz/filtre doğrulanamadı, yeniden denenmedi") from exc
    finally:
        for event, callback in listeners:
            page.remove_listener(event, callback)
        print(f"ARAMA_IZI: {phase} istek={matching_requests} yanit={matching_responses} "
              f"engelleyici_http={blocking_status}", flush=True)


def run_with_retry(browser, operation, index, path, field, year, month, attempts=3):
    """Bounded exponential backoff; discard incomplete windows before retrying."""
    for attempt in range(1, attempts + 1):
        context = browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul")
        try:
            print(f"DENEME: {index} {year}-{month:02d} {attempt}/{attempts}", flush=True)
            return operation(context.new_page(), index, path, field, year, month)
        except SearchTransientError as exc:
            if attempt == attempts:
                raise
            delay = 3 * 2 ** (attempt - 1)
            print(f"YENIDEN_DENEME: {index} {year}-{month:02d} neden={exc} "
                  f"bekleme={delay}s", flush=True)
        finally:
            context.close()
        clock.sleep(delay)


class InitialSearchTrace:
    """Only phase counters and HTTP status codes; never headers, bodies or URLs."""
    def __init__(self, index, field):
        self.index, self.field = index, field
        self.requests = self.sorted_requests = self.expected_sort_requests = 0
        self.responses = self.sorted_responses = self.expected_sort_responses = 0
        self.failures = self.sorted_failures = 0
        self.statuses = {}

    def on_request(self, request):
        if not is_search_request(request):
            return
        self.requests += 1
        qs = request_queries(request, self.index)
        self.sorted_requests += int(any(q.get("sort") for q in qs))
        self.expected_sort_requests += int(any(q.get("sort") == [f"{self.field}:desc"] for q in qs))

    def on_response(self, response):
        if response.url != SEARCH or not is_search_request(response.request):
            return
        self.responses += 1
        qs = queries(response, self.index)
        self.sorted_responses += int(any(q.get("sort") for q in qs))
        self.expected_sort_responses += int(any(q.get("sort") == [f"{self.field}:desc"] for q in qs))
        status = str(response.status)
        self.statuses[status] = self.statuses.get(status, 0) + 1

    def on_failed(self, request):
        if not is_search_request(request):
            return
        self.failures += 1
        self.sorted_failures += int(any(q.get("sort") for q in request_queries(request, self.index)))

    def outcome(self):
        if self.sorted_responses:
            return "MATCHED_RESPONSE"
        if self.sorted_failures:
            return "MATCHED_TRANSPORT_FAILURE"
        if self.sorted_requests:
            return "MATCHED_REQUEST_NO_RESPONSE"
        if self.responses:
            return "UNMATCHED_RESPONSE"
        if self.requests:
            return "UNMATCHED_REQUEST_NO_RESPONSE"
        return "NO_SEARCH_REQUEST"

    def report(self, year, month, phase, result):
        counts = {
            "requests": self.requests, "sorted_requests": self.sorted_requests,
            "expected_sort_requests": self.expected_sort_requests,
            "responses": self.responses, "sorted_responses": self.sorted_responses,
            "expected_sort_responses": self.expected_sort_responses,
            "request_failures": self.failures, "sorted_failures": self.sorted_failures,
            "http_status_counts": self.statuses, "outcome": self.outcome(),
        }
        print(f"ILK_ARAMA: {self.index} {year}-{month:02d} phase={phase} result={result} "
              f"{json.dumps(counts, sort_keys=True)}", flush=True)


def initial_search(page, index, path, field, year, month):
    trace = InitialSearchTrace(index, field)
    listeners = (("request", trace.on_request), ("response", trace.on_response),
                 ("requestfailed", trace.on_failed))
    for event, callback in listeners:
        page.on(event, callback)
    phase, result = "navigation", "ERROR"
    try:
        with page.expect_response(lambda r: any(q.get("sort") for q in queries(r, index)), timeout=60000) as initial:
            navigation = page.goto(BASE + path, wait_until="domcontentloaded", timeout=90000)
            if navigation is not None and not navigation.ok:
                result = f"HTTP_{navigation.status}"
                require_response(navigation, "Sayfa açılışı", InitialSearchTransientError)
            phase = "initial_response"
        response = initial.value
        blocked = BLOCKING_STATUSES.intersection(map(int, trace.statuses))
        if blocked:
            raise RuntimeError(f"İlk arama HTTP {min(blocked)}")
        if not response.ok:
            result = f"HTTP_{response.status}"
        require_response(response, "İlk arama", InitialSearchTransientError)
        result = "OK"
    except PlaywrightTimeout as exc:
        result = "TIMEOUT"
        outcome = trace.outcome()
        blocked = BLOCKING_STATUSES.intersection(map(int, trace.statuses))
        if blocked:
            raise RuntimeError(f"İlk arama HTTP {min(blocked)}") from exc
        if outcome in ("UNMATCHED_RESPONSE", "MATCHED_RESPONSE"):
            # A response arrived, but did not identify the required sorted source.
            # Retrying blindly could conceal a changed search contract.
            raise RuntimeError(f"İlk arama eşleşmedi: {outcome}") from exc
        raise InitialSearchTransientError(f"İlk arama zaman aşımı: {phase}, {outcome}") from exc
    except PlaywrightError as exc:
        # Retry only a clearly identified navigation transport error; never log the raw URL.
        failure = re.search(r"net::(ERR_[A-Z_]+)", str(exc))
        if failure and failure[1] in {
            "ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_TIMED_OUT",
            "ERR_TIMED_OUT", "ERR_NAME_NOT_RESOLVED", "ERR_NETWORK_CHANGED",
            "ERR_INTERNET_DISCONNECTED", "ERR_CONNECTION_REFUSED",
        }:
            result = failure[1]
            raise InitialSearchTransientError(f"İlk arama bağlantı hatası: {failure[1]}") from exc
        raise
    finally:
        for event, callback in listeners:
            page.remove_listener(event, callback)
        trace.report(year, month, phase, result)


def diagnose(page, index, path, field, year, month, *, target=None, ui_dates=None):
    first, after = target or month_window(year, month)
    initial_search(page, index, path, field, year, month)
    page.get_by_text("DETAY", exact=True).first.wait_for(timeout=30000)
    panel = page.get_by_role("button", name="Filtreleri Göster", exact=True)
    if panel.is_visible():
        panel.click()
    toggle = page.get_by_role("button", name="Filtreleme için tarih aralığı seçin", exact=True)
    toggle.click(timeout=10000)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    start = page.locator("input#dateFrom[type=date]:visible")
    end = page.locator("input#dateTo[type=date]:visible")
    left,right = ui_dates or (first-timedelta(days=1),after)
    start_value,end_value = left.isoformat(),right.isoformat()
    predicate = (lambda q: exact_ui_query(q,index,field,left,right)) if ui_dates else (
        lambda q: covers_month(q,index,field,first,after))

    def apply_dates():
        start.fill(start_value)
        end.fill(end_value)
        end.blur()

    response = wait_search_response(
        page, index, predicate,
        apply_dates, "Tarih filtresi",
    )
    expect(start).to_have_value(start_value)
    expect(end).to_have_value(end_value)
    query = next(q for q in queries(response, index) if predicate(q))
    bounds = filter_window(query["filter"], field)
    results = [r for r in response.json()["results"] if r.get("indexUid") == index]
    if len(results) != 1:
        raise ValueError("Beklenen tek kaynak yanıtı alınamadı")
    result = results[0]
    if result.get("hitsPerPage") != query.get("hitsPerPage"):
        raise ValueError("İstek ve yanıt sayfa boyutu farklı")
    hits = validate_result(result, index, field, bounds)
    in_month = sum(midnight_ms(first) <= h[field] < midnight_ms(after) for h in hits)
    print(f"::notice::{index} {year}-{month:02d}: UI aralığı {start_value} / {end_value}; "
          f"aralık toplamı={result['totalHits']}, sayfa={result['totalPages']}, "
          f"ilk sayfada aya ait={in_month}; sınırlar={bounds}")
    if result["totalHits"] >= 1000:
        print("::warning::1000 kayıt sınırı: tam tarama için pencere bölünmeli")
    return query, result, bounds


def main():
    failed = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for index, (path, field) in SOURCES.items():
            for year, month in ((2019, 6), (2026, 6)):
                try:
                    run_with_retry(browser, diagnose, index, path, field, year, month)
                except Exception as exc:
                    failed.append(f"{index}/{year}-{month}")
                    print(f"::error::{index} {year}-{month}: {type(exc).__name__}: {str(exc).splitlines()[:1]}")
        browser.close()
    if failed:
        raise SystemExit("Başarısız: " + ", ".join(failed))


if __name__ == "__main__":
    main()
