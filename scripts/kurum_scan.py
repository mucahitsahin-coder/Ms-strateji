"""Bounded, official IBB institutional-page pilot; no AI or PDF traversal."""
import hashlib
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.error import HTTPError
from urllib.parse import urljoin, urlunsplit
from urllib.request import build_opener
from urllib.robotparser import RobotFileParser
from .istirak_scan import Api, public_url, NoRedirect, UA, MAX_BODY, profile, DirectoryOnly, save_directory, read_public, reason

HOSTS={"www.ibb.istanbul","ibb.istanbul"}

def canonical_target(current, location, slug=None):
    target=urljoin(current,location)
    p=public_url(target)
    if p.hostname not in HOSTS or p.query:
        raise ValueError("Redirect outside approved IBB host or path")
    segments=p.path.strip("/").split("/")
    if slug is None:
        if segments!=["robots.txt"]: raise ValueError("Unexpected robots target")
    elif slug not in segments:
        raise ValueError("Redirect loses unit identity")
    return target

def canonical_get(url, limit, opener, slug=None, before=lambda _:None, sleep=time.sleep):
    target=url
    for attempt in range(3):
        try:
            return read_public(opener,target,limit,sleep,before)
        except HTTPError as e:
            if e.code not in (301,302,307,308) or attempt==2 or not e.headers.get("Location"):
                raise
            target=canonical_target(target,e.headers["Location"],slug)
    raise ValueError("Redirect limit")

def fetch_page(url, opener=None, sleep=time.sleep):
    p=public_url(url)
    if p.hostname not in HOSTS: raise ValueError("Unapproved unit host")
    slug=p.path.strip("/").split("/")[-1]
    if not slug: raise ValueError("Missing unit identity")
    opener=opener or build_opener(NoRedirect())
    policies={}
    def before(target):
        t=public_url(target)
        origin=(t.scheme,t.netloc)
        if origin not in policies:
            robots_url=urlunsplit((t.scheme,t.netloc,"/robots.txt","",""))
            try:
                data,_=canonical_get(robots_url,100_000,opener,sleep=sleep)
            except HTTPError as e:
                if e.code!=404: raise
                policies[origin]=None
            else:
                policy=RobotFileParser()
                policy.parse(data.decode("utf-8",errors="replace").splitlines())
                policies[origin]=policy
        policy=policies[origin]
        delay=1
        if policy:
            if not policy.can_fetch(UA,target): raise ValueError("Robots policy denies access")
            delay=max(1,policy.crawl_delay(UA) or 1)
            rate=policy.request_rate(UA)
            if rate: delay=max(delay,rate.seconds/rate.requests)
            if delay>15: raise ValueError("Robots delay exceeds batch budget")
        sleep(delay)
    raw,headers=canonical_get(url,MAX_BODY,opener,slug,before,sleep)
    if headers.get_content_type()!="text/html": raise ValueError("HTML expected")
    return profile(raw,headers.get_content_charset() or "utf-8",url)


BATCH = 5

def pilot_rows(rows):
    chosen = {}
    for row in sorted(rows, key=lambda r:(r["unit_kind"]!="daire",r["unit_code"])):
        chosen.setdefault(row["agent_code"],row)
    return list(chosen.values())

def scheduled_rows(rows, day):
    ordered=sorted(rows,key=lambda r:r["unit_code"])
    chunks=(len(ordered)+BATCH-1)//BATCH
    start=(day.toordinal()%chunks)*BATCH
    return ordered[start:start+BATCH]

def validate(rows):
    if not rows or len(rows)>500 or len({r["unit_code"] for r in rows})!=len(rows):
        raise ValueError("Invalid catalogue")
    for row in rows:
        p=public_url(row["source_url"])
        if p.hostname not in ("www.ibb.istanbul","ibb.istanbul") or not row["roster_url"]:
            raise ValueError("Source outside official IBB roster")
        if not re.fullmatch(r"[a-z0-9-]+",row["unit_code"]):
            raise ValueError("Invalid unit code")

def save(api,row,body):
    url=row["source_url"]
    code="IBB-BIRIM-"+row["unit_code"].upper()
    api.capacity()
    api.call("POST","discovered_documents",{"on_conflict":"source_code,document_url"},{
        "source_code":code,"agent_code":row["agent_code"],"title":row["unit_name"],
        "document_url":url,"listing_url":row["roster_url"],"status":"discovered",
        "source_metadata":{"scope":"institutional_page_snapshot","unit_kind":row["unit_kind"],"roster_url":row["roster_url"]}
    },"resolution=ignore-duplicates,return=minimal")
    matches=api.call("GET","discovered_documents",{"source_code":"eq."+code,"document_url":"eq."+url,"select":"id,agent_code"})
    if len(matches)!=1 or matches[0]["agent_code"]!=row["agent_code"]:
        raise ValueError("Unit routing mismatch")
    data=body.encode("utf-8")
    digest=hashlib.sha256(data).hexdigest()
    api.call("POST","document_versions",{"on_conflict":"document_id,sha256"},{ 
        "document_id":matches[0]["id"],"sha256":digest,"byte_count":len(data),"content_type":"text/plain",
        "content_text":body,"analysis_status":"pending"
    },"resolution=ignore-duplicates,return=minimal")
    if len(api.call("GET","document_versions",{"document_id":"eq."+matches[0]["id"],"sha256":"eq."+digest,"select":"id"}))!=1:
        raise ValueError("Version unverified")

def run(api, mode, fetch=fetch_page, pause=time.sleep):
    if mode not in ("pilot","daily"): raise ValueError("Bad mode")
    rows=api.call("GET","ms_kurum_birim_katalogu",{
        "select":"unit_code,unit_name,unit_kind,agent_code,source_url,roster_url",
        "source_status":"eq.verified_listing","limit":"501","order":"unit_code.asc"})
    validate(rows)
    selected=pilot_rows(rows) if mode=="pilot" else scheduled_rows(rows,datetime.now(ZoneInfo("Europe/Istanbul")).date())
    if mode=="pilot" and len(selected)>20: raise ValueError("Pilot exceeds bound")
    failures=0
    for row in selected:
        try:
            row=dict(row,source_url=row["source_url"].rstrip("/")+"/")
            body=fetch(row["source_url"])
            if isinstance(body,DirectoryOnly):
                save_directory(api,row,body)
                print(row["agent_code"],row["unit_code"],"DIRECTORY_ONLY")
                continue
            save(api,row,body)
            print(row["agent_code"],row["unit_code"],"SAVED",len(body))
        except Exception as e:
            print(row["agent_code"],row["unit_code"],"FAILED",type(e).__name__,reason(e))
            failures+=1
        pause(2)
    print("ATTEMPTED",len(selected),"FAILED",failures)
    return failures

def main():
    api=Api(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SECRET_KEY"])
    if run(api,os.getenv("KURUM_MODE") or "daily"): raise SystemExit(1)

if __name__=="__main__": main()
