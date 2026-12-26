"""Bounded, official IBB institutional-page pilot; no AI or PDF traversal."""
import hashlib
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from .istirak_scan import Api, fetch_page, public_url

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
            body=fetch(row["source_url"])
            save(api,row,body)
            print(row["agent_code"],row["unit_code"],"SAVED",len(body))
        except Exception as e:
            print(row["agent_code"],row["unit_code"],"FAILED",type(e).__name__,getattr(e,"code",""))
            failures+=1
        pause(2)
    print("ATTEMPTED",len(selected),"FAILED",failures)
    return failures

def main():
    api=Api(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SECRET_KEY"])
    if run(api,os.getenv("KURUM_MODE") or "daily"): raise SystemExit(1)

if __name__=="__main__": main()
