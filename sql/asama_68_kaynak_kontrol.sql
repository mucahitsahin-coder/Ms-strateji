-- Aşama 68: tek seferlik öneri kuyruğu. Yönetici tek işlemde çalıştırır.
-- Önceki pilot, indirme ve yayın durumları korunur.
WITH roles AS (
 SELECT agent_code a,description::jsonb j,assigned_by boss,
 CASE agent_code
 WHEN 'OZL-001' THEN 'performans program|stratejik plan'
 WHEN 'OZL-002' THEN 'yatırım ve hizmet|faaliyet rapor'
 WHEN 'OZL-003' THEN 'bütçe|kesin hesap|denetim'
 WHEN 'OZL-004' THEN 'kreş|sosyal yardım|ücret tarif'
 WHEN 'OZL-005' THEN 'ulaşım|vapur|taşımacılı|otobüs|metro'
 END pattern
 FROM public.tasks WHERE batch_key='pilot-066'
 AND description::jsonb->>'route_state' NOT IN ('KOORDINASYON','OKUNMUS_KAYNAK_VAR')
), queue AS (
 SELECT r.*,coalesce(j->>'candidate_url_unverified',k.source_url,d.document_url) url,
 k.unit_code,d.id doc,d.title label
 FROM roles r
 LEFT JOIN LATERAL (
 SELECT unit_code,source_url FROM public.ms_kurum_birim_katalogu
 WHERE agent_code=r.a AND source_status='verified_listing'
 AND j->>'route_state'='KATALOG_VAR_CANLI_KAYNAK_KONTROLU'
 ORDER BY unit_code LIMIT 1
 ) k ON true
 LEFT JOIN LATERAL (
 SELECT id,title,document_url FROM public.discovered_documents s
 WHERE status='discovered' AND (
 (j->>'route_state'='BELGE_OKUMA_BEKLIYOR' AND s.agent_code=r.a)
 OR (j->'shared_source_codes' ? s.source_code AND
 lower(translate(title,'İI','iı')) ~ pattern))
 ORDER BY document_date DESC NULLS LAST, id LIMIT 1
 ) d ON true
)
INSERT INTO public.tasks(task_key,batch_key,agent_code,assigned_by,title,description,status,priority,source_scope,source_url)
SELECT 'pilot-068-'||a,'pilot-068',a,boss,'Kaynak doğrulama / '||a,
 jsonb_build_object('previous',j->>'route_state','unit',unit_code,'document_id',doc,'title',label,
 'topic_pattern',pattern,'verified',false,'pilot_only',true,
 'action',CASE WHEN a='OZL-007' THEN 'Yalnız toplulaştırılmış resmi başvuru istatistiği ara. Bireysel kayıt alma.'
 WHEN url IS NULL THEN 'Eksik resmi kaynağı araştır'
 WHEN pattern IS NOT NULL THEN 'Başlık eşleşmesini metin ve dönemle kontrol et. Vaat veya sonuç çıkarma.'
 ELSE 'Resmi kaynak erişimini, tarihini ve içeriğini kontrol et' END,
 'publication_allowed',false)::text,
 'proposed',1,'pilot-068',url FROM queue
ON CONFLICT(task_key) DO NOTHING;

DO $$
BEGIN
 IF (SELECT count(distinct agent_code) FROM public.tasks WHERE batch_key='pilot-068')<>24
 OR (SELECT count(*) FROM public.tasks WHERE batch_key='pilot-068')<>24
 OR EXISTS(SELECT FROM public.tasks t JOIN public.agents a ON a.code=t.agent_code
 WHERE t.batch_key='pilot-068' AND (t.status<>'proposed' OR t.assigned_by IS DISTINCT FROM a.supervisor_code
 OR t.description::jsonb->>'verified' IS DISTINCT FROM 'false'
 OR t.description::jsonb->>'publication_allowed' IS DISTINCT FROM 'false'))
 THEN RAISE EXCEPTION 'Pilot 68 kontrol hatası'; END IF;
END $$;
