import unittest
from unittest.mock import Mock

from scripts.ibb_tarih_filtre import check_month


class MonthTest(unittest.TestCase):
    def setUp(self):
        self.page = Mock()
        self.request = Mock()
        self.request.post_data_json = {"queries": [{"indexUid": "meclis-karar"}]}
        self.reply = self.page.request.fetch.return_value
        self.result = {"indexUid": "meclis-karar", "totalHits": 1}
        self.reply.json.return_value = {"results": [self.result]}

    def run_month(self, timestamp):
        self.result["hits"] = [{"tarih": timestamp}]
        check_month(self.page, self.request, "meclis-karar", "tarih", 2025, 12)

    def test_december_starts_at_istanbul_midnight(self):
        self.run_month(1764536400000)
        query = self.page.request.fetch.call_args.kwargs["data"]["queries"][0]
        self.assertEqual(query["filter"], "tarih >= 1764536400000 AND tarih < 1767214800000")

    def test_next_year_excluded(self):
        with self.assertRaises(ValueError):
            self.run_month(1767214800000)

    def test_wrong_index(self):
        self.result["indexUid"] = "meclis-gundem"
        with self.assertRaises(ValueError):
            self.run_month(1764536400000)
