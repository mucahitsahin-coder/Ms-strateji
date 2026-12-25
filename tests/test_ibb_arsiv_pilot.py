import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch, call
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from scripts.ibb_arsiv_pilot import Window, same_query, run_window, navigate_page
from scripts.ibb_tarih_filtre import (midnight_ms, SEARCH, InitialSearchTrace, InitialSearchTransientError, SearchTransientError, initial_search, wait_search_response)

class PilotTests(unittest.TestCase):
    def setUp(self):
        self.lo = midnight_ms(date(2026, 6, 1))
        self.hi = midnight_ms(date(2026, 7, 1))
        self.bounds = (self.lo - 86400000, self.hi + 86400000)
        self.query = {"indexUid": "meclis-karar", "q": "", "page": 1,
                      "sort": ["tarih:desc"], "hitsPerPage": 2,
                      "filter": f"tarih >= {self.bounds[0]} AND tarih < {self.bounds[1]}"}
    def result(self, page, ids, total=3, pages=2):
        return {"indexUid":"meclis-karar", "page":page, "totalHits":total,
                "totalPages":pages,"hitsPerPage":2,
                "hits":[{"id":i,"tarih":t} for i,t in ids]}
    def window(self):
        return Window("meclis-karar","tarih",2026,6,self.bounds,
                      self.result(1, [(1,self.hi),(2,self.lo)]))
    def test_complete(self):
        w = self.window()
        w.add(self.result(2,[(3,self.lo+1)]))
        r=w.finish()
        self.assertEqual((r["benzersiz_belge"],r["hedef_ay"],r["tampon_dislanan"]),(3,2,1))
    def test_missing_page(self):
        with self.assertRaises(ValueError): self.window().finish()
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.window().add(self.result(2,[(2,self.lo)]))
    def test_changed_total(self):
        with self.assertRaises(ValueError):
            self.window().add(self.result(2,[(3,self.lo),(4,self.lo)],total=4))
    def test_cap(self):
        with self.assertRaises(ValueError):
            Window("meclis-karar","tarih",2026,6,self.bounds,
                   self.result(1,[(1,self.lo),(2,self.lo)],total=1000,pages=500))
    def test_empty(self):
        w=Window("meclis-karar","tarih",2026,6,self.bounds,self.result(1,[],total=0,pages=0))
        self.assertEqual(w.finish()["durum"],"BOS_DOGRULANDI")
    def test_query_match(self):
        self.assertTrue(same_query(dict(self.query,page=2),self.query,"tarih",self.bounds,2))
        self.assertTrue(same_query(dict(self.query,page=2,attributesToHighlight=["*"]),self.query,"tarih",self.bounds,2))
        self.assertFalse(same_query(dict(self.query,page=2,q="x"),self.query,"tarih",self.bounds,2))
        self.assertFalse(same_query(dict(self.query,page=2,filter="tarih >= 1 AND tarih < 2"),self.query,"tarih",self.bounds,2))
    def test_distant_page_visible_hops(self):
        w=SimpleNamespace(total=16,pages=8,per_page=2)
        page=MagicMock()
        accessible={7}
        def button(_page,n):
            obj=MagicMock()
            obj.count.return_value=int(n in accessible)
            return obj
        def read(_page,_index,_field,_query,_bounds,n):
            accessible.add(8)
            return self.result(n,[(2*n-1,self.lo),(2*n,self.lo)],total=16,pages=8)
        with patch("scripts.ibb_arsiv_pilot.page_button",side_effect=button), patch(
                "scripts.ibb_arsiv_pilot.read_page",side_effect=read) as reads, patch(
                "scripts.ibb_arsiv_pilot.expect"):
            self.assertEqual(navigate_page(page,"meclis-karar","tarih",self.query,self.bounds,8,w)["page"],8)
        self.assertEqual([c.args[-1] for c in reads.call_args_list],[7,8])
    def test_final_page_uses_verified_response_without_detail_href(self):
        w=SimpleNamespace(total=3,pages=2,per_page=2)
        page=MagicMock()
        page_button_mock=MagicMock()
        page_button_mock.count.return_value=1
        with patch("scripts.ibb_arsiv_pilot.page_button",return_value=page_button_mock), patch(
                "scripts.ibb_arsiv_pilot.read_page",return_value=self.result(2,[(3,self.lo)])), patch(
                "scripts.ibb_arsiv_pilot.expect") as ui_wait:
            self.assertEqual(navigate_page(page,"meclis-karar","tarih",self.query,self.bounds,2,w)["page"],2)
            ui_wait.assert_not_called()

    def test_outside_filter(self):
        with self.assertRaises(ValueError):
            self.window().add(self.result(2,[(3,self.bounds[1])]))


