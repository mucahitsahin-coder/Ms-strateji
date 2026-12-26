-- GMT 04:17 and 16:17. Stop with SELECT cron.unschedule('ms-research-070');
-- Keep at most 20 proposed items. Never publish or modify existing tasks.
CREATE EXTENSION IF NOT EXISTS pg_cron;
SELECT cron.schedule('ms-research-070','17 4,16 * * *',$scan$
WITH rules(agent,topic,pattern) AS (VALUES
 ('OZL-003','Mali inceleme','kamu zararı|maliyet artışı|gelir desteği|ek ödenek'),
 ('OZL-005','Ulaşım','deniz taşımacılığına sübvanse|sefer iptal|vapur hattı devri|hat iptali'),
 ('OZL-004','Hizmet süreci','süre uzatımı|gecikme cezası|hizmet kesintisi|işin durdurulması'),
 ('SIY-008','Meclis süreci','müdürlüğüne iade|müdürlüğümüze iade|itirazların reddi|oyçokluğu ile redd')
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
), matched AS MATERIALIZED (
 SELECT s.*,r.agent,r.topic,
 (regexp_match(lower(translate(body,'İI','iı')),pattern))[1] term,
 concat_ws(':','research-070',id,sha256,pg,r.agent) k
 FROM src s CROSS JOIN rules r
 WHERE url LIKE 'https://%' AND sha256 ~ '^[0-9a-f]{64}$' AND length(trim(body))>30
), candidates AS (
 SELECT DISTINCT ON(k) m.*,strpos(lower(translate(body,'İI','iı')),term) pos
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
ORDER BY row_number() OVER(PARTITION BY agent ORDER BY k),agent
LIMIT (SELECT greatest(0,20-count(*)) FROM public.tasks WHERE batch_key='research-070' AND status='proposed')
ON CONFLICT(task_key) DO NOTHING;
$scan$);
