"""Bounded institutional-page snapshots; no AI calls or link traversal."""
import hashlib
import socket
from urllib.error import URLError
from urllib.parse import urljoin
import json
import os
import re
import time
from datetime import datetime
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

PROJECT = "https://wsmfqymouyptmvrktxgu.supabase.co"
UA = "MS-STRATEJI-Research/1.0"
MAX_BODY = 1_000_000
MAX_TEXT = 40_000
CAP = 350 * 1024 * 1024

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def public_url(url):
    p = urlsplit(url)
    if (p.scheme != "https" or not p.hostname or p.username or p.password
        or p.port not in (None, 443) or not p.hostname.endswith((".istanbul", ".gov.tr"))
        or p.fragment):
        raise ValueError("Unapproved URL")
    return p

class TextParser(HTMLParser):
    SKIP = {"script","style","noscript","nav","header","footer","form","svg","iframe","head"}
    BLOCK = {"p","div","section","article","main","h1","h2","h3","h4","li","tr","br"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = []
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip.append(tag)
        elif not self.skip and tag in self.BLOCK:
            self.parts.append("\n")
    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag in self.BLOCK:
            self.parts.append("\n")
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
    def text(self):
        lines = [" ".join(x.split()) for x in "".join(self.parts).splitlines()]
        return "\n".join(x for x in lines if x)

def extract(raw, charset="utf-8"):
    parser = TextParser()
    parser.feed(raw.decode(charset, errors="replace"))
    result = parser.text()
    if len(result) < 200:
        raise ValueError("Insufficient HTML text")
    if len(result) > MAX_TEXT:
        result = result[:MAX_TEXT] + "\n[METIN KAPSAM SINIRI: devamı okunmadı]"
    return result

class DirectoryOnly:
    """Official navigation record. Never a text version."""
    def __init__(self, title, slug, sections):
        self.metadata = {"scope":"official_directory_only", "page_title":title,
                         "slug":slug, "sections":sections, "full_text":False}

def profile(raw, charset, url):
    p=public_url(url)
    if p.hostname in {"ibb.istanbul","www.ibb.istanbul"}:
        html=raw.decode(charset,errors="replace")
        slug=p.path.strip("/")
        ids=re.findall(r'\bparent-slug="([a-z0-9-]+)"',html)
        if ids:
            title=re.search(r'<title[^>]*>([^<>]{1,160})\s*\| IBB</title>',html)
            sections=sorted(set(re.findall(r'href="#([a-z-]{2,40})"',html)))
            if ids != [slug] or not title or len(sections)<2:
                raise ValueError("Directory mismatch")
            if not re.search(r'<(?:article|p)\b',html,re.I):
                return DirectoryOnly(title[1].strip(),slug,sections)
            try:
                return extract(raw,charset)
            except ValueError as exc:
                if str(exc)!="Insufficient HTML text": raise
                return DirectoryOnly(title[1].strip(),slug,sections)
    return extract(raw,charset)

def save_directory(api,row,page):
    unit="unit_code" in row
    code=("IBB-BIRIM-"+row["unit_code"].upper() if unit else "ISTIRAK-"+row["company_code"])
    url=row["source_url"] if unit else row["official_website"]
    if public_url(url).path.strip("/") != page.metadata["slug"]:
        raise ValueError("Directory mismatch")
    api.capacity()
    api.call("POST","discovered_documents",{"on_conflict":"source_code,document_url"},{
        "source_code":code,"agent_code":row["agent_code"],
        "title":row["unit_name"] if unit else row["company_name"],
        "document_url":url,"listing_url":row.get("roster_url") or url,
        "status":"discovered","source_metadata":page.metadata
    },"resolution=ignore-duplicates,return=minimal")
    result=api.call("GET","discovered_documents",{"source_code":"eq."+code,
        "document_url":"eq."+url,"select":"id,agent_code,source_metadata"})
    if len(result)!=1 or result[0]["agent_code"]!=row["agent_code"]:
        raise ValueError("Directory mismatch")
    if result[0]["source_metadata"]!=page.metadata:
        raise ValueError("Directory changed")

def transient(e):
    if isinstance(e, HTTPError):
        return e.code in (408,502,503,504) and not (e.headers or {}).get("Retry-After")
    cause = getattr(e, "reason", e)
    return isinstance(cause, (TimeoutError, ConnectionResetError)) or (
        isinstance(cause, socket.gaierror) and cause.errno == socket.EAI_AGAIN)

def read_public(opener, target, limit, sleep, before):
    for attempt in range(2):
        before(target)
        try:
            req = Request(target, headers={"User-Agent":UA,"Accept-Encoding":"identity"})
            with opener.open(req, timeout=10) as r:
                if r.geturl() != target:
                    raise ValueError("Unexpected redirect")
                body = r.read(limit+1)
                if len(body)>limit:
                    raise ValueError("Response too large")
                return body,r.headers
        except (URLError, OSError) as e:
            if attempt or not transient(e):
                raise
            if isinstance(e, HTTPError):
                e.close()
            sleep(3)

def reason(e):
    if isinstance(e,HTTPError):
        return "HTTP_" + str(e.code)
    if transient(e):
        return "NETWORK_TRANSIENT"
    if isinstance(e,URLError):
        return "NETWORK_OTHER"
    allowed = {
        "Unexpected redirect","Response too large","Robots policy denies access",
        "Robots delay exceeds batch budget","Insufficient HTML text","HTML expected",
        "Redirect outside approved IBB host or path","Unexpected robots target",
        "Redirect loses unit identity","Unapproved URL","DB capacity guard",
        "Document routing mismatch","Unit routing mismatch","Version unverified",
        "Version not verified","Redirect blocked","Directory mismatch","Directory changed"
    }
    return str(e).upper().replace(" ","_") if str(e) in allowed else "OTHER"

def fetch_page(url, opener=None, sleep=time.sleep):
    p = public_url(url)
    opener = opener or build_opener(NoRedirect())
    robots_url = urlunsplit((p.scheme, p.netloc, "/robots.txt", "", ""))
    delay = 1
    policy = None
    def before(target):
        if policy and not policy.can_fetch(UA,target):
            raise ValueError("Robots policy denies access")
        sleep(max(1,delay))
    def get(target, limit):
        robots_request = target == robots_url
        for hop in range(3):
            try:
                return read_public(opener,target,limit,sleep,
                                   (lambda _:None) if robots_request else before)
            except HTTPError as e:
                location = (e.headers or {}).get("Location")
                if hop == 2 or e.code not in (301,302,307,308) or not location:
                    raise
                dest = urljoin(target,location)
                parsed = public_url(dest)
                if (parsed.netloc != p.netloc or parsed.query or
                    (robots_request and parsed.path.rstrip("/") != "/robots.txt")):
                    raise ValueError("Redirect blocked")
                e.close()
                target = dest
    try:
        robots, _ = get(robots_url, 100_000)
    except HTTPError as e:
        if e.code != 404:
            raise
    else:
        policy = RobotFileParser()
        policy.parse(robots.decode("utf-8", errors="replace").splitlines())
        if not policy.can_fetch(UA, url):
            raise ValueError("Robots policy denies access")
        delay = policy.crawl_delay(UA) or 1
        rate = policy.request_rate(UA)
        if rate:
            delay = max(delay, rate.seconds / rate.requests)
        if delay > 15:
            raise ValueError("Robots delay exceeds batch budget")
    raw, headers = get(url, MAX_BODY)
    if headers.get_content_type() != "text/html":
        raise ValueError("HTML expected")
    return profile(raw, headers.get_content_charset() or "utf-8",url)

class Api:
    def __init__(self, base, key):
        if base.rstrip("/") != PROJECT or not key or not (key.startswith("sb_secret_") or key.count(".") == 2):
            raise ValueError("Supabase config")
        self.headers = {"apikey":key, "Content-Type":"application/json"}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = "Bearer " + key
        self.opener = build_opener(NoRedirect())
    def call(self, method, endpoint, params=None, data=None, prefer=None):
        u = PROJECT + "/rest/v1/" + endpoint
        if params: u += "?" + urlencode(params)
        headers = dict(self.headers)
        if prefer: headers["Prefer"] = prefer
        with self.opener.open(Request(u, data=None if data is None else json.dumps(data).encode(),headers=headers,method=method), timeout=30) as r:
            raw = r.read(500_001)
            if len(raw) > 500_000: raise ValueError("DB response too large")
            return json.loads(raw) if raw else None
    def capacity(self):
        n = self.call("POST","rpc/ms_arsiv_kapasite",data={})
        if type(n) is not int or not 0 <= n < CAP:
            raise ValueError("DB capacity guard")
    def save(self, row, text):
        code = "ISTIRAK-" + row["company_code"]
        url = row["official_website"]
        key = {"source_code":"eq."+code,"document_url":"eq."+url}
        self.capacity()
        self.call("POST","discovered_documents",{"on_conflict":"source_code,document_url"},{
            "source_code":code,"agent_code":row["agent_code"],"title":row["company_name"]+" – resmi kaynak",
            "document_url":url,"listing_url":url,"status":"discovered",
            "source_metadata":{"source_kind":row["website_source_kind"],"evidence_url":row["website_evidence_url"],
                               "scope":"institutional_page_snapshot"}
        }, "resolution=ignore-duplicates,return=minimal")
        rows = self.call("GET","discovered_documents",{**key,"select":"id,agent_code"})
        if len(rows)!=1 or rows[0]["agent_code"] != row["agent_code"]:
            raise ValueError("Document routing mismatch")
        data = text.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        self.call("POST","document_versions",{"on_conflict":"document_id,sha256"},{
            "document_id":rows[0]["id"],"sha256":digest,"byte_count":len(data),
            "content_type":"text/plain","content_text":text,"analysis_status":"pending"
        }, "resolution=ignore-duplicates,return=minimal")
        saved = self.call("GET","document_versions",{"document_id":"eq."+rows[0]["id"],"sha256":"eq."+digest,"select":"id"})
        if len(saved)!=1: raise ValueError("Version not verified")

FALLBACKS = {
    "BELBIM": "https://ibb.istanbul/belbim-as/",
    "BOGAZICI-YONETIM": "https://ibb.istanbul/bogazici-yonetim-as/",
}

def group_for(day):
    return "IST-%03d" % (day.toordinal()%6+1)

def run(api, group, fetch=fetch_page):
    if not re.fullmatch(r"IST-00[1-6]",group): raise ValueError("Bad group")
    rows = api.call("GET","ms_istirak_katalogu",{
        "select":"company_code,company_name,agent_code,official_website,website_evidence_url,website_source_kind",
        "agent_code":"eq."+group,"source_status":"in.(verified,pilot_passed)",
        "order":"company_code.asc","limit":"6"})
    if len(rows)!=5 or len({r["company_code"] for r in rows})!=5:
        raise ValueError("Expected 5 verified sources")
    failures=0
    for row in rows:
        try:
            if row["agent_code"]!=group or not re.fullmatch(r"[A-Z0-9-]+",row["company_code"]):
                raise ValueError("Bad routing")
            if not row["website_evidence_url"]: raise ValueError("Evidence missing")
            try:
                text=fetch(row["official_website"])
            except OSError as exc:
                alternate=FALLBACKS.get(row["company_code"])
                if not alternate or not transient(exc):
                    raise
                print(row["company_code"],"PRIMARY_UNAVAILABLE",reason(exc))
                row=dict(row,official_website=alternate,website_source_kind="municipality_profile",
                         website_evidence_url=alternate)
                text=fetch(alternate)
                if not isinstance(text,DirectoryOnly):
                    raise ValueError("Directory mismatch")
            if isinstance(text,DirectoryOnly):
                save_directory(api,row,text)
                print(row["company_code"],"DIRECTORY_ONLY")
                continue
            api.save(row,text)
            print(row["company_code"],"SAVED",len(text))
        except Exception as e:
            failures+=1
            print(row["company_code"],"FAILED",type(e).__name__,reason(e))
        time.sleep(1)
    return failures

def main():
    group=os.getenv("ISTIRAK_GROUP") or group_for(datetime.now(ZoneInfo("Europe/Istanbul")).date())
    api=Api(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SECRET_KEY"])
    if run(api,group):
        raise SystemExit(1)

if __name__=="__main__":
    main()
