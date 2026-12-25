# Aşama 54 — İSKİ rapor arşivi

İSKİ-001 ajanına bağlı ISKI-RAPOR PDF kaynağı. İlk pilot 5 resmî CDN belgesi ile sınırlı; tam katalog keşfi ve OCR henüz doğrulanmadı. PDF arşivi günlük 06:27 İstanbul saatinde en çok iki dosya indirir (GitHub zamanlaması gecikebilir). İETT ve İBB için mevcut motor, sınırlamalar ve concurrency korunur. Yeni PDF kaynağının yalnızca cdn.iski.istanbul/uploads/ HTTPS adresleri kabul edilir. Ücretli yeni hizmet veya API çağrısı eklenmez.

İlk katalog SQL (tekrar çalıştırılabilir):
```sql
with items(title,url,report_year) as (values
('İSKİ 2025 Mali Durum ve Beklentiler Raporu','https://cdn.iski.istanbul/uploads/2025_MDB_Raporu_3be9ff342b.pdf',2025),
('İSKİ 2023 Performans Programı','https://cdn.iski.istanbul/uploads/2023_PERFORMANS_PROGRAMI_f4639e51b8.pdf',2023),
('İSKİ 2019 Performans Programı','https://cdn.iski.istanbul/uploads/2019_PERFORMANS_PROGRAMI_WEB_5f1248532e.pdf',2019),
('İSKİ 2016 Performans Programı','https://cdn.iski.istanbul/uploads/PP_2016_d3b6aa8fc7.pdf',2016),
('İSKİ 2013 Performans Programı','https://cdn.iski.istanbul/uploads/ISKI_Performans_Programi_2013_42d99a5ff7.pdf',2013)
), ins as (insert into public.discovered_documents(source_code,agent_code,title,document_url,listing_url,source_metadata,status) select 'ISKI-RAPOR','ISKI-001',title,url,url,jsonb_build_object('report_year',report_year,'discovery','official_pdf'), 'discovered' from items on conflict (source_code,document_url) do nothing returning id)
select count(*) as yeni_belge from ins;

insert into public.pdf_archive(document_id,source_code,pdf_url)
select id,source_code,document_url from public.discovered_documents
where source_code='ISKI-RAPOR' and status='discovered'
and document_url ~* '^https://cdn\.iski\.istanbul/uploads/[^/?#]+\.pdf$'
on conflict(document_id,pdf_url) do nothing;
```

## Alternatif resmî katalog (bağımsız manuel pilot)

Cumhurbaşkanlığı Strateji ve Bütçe Başkanlığı `www.sp.gov.tr` portalındaki İSKİ 2026-2030 Stratejik Planı, 2026 Performans Programı ve 2025 Faaliyet Raporu ayrı `ISKI-SP-RAPOR` kaynağına eklendi. Yalnızca üç doğrulanmış katalog bağlantısı kabul edilir; henüz indirme doğrulanmadı. Otomatik zamanlama eklenmedi; GitHub Actions üzerinden elle kaynak seçilir. Kaynak sayfaları:
- https://www.sp.gov.tr/stratejik_plan/2026-2030-donemi-istanbul-iski-genel-mudurlugu-stratejik-plani/
- https://www.sp.gov.tr/stratejik_plan/2021-2025-donemi-istanbul-iski-genel-mudurlugu-stratejik-plani/