class ConnectionRetryTests(unittest.TestCase):
    def request(self, index="meclis-gundem", sort=None):
        return SimpleNamespace(url=SEARCH, method="POST", post_data_json={
            "queries": [{"indexUid": index, "sort": sort or ["baslama:desc"]}]
        })

    def test_trace_distinguishes_transport_and_predicate(self):
        trace = InitialSearchTrace("meclis-gundem", "baslama")
        self.assertEqual(trace.outcome(), "NO_SEARCH_REQUEST")
        request = self.request()
        trace.on_request(request)
        self.assertEqual(trace.outcome(), "MATCHED_REQUEST_NO_RESPONSE")
        trace.on_failed(request)
        self.assertEqual(trace.outcome(), "MATCHED_TRANSPORT_FAILURE")
        trace.on_response(SimpleNamespace(url=SEARCH, request=request, status=503))
        self.assertEqual(trace.outcome(), "MATCHED_RESPONSE")
        self.assertEqual(trace.statuses, {"503": 1})
        self.assertEqual(trace.expected_sort_requests, 1)

    def test_trace_wrong_source_is_distinct(self):
        trace = InitialSearchTrace("meclis-gundem", "baslama")
        request = self.request(index="meclis-karar")
        trace.on_request(request)
        trace.on_response(SimpleNamespace(url=SEARCH, request=request, status=200))
        self.assertEqual(trace.outcome(), "UNMATCHED_RESPONSE")
        self.assertEqual(trace.sorted_requests, 0)

    def test_timeout_after_no_search_request_is_retryable(self):
        page = MagicMock()
        page.goto.side_effect = PlaywrightTimeout("navigation")
        with self.assertRaises(InitialSearchTransientError):
            initial_search(page, "meclis-gundem", "", "baslama", 2019, 6)
        self.assertEqual(page.remove_listener.call_count, 3)

    def test_unmatched_response_does_not_retry(self):
        page = MagicMock()
        listeners = {}
        page.on.side_effect = lambda event, callback: listeners.update({event: callback})
        request = self.request(index="meclis-karar")
        def go(*args, **kwargs):
            listeners["request"](request)
            listeners["response"](SimpleNamespace(url=SEARCH, request=request, status=200))
            raise PlaywrightTimeout("waiting")
        page.goto.side_effect = go
        with self.assertRaises(RuntimeError) as caught:
            initial_search(page, "meclis-gundem", "", "baslama", 2019, 6)
        self.assertNotIsInstance(caught.exception, InitialSearchTransientError)

    def test_retry_once_in_fresh_context(self):
        browser = MagicMock()
        a, b = MagicMock(), MagicMock()
        browser.new_context.side_effect = [a, b]
        with patch("scripts.ibb_arsiv_pilot.pilot", side_effect=[
            InitialSearchTransientError("timeout"), {"durum": "TAMAMLANDI"},
        ]) as attempt, patch("scripts.ibb_tarih_filtre.clock.sleep"):
            row = run_window(browser, "meclis-gundem", "", "baslama", 2019, 6)
        self.assertEqual(row["durum"], "TAMAMLANDI")
        self.assertIs(attempt.call_args_list[0].args[0], a.new_page.return_value)
        self.assertIs(attempt.call_args_list[1].args[0], b.new_page.return_value)
        a.close.assert_called_once()
        b.close.assert_called_once()

    def test_retry_is_bounded_and_validation_not_retried(self):
        browser = MagicMock()
        with patch("scripts.ibb_arsiv_pilot.pilot", side_effect=InitialSearchTransientError("timeout")) as attempt, patch("scripts.ibb_tarih_filtre.clock.sleep"):
            with self.assertRaises(InitialSearchTransientError):
                run_window(browser, "meclis-gundem", "", "baslama", 2019, 6)
        self.assertEqual(attempt.call_count, 3)
        with patch("scripts.ibb_arsiv_pilot.pilot", side_effect=ValueError("validation")) as attempt:
            with self.assertRaises(ValueError):
                run_window(browser, "meclis-gundem", "", "baslama", 2019, 6)
        self.assertEqual(attempt.call_count, 1)

    def test_retryable_and_nonretryable_http_status(self):
        for status, should_retry in ((503, True), (408, True), (403, False), (429, False), (401, False)):
            page = MagicMock()
            page.expect_response.return_value.__enter__.return_value = SimpleNamespace(
                value=SimpleNamespace(ok=False, status=status)
            )
            with self.assertRaises(RuntimeError) as caught:
                initial_search(page, "meclis-gundem", "", "baslama", 2019, 6)
            self.assertEqual(isinstance(caught.exception, InitialSearchTransientError), should_retry)
            self.assertEqual(page.remove_listener.call_count, 3)


    def test_backoff_and_context_cleanup(self):
        browser = MagicMock()
        contexts = [MagicMock() for _ in range(3)]
        browser.new_context.side_effect = contexts
        with patch("scripts.ibb_arsiv_pilot.pilot", side_effect=[
            SearchTransientError("filter"), SearchTransientError("page"), {"ok": True},
        ]) as operation, patch("scripts.ibb_tarih_filtre.clock.sleep") as sleep:
            self.assertEqual(run_window(browser, "meclis-gundem", "", "baslama", 2019, 6), {"ok": True})
        self.assertEqual(operation.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(3), call(6)])
        for context in contexts:
            context.close.assert_called_once()

    def test_response_timeout_classification(self):
        for label, matching, status, retry in [
            ("matching", True, None, True),
            ("mismatch", False, None, False),
            ("forbidden", True, 403, False),
            ("rate_limit", True, 429, False),
        ]:
            with self.subTest(label=label):
                page = MagicMock()
                listeners = {}
                page.on.side_effect = lambda event, fn: listeners.update({event: fn})
                cm = page.expect_response.return_value
                cm.__exit__.side_effect = PlaywrightTimeout("response")
                request = self.request(index="meclis-gundem" if matching else "meclis-karar")
                def action():
                    listeners["request"](request)
                    if status:
                        listeners["response"](SimpleNamespace(url=SEARCH, request=request, status=status))
                with self.assertRaises(RuntimeError) as caught:
                    wait_search_response(page, "meclis-gundem", lambda q: True, action, "test")
                self.assertEqual(isinstance(caught.exception, SearchTransientError), retry)
                self.assertEqual(page.remove_listener.call_count, 2)

    def test_action_timeout_not_retried(self):
        page = MagicMock()
        def action():
            raise PlaywrightTimeout("click")
        with self.assertRaises(RuntimeError) as caught:
            wait_search_response(page, "meclis-gundem", lambda q: True, action, "test")
        self.assertNotIsInstance(caught.exception, SearchTransientError)

    def test_successful_filtered_response(self):
        page = MagicMock()
        response = SimpleNamespace(ok=True, status=200)
        page.expect_response.return_value.__enter__.return_value = SimpleNamespace(value=response)
        self.assertIs(wait_search_response(page, "meclis-gundem", lambda q: True, lambda: None, "test"), response)
        self.assertEqual(page.remove_listener.call_count, 2)


class RecordExportTests(unittest.TestCase):
    setUp = PilotTests.setUp
    result = PilotTests.result
    window = PilotTests.window
    def test_export_requires_complete_window_and_excludes_buffer(self):
        w = self.window()
        with self.assertRaises(ValueError):
            w.target_records()
        w.add(self.result(2, [(3, self.lo + 1)]))
        self.assertEqual([h["id"] for h in w.target_records()], [2, 3])
