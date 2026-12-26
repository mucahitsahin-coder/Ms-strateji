-- Replaces only the named Stage 70 scan. GMT. Pause both jobs together.
-- Human approval required. No automatic publication or external requests.
SELECT cron.schedule('ms-research-070','17 4,16 * * *',$scan$
WITH rules(agent,topic,pattern) AS (VALUES
 ('OZL-003','Mali inceleme','kamu zararı|maliyet artışı|gelir desteği|ek ödenek'),
 ('OZL-005','Ulaşım','deniz taşımacılığına sübvanse|sefer iptal|vapur hattı devri|hat iptali'),
 ('OZL-004','Hizmet süreci','süre uzatımı|gecikme cezası|hizmet kesintisi|işin durdurulması'),
 ('SIY-008','Meclis süreci','müdürlüğüne iade|müdürlüğümüze iade|itirazların reddi|oyçokluğu ile redd'),
 ('SIY-001','Başkanlık','belediye başkanının açıklaması|başkanlık teklifi'),
 ('SIY-002','CHP grubu','chp grubu|cumhuriyet halk partisi grubu'),
 ('SIY-003','AK Parti grubu','ak parti grubu|adalet ve kalkınma partisi grubu'),
 ('SIY-004','DEM grubu','dem parti grubu'),
 ('SIY-005','MHP grubu','mhp grubu|milliyetçi hareket partisi grubu'),
 ('SIY-006','BBP grubu','bbp grubu|büyük birlik partisi grubu'),
 ('SIY-007','Diğer gruplar','bağımsız meclis üye|diğer siyasi grup'),
 ('SIY-009','Yeni Parti grubu','yeni parti grubu'),
 ('ISKI-001','İSKİ','iski genel müdürlüğü|su kesintisi'),
 ('IETT-001','İETT','iett genel müdürlüğü|iett işletmeleri'),
 ('DEN-001','Denetim','denetim komisyonu raporu'),
 ('DEN-002','Sayıştay','sayıştay raporu|sayıştay denetim|denetim bulgusu'),
 ('OZL-001','Vaat','taahhüt ediyoruz|vaat edil'),
 ('OZL-002','Hedef takibi','hedefe ulaşılam|gerçekleşmeyen hedef|hedefin altında'),
 ('OZL-006','Medya','basın açıklaması|tekzip metni'),
 ('OZL-007','Toplu bildirim istatistiği','şikâyet sayısı|şikayet sayısı|toplam başvuru sayısı')
 UNION ALL
 SELECT agent_code,'Kurum atfı',string_agg(clean,'|' ORDER BY length(clean) DESC,clean)
 FROM (
 SELECT agent_code,trim(regexp_replace(lower(translate(label,'İI','iı')),'[^a-z0-9çğıöşü ]+',' ','g')) clean
 FROM (
 SELECT agent_code,unit_name label FROM public.ms_kurum_birim_katalogu WHERE agent_code LIKE 'DB-%'
 UNION ALL SELECT agent_code,regexp_replace(company_name,' AŞ$','') FROM public.ms_istirak_katalogu WHERE agent_code LIKE 'IST-%'
 ) names) normalized WHERE length(clean)>=4 GROUP BY agent_code
), docs AS (
 SELECT id,source_code,document_url FROM public.discovered_documents
 WHERE status='discovered' AND source_metadata->>'scope' IS DISTINCT FROM 'official_directory_only'
), src AS (
 SELECT d.id,d.source_code,d.document_url url,v.sha256,0 AS pg,v.content_text body,'web' kind
 FROM docs d CROSS JOIN LATERAL (
 SELECT * FROM public.document_versions WHERE document_id=d.id
 ORDER BY fetched_at DESC,id DESC LIMIT 1) v
 UNION ALL
 SELECT d.id,d.source_code,p.pdf_url,p.sha256,0,p.content_text,'pdf'
 FROM docs d JOIN public.pdf_archive p ON p.document_id=d.id WHERE p.status='extracted'
 UNION ALL
 SELECT d.id,d.source_code,p.pdf_url,p.sha256,o.page_number,o.content_text,'ocr'
 FROM docs d JOIN public.pdf_archive p ON p.document_id=d.id
 JOIN public.pdf_ocr_pages o ON o.pdf_id=p.id AND o.pdf_sha256=p.sha256
 WHERE p.status='ocr_required' AND o.status='completed' AND o.page_number BETWEEN 1 AND p.page_count
), norm AS MATERIALIZED (SELECT *, lower(translate(body,'İI','iı')) folded FROM src
), matched AS MATERIALIZED (
 SELECT s.*,r.agent,r.topic,
 (regexp_match(folded,'\m('||pattern||')'))[1] term,
 concat_ws(':','research-070',id,sha256,pg,r.agent) k
 FROM norm s CROSS JOIN rules r
 WHERE url LIKE 'https://%' AND sha256 ~ '^[0-9a-f]{64}$' AND length(trim(body))>30
), candidates AS (
 SELECT DISTINCT ON(k) m.*,regexp_instr(folded,'\m'||term) pos
 FROM matched m WHERE term IS NOT NULL
 AND NOT EXISTS (SELECT 1 FROM public.tasks t WHERE t.task_key=m.k)
 ORDER BY k,url
)
INSERT INTO public.tasks(task_key,batch_key,agent_code,assigned_by,title,description,status,priority,source_url,source_scope,source_type)
SELECT k,'research-070',agent,a.supervisor_code,topic||' / '||term,
 jsonb_build_object('document_id',c.id,'sha256',sha256,'page',nullif(pg,0),
 'term',term,'excerpt',substring(body from greatest(1,pos-150) for 400),
 'verified',false,'requires_human_review',true,'publication_allowed',false,
 'note','Ön eşleşme. Önceki karar, olumsuzlama, istisna ve nihai sonucu asıl belgede kontrol et.')::text,
 'proposed',2,url,source_code||CASE WHEN pg>0 THEN ' / OCR s. '||pg ELSE ' / '||kind END,
 CASE WHEN kind='web' THEN 'web' ELSE 'pdf' END
FROM candidates c JOIN public.agents a ON a.code=c.agent
WHERE a.supervisor_code IS NOT NULL
ORDER BY row_number() OVER(PARTITION BY agent ORDER BY k), (SELECT count(*) FROM public.tasks past WHERE past.batch_key='research-070' AND past.agent_code=c.agent),agent
LIMIT (SELECT greatest(0,20-count(*)) FROM public.tasks WHERE batch_key='research-070' AND status='proposed')
ON CONFLICT(task_key) DO NOTHING;
$scan$);
SELECT cron.schedule('ms-research-070-review','24 4,16 * * *',$review$
WITH docs AS (
 SELECT id,source_code,document_url FROM public.discovered_documents
 WHERE status='discovered' AND source_metadata->>'scope' IS DISTINCT FROM 'official_directory_only'
), src AS (
 SELECT d.id,d.source_code,d.document_url url,v.sha256,0 AS pg,v.content_text body,'web' kind
 FROM docs d CROSS JOIN LATERAL (
 SELECT * FROM public.document_versions WHERE document_id=d.id
 ORDER BY fetched_at DESC,id DESC LIMIT 1) v
 UNION ALL
 SELECT d.id,d.source_code,p.pdf_url,p.sha256,0,p.content_text,'pdf'
 FROM docs d JOIN public.pdf_archive p ON p.document_id=d.id WHERE p.status='extracted'
 UNION ALL
 SELECT d.id,d.source_code,p.pdf_url,p.sha256,o.page_number,o.content_text,'ocr'
 FROM docs d JOIN public.pdf_archive p ON p.document_id=d.id
 JOIN public.pdf_ocr_pages o ON o.pdf_id=p.id AND o.pdf_sha256=p.sha256
 WHERE p.status='ocr_required' AND o.status='completed' AND o.page_number BETWEEN 1 AND p.page_count
), checks AS (
 SELECT DISTINCT ON(t.id) t.id tid,t.task_key,t.agent_code,t.assigned_by,t.title,t.source_url,t.source_scope,
 j,CASE
 WHEN lower(translate(j->>'excerpt','İI','iı')) !~ ('\m'||(j->>'term')) THEN 'kelime_siniri_hatasi'
 WHEN j->>'term'='kamu zararı' AND lower(j->>'excerpt') LIKE '%önüne geç%' THEN 'önleme_bağlamı'
 WHEN s.kind='ocr' THEN 'görsel_kontrol'
 WHEN s.kind='pdf' THEN 'sayfa_kontrol'
 ELSE 'bağlam_kontrol' END quality
 FROM public.tasks t JOIN public.agents a ON a.code=t.agent_code AND t.assigned_by=a.supervisor_code
 CROSS JOIN LATERAL (SELECT t.description::jsonb j) x
 JOIN src s ON s.id::text=j->>'document_id' AND s.sha256=j->>'sha256' AND s.url=t.source_url
 AND s.pg::text=coalesce(j->>'page','0')
 WHERE t.batch_key='research-070' AND t.status='proposed'
 AND length(j->>'excerpt')>=30 AND strpos(s.body,j->>'excerpt')>0
 AND j->>'term' ~ '^[a-z0-9çğıöşü ]{3,150}$'
 AND strpos(lower(translate(j->>'excerpt','İI','iı')),j->>'term')>0
 ORDER BY t.id
), made AS (
 INSERT INTO public.reports(agent_code,title,content,status,source_url,source_scope,run_key)
 SELECT agent_code,'Ön kontrol / '||quality||' / '||title,
 (j||jsonb_build_object('quality',quality,'task',task_key,'supervisor',assigned_by,
 'verified',false,'requires_human_review',true,'publication_allowed',false,
 'question',CASE quality WHEN 'kelime_siniri_hatasi' THEN 'Yanlış alt dize eşleşmesi. Bulgulardan çıkar.'
 WHEN 'önleme_bağlamı' THEN 'Önleme amacı ifade edilmiş. Gerçekleşmiş zarar sonucu çıkarma.'
 ELSE 'Konu hangi kurumu ilgilendiriyor? Teklif, önceki karar ve nihai sonucu belge üzerinden ayır.' END))::text,
 'draft',source_url,source_scope,'check:'||task_key FROM checks
 ON CONFLICT(run_key,agent_code) DO NOTHING RETURNING run_key,agent_code
)
UPDATE public.tasks t SET status='review_pending' FROM made m
WHERE t.batch_key='research-070' AND t.status='proposed' AND 'check:'||t.task_key=m.run_key AND t.agent_code=m.agent_code;
WITH r AS (
 SELECT a.supervisor_code boss,t.agent_code,t.task_key,t.source_url,t.source_scope,
 p.content::jsonb->>'quality' quality,t.title
 FROM public.tasks t JOIN public.reports p ON p.run_key='check:'||t.task_key AND p.agent_code=t.agent_code
 JOIN public.agents a ON a.code=t.agent_code AND a.supervisor_code=t.assigned_by
 WHERE t.batch_key='research-070' AND p.status='draft' AND t.status='review_pending'
 AND (p.created_at AT TIME ZONE 'Europe/Istanbul')::date=(now() AT TIME ZONE 'Europe/Istanbul')::date
), rollup AS (
 SELECT coalesce(boss,'GM-001') code,count(*) n,
 count(*) FILTER(WHERE quality IN ('kelime_siniri_hatasi','önleme_bağlamı')) excluded,
 jsonb_agg(to_jsonb(r) ORDER BY task_key) items FROM r GROUP BY GROUPING SETS ((boss),())
)
INSERT INTO public.reports(agent_code,title,content,status,source_scope,run_key)
SELECT code,'Günlük kaynak kontrolü / '||n||' kayıt',
 jsonb_build_object('items',items,'excluded',excluded,'review_count',n-excluded,'verified',false,
 'publication_allowed',false,'requires_human_review',true)::text,'draft','Gün içi birikimli kontrol özeti',
 'digest-070:'||to_char(now() AT TIME ZONE 'Europe/Istanbul','YYYY-MM-DD')||':'||
 CASE WHEN extract(hour FROM now() AT TIME ZONE 'Europe/Istanbul')<19 THEN 'am' ELSE 'pm' END
 FROM rollup WHERE n>0 ON CONFLICT(run_key,agent_code) DO NOTHING;
$review$);
