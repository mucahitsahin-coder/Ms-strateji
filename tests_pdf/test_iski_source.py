import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
with patch.dict(os.environ, {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_SECRET_KEY": "test-only"}):
    import pdf_archive as archive

class IskiSourceTest(unittest.TestCase):
    def test_official_pdf(self):
        url = "https://cdn.iski.istanbul/uploads/2025_MDB_Raporu_3be9ff342b.pdf"
        self.assertEqual(archive.approved_url(url, "ISKI-RAPOR"), url)

    def test_utf8_encoding(self):
        self.assertEqual(archive.approved_url("https://cdn.iski.istanbul/uploads/İSKİ rapor.pdf", "ISKI-RAPOR"), "https://cdn.iski.istanbul/uploads/%C4%B0SK%C4%B0%20rapor.pdf")

    def test_reject_incorrect_source_and_path(self):
        for url in ("https://cdn.iski.istanbul.evil.example/uploads/a.pdf",
                    "https://cdn.iski.istanbul/uploads/%2fetc.pdf",
                    "https://cdn.iski.istanbul/uploads/../a.pdf",
                    "https://cdn.iski.istanbul/uploads/a.pdf?x=1",
                    "http://cdn.iski.istanbul/uploads/a.pdf"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                archive.approved_url(url, "ISKI-RAPOR")
        with self.assertRaises(ValueError):
            archive.approved_url("https://cdn.iski.istanbul/uploads/a.pdf", "IETT-RAPOR")

    def test_queue_isolation(self):
        with patch.object(archive, "SOURCE", "ISKI-RAPOR"), patch.object(archive, "LIMIT", 2), patch.object(archive, "db") as db:
            db.return_value.json.return_value = []
            archive.queue()
            self.assertTrue(db.call_args_list)
            for call in db.call_args_list:
                self.assertEqual(call.kwargs["params"]["source_code"], "eq.ISKI-RAPOR")


    def test_public_strategy_portal(self):
        for url in (
            "https://www.sp.gov.tr/wp-content/uploads/2026/10/GrUqOstratejik_plan_2026_2030.pdf",
            "https://www.sp.gov.tr/wp-content/uploads/2026/11/iski_26_pp.pdf",
            "https://www.sp.gov.tr/wp-content/uploads/2026/11/iski_frr_25.pdf",
        ):
            self.assertEqual(archive.approved_url(url, "ISKI-SP-RAPOR"), url)
        for url in ("https://www.sp.gov.tr/wp-content/uploads/2026/11/other.pdf",
                    "https://www.sp.gov.tr.evil.example/wp-content/uploads/2026/11/iski_26_pp.pdf",
                    "https://www.sp.gov.tr/wp-content/uploads/2026/11/iski_26_pp.pdf?x=1"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                archive.approved_url(url, "ISKI-SP-RAPOR")
