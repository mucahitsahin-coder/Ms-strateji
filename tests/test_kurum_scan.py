import unittest
from datetime import date
from scripts.kurum_scan import pilot_rows,scheduled_rows,validate,run,canonical_target,fetch_page

def row(code,agent,kind="sube"):
    return {"unit_code":code,"unit_name":code,"unit_kind":kind,"agent_code":agent,
        "source_url":"https://www.ibb.istanbul/"+code,"roster_url":"https://www.ibb.istanbul/organizasyon"}
class Tests(unittest.TestCase):
    def test_pilot_one_each(self):
        rows=[row("a","DB-001"),row("b","DB-001","daire"),row("c","DB-002")]
        self.assertEqual({x["unit_code"] for x in pilot_rows(rows)},{"b","c"})
    def test_rotation_complete(self):
        rows=[row(str(i),"DB-001") for i in range(167)]
        from datetime import timedelta
        days=[date(2026,1,1)+timedelta(days=i) for i in range(34)]
        groups=[scheduled_rows(rows,d) for d in days]
        self.assertTrue(all(len(g)<=5 for g in groups))
        self.assertEqual({r["unit_code"] for g in groups for r in g},{r["unit_code"] for r in rows})
    def test_reject_unapproved(self):
        bad=row("a","DB-001")
        bad["source_url"]="https://other.istanbul/a"
        with self.assertRaises(ValueError): validate([bad])
    def test_reject_duplicate(self):
        a=row("a","DB-001")
        with self.assertRaises(ValueError): validate([a,a])
    def test_failed_source_does_not_stop(self):
        class Fake:
            def call(self,*args,**kw): return [row("a","DB-001"),row("b","DB-002")]
        seen=[]
        def fetch(url):
            seen.append(url)
            raise ValueError("test")
        self.assertEqual(run(Fake(),"pilot",fetch,lambda _:None),2)
        self.assertEqual(len(seen),2)

class RedirectTests(unittest.TestCase):
    def test_unit_canonical(self):
        self.assertEqual(canonical_target("https://www.ibb.istanbul/unit","https://ibb.istanbul/ibb/unit/","unit"),"https://ibb.istanbul/ibb/unit/")
    def test_disallow_other_host(self):
        with self.assertRaises(ValueError): canonical_target("https://www.ibb.istanbul/unit","https://other.istanbul/unit","unit")
    def test_disallow_generic_page(self):
        with self.assertRaises(ValueError): canonical_target("https://www.ibb.istanbul/unit","/","unit")
    def test_robots_canonical(self):
        self.assertEqual(canonical_target("https://www.ibb.istanbul/robots.txt","https://ibb.istanbul/robots.txt"),"https://ibb.istanbul/robots.txt")
    def test_live_fetch_model(self):
        from urllib.error import HTTPError
        from email.message import Message
        class Response:
            def __init__(self,url,body):
                self.url=url; self.body=body; self.headers=Message(); self.headers["Content-Type"]="text/html; charset=utf-8"
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def geturl(self): return self.url
            def read(self,n): return self.body[:n]
        class Opener:
            def open(self,req,timeout):
                url=req.full_url
                if url=="https://www.ibb.istanbul/unit":
                    h=Message(); h["Location"]="https://ibb.istanbul/ibb/unit/"
                    raise HTTPError(url,301,"Moved",h,None)
                if url.endswith("/robots.txt"):
                    return Response(url,b"User-agent: *\nAllow: /")
                return Response(url,b"<main><p>"+b"verified public text "*20+b"</p></main>")
        self.assertIn("verified public text",fetch_page("https://www.ibb.istanbul/unit",Opener(),lambda _:None))
