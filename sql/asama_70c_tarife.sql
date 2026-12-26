-- Recheck archived tariff readings twice daily, Istanbul 07:30 / 19:30.
-- Pause with SELECT cron.unschedule('ms-070c-tarife');
SELECT cron.schedule('ms-070c-tarife','30 4,16 * * *',$tar$
WITH lines AS (
 SELECT t.id,t.model,p.pdf_url,t.belge_hash,t.sayfa_no,h,n,
 substring(h->>'kanit' from '^ *([0-9]+[.][0-9]+)') item,
 CASE WHEN h->>'ucret_2026' ~ '^[0-9]{1,14}([.][0-9]{1,2})?$' THEN (h->>'ucret_2026')::numeric END old_fee,
 CASE WHEN h->>'teklif_2027' ~ '^[0-9]{1,14}([.][0-9]{1,2})?$' THEN (h->>'teklif_2027')::numeric END offer,
 g.eski_ucret,g.teklif_ucreti,g.belge_metni,g.id visual
 FROM public.ms_tarife_v2 t JOIN public.pdf_archive p ON p.id=t.belge_id AND p.sha256=t.belge_hash
 JOIN public.pdf_ocr_pages o ON o.pdf_id=p.id AND o.pdf_sha256=p.sha256 AND o.page_number=t.sayfa_no AND o.status='completed'
 CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(t.analiz_sonucu)='array' THEN t.analiz_sonucu ELSE '[]'::jsonb END) WITH ORDINALITY x(h,n)
 LEFT JOIN public.ms_gorsel_dogrulama g ON g.belge_id=p.id AND g.belge_hash=p.sha256 AND g.sayfa_no=t.sayfa_no AND g.madde_no=substring(h->>'kanit' from '^ *([0-9]+[.][0-9]+)')
 WHERE p.file_name LIKE '2027%TARIFELERI%' AND length(h->>'kanit')>10 AND strpos(o.content_text,h->>'kanit')>0
), checks AS (
 SELECT *,CASE WHEN old_fee IS NULL OR offer IS NULL THEN 'eksik'
 WHEN visual IS NULL THEN 'tek_okuma'
 WHEN old_fee IS DISTINCT FROM eski_ucret OR offer IS DISTINCT FROM teklif_ucreti THEN 'uyusmazlik'
 ELSE 'tutar_uyumlu' END quality FROM lines
)
INSERT INTO public.reports(agent_code,title,content,status,source_url,source_scope,run_key)
SELECT 'KOR-003','2026 ücret / 2027 teklif kontrolü · '||(h->>'hizmet'),
 jsonb_build_object('quality',quality,'model',model,'sha256',belge_hash,'page',sayfa_no,'item',item,
 'ocr',h->>'kanit','visual_text',belge_metni,'ocr_2026',old_fee,'ocr_offer',offer,
 'visual_2026',eski_ucret,'visual_offer',teklif_ucreti,
 'offer_change_pct',CASE WHEN quality='tutar_uyumlu' THEN round(100*(offer-old_fee)/nullif(old_fee,0),2) END,
 'verified',false,'decision_verified',false,'publication_allowed',false,'requires_human_review',true)::text,
 'draft',pdf_url,'Tarife teklifi / s. '||sayfa_no,
 concat_ws(':','tarife-070c',id,n,md5(jsonb_build_array(h,visual,eski_ucret,teklif_ucreti,belge_metni)::text))
FROM checks ON CONFLICT(run_key,agent_code) DO NOTHING;
$tar$);
WITH lines AS (
 SELECT t.id,t.model,p.pdf_url,t.belge_hash,t.sayfa_no,h,n,
 substring(h->>'kanit' from '^ *([0-9]+[.][0-9]+)') item,
 CASE WHEN h->>'ucret_2026' ~ '^[0-9]{1,14}([.][0-9]{1,2})?$' THEN (h->>'ucret_2026')::numeric END old_fee,
 CASE WHEN h->>'teklif_2027' ~ '^[0-9]{1,14}([.][0-9]{1,2})?$' THEN (h->>'teklif_2027')::numeric END offer,
 g.eski_ucret,g.teklif_ucreti,g.belge_metni,g.id visual
 FROM public.ms_tarife_v2 t JOIN public.pdf_archive p ON p.id=t.belge_id AND p.sha256=t.belge_hash
 JOIN public.pdf_ocr_pages o ON o.pdf_id=p.id AND o.pdf_sha256=p.sha256 AND o.page_number=t.sayfa_no AND o.status='completed'
 CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(t.analiz_sonucu)='array' THEN t.analiz_sonucu ELSE '[]'::jsonb END) WITH ORDINALITY x(h,n)
 LEFT JOIN public.ms_gorsel_dogrulama g ON g.belge_id=p.id AND g.belge_hash=p.sha256 AND g.sayfa_no=t.sayfa_no AND g.madde_no=substring(h->>'kanit' from '^ *([0-9]+[.][0-9]+)')
 WHERE p.file_name LIKE '2027%TARIFELERI%' AND length(h->>'kanit')>10 AND strpos(o.content_text,h->>'kanit')>0
), checks AS (
 SELECT *,CASE WHEN old_fee IS NULL OR offer IS NULL THEN 'eksik'
 WHEN visual IS NULL THEN 'tek_okuma'
 WHEN old_fee IS DISTINCT FROM eski_ucret OR offer IS DISTINCT FROM teklif_ucreti THEN 'uyusmazlik'
 ELSE 'tutar_uyumlu' END quality FROM lines
)
INSERT INTO public.reports(agent_code,title,content,status,source_url,source_scope,run_key)
SELECT 'KOR-003','2026 ücret / 2027 teklif kontrolü · '||(h->>'hizmet'),
 jsonb_build_object('quality',quality,'model',model,'sha256',belge_hash,'page',sayfa_no,'item',item,
 'ocr',h->>'kanit','visual_text',belge_metni,'ocr_2026',old_fee,'ocr_offer',offer,
 'visual_2026',eski_ucret,'visual_offer',teklif_ucreti,
 'offer_change_pct',CASE WHEN quality='tutar_uyumlu' THEN round(100*(offer-old_fee)/nullif(old_fee,0),2) END,
 'verified',false,'decision_verified',false,'publication_allowed',false,'requires_human_review',true)::text,
 'draft',pdf_url,'Tarife teklifi / s. '||sayfa_no,
 concat_ws(':','tarife-070c',id,n,md5(jsonb_build_array(h,visual,eski_ucret,teklif_ucreti,belge_metni)::text))
FROM checks ON CONFLICT(run_key,agent_code) DO NOTHING;