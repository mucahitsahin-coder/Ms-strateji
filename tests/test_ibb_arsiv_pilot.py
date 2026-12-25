import unittest
from datetime import date

from scripts.ibb_arsiv_pilot import Window, same_query
from scripts.ibb_tarih_filtre import midnight_ms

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
    def test_outside_filter(self):
        with self.assertRaises(ValueError):
            self.window().add(self.result(2,[(3,self.bounds[1])]))
