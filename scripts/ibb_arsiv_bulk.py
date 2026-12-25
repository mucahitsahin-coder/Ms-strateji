"""Controlled monthly archive writer. No model calls; no agenda PDF downloads."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

from playwright.sync_api import sync_playwright
from scripts.ibb_arsiv_payload import payload, SOURCE_CODES
from scripts.ibb_arsiv_pilot import pilot, WindowCapacityError
from scripts.ibb_tarih_filtre import SOURCES, ZONE, month_window, run_with_retry, SearchTransientError, ui_date_bounds

PROJECT_URL = "https://wsmfqymouyptmvrktxgu.supabase.co"
QUEUE = "ms_arsiv_ay_kuyrugu"
INDEX = {v: k for k, v in SOURCE_CODES.items()}
PILOT = (("IBB-KARAR", "2019-06-01"), ("IBB-GUNDEM", "2019-06-01"))
REPAIR = ("IBB-KARAR", "2026-11-01")
TRANSIENT = {408, 500, 502, 503, 504}
TERMINAL = {"completed", "empty"}
MAX_ATTEMPTS = 4
MAX_BYTES = 1_500_000
DB_SOFT_LIMIT = 350 * 1024 * 1024


class CapacityLimit(RuntimeError):
    pass


class ApiFailure(RuntimeError):
    def __init__(self, status=None):
        self.status = status
        super().__init__(f"Supabase HTTP {status}" if status else "Supabase transport error")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Api:
    def __init__(self, url, key, *, opener=None, sleep=time.sleep):
        if url.rstrip("/") != PROJECT_URL:
            raise ValueError("Supabase proje adresi doğrulanmadı")
        if not key or not (key.startswith("sb_secret_") or key.count(".") == 2):
            raise ValueError("Sunucu anahtarı eksik veya geçersiz")
        self.headers = {"apikey": key, "Content-Type": "application/json",
                        "User-Agent": "MS-STRATEJI-Archive/1.0"}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = "Bearer " + key
        self.opener = opener or build_opener(NoRedirect())
        self.sleep = sleep

    def request(self, method, endpoint, params=None, data=None, prefer=None):
        url = PROJECT_URL + "/rest/v1/" + endpoint
        if params:
            url += "?" + urlencode(params)
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        body = None if data is None else json.dumps(data, ensure_ascii=False).encode()
        for attempt in range(3):
            try:
                with self.opener.open(Request(url, data=body, headers=headers, method=method), timeout=60) as response:
                    raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("API yanıtı çok büyük")
                return json.loads(raw)
            except HTTPError as exc:
                error = ApiFailure(exc.code)
                if exc.code not in TRANSIENT or attempt == 2:
                    raise error from None
            except (URLError, TimeoutError, ConnectionError):
                if attempt == 2:
                    raise ApiFailure() from None
            self.sleep(3 * 2 ** attempt)

    def windows(self):
        rows = self.request("GET", QUEUE, {"select": "*", "order": "month_start.desc,source_code.asc", "limit": "192"})
        if not isinstance(rows, list) or len(rows) != 192:
            raise ValueError("Kuyrukta 192 pencere bekleniyor")
        return rows

    def patch(self, row, **updates):
        output = self.request("PATCH", QUEUE, {"source_code": "eq."+row["source_code"],
                                             "month_start": "eq."+row["month_start"]},
                              updates, "return=representation")
        if not isinstance(output,list) or len(output)!=1 or any(output[0].get(k)!=v for k,v in updates.items() if k!="checked_at"):
            raise ValueError("Kuyruk güncellemesi doğrulanmadı")
        return output[0]

    def check_capacity(self):
        size = self.request("POST", "rpc/ms_arsiv_kapasite", data={})
        if type(size) is not int or size < 0:
            raise ValueError("Veritabani boyutu dogrulanamadi")
        if size >= DB_SOFT_LIMIT:
            raise CapacityLimit("Veritabani koruma sinirina ulasildi (350 MiB)")
        return size

    def save(self, records):
        self.check_capacity()
        results = self.request("POST", "rpc/ms_arsiv_grup_kaydet", data={"p_records":records})
        if not isinstance(results,list) or len(results)!=len(records):
            raise ValueError("Eksik kayıt yanıtı")
        for result, record in zip(results,records):
            if (result.get("external_id")!=record["p_kimlik"] or result.get("kaynak")!=record["p_kaynak"]
                or result.get("islem") not in ("YENI_BELGE","MEVCUT_BELGE")
                or result.get("yeni_surum") not in (0,1) or not result.get("belge_id")):
                raise ValueError("Kayıt yanıtı doğrulanmadı")
        return results


def select_windows(rows, mode, limit, today):
    closed = today.replace(day=1).isoformat()
    if mode == "repair":
        # Explicit manual repair of the diagnosed review window only. After #21's
        # source navigation timeout and #22's verified successful live transfer,
        # allow one additional attempt (6th); never reset or schedule the counter.
        return [r for r in rows if (r["source_code"],r["month_start"])==REPAIR
                and r["month_start"]<closed and r["status"]=="review"
                and (r["attempts"]==MAX_ATTEMPTS or
                     (r["attempts"]==MAX_ATTEMPTS+1 and
                      r.get("last_error")=="InitialSearchTransientError"))][:1]
    if mode == "pilot":
        by_key = {(r["source_code"],r["month_start"]):r for r in rows}
        selected = [by_key[k] for k in PILOT]
    else:
        selected = rows
    return [r for r in selected if r["month_start"] < closed and
            r["status"] in ("pending","retry") and r["attempts"]<MAX_ATTEMPTS][:limit]


def collect_month(browser,index,year,month, *, run=run_with_retry):
    path, field = SOURCES[index]
    first, after = month_window(year,month)
    details, hits = [], []
    def exact_partition(lo,hi,parent_total):
        # Partition observed inclusive UTC-midnight ranges into disjoint chunks.
        # Calendar dates alone leave time gaps: accept the split only when the
        # fully verified child counts equal the original parent count.
        if lo>=hi or parent_total>=1000:
            raise WindowCapacityError("Tek tarih veya kaynak sayim siniri; manuel kontrol")
        mid=lo+(hi-lo)//2
        count=exact_walk(lo,mid)+exact_walk(mid+timedelta(days=1),hi)
        if count!=parent_total:
            raise ValueError("Alt UTC araliklari ust toplamla eslesmedi; eksik olabilecek belge")
        print(f"ARALIK_UYUMLU: {lo} / {hi} toplam={count}",flush=True)
        return count
    def exact_walk(lo,hi):
        def operation(page,index,path,field,year,month):
            return pilot(page,index,path,field,year,month,collect=True,target=(first,after),
                         ui_dates=(lo,hi),max_pages=7)
        try:
            info,records=run(browser,operation,index,path,field,year,month)
        except WindowCapacityError as exc:
            if exc.bounds!=ui_date_bounds(lo,hi) or type(exc.total) is not int:
                raise
            return exact_partition(lo,hi,exc.total)
        if info["durum"] not in ("TAMAMLANDI","BOS_DOGRULANDI") or info["hedef_ay"]!=len(records):
            raise ValueError("Eksik UTC alt penceresi")
        details.append({"ui_from":lo.isoformat(),"ui_to":hi.isoformat(),**info})
        hits.extend(records)
        return info["arayuz_toplami"]
    def walk(lo,hi):
        def operation(page,index,path,field,year,month):
            return pilot(page,index,path,field,year,month,collect=True,target=(lo,hi),max_pages=7)
        try:
            info, records = run(browser,operation,index,path,field,year,month)
        except WindowCapacityError as exc:
            left=lo-timedelta(days=1)
            if index=="meclis-karar" and (lo,hi)==(first,after) and (
                    exc.bounds==ui_date_bounds(left,hi) and type(exc.total) is int and exc.total<1000):
                exact_partition(left,hi,exc.total)
                return
            days=(hi-lo).days
            if days<2:
                raise WindowCapacityError("Tek günlük pencere kapasitesi aşıldı; manuel kontrol")
            mid=lo+(hi-lo)//2
            walk(lo,mid)
            walk(mid,hi)
            return
        if info["durum"] not in ("TAMAMLANDI","BOS_DOGRULANDI") or info["hedef_ay"]!=len(records):
            raise ValueError("Eksik alt pencere")
        details.append({"from":lo.isoformat(),"until":hi.isoformat(),**info})
        hits.extend(records)
    walk(first,after)
    return details,hits


# Only fixed, application-generated error descriptions and numeric source IDs
# are permitted in logs/queue diagnostics. Never log raw response or content.
PAYLOAD_CODES = {
    "Hedef ay dışında belge": "TARIH_UYUSMAZLIGI",
    "Eksik kaynak kimliği veya slug": "KIMLIK_VEYA_SLUG",
    "Kaynak kimliği çakışması": "KAYNAK_KIMLIGI_CAKISMASI",
    "Belge başlığı yok": "BASLIK_EKSIK",
    "Belge metni yok": "METIN_EKSIK",
    "Karar metni eksik; ayrıntı sayfası kontrolü gerekli": "METIN_COK_KISA",
    "Geçersiz kaynak zaman damgası": "ZAMAN_DAMGASI",
    "Geçersiz metaveri": "METAVERI",
    "Gündem dosya metaverisi geçersiz": "DOSYA_METAVERI",
}


def safe_id(value):
    value=str(value)
    return value if re.fullmatch(r"[0-9]{1,20}",value) else "BILINMIYOR"


def prepare_month(index,hits,year,month):
    records,issues=[],[]
    by_id,by_url=defaultdict(list),defaultdict(list)
    for h in hits:
        identifier=safe_id(h.get("id"))
        by_id[str(h.get("id"))].append(identifier)
        # Detect address collisions even if the other record fails payload validation.
        slug=h.get("slug")
        if isinstance(slug,str):
            normalized=slug.strip().strip("/")
            if re.fullmatch(r"[a-zA-Z0-9_-]+",normalized):
                by_url[normalized].append(identifier)
        try:
            record=payload(index,h,year,month)
        except (ValueError,TypeError,OverflowError) as exc:
            issues.append({"id":identifier,"code":PAYLOAD_CODES.get(str(exc),"PAYLOAD_BICIMI")})
            continue
        records.append(record)
    for groups,code in ((by_id,"YINELENEN_ID"),(by_url,"YINELENEN_URL")):
        for ids in groups.values():
            if len(ids)>1:
                for identifier in ids:
                    issues.append({"id":identifier,"code":code})
    for r in records:
        if len(json.dumps({"p_records":[r]},ensure_ascii=False).encode())>MAX_BYTES:
            issues.append({"id":safe_id(r["p_kimlik"]),"code":"BELGE_BOYUTU"})
    summary=Counter(i["code"] for i in issues)
    print(f"PAYLOAD_OZET: kaynak={index} ay={year}-{month:02d} toplam={len(hits)} "
          f"hazir={len(records)} sorun={len(issues)} nedenler={json.dumps(summary,sort_keys=True)}",flush=True)
    for issue in issues[:100]:
        print(f"PAYLOAD_KONTROL: id={issue['id']} neden={issue['code']}",flush=True)
    return records,issues


class MonthPreparationError(ValueError):
    def __init__(self,total,details,issues,records=None):
        self.total=total
        self.records=records
        self.details=details+[{"payload_validation":{"issue_count":len(issues),
                            "quarantined_records":None if records is None else total-len(records),
                            "issues":issues[:100]}}]
        super().__init__("Kaynak kayitlari mutabik; payload incelemesi gerekiyor")


def scan_month(browser,index,year,month, *, run=run_with_retry):
    details,hits=collect_month(browser,index,year,month,run=run)
    records,issues=prepare_month(index,hits,year,month)
    if issues:
        # Permit partial archival only when every excluded hit is individually
        # identifiable, the source inventory is unique and fully reconciled, and
        # all exclusion reasons can be preserved. Neither ambiguous URL member
        # is written. Missing/invalid source links are never guessed.
        ids=[safe_id(h.get("id")) for h in hits]
        excluded={i["id"] for i in issues}
        valid=[r for r in records if safe_id(r["p_kimlik"]) not in excluded]
        partial=(valid if "BILINMIYOR" not in ids and len(set(ids))==len(ids)
                 and excluded.issubset(ids) and len(issues)<=100
                 and len(valid)+len(excluded)==len(hits) and valid else None)
        raise MonthPreparationError(len(hits),details,issues,partial)
    return details,records


def chunks(records):
    batch=[]
    for record in records:
        if len(json.dumps({"p_records":[record]},ensure_ascii=False).encode()) > MAX_BYTES:
            raise ValueError("Tek belge aktarım boyutunu aşıyor")
        candidate=batch+[record]
        if batch and (len(candidate)>20 or len(json.dumps({"p_records":candidate},ensure_ascii=False).encode())>MAX_BYTES):
            yield batch
            batch=[record]
        else:
            batch=candidate
    if batch:
        yield batch


def now():
    return datetime.now(ZONE).isoformat()


def process(api,browser,row, *, scan=scan_month):
    key=f'{row["source_code"]} {row["month_start"]}'
    attempts=row["attempts"]+1
    # Record the attempt before contacting the source; an interrupted run can restart safely.
    row=api.patch(row,status="retry",attempts=attempts,checked_at=now(),last_error=None,
                  total_records=None,saved_records=0,new_versions=0,scan_details=[])
    saved=versions=0
    try:
        day=date.fromisoformat(row["month_start"])
        partial=False
        try:
            details,records=scan(browser,INDEX[row["source_code"]],day.year,day.month)
            total=len(records)
        except MonthPreparationError as exc:
            if exc.records is None:
                raise
            details,records,total=exc.details,exc.records,exc.total
            partial=True
        batches=list(chunks(records)) # validate every payload before the first write
        api.patch(row,total_records=total,scan_details=details)
        for batch in batches:
            results=api.save(batch)
            saved+=len(results)
            versions+=sum(r["yeni_surum"] for r in results)
            api.patch(row,saved_records=saved,new_versions=versions,checked_at=now())
        api.patch(row,status="review" if partial else ("completed" if records else "empty"),
                  checked_at=now(),last_error="PAYLOAD_KONTROL" if partial else None,
                  total_records=total,saved_records=saved,new_versions=versions,scan_details=details)
        if partial:
            print(f"ARSIV_KISMI: {key} kaynak={total} kayit={saved} inceleme={total-saved} yeni_surum={versions}",flush=True)
        else:
            print(f"ARSIV_OK: {key} kayit={saved} yeni_surum={versions}",flush=True)
    except MonthPreparationError as exc:
        api.patch(row,status="review",last_error="PAYLOAD_KONTROL",checked_at=now(),
                  total_records=exc.total,scan_details=exc.details)
        print(f"ARSIV_HATA: {key} review PAYLOAD_KONTROL",flush=True)
        raise RuntimeError(f"{key}: PAYLOAD_KONTROL; durum=review") from None
    except CapacityLimit:
        api.patch(row,status="retry",attempts=attempts-1,last_error="CapacityLimit",checked_at=now())
        print(f"ARSIV_DURDU: {key} veritabani kapasite korumasi",flush=True)
        raise
    except Exception as exc:
        # Only known transient failures are eligible for a later retry. Never log raw
        # database responses, page text, keys, or request objects.
        retryable=isinstance(exc,SearchTransientError) or isinstance(exc,ApiFailure) and (
            exc.status is None or exc.status in TRANSIENT)
        reason=type(exc).__name__
        if isinstance(exc,ApiFailure):
            reason+=f" HTTP {exc.status}" if exc.status else " transport"
        elif re.search(r"HTTP (401|403|429)",str(exc)):
            reason+=" "+re.search(r"HTTP (401|403|429)",str(exc))[0]
        status="retry" if retryable and attempts<MAX_ATTEMPTS else "review"
        api.patch(row,status=status,last_error=reason,checked_at=now())
        print(f"ARSIV_HATA: {key} {status} {reason}",flush=True)
        raise RuntimeError(f"{key}: {reason}; durum={status}") from None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=("pilot","next","diagnose","repair"),default="pilot")
    parser.add_argument("--limit",type=int,choices=(1,2,3,4),default=2)
    args=parser.parse_args()
    if args.mode=="diagnose":
        # Read-only targeted check; does not initialize database access.
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                details,hits=collect_month(browser,"meclis-karar",2026,11)
                records,issues=prepare_month("meclis-karar",hits,2026,11)
                print(f"TESHIS_TAMAM: kaynak={len(hits)} hazir={len(records)} sorun={len(issues)}",flush=True)
            finally:
                browser.close()
        return
    api=Api(os.environ.get("SUPABASE_URL",""),os.environ.get("SUPABASE_SECRET_KEY",""))
    windows=select_windows(api.windows(),args.mode,args.limit,datetime.now(ZONE).date())
    print(f"ARSIV_KUYRUK: secilen={len(windows)} mod={args.mode}",flush=True)
    if not windows:
        return
    print(f"ARSIV_KAPASITE: {api.check_capacity()} byte",flush=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        try:
            for row in windows:
                process(api,browser,row)
                time.sleep(2)
        finally:
            browser.close()


if __name__=="__main__":
    main()
