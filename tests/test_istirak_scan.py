import unittest
from datetime import date,timedelta
from scripts import istirak_scan as s
from unittest.mock import patch

class Tests(unittest.TestCase):
    def test_group_rotation(self):
        day=date(2026,12,26)
        self.assertEqual(len({s.group_for(day+timedelta(days=i)) for i in range(6)}),6)
    def test_urls(self):
        self.assertEqual(s.public_url("https://ibb.istanbul/guven-su-as/").hostname,"ibb.istanbul")
        for u in ("http://ibb.istanbul","https://ibb.istanbul.evil.com/","https://user@ibb.istanbul/","https://ibb.istanbul:123/","https://localhost/"):
            with self.assertRaises(ValueError): s.public_url(u)
    def test_extract(self):
        raw=("<html><head><title>bad</title></head><body><nav>nav text</nav><main><p>"+("Hizmet bilgisi "*30)+"</p></main><script>bad</script></body></html>").encode()
        text=s.extract(raw)
        self.assertNotIn("bad",text);self.assertNotIn("nav text",text)
        self.assertIn("Hizmet bilgisi",text)
    def test_short(self):
        with self.assertRaises(ValueError): s.extract(b"<p>short</p>")
    def test_bound(self):
        self.assertIn("KAPSAM SINIRI",s.extract(("<p>"+"x"*50000+"</p>").encode()))
    def test_run(self):
        class Api:
            def call(self,*a,**kw):
                return [dict(company_code="C"+str(i),agent_code="IST-001",official_website="https://ibb.istanbul/",website_evidence_url="https://ibb.istanbul/") for i in range(5)]
            def save(self,row,text):
                seen.append(row["company_code"])
        seen=[]
        with patch.object(s.time,"sleep"):
            self.assertEqual(s.run(Api(),"IST-001",lambda url:"x"*300),0)
        self.assertEqual(len(seen),5)
    def test_bad_group(self):
        with self.assertRaises(ValueError): s.run(None,"IST-999")
    def test_no_extra_rows(self):
        class Api:
            def call(self,*a): return []
        with self.assertRaises(ValueError): s.run(Api(),"IST-001")
    def test_capacity(self):
        a=s.Api(s.PROJECT,"sb_secret_test")
        with patch.object(a,"call",return_value=s.CAP):
            with self.assertRaises(ValueError): a.capacity()
    def test_version_idempotence(self):
        a=s.Api(s.PROJECT,"sb_secret_test")
        row={"company_code":"C0","company_name":"C0","agent_code":"IST-001","official_website":"https://ibb.istanbul/","website_evidence_url":"https://ibb.istanbul/","website_source_kind":"municipality_profile"}
        with patch.object(a,"call",side_effect=[1,None,[{"id":"id","agent_code":"IST-001"}],None,[{"id":"v"}]]) as call:
            a.save(row,"x"*300)
            self.assertEqual(call.call_args_list[1].args[-1],"resolution=ignore-duplicates,return=minimal")
            self.assertEqual(call.call_args_list[3].args[-1],"resolution=ignore-duplicates,return=minimal")

if __name__=="__main__": unittest.main()
