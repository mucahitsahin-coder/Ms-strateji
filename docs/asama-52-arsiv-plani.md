# MS STRATEJİ — Aşama 52: 2019–2026 meclis arşivi

Durum: Taslak / Aşama 51/B'nin yeni canlı testi ve birleştirme onayı bekleniyor.
Bu belge bir plan olup otomatik taramayı veya Supabase yazımını başlatmaz.

## Kapsam

- 1 Ocak 2019 dahil, 1 Ocak 2027 hariç; Europe/Istanbul saat diliminde 96 ay.
- IBB-KARAR: meclis-karar / tarih. IBB-GUNDEM: meclis-gundem / baslama.
- Her kaynakta 96 pencere, toplam 192 başlangıç penceresi. Önce en yakın
  tamamlanmış dönemlerden başlayarak, her ay ayrı ilerleme kaydı.
- Kaynağın normal halka açık web arama formu ve sayfalama kontrolleri
  kullanılır; tarayıcı dışında oturum/anahtar aktarılmaz veya özel API denenmez.
- Aşama 51/B'deki sınır doğrulaması: arayüz bir gün tamponla sorgulanır,
  sayfaların tümü doğrulandıktan sonra yerel olarak hedef ayın başlangıcı
  dahil, sonraki ay başlangıcı hariç kayıtları tutulur. Yok sayılan tampon
  kayıtları sayılır; tampon kapsamı doğrulanamazsa pencere tamamlandı sayılmaz.

## 52/A — Salt okunur envanter ve pilot

1. İki kaynak için 2019 Haziran ve 2026 Haziran örneklerini tüm sayfalarıyla
   çek. Her sayfanın kaynak, tarih filtresi, sıra numarası, sonuç sayısı ve
   benzersiz belge id'lerini doğrula.
2. Her pencere için arayüz toplamı, sayfa sayısı, indirilen benzersiz id
   sayısı ve hedef ay içindeki kayıt sayısını ayrı raporla. Boş sonucu yalnız
   doğru filtre ve doğrulanmış sıfır toplamla kabul et.
3. 1000 kayıt veya 50 sayfaya ulaşılırsa sonucu eksiksiz varsayma; hedef
   zaman aralığını alt pencerelere böl. Haftaya, gerekiyorsa güne in.
   Tampon nedeniyle tek günlük pencere bile kapasiteye ulaşırsa durumu
   MANUEL_KONTROL olarak işaretle; kayıp olmadığını iddia etme.
4. Sayfalama boyunca toplam sayı değişirse, id yinelenirse veya sayfa eksikse
   pencereyi yeniden başlat; sınırlı tekrar sonrası hata kaydı tut.
5. Bu pilot Supabase'e yazmaz. Yalnızca sayım raporu ve örnek doğrulama
   sonuçları üretilir. İş akışı manuel başlatılır.

## 52/B — Kontrollü arşiv (ayrı onay ve pilot sonrası)

- Supabase'te mevcut public.discovered_documents ve public.document_versions
  tabloları ile public.ms_arsiv_belge_kaydet fonksiyonunu doğrula. Yeni
  sütun/izin gerekirse önce ayrı inceleme; mevcut veriler silinmez.
- Kimlik: source_code + external_id; URL ve mevcut unique kısıtlarıyla
  uyumlu olarak önce var olan belgeyle eşleştir. Bir kaynak kimliği iki
  URL ile çakışırsa otomatik birleştirme yapma; incelemeye al.
- Karar no, dosya no, belge tarihi, yayın/güncelleme tarihi, toplantı
  dönemi ve birleşimi varsa kaynaktan al. Eksik alanlar tahmin edilmez.
- Karar detay metnini kaynağa bağla; gündem PDF'lerinin gerçek URL'lerini
  resmî detay sayfasından al (arama yanıtındaki files.id tek başına URL
  değildir). PDF kayıtlarında mevcut document_id + pdf_url kısıtını koru.
- Sürüm hash'i: sıralı ve deterministik içerik; menü, hava durumu,
  arama vurgusu ve oynak metaveriler hariç. Hash değişmedikçe sürüm ekleme.
- Her pencereyi ancak tüm parçaları doğrulanıp kaydı tamamlanınca bitmiş
  işaretle. Çakışan tampon aralıkları source_code + external_id ile
  tekilleştir; yarıda kalan işlem sonraki çalıştırmada devam etsin.
- Ağ hatalarında sınırlı, artan beklemeli tekrar; 429 olduğunda Retry-After
  değerine uy; 401/403 durumlarında dur, yetkiyi aşmaya çalışma.
- Önce tek pencere yazımı ve tekrar çalıştırma testi; sonra küçük gruplar.
  PDF/OCR ve Gemini analizleri ayrı iş akışı; otomatik yayın yok.
- Kota ve çalışma süresi ölçülmeden yoğun tarama veya ücretli API çağrısı
  başlatılmaz. İlk pilot düşük eşzamanlılıkla, normal arayüz üzerinden.

## Kabul kriterleri

- 192 başlangıç penceresinin her biri için TAMAMLANDI, BOS_DOGRULANDI veya
  KONTROL_GEREKIYOR durumu ve hata/deneme sayısı; alt pencere kayıtları dahil.
