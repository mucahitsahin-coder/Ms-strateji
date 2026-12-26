-- Aşama 59: Resmi kaynak kanıtı, tarama aktivasyonu değildir.
alter table public.ms_istirak_katalogu add column if not exists website_evidence_url text, add column if not exists website_source_kind text, add column if not exists website_verified_at timestamptz;
with verified(company_code, source_url, evidence_url, source_kind) as (values
('BELBIM','https://belbim.istanbul/','https://www.turkiye.gov.tr/belbim-elektronik-para-ve-odeme-hizmetleri-as','corporate_website'),
('BELTUR','https://beltur.istanbul/tr/hakkimizda','https://beltur.istanbul/tr/hakkimizda','corporate_website'),
('BOGAZICI-YONETIM','https://bogaziciyonetim.istanbul/','https://bogaziciyonetim.istanbul/wp-content/uploads/2026/04/2026-561584_idari_sartname.pdf','corporate_website'),
('GUVEN-SU','https://ibb.istanbul/guven-su-as/','https://ibb.istanbul/guven-su-as/','municipality_profile'),
('HAMIDIYE','https://ibb.istanbul/hamidiye-su-as/','https://ibb.istanbul/hamidiye-su-as/','municipality_profile'),
('IGDAS','https://igdas.istanbul/?lang=tr','https://igdas.istanbul/?lang=tr','corporate_website'),
('IPA','https://ipa.istanbul/bilgi-toplumu-hizmetleri','https://ipa.istanbul/bilgi-toplumu-hizmetleri','corporate_website'),
('ISBAK','https://www.isbak.istanbul/','https://www.isbak.istanbul/','corporate_website'),
('ISETAS','https://isetas.istanbul/kurumsal/ticari-bilgiler/','https://isetas.istanbul/kurumsal/ticari-bilgiler/','corporate_website'),
('ISFALT','https://www.isfalt.istanbul/tr','https://www.isfalt.istanbul/tr','corporate_website'),
('ISPARK','https://ispark.istanbul/sirket-bilgileri/','https://ispark.istanbul/sirket-bilgileri/','corporate_website'),
('ISPER','https://www.isper.istanbul/','https://bio.ibb.istanbul/static/media/EK-I%20%C4%B0SPER_B%C4%B0O_%C4%B0leti%C5%9Fim%20Formu%20Ayd%C4%B1nlatma%20Metni.b860c60f.pdf','corporate_website'),
('ISTAC','https://www.istac.istanbul/','https://www.istac.istanbul/','corporate_website'),
('AGAC','https://agac.istanbul/','https://agac.istanbul/images/22-11-20212e47eb20-d571-4625-8c46-b74ec787d98e.pdf','corporate_website'),
('IST-ENERJI','https://www.enerji.istanbul/','https://www.turkiye.gov.tr/istanbul-enerji-sanayi-ve-ticaret-as','corporate_website'),
('HALK-EKMEK','https://ibb.istanbul/istanbul-halk-ekmek-as/','https://ibb.istanbul/istanbul-halk-ekmek-as/','municipality_profile'),
('IST-IMAR','https://imar.istanbul/','https://imar.istanbul/','corporate_website'),
('SEHIR-HATLARI','https://sehirhatlari.istanbul/tr/','https://sehirhatlari.istanbul/tr/','corporate_website'),
('IST-ULASIM','https://ulasim.istanbul/sirket-bilgileri','https://ulasim.istanbul/sirket-bilgileri','corporate_website'),
('ISTGUVEN','https://istguven.istanbul/hakkimizda','https://istguven.istanbul/hakkimizda','corporate_website'),
('ISTON','https://iston.istanbul/biz-kimiz','https://iston.istanbul/biz-kimiz','corporate_website'),
('ISTTELKOM','https://isttelkom.istanbul/kurumsal-yonetim/','https://isttelkom.istanbul/kurumsal-yonetim/','corporate_website'),
('ISYON','https://www.isyon.istanbul/','https://www.isyon.istanbul/','corporate_website'),
('IYA','https://iya.istanbul/','https://iya.istanbul/','corporate_website'),
('KIPTAS','https://kiptas.istanbul/','https://kiptas.istanbul/','corporate_website'),
('KULTUR','https://kultur.istanbul/kultur-a-s/','https://kultur.istanbul/kultur-a-s/','corporate_website'),
('MEDYA','https://medya.istanbul/','https://medya.istanbul/wp-content/uploads/2022/07/medyaas-gk-tutanak-22-04-2022.pdf','corporate_website'),
('METRO-ISTANBUL','https://metro.istanbul/icerik/finansal-bilgiler','https://metro.istanbul/icerik/finansal-bilgiler','corporate_website'),
('SPOR-ISTANBUL','https://spor.istanbul/','https://spor.istanbul/','corporate_website'),
('UGETAM','https://ugetam.istanbul/','https://ugetam.istanbul/','corporate_website')
)
update public.ms_istirak_katalogu k set official_website=v.source_url, website_evidence_url=v.evidence_url, website_source_kind=v.source_kind, website_verified_at=now(), source_status='verified'
from verified v where k.company_code=v.company_code and k.source_status='verification_pending' and k.official_website is null;
