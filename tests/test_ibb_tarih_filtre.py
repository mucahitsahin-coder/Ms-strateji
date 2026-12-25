import unittest
from datetime import date, timedelta

from scripts.ibb_tarih_filtre import (
    covers_month, filter_window, midnight_ms, month_window, validate_result,
)


class DateFilterTest(unittest.TestCase):
    def setUp(self):
        self.first, self.after = month_window(2025, 12)
        self.lo, self.hi = midnight_ms(self.first), midnight_ms(self.after)
        self.query = {"indexUid": "meclis-karar", "q": "", "page": 1,
                      "sort": ["tarih:desc"], "filter": f"tarih >= {self.lo} AND tarih < {self.hi}"}
        self.result = {"indexUid": "meclis-karar", "page": 1, "hitsPerPage": 20,
                       "totalHits": 1, "totalPages": 1, "hits": [{"id": 1, "tarih": self.lo}]}

    def covers(self):
        return covers_month(self.query, "meclis-karar", "tarih", self.first, self.after)

    def validate(self):
        return validate_result(self.result, "meclis-karar", "tarih", (self.lo, self.hi))

    def test_istanbul_year_boundary(self):
        self.assertEqual((self.lo, self.hi), (1764536400000, 1767214800000))
        self.assertEqual(self.after, date(2026, 1, 1))
        self.assertTrue(self.covers())

    def test_leap_year(self):
        self.assertEqual(month_window(2024, 2), (date(2024, 2, 1), date(2024, 3, 1)))

    def test_inclusive_upper(self):
        self.assertEqual(filter_window([f"tarih >= {self.lo}", f"tarih <= {self.hi - 1}"], "tarih"), (self.lo, self.hi))

    def test_to_range(self):
        self.assertEqual(filter_window(f"tarih {self.lo} TO {self.hi - 1}", "tarih"), (self.lo, self.hi))

    def test_date_buffer(self):
        self.query["filter"] = f"tarih >= {midnight_ms(self.first - timedelta(days=1))} AND tarih <= {self.hi}"
        self.assertTrue(self.covers())

    def test_empty_query_or_partial_range(self):
        for value in (None, "", f"tarih >= {self.lo + 1} AND tarih < {self.hi}", f"tarih >= {self.lo} AND tarih < {self.hi - 1}"):
            self.query["filter"] = value
            self.assertFalse(self.covers())

    def test_other_filters_rejected(self):
        self.query["filter"] += " AND durum = 1"
        self.assertFalse(self.covers())

    def test_wrong_index(self):
        self.result["indexUid"] = "meclis-gundem"
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_page(self):
        self.result["page"] = 2
        with self.assertRaises(ValueError):
            self.validate()

    def test_next_year_excluded(self):
        self.result["hits"][0]["tarih"] = self.hi
        with self.assertRaises(ValueError):
            self.validate()

    def test_valid_empty(self):
        self.result.update(hits=[], totalHits=0, totalPages=0)
        self.assertEqual(self.validate(), [])
        self.result["totalPages"] = 1
        self.assertEqual(self.validate(), [])

    def test_false_empty_rejected(self):
        self.result["hits"] = []
        with self.assertRaises(ValueError):
            self.validate()

    def test_duplicate_id_rejected(self):
        self.result.update(hits=self.result["hits"] * 2, totalHits=2)
        with self.assertRaises(ValueError):
            self.validate()

    def test_missing_date_rejected(self):
        self.result["hits"][0].pop("tarih")
        with self.assertRaises(ValueError):
            self.validate()

    def test_inconsistent_page_count(self):
        self.result["totalPages"] = 2
        with self.assertRaises(ValueError):
            self.validate()


class ExactDateTests(unittest.TestCase):
    def test_utc_bounds_and_extra_filter_rejected(self):
        from datetime import date
        from scripts.ibb_tarih_filtre import exact_ui_query,ui_date_bounds
        start=end=date(2026,11,12)
        lo,hi=ui_date_bounds(start,end)
        self.assertEqual(hi-lo,1)
        query=dict(indexUid="meclis-karar",page=1,q="",sort=["tarih:desc"],
                   filter=f"tarih >= {lo} AND tarih < {hi}")
        self.assertTrue(exact_ui_query(query,"meclis-karar","tarih",start,end))
        self.assertFalse(exact_ui_query(dict(query,filter=query["filter"]+" AND id > 0"),"meclis-karar","tarih",start,end))
        self.assertFalse(exact_ui_query(dict(query,filter=f"tarih >= {lo-1} AND tarih < {hi}"),"meclis-karar","tarih",start,end))
