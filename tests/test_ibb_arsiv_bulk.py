import unittest
from datetime import date
from importlib import import_module
from urllib.error import HTTPError
from unittest.mock import Mock
from scripts.ibb_arsiv_bulk import Api, ApiFailure, CapacityLimit, DB_SOFT_LIMIT, PROJECT_URL, chunks, process, scan_month, select_windows, prepare_month, MonthPreparationError
from scripts.ibb_arsiv_pilot import WindowCapacityError
from scripts.ibb_tarih_filtre import SearchTransientError, ui_date_bounds

class BulkTest(unittest.TestCase):
    def row(self,source="IBB-KARAR",month="2019-06-01",status="pending",attempts=0):
        return dict(source_code=source,month_start=month,status=status,attempts=attempts)
    def test_selection(self):
        rows=[self.row(month="2026-12-01"),self.row(status="completed"),self.row("IBB-GUNDEM",attempts=4),self.row(month="2026-11-01")]
        self.assertEqual(select_windows(rows,"next",2,date(2026,12,25)),[rows[-1]])
    def test_pilot_selection(self):
        a,b=self.row(),self.row("IBB-GUNDEM")
        self.assertEqual(select_windows([b,a],"pilot",2,date(2026,12,25)),[a,b])
    def test_repair_only_diagnosed_window_and_once(self):
        rows=[self.row(month="2026-11-01",status="review",attempts=4),
              self.row(month="2026-10-01",status="review",attempts=4),
              self.row("IBB-GUNDEM",month="2026-11-01",status="review",attempts=4),
              self.row(month="2026-11-01",status="review",attempts=5)]
        self.assertEqual(select_windows(rows,"repair",2,date(2026,12,25)),rows[:1])
        self.assertEqual(select_windows(rows,"next",2,date(2026,12,25)),[])
    def test_repair_after_verified_source_recovery_is_bounded(self):
        row=self.row(month="2026-11-01",status="review",attempts=5)
        row["last_error"]="InitialSearchTransientError"
        today=date(2026,12,26)
        self.assertEqual(select_windows([row],"repair",2,today),[row])
        self.assertEqual(select_windows([row],"next",2,today),[])
        for error in ("PAYLOAD_KONTROL","ApiFailure HTTP 403","SearchTransientError",None):
            self.assertEqual(select_windows([dict(row,last_error=error)],"repair",2,today),[])
        self.assertEqual(select_windows([dict(row,attempts=6)],"repair",2,today),[])
        self.assertEqual(select_windows([dict(row,source_code="IBB-GUNDEM")],"repair",2,today),[])
    def test_partial_archives_only_good_records_and_preserves_source_count(self):
        from unittest.mock import patch
        from scripts.ibb_tarih_filtre import midnight_ms
        h=dict(id=1,slug="ornek",tarih=midnight_ms(date(2026,11,12)),
               ozet="Örnek",detay="<p>"+"Karar metni "*10+"</p>")
        hits=[h,dict(h,id=31858,slug=None)]
        api=Mock(); api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        api.save.return_value=[{"yeni_surum":1}]
        with patch("scripts.ibb_arsiv_bulk.collect_month",return_value=([{"durum":"TAMAMLANDI"}],hits)):
            process(api,None,self.row(month="2026-11-01",status="review",attempts=4))
        self.assertEqual([r["p_kimlik"] for r in api.save.call_args.args[0]],["1"])
        result=api.patch.call_args.kwargs
        self.assertEqual((result["status"],result["total_records"],result["saved_records"]),("review",2,1))
        self.assertEqual(result["scan_details"][-1]["payload_validation"]["issues"],[{"id":"31858","code":"KIMLIK_VEYA_SLUG"}])
    def test_partial_quarantines_both_url_members_even_when_one_invalid(self):
        from unittest.mock import patch
        from scripts.ibb_tarih_filtre import midnight_ms
        h=dict(id=1,slug="ornek",tarih=midnight_ms(date(2026,11,12)),
               ozet="Örnek",detay="<p>"+"Karar metni "*10+"</p>")
        hits=[h,dict(h,id=2,detay=None),dict(h,id=3,slug="other")]
        with patch("scripts.ibb_arsiv_bulk.collect_month",return_value=([],hits)):
            with self.assertRaises(MonthPreparationError) as err:
                scan_month(None,"meclis-karar",2026,11)
        self.assertEqual([r["p_kimlik"] for r in err.exception.records],["3"])
        self.assertEqual(err.exception.total,3)
    def test_duplicate_identity_or_unknown_id_blocks_partial_archive(self):
        from unittest.mock import patch
        from scripts.ibb_tarih_filtre import midnight_ms
        h=dict(id=1,slug="ornek",tarih=midnight_ms(date(2026,11,12)),
               ozet="Örnek",detay="<p>"+"Karar metni "*10+"</p>")
        for bad in (dict(h,slug="other"),dict(h,id="nonnumeric",slug=None)):
            with patch("scripts.ibb_arsiv_bulk.collect_month",return_value=([],[h,bad,dict(h,id=3,slug="third")])):
                with self.assertRaises(MonthPreparationError) as err:
                    scan_month(None,"meclis-karar",2026,11)
                self.assertIsNone(err.exception.records)
    def test_chunks(self):
        self.assertEqual([len(x) for x in chunks([{"p_kimlik":str(i)} for i in range(43)])],[20,20,3])
    def test_split(self):
        calls=[]
        def fake_run(*args):
            calls.append(args)
            if len(calls)==1: raise WindowCapacityError("cap")
            return {"durum":"BOS_DOGRULANDI","hedef_ay":0},[]
        details,records=scan_month(None,"meclis-karar",2019,6,run=fake_run)
        self.assertEqual([(d["from"],d["until"]) for d in details],[("2019-06-01","2019-06-16"),("2019-06-16","2019-07-01")])
        self.assertEqual(records,[])
    def test_exact_partition_reconciles_parent_count(self):
        from unittest.mock import patch
        start,end=date(2026,10,31),date(2026,12,1)
        with patch("scripts.ibb_arsiv_bulk.pilot") as pilot:
            def run(_browser,operation,index,path,field,year,month):
                return operation(None,index,path,field,year,month)
            def fake(*args,**kw):
                dates=kw.get("ui_dates")
                if dates is None:
                    raise WindowCapacityError("cap", 12, ui_date_bounds(start,end))
                return {"durum":"BOS_DOGRULANDI","hedef_ay":0,"arayuz_toplami":6},[]
            pilot.side_effect=fake
            d,r=scan_month(None,"meclis-karar",2026,11,run=run)
            self.assertEqual(len(d),2)
            self.assertEqual(r,[])
            self.assertEqual(sum(x["arayuz_toplami"] for x in d),12)
            def incomplete(*args,**kw):
                if kw.get("ui_dates") is None:
                    raise WindowCapacityError("cap", 13, ui_date_bounds(start,end))
                return {"durum":"BOS_DOGRULANDI","hedef_ay":0,"arayuz_toplami":6},[]
            pilot.side_effect=incomplete
            with self.assertRaisesRegex(ValueError,"ust toplamla"):
                scan_month(None,"meclis-karar",2026,11,run=run)
    def test_payload_reports_colliding_urls_and_missing_text(self):
        from scripts.ibb_tarih_filtre import midnight_ms
        sample=dict(id=1,slug="ornek",tarih=midnight_ms(date(2026,11,12)),
                    ozet="Örnek",detay="<p>"+"Karar metni "*10+"</p>")
        valid,issues=prepare_month("meclis-karar",[
            sample,dict(sample,id=2),dict(sample,id=3,slug="eksik",detay=None)
        ],2026,11)
        self.assertEqual(len(valid),2)
        self.assertEqual({(i["id"],i["code"]) for i in issues},
                         {("1","YINELENEN_URL"),("2","YINELENEN_URL"),("3","METIN_EKSIK")})
    def test_preparation_failure_persists_source_count_without_writing(self):
        api=Mock()
        api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        exc=MonthPreparationError(173,[],[{"id":"1","code":"YINELENEN_URL"}])
        with self.assertRaises(RuntimeError):
            process(api,None,self.row(),scan=Mock(side_effect=exc))
        api.save.assert_not_called()
        self.assertEqual(api.patch.call_args.kwargs["total_records"],173)
        self.assertEqual(api.patch.call_args.kwargs["status"],"review")
        self.assertEqual(api.patch.call_args.kwargs["last_error"],"PAYLOAD_KONTROL")
    def test_completed_only_after_save(self):
        api=Mock()
        api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        api.save.return_value=[{"yeni_surum":1}]
        process(api,None,self.row(),scan=lambda *a:([{"durum":"TAMAMLANDI"}],[{"p_kimlik":"x"}]))
        self.assertEqual(api.patch.call_args.kwargs["status"],"completed")
        self.assertEqual(api.patch.call_args.kwargs["saved_records"],1)
    def test_partial_or_failed_not_complete(self):
        api=Mock()
        api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        api.save.side_effect=ApiFailure(403)
        with self.assertRaises(RuntimeError):
            process(api,None,self.row(),scan=lambda *a:([],[{"p_kimlik":"x"}]))
        self.assertEqual(api.patch.call_args.kwargs["status"],"review")
    def test_transient_reschedule(self):
        api=Mock()
        api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        for count,want in [(0,"retry"),(3,"review")]:
            with self.assertRaises(RuntimeError):
                process(api,None,self.row(attempts=count),scan=Mock(side_effect=SearchTransientError("timeout")))
            self.assertEqual(api.patch.call_args.kwargs["status"],want)
    def test_capacity_guard(self):
        api=Api(PROJECT_URL,"sb_secret_test")
        api.request=Mock(return_value=DB_SOFT_LIMIT)
        with self.assertRaises(CapacityLimit):
            api.save([{"p_kimlik":"x"}])
        self.assertEqual(api.request.call_count,1)
    def test_capacity_does_not_consume_attempt(self):
        api=Mock()
        api.patch.side_effect=lambda row,**kw:dict(row,**kw)
        api.save.side_effect=CapacityLimit()
        with self.assertRaises(CapacityLimit):
            process(api,None,self.row(attempts=1),scan=lambda *a:([],[{"p_kimlik":"x"}]))
        self.assertEqual(api.patch.call_args.kwargs["attempts"],1)
        self.assertEqual(api.patch.call_args.kwargs["status"],"retry")
    def test_api_rejects_other_host(self):
        with self.assertRaises(ValueError): Api("https://example.com","sb_secret_test")
    def test_api_rate_limit_no_retry(self):
        opener=Mock(); opener.open.side_effect=HTTPError(PROJECT_URL,429,"limit",{},None)
        sleep=Mock()
        with self.assertRaises(ApiFailure): Api(PROJECT_URL,"sb_secret_test",opener=opener,sleep=sleep).request("GET","x")
        self.assertEqual(opener.open.call_count,1); sleep.assert_not_called()
    def test_api_retry(self):
        opener=Mock(); opener.open.side_effect=HTTPError(PROJECT_URL,503,"unavailable",{},None)
        sleep=Mock()
        with self.assertRaises(ApiFailure): Api(PROJECT_URL,"sb_secret_test",opener=opener,sleep=sleep).request("GET","x")
        self.assertEqual(opener.open.call_count,3); self.assertEqual([x.args for x in sleep.call_args_list],[(3,),(6,)])
if __name__=="__main__":unittest.main()
