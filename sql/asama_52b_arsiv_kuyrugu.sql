BEGIN;
CREATE TABLE public.ms_arsiv_ay_kuyrugu (
  source_code text NOT NULL CHECK (source_code IN ('IBB-KARAR','IBB-GUNDEM')),
  month_start date NOT NULL CHECK (month_start >= DATE '2019-01-01' AND month_start < DATE '2027-01-01' AND extract(day FROM month_start)=1),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','retry','completed','empty','review')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  total_records integer CHECK (total_records >= 0),
  saved_records integer NOT NULL DEFAULT 0 CHECK (saved_records >= 0),
  new_versions integer NOT NULL DEFAULT 0 CHECK (new_versions >= 0),
  scan_details jsonb NOT NULL DEFAULT '[]'::jsonb,
  last_error text,
  checked_at timestamptz,
  PRIMARY KEY(source_code,month_start),
  CHECK (status NOT IN ('completed','empty') OR (total_records IS NOT NULL AND total_records=saved_records)),
  CHECK (status <> 'empty' OR total_records=0)
);
ALTER TABLE public.ms_arsiv_ay_kuyrugu ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.ms_arsiv_ay_kuyrugu FROM PUBLIC, anon, authenticated, ms_runner;
GRANT SELECT, INSERT, UPDATE ON public.ms_arsiv_ay_kuyrugu TO service_role;
INSERT INTO public.ms_arsiv_ay_kuyrugu(source_code,month_start)
SELECT source_code, month_start::date
FROM (VALUES ('IBB-KARAR'),('IBB-GUNDEM')) AS s(source_code)
CROSS JOIN generate_series(DATE '2019-01-01',DATE '2026-12-01',INTERVAL '1 month') AS m(month_start);

-- Chunked writes reuse the existing invoker RPC; one chunk is all-or-nothing.
CREATE FUNCTION public.ms_arsiv_grup_kaydet(p_records jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path TO 'public','pg_catalog' AS $$
DECLARE
  r jsonb;
  item jsonb;
  results jsonb := '[]'::jsonb;
BEGIN
  IF jsonb_typeof(p_records) IS DISTINCT FROM 'array' OR jsonb_array_length(p_records) NOT BETWEEN 1 AND 20 THEN
    RAISE EXCEPTION 'Gecersiz grup boyutu';
  END IF;
  FOR r IN SELECT value FROM jsonb_array_elements(p_records) LOOP
    IF r->>'p_kaynak' = 'IBB-KARAR' AND length(btrim(coalesce(r->>'p_metin',''))) < 50 THEN
      RAISE EXCEPTION 'Eksik karar metni';
    END IF;
    item := public.ms_arsiv_belge_kaydet(
      r->>'p_kaynak', r->>'p_kimlik', r->>'p_baslik', r->>'p_url', (r->>'p_tarih')::date,
      r->>'p_karar_no', r->>'p_dosya_no', r->>'p_donem', r->>'p_birlesim', r->>'p_toplanti_turu',
      (r->>'p_yayin_tarihi')::timestamptz, (r->>'p_guncelleme_tarihi')::timestamptz,
      coalesce(r->'p_metadata','{}'::jsonb), r->>'p_metin');
    IF item->>'islem' NOT IN ('YENI_BELGE','MEVCUT_BELGE') OR item->>'belge_id' IS NULL OR
       item->>'external_id' IS DISTINCT FROM r->>'p_kimlik' OR
       item->>'kaynak' IS DISTINCT FROM r->>'p_kaynak' THEN
      RAISE EXCEPTION 'Belge sonucu uyusmuyor veya eski veri';
    END IF;
    -- Confirm current identity/date and a version with precisely the supplied text.
    IF NOT EXISTS (
      SELECT 1 FROM public.discovered_documents d
      WHERE d.id=(item->>'belge_id')::uuid AND d.source_code=r->>'p_kaynak'
        AND d.external_id=r->>'p_kimlik' AND d.document_date=(r->>'p_tarih')::date
        AND rtrim(d.document_url,'/')=rtrim(r->>'p_url','/')
        AND d.status <> 'irrelevant'
        AND (r->>'p_kaynak' <> 'IBB-KARAR' OR EXISTS (
          SELECT 1 FROM public.document_versions v WHERE v.document_id=d.id
            AND v.sha256=encode(sha256(convert_to(r->>'p_metin','UTF8')),'hex')
        ))
    ) THEN RAISE EXCEPTION 'Arsiv dogrulamasi basarisiz'; END IF;
    results := results || jsonb_build_array(item);
  END LOOP;
  RETURN results;
END;
$$;
REVOKE ALL ON FUNCTION public.ms_arsiv_grup_kaydet(jsonb) FROM PUBLIC, anon, authenticated, ms_runner;
GRANT EXECUTE ON FUNCTION public.ms_arsiv_grup_kaydet(jsonb) TO service_role;
COMMIT;
