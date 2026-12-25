import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
with patch.dict(os.environ, {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_SECRET_KEY": "sb_secret_test"}):
    import pdf_archive as archive

class SayistayTests(unittest.TestCase):
    def test_confirmed_public_downloads(self):
        for url in (
            "https://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi",
            "https://www.sayistay.gov.tr/reports/download/47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski",
            "https://www.sayistay.gov.tr/reports/download/2Mgpb5XYjy-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/legKNe2ov2-istanbul-buyuksehir-belediyesi",
            "https://www.sayistay.gov.tr/reports/download/p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett",
        ):
            with self.subTest(url=url):
                self.assertEqual(archive.approved_url(url, "SAYISTAY-RAPOR"), url)
                with self.assertRaises(ValueError):
                    archive.approved_url(url, "IBB-GUNDEM")

    def test_reject_non_allowlisted_urls(self):
        for url in (
            "https://www.sayistay.gov.tr/reports/download/unlisted",
            "https://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi?x=1",
            "https://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi#page=1",
            "https://www.sayistay.gov.tr.evil.example/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi",
            "http://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                archive.approved_url(url, "SAYISTAY-RAPOR")

    def test_queue_isolation(self):
        with patch.object(archive, "SOURCE", "SAYISTAY-RAPOR"), patch.object(archive, "db") as db:
            db.return_value.json.return_value = []
            self.assertEqual(archive.queue(), [])
            for call in db.call_args_list:
                self.assertEqual(call.kwargs["params"]["source_code"], "eq.SAYISTAY-RAPOR")
