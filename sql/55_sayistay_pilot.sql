-- Aşama 55 pilot: public audit reports, no claim of complete inventory.
begin;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','İBB 2025 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/1aYBj4VYew-istanbul-buyuksehir-belediyesi','https://www.sayistay.gov.tr/reports','discovered','1aYBj4VYew-istanbul-buyuksehir-belediyesi','{"report_year":2025,"institution":"İBB","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/1aYBj4VYew-istanbul-buyuksehir-belediyesi',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/1aYBj4VYew-istanbul-buyuksehir-belediyesi'
on conflict (document_id,pdf_url) do nothing;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','Metro İstanbul 2025 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi','https://www.sayistay.gov.tr/reports','discovered','A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi','{"report_year":2025,"institution":"Metro İstanbul","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/A6gVRGBgjz-metro-istanbul-sanayi-ve-ticaret-anonim-sirketi'
on conflict (document_id,pdf_url) do nothing;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','İSKİ 2025 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski','https://www.sayistay.gov.tr/reports','discovered','47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski','{"report_year":2025,"institution":"İSKİ","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/47o879JYy6-istanbul-su-ve-kanalizasyon-idaresi-genel-mudurlugu-iski'
on conflict (document_id,pdf_url) do nothing;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','İBB 2024 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/2Mgpb5XYjy-istanbul-buyuksehir-belediyesi','https://www.sayistay.gov.tr/reports','discovered','2Mgpb5XYjy-istanbul-buyuksehir-belediyesi','{"report_year":2024,"institution":"İBB","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/2Mgpb5XYjy-istanbul-buyuksehir-belediyesi',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/2Mgpb5XYjy-istanbul-buyuksehir-belediyesi'
on conflict (document_id,pdf_url) do nothing;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','İBB 2023 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/legKNe2ov2-istanbul-buyuksehir-belediyesi','https://www.sayistay.gov.tr/reports','discovered','legKNe2ov2-istanbul-buyuksehir-belediyesi','{"report_year":2023,"institution":"İBB","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/legKNe2ov2-istanbul-buyuksehir-belediyesi',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/legKNe2ov2-istanbul-buyuksehir-belediyesi'
on conflict (document_id,pdf_url) do nothing;
insert into public.discovered_documents (source_code,agent_code,title,document_url,listing_url,status,external_id,source_metadata)
values ('SAYISTAY-RAPOR','DEN-002','İETT 2023 Sayıştay Denetim Raporu','https://www.sayistay.gov.tr/reports/p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett','https://www.sayistay.gov.tr/reports','discovered','p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett','{"report_year":2023,"institution":"İETT","report_kind":"Sayıştay denetim raporu","pilot":true}'::jsonb)
on conflict (source_code,document_url) do nothing;
insert into public.pdf_archive (document_id,source_code,pdf_url,created_at)
select id,source_code,'https://www.sayistay.gov.tr/reports/download/p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett',clock_timestamp() from public.discovered_documents
where source_code='SAYISTAY-RAPOR' and document_url='https://www.sayistay.gov.tr/reports/p1gz1jdo6d-istanbul-elektrik-tramvay-ve-tunel-isletmeleri-genel-mudurlugu-iett'
on conflict (document_id,pdf_url) do nothing;
commit;
