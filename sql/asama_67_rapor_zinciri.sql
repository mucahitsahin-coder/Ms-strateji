-- Aşama 67: belge -> teknik taslak -> koordinatör -> genel müdür.
-- Yönetici tarafından manuel uygulanır; araştırma sonucu değil, kaynak zinciri testi.
-- RLS/GRANT değişikliği yok; mevcut görevler ve raporlar değiştirilmez.
WITH candidates AS (
 SELECT d.agent_code,d.id doc_id,d.title,d.document_url AS url,v.id AS version_id,v.sha256,v.fetched_at AS seen,
        length(v.content_text) AS chars,'web' AS kind,left(v.content_text,400) AS sample
 FROM public.discovered_documents d JOIN public.document_versions v ON v.document_id=d.id
 WHERE d.status='discovered' AND length(btrim(v.content_text))>=100
 UNION ALL
 SELECT d.agent_code,d.id,d.title,p.pdf_url,p.id,p.sha256,p.extracted_at,length(p.content_text),'pdf',left(p.content_text,400)
 FROM public.discovered_documents d JOIN public.pdf_archive p ON p.document_id=d.id
 WHERE d.status='discovered' AND p.status='extracted' AND length(btrim(p.content_text))>=100
), selected AS (
 SELECT DISTINCT ON (c.agent_code) c.*
 FROM candidates c JOIN public.tasks t ON t.agent_code=c.agent_code AND t.batch_key='pilot-066'
 WHERE t.description::jsonb->>'route_state'='OKUNMUS_KAYNAK_VAR'
 AND c.url LIKE 'https://%' AND c.sha256 ~ '^[0-9a-f]{64}$'
 ORDER BY c.agent_code,c.seen DESC NULLS LAST,c.version_id
)
INSERT INTO public.reports(agent_code,title,content,status,source_url,source_scope,run_key)
SELECT agent_code,'Aşama 67 / kaynak zinciri pilotu',
 jsonb_build_object('technical_pilot',true,'human_approved',false,'document_id',doc_id,
 'archive_version_id',version_id,'sha256',sha256,'source_title',title,'source_kind',kind,
 'character_count',chars,'source_url',url,'unverified_excerpt',sample,
 'limitations','Metin örneği otomatik arşivden gelir; bağlam, OCR, sayfa ve iddialar doğrulanmadı. Araştırma bulgusu veya yayına hazır içerik değildir.')::text,
 'draft',url,'Teknik örnek: arşiv metni; sayfa doğrulanmadı','pilot-067-'||agent_code
FROM selected ON CONFLICT(run_key,agent_code) DO NOTHING;

INSERT INTO public.reports(agent_code,title,content,status,source_scope,run_key)
SELECT a.code,'Aşama 67 / koordinasyon zinciri pilotu',
 jsonb_build_object('technical_pilot',true,'human_approved',false,
 'direct_roles',count(b.code),'technical_drafts',count(r.id),
 'roles',coalesce(jsonb_agg(jsonb_build_object('agent',b.code,'route_state',t.description::jsonb->>'route_state',
 'draft_id',r.id) ORDER BY b.code) FILTER(WHERE b.code IS NOT NULL),'[]'::jsonb),
 'limitations','Taslak eksikliği kaynağın bulunmadığı veya hizmet sorununun olmadığı anlamına gelmez. İnsan incelemesi gerekli.')::text,
 'draft','Teknik pilot: bağlı görev ve taslak kayıtları','pilot-067-'||a.code
FROM public.agents a LEFT JOIN public.agents b ON b.supervisor_code=a.code
LEFT JOIN public.tasks t ON t.agent_code=b.code AND t.batch_key='pilot-066'
LEFT JOIN public.reports r ON r.agent_code=b.code AND r.run_key='pilot-067-'||b.code AND r.status='draft'
WHERE a.code LIKE 'KOR-%' GROUP BY a.code
ON CONFLICT(run_key,agent_code) DO NOTHING;

INSERT INTO public.reports(agent_code,title,content,status,source_scope,run_key)
SELECT 'GM-001','Aşama 67 / genel müdür kaynak zinciri pilotu',
 jsonb_build_object('technical_pilot',true,'human_approved',false,
 'coordinators',jsonb_agg(jsonb_build_object('agent',a.code,'draft_id',r.id) ORDER BY a.code),
 'coordinator_drafts',count(r.id),'proposed_roles',(SELECT count(*) FROM public.tasks WHERE batch_key='pilot-066'),
 'limitations','Sadece yönlendirme ve taslak zinciri doğrulandı. Araştırma tamamlanmadı; hiçbir taslak yayınlanmadı.')::text,
 'draft','Teknik pilot: dört koordinatör','pilot-067-GM-001'
FROM public.agents a LEFT JOIN public.reports r ON r.agent_code=a.code AND r.run_key='pilot-067-'||a.code AND r.status='draft'
WHERE a.supervisor_code='GM-001'
ON CONFLICT(run_key,agent_code) DO NOTHING;

DO $$
DECLARE expected integer;
BEGIN
 SELECT count(*) INTO expected FROM public.tasks WHERE batch_key='pilot-066' AND description::jsonb->>'route_state'='OKUNMUS_KAYNAK_VAR';
 IF (SELECT count(*) FROM public.reports WHERE run_key LIKE 'pilot-067-%' AND status='draft')<>expected+5 THEN
 RAISE EXCEPTION 'Teknik taslak sayısı eşleşmedi'; END IF;
 IF EXISTS (SELECT 1 FROM public.reports WHERE run_key LIKE 'pilot-067-%' AND (status<>'draft' OR content::jsonb->>'human_approved' IS DISTINCT FROM 'false')) THEN
 RAISE EXCEPTION 'İnsan onayı koruması başarısız'; END IF;
 IF (SELECT (content::jsonb->>'coordinator_drafts')::int FROM public.reports WHERE run_key='pilot-067-GM-001' AND agent_code='GM-001') IS DISTINCT FROM 4 THEN
 RAISE EXCEPTION 'Dört koordinatör doğrulanmadı'; END IF;
 IF EXISTS(SELECT 1 FROM public.reports r JOIN public.agents a ON a.code=r.agent_code WHERE r.run_key LIKE 'pilot-067-%' AND a.code NOT LIKE 'KOR-%' AND a.code<>'GM-001'
 AND NOT EXISTS(SELECT 1 FROM public.discovered_documents d WHERE d.id=(r.content::jsonb->>'document_id')::uuid AND d.agent_code=r.agent_code)) THEN
 RAISE EXCEPTION 'Kaynak/ajan eşleşmesi hatalı'; END IF;
END $$;
