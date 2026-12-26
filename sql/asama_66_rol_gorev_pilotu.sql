-- Aşama 66: 37 rol için ücretsiz, insan onaylı kaynak/görev yönlendirme pilotu.
-- Yetkili yönetici tarafından çalıştırılır. Mevcut ms_runner pilot RLS kapsamı
-- genişletilmez. Bu bir araştırma sonucu veya otomatik yayın değildir.
-- Tekrar çalıştırma eski önerileri güncellemez.
WITH
shared_routes(code, sources, candidate_url) AS (
 VALUES
 ('DEN-001',ARRAY['IBB-GUNDEM']::text[],NULL::text),
 ('OZL-001',ARRAY['IBB-GUNDEM','IBB-KARAR'],NULL),
 ('OZL-002',ARRAY['IBB-GUNDEM','IBB-KARAR'],NULL),
 ('OZL-003',ARRAY['IBB-GUNDEM','SAYISTAY-RAPOR'],NULL),
 ('OZL-004',ARRAY['IBB-KARAR','IBB-GUNDEM'],NULL),
 ('OZL-005',ARRAY['IETT-RAPOR','IBB-KARAR'],NULL),
 ('OZL-006',ARRAY[]::text[],'https://www.ibb.istanbul/gundem/haberler'),
 ('OZL-007',ARRAY[]::text[],NULL),
 ('SIY-001',ARRAY['IBB-GUNDEM'],NULL),
 ('SIY-002',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/cumhuriyet-halk-partisi-grup-yoenetimi'),
 ('SIY-003',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/ak-parti-grup-yonetimi'),
 ('SIY-004',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/dem-parti-grup-yoenetimi'),
 ('SIY-005',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/mhp-grup-yonetimi'),
 ('SIY-006',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/bbp-grup-yonetimi'),
 ('SIY-007',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1'),
 ('SIY-009',ARRAY[]::text[],'https://www.ibb.istanbul/ibb/buyuksehir-belediye-meclisi/parti-grup-baskanliklari-1/yeni-parti-grup-yoenetimi')
),
routes AS (
 SELECT a.code,a.name,a.supervisor_code,s.candidate_url,
 coalesce(s.sources,ARRAY[]::text[]) shared_sources,
 (SELECT count(*) FROM public.ms_kurum_birim_katalogu k WHERE k.agent_code=a.code AND k.source_status='verified_listing') units,
 (SELECT count(*) FROM public.ms_istirak_katalogu k WHERE k.agent_code=a.code AND k.source_status IN ('verified','pilot_passed')) companies,
 (SELECT count(*) FROM public.discovered_documents d WHERE d.agent_code=a.code AND d.status='discovered') direct_documents,
 (SELECT count(*) FROM public.discovered_documents d WHERE d.agent_code=a.code AND d.status='discovered' AND EXISTS(SELECT 1 FROM public.document_versions v WHERE v.document_id=d.id AND length(btrim(v.content_text))>=100)) direct_web_readable,
 (SELECT count(*) FROM public.discovered_documents d WHERE d.agent_code=a.code AND d.status='discovered' AND EXISTS(SELECT 1 FROM public.pdf_archive p WHERE p.document_id=d.id AND p.status='extracted' AND length(btrim(p.content_text))>=100)) direct_pdf_readable,
 (SELECT count(*) FROM public.discovered_documents d WHERE d.source_code=ANY(s.sources) AND d.status='discovered') shared_candidates,
 (SELECT coalesce(jsonb_agg(b.code ORDER BY b.code),'[]'::jsonb) FROM public.agents b WHERE b.supervisor_code=a.code) children
 FROM public.agents a LEFT JOIN shared_routes s ON a.code=s.code
),
planned AS (
 SELECT *,CASE
 WHEN code LIKE 'KOR-%' OR code='GM-001' THEN 'KOORDINASYON'
 WHEN direct_web_readable+direct_pdf_readable>0 THEN 'OKUNMUS_KAYNAK_VAR'
 WHEN direct_documents>0 THEN 'BELGE_OKUMA_BEKLIYOR'
 WHEN units+companies>0 THEN 'KATALOG_VAR_CANLI_KAYNAK_KONTROLU'
 WHEN shared_candidates>0 THEN 'ORTAK_BELGE_KONU_ESLESMESI_BEKLIYOR'
 WHEN candidate_url IS NOT NULL THEN 'URL_DOGRULAMA_BEKLIYOR'
 ELSE 'KAYNAK_BELIRLEME_BEKLIYOR' END AS route_state
 FROM routes
)
INSERT INTO public.tasks (task_key,batch_key,agent_code,assigned_by,title,description,status,priority,source_scope)
SELECT 'pilot-066-'||code,'pilot-066',code,supervisor_code,
 'Aşama 66 / '||name||' / kaynak yönlendirme pilotu',
 jsonb_build_object(
 'pilot_only',true,'route_state',route_state,'supervisor',supervisor_code,
 'unit_catalog_count',units,'company_catalog_count',companies,
 'direct_documents',direct_documents,'direct_web_readable',direct_web_readable,
 'direct_pdf_readable',direct_pdf_readable,'shared_source_codes',shared_sources,
 'shared_candidates',shared_candidates,'candidate_url_unverified',candidate_url,
 'direct_reports_from',children,
 'rules','Yalnız resmi kamu hizmeti ve kurumsal faaliyetler. Kaynak adayları kanıt değildir. Kişisel profil yok. Kaynak ve bağlam doğrulanmadan iddia, gerçekleşme veya ihlal sonucu çıkarma. İnsan onayı olmadan yayın yok. Bu görev henüz yürütülmedi.'
 )::text,
 'proposed',1,'pilot-066: '||route_state
 FROM planned ON CONFLICT(task_key) DO NOTHING;

-- Başarı kriteri: mevcut rollere birer öneri, doğru üst yönetici, hiçbir
-- araştırma çalıştırılmış veya insan tarafından onaylanmış sayılmaz.
DO $$
BEGIN
 IF (SELECT count(*) FROM public.agents) <> 37 THEN RAISE EXCEPTION 'Beklenen ajan sayısı 37'; END IF;
 IF (SELECT count(*) FROM public.tasks WHERE batch_key='pilot-066') <> 37 THEN RAISE EXCEPTION 'Pilot öneri sayısı 37 değil'; END IF;
 IF EXISTS(SELECT 1 FROM public.agents a LEFT JOIN public.tasks t ON t.task_key='pilot-066-'||a.code AND t.batch_key='pilot-066'
 WHERE t.agent_code IS DISTINCT FROM a.code OR t.assigned_by IS DISTINCT FROM a.supervisor_code OR t.status IS DISTINCT FROM 'proposed'
 OR (t.description::jsonb->>'pilot_only') IS DISTINCT FROM 'true') THEN RAISE EXCEPTION 'Pilot yönlendirme/veri durumu hatalı'; END IF;
 IF EXISTS(SELECT 1 FROM public.reports WHERE run_key LIKE 'pilot-066-%') THEN RAISE EXCEPTION 'Pilot araştırma raporu üretmemeli'; END IF;
END $$;
