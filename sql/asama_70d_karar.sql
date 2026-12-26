-- One-time repair: require the header and final vote to agree with the batch.
WITH docs AS MATERIALIZED (
SELECT d.id,d.document_url url,d.title,d.decision_no no,d.document_date dt,v.sha256 sha,v.content_text body,lower(translate(v.content_text,'İI','iı')) txt
FROM public.discovered_documents d CROSS JOIN LATERAL (select * from public.document_versions where document_id=d.id order by fetched_at desc,id desc limit 1)v
WHERE d.status='discovered' and d.source_code='IBB-KARAR' and d.document_url like 'https://%' and length(v.content_text)>100
), matched AS (
SELECT id,substring(body,'([0-9]+) KARAR NUMARALI') num FROM docs
WHERE dt IS NULL AND no IS NULL AND body LIKE '%Toplantılarının 17 Aralık 2026 tarihli 3. birleşiminde%'
AND substring(body,'([0-9]+) KARAR NUMARALI')=substring(replace(body,'\t',' '),'Karar No :\s*([0-9]+)')
)
UPDATE public.discovered_documents d SET document_date=date '2026-12-17',decision_no=m.num
FROM matched m WHERE d.id=m.id AND d.document_date IS NULL AND d.decision_no IS NULL AND d.document_year IS NULL
AND m.num IN ('1376','1377','1379','1390','1391','1392','1393')
AND NOT EXISTS(SELECT FROM public.discovered_documents e WHERE e.source_code=d.source_code AND e.document_date=date '2026-12-17' AND e.decision_no=m.num);

