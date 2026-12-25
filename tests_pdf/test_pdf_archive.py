import os
import sys
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

# Tests do not contact any network. The runner installs the real dependencies.
try:
    import requests
except ImportError:
    sys.modules['requests'] = SimpleNamespace()
with patch.dict(os.environ, {'SUPABASE_URL':'https://test.supabase.co','SUPABASE_SECRET_KEY':'test'}):
    from scripts import pdf_archive as m

class ArchiveTests(unittest.TestCase):
    def test_known_sources_unicode(self):
        self.assertEqual(m.approved_url('https://iett.istanbul/BBImages/Slider/Image/bütçe.PDF','IETT-RAPOR'), 'https://iett.istanbul/BBImages/Slider/Image/b%C3%BCt%C3%A7e.PDF')
        self.assertEqual(m.approved_url('https://uploads.ibb.istanbul/uploads/test.pdf','IBB-GUNDEM'),'https://uploads.ibb.istanbul/uploads/test.pdf')
    def test_unsafe_url_rejected(self):
        base='https://iett.istanbul/BBImages/Slider/Image/'
        for url in [base+'../x.pdf',base+'%2fsecret.pdf',base+'%252fsecret.pdf',base+'x.pdf?key=1',base+'x.pdf#f',base+'x.pdf\\foo.pdf',base+'x.pdf\n', 'http://iett.istanbul/BBImages/Slider/Image/x.pdf','https://iett.istanbul.evil.test/BBImages/Slider/Image/x.pdf','https://x@iett.istanbul/BBImages/Slider/Image/x.pdf','https://uploads.ibb.istanbul/uploads/x.pdf']:
            with self.subTest(url=url), self.assertRaises(ValueError): m.approved_url(url,'IETT-RAPOR')
    def test_queue_source_and_limit(self):
        with patch.object(m,'SOURCE','IETT-RAPOR'), patch.object(m,'LIMIT',4), patch.object(m,'db') as db:
            db.return_value.json.side_effect=[[{'id':'1'}],[{'id':'2'}]]
            self.assertEqual(len(m.queue()),2)
            for call in db.call_args_list: self.assertEqual(call.kwargs['params']['source_code'],'eq.IETT-RAPOR')
            self.assertEqual(db.call_args_list[0].kwargs['params']['limit'],4)
            self.assertEqual(db.call_args_list[1].kwargs['params']['limit'],3)
    def test_capacity_fails_closed(self):
        with patch.object(m,'db') as db:
            for v in [{'db_bytes':10,'storage_bytes':None},{'db_bytes':m.DB_SOFT_LIMIT,'storage_bytes':0},{'db_bytes':10,'storage_bytes':m.STORAGE_SOFT_LIMIT-5}]:
                db.return_value.json.return_value=v
                with self.assertRaises(m.CapacityStop): m.check_capacity(6)
            db.return_value.json.return_value={'db_bytes':10,'storage_bytes':10}; m.check_capacity(6)
            db.side_effect=RuntimeError('offline')
            with self.assertRaises(m.CapacityStop): m.check_capacity()
    def test_capacity_does_not_burn_retry(self):
        with patch.object(m,'SOURCE','IETT-RAPOR'),patch.object(m,'check_capacity',side_effect=m.CapacityStop()),patch.object(m,'save') as save,patch.object(m,'download') as download:
            with self.assertRaises(m.CapacityStop): m.process({'source_code':'IETT-RAPOR','pdf_url':'url'})
            save.assert_not_called(); download.assert_not_called()
    def test_successful_pdf_uses_source_folder(self):
        import io
        from pypdf import PdfWriter
        b=io.BytesIO(); w=PdfWriter(); w.add_blank_page(width=100,height=100); w.write(b)
        row={'source_code':'IETT-RAPOR','pdf_url':'https://iett.istanbul/BBImages/Slider/Image/b.pdf','id':'id','retry_count':0,'status':'pending'}
        with patch.object(m,'SOURCE','IETT-RAPOR'),patch.object(m,'check_capacity'),patch.object(m,'download',return_value=b.getvalue()),patch.object(m,'db') as db,patch.object(m,'save') as save:
            self.assertTrue(m.process(row))
            self.assertTrue(db.call_args.args[1].startswith('/storage/v1/object/pdf-archive/IETT-RAPOR/'))
            self.assertEqual(save.call_args.args[1]['status'],'ocr_required')
            self.assertEqual(save.call_args.args[1]['page_count'],1)
if __name__=='__main__': unittest.main()
