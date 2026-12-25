import unittest
from datetime import date
from scripts.ibb_arsiv_payload import payload, clean_html
from scripts.ibb_tarih_filtre import midnight_ms


class ArchivePayloadTest(unittest.TestCase):
    def setUp(self):
        self.stamp = midnight_ms(date(2026, 6, 3))
        self.hit = dict(id=32094, _meilisearch_id="meclis-karar-32094",
                        slug="ornek-karar", tarih=self.stamp, ozet="Örnek karar",
                        kararNo="123", dosyaNo="456",
                        detay="<p>Örnek belgenin karar metni ve resmi kaynak bilgisi yer almaktadır.</p>",
                        updatedAt="2026-06-04T01:20:00Z", publishedAt=self.stamp)

    def test_decision_mapping_and_stable_text(self):
        first = payload("meclis-karar", self.hit, 2026, 6)
        altered = dict(self.hit, detay="<p><span>Örnek belgenin karar metni ve resmi kaynak bilgisi yer almaktadır.</span></p>", _formatted={"detay": "vurgulu"})
        self.assertEqual(first, payload("meclis-karar", altered, 2026, 6))
        self.assertEqual(first["p_kimlik"], "32094")
        self.assertEqual(first["p_tarih"], "2026-06-03")
        self.assertEqual(first["p_karar_no"], "123")

    def test_agenda_no_invented_pdf_url(self):
        data = dict(id=6109, slug="ornek-gundem", baslama=self.stamp,
                    aciklama="Örnek gündem", files=[{"id": 5247, "title": "Komisyon raporu"}])
        record = payload("meclis-gundem", data, 2026, 6)
        self.assertNotIn("p_metin", record)
        self.assertEqual(record["p_metadata"]["file_refs"], [{"id": "5247", "title": "Komisyon raporu"}])

    def test_buffer_and_invalid_slug_rejected(self):
        for edits in ({"tarih": self.stamp - 4*86400000}, {"slug": "../other"}, {"_meilisearch_id": "meclis-karar-1"}, {"detay": "<div>eksik</div>"}):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                payload("meclis-karar", dict(self.hit, **edits), 2026, 6)

    def test_clean_html_no_script(self):
        self.assertEqual(clean_html("<p>A&nbsp;B</p><script>bad</script><p>C</p>"), "A B\nC")


class DryRunTest(unittest.TestCase):
    setUp = ArchivePayloadTest.setUp
    def test_preparation_requires_complete_unique_records(self):
        from scripts.ibb_arsiv_dry_run import prepare
        row = {"durum": "TAMAMLANDI", "hedef_ay": 1}
        self.assertEqual(len(prepare(row, [self.hit], "meclis-karar", 2026, 6)), 1)
        with self.assertRaises(ValueError):
            prepare(dict(row, hedef_ay=2), [self.hit], "meclis-karar", 2026, 6)
        with self.assertRaises(ValueError):
            prepare(dict(row, hedef_ay=2), [self.hit, self.hit], "meclis-karar", 2026, 6)
        with self.assertRaises(ValueError):
            prepare(dict(row, durum="KONTROL_GEREKIYOR"), [self.hit], "meclis-karar", 2026, 6)