- Benzersiz toplam, sayfa toplamları ve hedef aylara ait toplamlar
  birbirleriyle uzlaştırılmış; eksik/kısıtlı aralıklar ayrı listelenmiş.
- Mevcut veriler korunmuş, aynı içerik ikinci kez yazılmamış.
- Resmî kaynak linki ve belge kimliği her kayıtta izlenebilir.
- Doğrulanmamış bulgular yayınlanmaz; teklif/komisyon/meclis kararı ayrımı
  korunur, iddia ile kanıt ayrıştırılır.

## Sonraki aşama

Aşama 52/A için ayrı pilot workflow ve testler; 52/B ancak pilot sonuçları
ve kullanıcı onayıyla. Ana dalda zamanlama ancak canlı aktarım ve kota denetiminden sonra etkinleştirilir.

## 52/B toplu aktarım motoru (25 Aralık 2026)

- SQL: `sql/asama_52b_arsiv_kuyrugu.sql` — 192 pencere, RLS ve yalnız
  service_role erişimli grup yazma fonksiyonu.
- Worker: `scripts/ibb_arsiv_bulk.py`, GitHub workflow:
  `ibb-tarih-filtre-teshis.yml`, `arsiv_toplu=true`.
- `pilot` iki Haziran 2019 penceresini; `next` bekleyen en yakın iki kapalı
  ay/kaynak penceresini seçer. Aralık 2026 ancak ay bittikten sonra seçilir.
- Yedi sayfayı aşan pencere iki tarih parçasına bölünür; tek günde
  gerekirse 49 sayfaya kadar doğrulanmış ileri arayüz adımları kullanılır.
  Kalan kapasite veya doğrulama sorunu incelemeye bırakılır. Bütün hedef ay
  doğrulanmadan hiçbir belge yazılmaz.
- 20 kayıt/1,5 MB sınırına göre atomik gruplar; mevcut kayıt fonksiyonu ve hash
  doğrulaması. Kısmi aktarım tekrar başlatıldığında aynı belgeler güvenle
  işlenebilir; tamamlanmış aylar atlanır. Her ayın sayacı ve durum bilgisi
  kuyrukta tutulur. Yeni sürüm sayısı o çalışmadaki teyit edilen eklemelerdir.
- Ağ geçici hataları sınırlı tekrar; yetki, kota veya veri tutarlılığı hatasında
  güvenli duruş. Manuel kontrol kayıtları otomatik olarak yeniden başlatılmaz.
- Gündemler yalnız üstveri ve ek referanslarıyla envantere girer. PDF bağlantısı
  çözümleme ve OCR ayrı aşamadır. Mevcut dönem sonradan kaynak güncellenirse
  ayrı güncelleme taraması gerekir. Planlı çalışma ana dalda günlük 05:17 İstanbul saati (02:17 UTC), iki
  pencere ile sınırlıdır. 350 MiB DB koruma eşiği sunucu boyutunun
  kontrolüyle uygulanır; bu tam bir Supabase faturalama ölçümü değildir.
  GitHub harcama limiti $0 olarak doğrulandı. Yeni tarih ve PDF iş akışları
  ayrı aşamalardır.

### Yoğun karar pencereleri
Yedi sayfadan büyük karar aylarında, arayüzün gösterdiği UTC tarih sınırları
ayrık küçük aralıklara bölünür. Alt aralıkların doğrulanmış toplamı üst
aralığın gösterdiği toplamla birebir eşleşmedikçe yazım yapılmaz. Tarih
seçicisinin tek gün veya farklı saatlerdeki kayıtları eksik döndürdüğü
durumlarda bu mutabakat zorunludur. Kapasite ve doğrulama hatası incelemede
kalır; dört kuyruk denemesinden sonra otomatik yeniden deneme olmaz.

### Belge bazlı kontrollü ayırma (26 Aralık 2026)
Salt okunur teşhis #20: Kasım 2026 kararlarının 173 kaynak kaydı mutabık;
172 payload hazırlandı, 31858 kaynak kimliğinin bağlantı/slug doğrulaması
başarısız oldu. Eksik adres tahmin edilmez. Tam kaynak envanteri doğrulandıktan
sonra benzersiz, sayısal kimliklerle izlenebilen hatalı kayıtlar ayrılır;
URL çakışmasının her iki tarafı da ayrılır. İnceleme listesi eksiksiz
saklanabiliyor ve kalan + ayrılan = kaynak toplamı ise kalanlar atomik
gruplarla yazılır. Ay durumu `review` olarak kalır; doğrulanmış toplam ile
kaydedilen sayı ayrı tutulur. Belirsiz kimlik veya yinelenen kayıt varsa
kısmi aktarım yapılmaz. `repair` yalnız Kasım 2026 karar penceresini ve dört
denemeden sonraki manuel yeniden çalıştırmayı seçer. #21 kaynak bağlantısı
zaman aşımında kaldı; #22 canlı aktarımı 132 yeni karar sürümüyle başarıyla
doğrulandı. Bu nedenle yalnız beşinci deneme `InitialSearchTransientError`
nedeniyle kesilmişse altıncı, son manuel deneme de seçilebilir; zamanlanmış `next`
modu inceleme durumundaki pencereye dokunmaz. Diğer pencerelerin taraması
ayrı devam edebilir. Başarısız servis/kapasite kontrolünde aktarım durur.
