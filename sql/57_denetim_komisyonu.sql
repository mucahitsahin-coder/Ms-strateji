-- Asama 57: DEN-001 belge/sayfa inceleme kuyrugu.
-- Terim eslesmesi raporun veya olumsuzlugun dogrulanmasi degildir.
create or replace view public.ms_denetim_komisyonu_adaylari
with (security_invoker = true) as
with docs as (
  select * from public.discovered_documents
  where source_code in ('IBB-GUNDEM','IBB-KARAR') and status <> 'irrelevant'
), candidates as (
  select d.id as document_id, d.source_code, d.document_url, d.document_date,
    d.title, 'BELGE_BASLIGI'::text as evidence_type, d.id::text as evidence_id,
    null::text as evidence_sha256, null::integer as page_number,
    concat_ws(' ', d.title, d.document_url, d.source_metadata::text) as evidence_text,
    d.document_url as evidence_url
  from docs d
  union all
  select d.id,d.source_code,d.document_url,d.document_date,d.title,
    'WEB_METNI',v.id::text,v.sha256,null::integer,v.content_text,d.document_url
  from docs d cross join lateral (
    select id,sha256,content_text from public.document_versions
    where document_id=d.id and nullif(btrim(content_text),'') is not null
    order by fetched_at desc,id desc limit 1
  ) v
  union all
  select d.id,d.source_code,d.document_url,d.document_date,d.title,
    'PDF_DOSYA_ADI',p.id::text,p.sha256,null::integer,
    concat_ws(' ',p.file_name,p.pdf_url),p.pdf_url
  from docs d join public.pdf_archive p on p.document_id=d.id and p.source_code=d.source_code
  union all
  select d.id,d.source_code,d.document_url,d.document_date,d.title,
    'PDF_SAYFA',p.id::text,p.sha256,(j.value->>'page')::integer,j.value->>'text',p.pdf_url
  from docs d join public.pdf_archive p on p.document_id=d.id and p.source_code=d.source_code
  cross join lateral jsonb_array_elements(case when jsonb_typeof(p.page_contents)='array' then p.page_contents else '[]'::jsonb end) j
  where j.value->>'page' ~ '^[0-9]{1,8}$' and not coalesce(j.value->>'ocr_required'='true',false)
  union all
  select d.id,d.source_code,d.document_url,d.document_date,d.title,
    'OCR_SAYFA',p.id::text,p.sha256,o.page_number,o.content_text,p.pdf_url
  from docs d join public.pdf_archive p on p.document_id=d.id and p.source_code=d.source_code
  join public.pdf_ocr_pages o on o.pdf_id=p.id and o.pdf_sha256=p.sha256
    and o.status='completed' and o.page_number between 1 and p.page_count
)
select 'DEN-001'::text as agent_code,document_id,source_code,document_url,document_date,title,
  evidence_type,evidence_id,evidence_sha256,page_number,evidence_url,
  substring(regexp_replace(evidence_text,'[[:space:]]+',' ','g')
    from '(?i).{0,100}denet[iıİI]̇?m[[:space:][:punct:]]+kom[iıİI]̇?syon.{0,180}') as evidence_excerpt,
  'INSAN_KONTROLU_BEKLIYOR'::text as review_status
from candidates
where replace(lower(translate(evidence_text,'İIı','iii')),chr(775),'') ~ 'denetim[[:space:][:punct:]]+komisyon';
revoke all on public.ms_denetim_komisyonu_adaylari from public, anon, authenticated;
grant select on public.ms_denetim_komisyonu_adaylari to service_role;