-- Istanbul 07:35 / 19:35. Manual pilot uses the exact registered command.
-- To pause: SELECT cron.unschedule('ms-070d-inceleme');
SELECT cron.schedule('ms-070d-inceleme','35 4,16 * * *',$job$
WITH docs AS MATERIALIZED (
SELECT d.id,d.document_url url,d.title,d.decision_no no,d.document_date dt,v.sha256 sha,v.content_text body,lower(translate(v.content_text,'İI','iı')) txt
FROM public.discovered_documents d CROSS JOIN LATERAL (select * from public.document_versions where document_id=d.id order by fetched_at desc,id desc limit 1)v
WHERE d.status='discovered' and d.source_code='IBB-KARAR' and d.document_url like 'https://%' and length(v.content_text)>100
), refs AS (
SELECT a.*,m[1] anchor,m[2] dd,m[3] mm,m[4] yy,m[5] refno,m[6] suffix
FROM docs a CROSS JOIN LATERAL regexp_matches(txt,'(\m([0-9]{1,2})[./-]([0-9]{1,2})[./-](20[0-9]{2})\s*(?:tarih(?:li)?|gün(?:lü)?)?[,;]?\s*(?:ve\s*)?([0-9]{1,4})\s*((?:sayılı|numaralı)[^.;\n]{0,46}karar))','g') m
), pairs AS (
SELECT distinct on (a.id,b.id) a.id,a.no,a.dt,a.url,a.title,a.sha,a.body,b.id bid,b.no bno,b.dt bdt,b.title btitle,b.url burl,b.sha bsha,b.body bbody,a.suffix,substring(a.body from greatest(1,strpos(a.txt,a.anchor)-95) for 315) evidence
FROM refs a JOIN docs b ON b.no=a.refno AND to_char(b.dt,'DDMMYYYY')=lpad(a.dd,2,'0')||lpad(a.mm,2,'0')||a.yy AND b.dt<a.dt
ORDER BY a.id,b.id,length(a.anchor) desc,a.anchor), targets AS (
 SELECT *,regexp_instr(txt,'vaat ediyoruz|söz verdik|taahhüt ediyoruz|seçim vaadi|vaadimiz|150 mahalleye') p,
 regexp_instr(txt,'planlanmaktadır|hedeflenmektedir') h FROM docs
), records AS (
 SELECT 'SIY-008' agent,concat_ws(':','pair-070d',id,sha,bid,bsha) k,url,
 'Karar karşılaştırması / '||bno||' → '||no label,
 jsonb_build_object('before_url',burl,'before_sha',bsha,'before_date',bdt,'before_title',btitle,
 'before_end',right(split_part(bbody,E'\nHizmetler\nAcil Hizmetler',1),850),'date',dt,'sha',sha,'title',title,'reference',evidence,
 'ending',right(split_part(body,E'\nHizmetler\nAcil Hizmetler',1),850),'days',dt-bdt,'kind',CASE WHEN right(split_part(body,E'\nHizmetler\nAcil Hizmetler',1),850) ILIKE '%düzelt%' THEN 'duzeltme_adayi'
 WHEN lower(translate(right(split_part(body,E'\nHizmetler\nAcil Hizmetler',1),850),'İI','iı')) LIKE '%iadesi%' THEN 'iade_adayi' ELSE 'atif' END) j FROM pairs
 UNION ALL
 SELECT CASE WHEN p>0 THEN 'OZL-001' ELSE 'OZL-002' END,concat_ws(':','target-070d',id,sha),url,
 CASE WHEN p>0 THEN 'Vaat ifadesi adayı / ' ELSE 'Plan veya hedef / ' END||title,
 jsonb_build_object('sha',sha,'date',dt,'no',no,'kind',CASE WHEN p>0 THEN 'vaat_adayi' ELSE 'plan_hedef' END,
 'excerpt',substring(body from greatest(1,coalesce(nullif(p,0),h)-155) for 460),
 'ending',right(body,600),'delivery','bilinmiyor','next','Sorumlu kurumu, ilk açıklamayı, süreyi ve gerçekleşme belgesini kontrol et.')
 FROM targets WHERE p>0 OR h>0
)
INSERT INTO public.reports(agent_code,title,content,status,source_url,source_scope,run_key)
SELECT agent,label,(j||jsonb_build_object('verified',false,'publication_allowed',false,'requires_human_review',true))::text,
 'draft',url,'70D / Karar arşivi',k FROM records ON CONFLICT(run_key,agent_code) DO NOTHING;

WITH queue AS (
 SELECT run_key,title,source_url,agent_code,coalesce(content::jsonb->>'kind',content::jsonb->>'quality') reason,created_at
 FROM public.reports WHERE status='draft' AND run_key LIKE ANY(ARRAY['pair-070d:%','target-070d:%','tarife-070c:%'])
 AND content::jsonb->>'publication_allowed'='false'
), ranks AS (
 SELECT *,CASE WHEN reason IN ('uyusmazlik','eksik','duzeltme_adayi') THEN 1
 WHEN reason IN ('vaat_adayi','iade_adayi','tutar_uyumlu') THEN 2 ELSE 3 END priority FROM queue
), ordered AS (
 SELECT *,row_number() OVER(ORDER BY priority,created_at DESC,run_key) rn FROM ranks
), summary AS (
 SELECT count(*) n,count(*) filter(where priority=1) urgent,
 jsonb_agg(to_jsonb(ordered) ORDER BY rn) filter(where rn<=20) items FROM ordered
)
INSERT INTO public.reports(agent_code,title,content,status,source_scope,run_key)
SELECT 'GM-001','İnceleme sırası / '||urgent||' öncelikli',
 jsonb_build_object('total',n,'priority1',urgent,'top20',items,'verified',false,'publication_allowed',false,
 'requires_human_review',true,'note','Sıralama doğrulama ihtiyacına göredir. İhlal veya gerçekleşme sonucu taşımaz.')::text,
 'draft','70D / Tarife, karar ve hedef kontrolü','gm-070d:'||md5(items::text||':'||n::text) FROM summary WHERE n>0
ON CONFLICT(run_key,agent_code) DO NOTHING;
$job$);
