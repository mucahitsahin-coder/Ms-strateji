# Aşama 53 – İETT PDF arşivi

İETT'nin resmî rapor kataloğunda daha önce keşfedilmiş 43 PDF, mevcut
pdf_archive tablosuna idempotent olarak eklenmiştir. PDF'ler kaynağa özel
kuyrukla indirilir, şifresiz içerik SHA-256 özetiyle doğrulanır ve özel
pdf-archive/IETT-RAPOR/ dizininde saklanır. Kısa sayfalar mevcut OCR kuyruğuna
gider. İlk çalışma en fazla dört dosya okur. PDF başına 50 MiB; projede
350 MiB veritabanı ve 650 MiB depolama koruma sınırı uygulanır. Kapasite
sorgusu yalnız servis rolüne açık ve security invoker'dır. Otomatik arşiv
işleri ortak concurrency grubunda seri çalışır. Kaynak kataloğunun gelecekte
yeniden keşfi henüz bu aşamada etkin değildir. Başarısız kayıtlar üç denemeden
sonra bekletilir; herhangi bir model çağrısı yapılmaz. Mevcut OCR zamanlaması
sürüyor. GitHub harcama bütçesi artırılmaz.

Kuyruğa ekleme SQL'i:
```sql
insert into public.pdf_archive(document_id,source_code,pdf_url)
select id,source_code,document_url from public.discovered_documents
where source_code='IETT-RAPOR' and status='discovered'
and document_url ~* '^https://iett\.istanbul/BBImages/Slider/Image/[^/?#]+\.pdf$'
on conflict(document_id,pdf_url) do nothing;
```

