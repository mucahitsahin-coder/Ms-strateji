import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
with patch.dict(os.environ, {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_SECRET_KEY": "sb_secret_test"}):
    import pdf_ocr as ocr


def response(rows):
    result = Mock()
    result.status_code = 200
    result.json.return_value = rows
    return result


class OcrQueueTests(unittest.TestCase):
    def test_skips_completed_document(self):
        first = {"id": "old", "sha256": "a", "page_count": 2, "page_contents": [{"page": 1, "ocr_required": True}, {"page": 2, "ocr_required": True}]}
        second = {"id": "new", "sha256": "b", "page_count": 3, "page_contents": [{"page": 1, "ocr_required": False}, {"page": 2, "ocr_required": True}, {"page": 3, "ocr_required": True}]}
        with patch.object(ocr, "SOURCE", "ALL"), patch.object(ocr.requests, "get", side_effect=[response([first]), response([{"page_number": 1}, {"page_number": 2}]), response([second]), response([{"page_number": 2}])]) as get:
            record, expected, completed = ocr.get_pdf()
            self.assertEqual(record["id"], "new")
            self.assertEqual(expected - completed, {3})
            self.assertEqual(get.call_args_list[2].kwargs["params"]["offset"], 1)
            self.assertEqual(get.call_args_list[3].kwargs["params"]["pdf_sha256"], "eq.b")

    def test_source_scoped_and_empty_queue(self):
        with patch.object(ocr, "SOURCE", "ISKI-SP-RAPOR"), patch.object(ocr.requests, "get", return_value=response([])) as get:
            self.assertIsNone(ocr.get_pdf())
            self.assertEqual(get.call_args.kwargs["params"]["source_code"], "eq.ISKI-SP-RAPOR")

    def test_missing_page_metadata_fallback(self):
        self.assertEqual(ocr.expected_pages({"page_count": 3, "page_contents": []}), {1, 2, 3})
