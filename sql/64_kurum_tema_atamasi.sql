-- Align department routing with the existing agents' thematic responsibilities.
WITH mapping(unit_code,agent_code) AS (VALUES ('saglik-isleri-dairesi-baskanligi','DB-001'),
('sosyal-hizmetler-dairesi-baskanligi','DB-001'),
('genclik-ve-spor-hizmetleri-dairesi-baskanligi','DB-001'),
('insan-kaynaklari-ve-egitim-dairesi-baskanligi','DB-001'),
('muhtarlik-isleri-dairesi-baskanligi','DB-001'),
('ulasim-dairesi-baskanligi','DB-002'),
('rayli-sistemler-dairesi-baskanligi','DB-002'),
('cevre-koruma-ve-kontrol-dairesi-baskanligi','DB-002'),
('tarimsal-hizmetler-dairesi-baskanligi','DB-002'),
('etut-ve-projeler-dairesi-baskanligi','DB-002'),
('deprem-risk-yonetimi-ve-kentsel-iyilestirme-dairesi-baskanligi','DB-003'),
('imar-ve-sehircilik-dairesi-baskanligi','DB-003'),
('afet-isleri-ve-risk-y-oe-netimi-dairesi-baskanligi','DB-003'),
('kent-tarihi-tanitim-ve-turizm-dairesi-baskanligi','DB-003'),
('kultur-sanat-ve-sosyal-isler-dairesi-baskanligi','DB-003'),
('mali-hizmetler-dairesi-baskanligi','DB-004'),
('satin-alma-dairesi-baskanligi','DB-004'),
('strateji-gelistirme-dairesi-baskanligi','DB-004'),
('emlak-ve-istimlak-dairesi-baskanligi','DB-004'),
('dis-iliskiler-dairesi-baskanligi','DB-004'),
('itfaiye-dairesi-baskanligi','DB-005'),
('zabita-dairesi-baskanligi','DB-005'),
('mezarliklar-dairesi-baskanligi','DB-005'),
('destek-hizmetleri-dairesi-baskanligi','DB-005'),
('basin-yayin-ve-halkla-iliskiler-dairesi-baskanligi','DB-005'),
('fen-isleri-dairesi-baskanligi','DB-006'),
('park-ve-bahceler-dairesi-baskanligi','DB-006'),
('yol-yapim-bakim-ve-onarim-dairesi-baskanligi','DB-006'),
('bilgi-islem-dairesi-baskanligi','DB-006'),
('yazi-isleri-ve-kararlar-dairesi-baskanligi','DB-006'),
('isletme-ve-istirakler-dairesi-baskanligi','DB-006'))
UPDATE public.ms_kurum_birim_katalogu c SET agent_code=m.agent_code FROM mapping m WHERE c.unit_code=m.unit_code AND c.unit_kind='daire' AND c.agent_code IS DISTINCT FROM m.agent_code;
UPDATE public.ms_kurum_birim_katalogu c SET agent_code=p.agent_code FROM public.ms_kurum_birim_katalogu p WHERE c.unit_kind='sube' AND p.unit_kind='daire' AND c.parent_code=p.unit_code AND c.agent_code IS DISTINCT FROM p.agent_code;
UPDATE public.ms_kurum_birim_katalogu SET agent_code='DB-003' WHERE unit_code='bogazici-imar-sube-mudurlugu' AND agent_code IS DISTINCT FROM 'DB-003';
DO $$
BEGIN
 IF (SELECT count(*) FROM public.ms_kurum_birim_katalogu WHERE unit_kind='daire') <> 31 OR
 EXISTS (SELECT 1 FROM public.ms_kurum_birim_katalogu WHERE unit_kind='daire' GROUP BY agent_code HAVING count(*) <> CASE WHEN agent_code='DB-006' THEN 6 ELSE 5 END)
 OR (SELECT count(distinct agent_code) FROM public.ms_kurum_birim_katalogu WHERE unit_kind='daire')<>6
 OR EXISTS (SELECT 1 FROM public.ms_kurum_birim_katalogu c JOIN public.ms_kurum_birim_katalogu p ON p.unit_code=c.parent_code WHERE c.unit_kind='sube' AND p.unit_kind='daire' AND c.agent_code IS DISTINCT FROM p.agent_code)
 THEN RAISE EXCEPTION 'Department routing verification failed'; END IF;
END $$;