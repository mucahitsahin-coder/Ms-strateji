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


class NetworkTests(unittest.TestCase):
    def test_retry_once(self):
        from scripts.istirak_scan import read_public
        from unittest.mock import Mock,MagicMock
        op=Mock()
        url="https://ibb.istanbul/test"
        response=MagicMock()
        response.__enter__.return_value=response
        response.geturl.return_value=url
        response.read.return_value=b"ok"
        op.open.side_effect=[TimeoutError(),response]
        pauses=[]
        self.assertEqual(read_public(op,url,10,pauses.append,lambda _:None)[0],b"ok")
        self.assertEqual(pauses,[3])

    def test_limit_and_denial(self):
        from scripts.istirak_scan import read_public
        from urllib.error import HTTPError
        from unittest.mock import Mock
        url="https://ibb.istanbul/test"
        for status,headers,expected in [(403,{},1),(429,{},1),(503,{},2),(503,{"Retry-After":"60"},1)]:
            op=Mock()
            op.open.side_effect=HTTPError(url,status,"error",headers,None)
            with self.assertRaises(HTTPError):
                read_public(op,url,10,lambda _:None,lambda _:None)
            self.assertEqual(op.open.call_count,expected)

    def test_no_raw_message(self):
        from scripts.istirak_scan import reason
        self.assertEqual(reason(ValueError("Insufficient HTML text")),"INSUFFICIENT_HTML_TEXT")
        self.assertEqual(reason(ValueError("sensitive")),"OTHER")

    def test_redirect_rules(self):
        from scripts import istirak_scan as s
        from unittest.mock import Mock,MagicMock
        from email.message import Message
        from urllib.error import HTTPError
        url="https://ibb.istanbul/"
        for loc in ("/tr/","/private/","https://other.istanbul/"):
            def reply(path,body):
                r=MagicMock()
                r.__enter__.return_value=r
                r.geturl.return_value=path
                r.headers=Message()
                r.headers["Content-Type"]="text/html"
                r.read.return_value=body
                return r
            op=Mock()
            op.open.side_effect=[reply(url+"robots.txt",b"User-agent: *\nDisallow: /private/"),
                HTTPError(url,301,"Moved",{"Location":loc},None),
                reply(url+"tr/",b"<main>"+b"a"*250+b"</main>")]
            if loc=="/tr/":
                self.assertEqual(s.fetch_page(url,op,lambda _:None),"a"*250)
            else:
                with self.assertRaises(ValueError):
                    s.fetch_page(url,op,lambda _:None)
                self.assertEqual(op.open.call_count,2)

class ProfileTests(unittest.TestCase):
    html=b'<title>TEST | IBB</title><div parent-slug="test"><a href="#haberler"></a><a href="#iletisim"></a></div>'
    url="https://www.ibb.istanbul/test/"
    def test_identity_and_empty(self):
        from scripts.istirak_scan import profile
        for html in (self.html.replace(b'"test"',b'"other"'),b"",b"<title>TEST | IBB</title>"):
            with self.assertRaises(ValueError):
                profile(html,"utf-8",self.url)

    def test_directory_not_text(self):
        from scripts.istirak_scan import profile,DirectoryOnly
        from unittest.mock import Mock
        page=profile(self.html,"utf-8",self.url)
        self.assertIsInstance(page,DirectoryOnly)
        api=Mock()
        api.call.side_effect=[[row("test","DB-001")],None,[dict(agent_code="DB-001",source_metadata=page.metadata)]]
        def read(url):
            self.assertEqual(url,self.url)
            return page
        self.assertEqual(run(api,"pilot",read,lambda _:None),0)
        self.assertFalse(any(x.args[1]=="document_versions" for x in api.call.call_args_list))
        self.assertFalse(page.metadata["full_text"])

    def test_no_http_redirect(self):
        with self.assertRaises(ValueError):
            canonical_target(self.url,"http://www.ibb.istanbul/test/","test")

    def test_fallback_only_transient(self):
        from scripts import istirak_scan as s
        from unittest.mock import Mock,patch
        from urllib.error import HTTPError
        api=Mock()
        api.call.return_value=[dict(company_code=c,agent_code="IST-001",official_website="https://belbim.istanbul/",website_evidence_url=self.url)
                               for c in ["BELBIM","A","B","C","D"]]
        for error,n in [(TimeoutError(),6),(HTTPError(self.url,403,"denied",{},None),5)]:
            fetch=Mock(side_effect=[error]+[s.DirectoryOnly("BELBİM","belbim-as",["iletisim","haberler"])]*(n-5)+["x"*300]*4)
            with patch.object(s.time,"sleep"),patch.object(s,"save_directory") as save:
                self.assertEqual(s.run(api,"IST-001",fetch),6-n)
                self.assertEqual(save.call_count,n-5)
                self.assertEqual(fetch.call_count,n)
