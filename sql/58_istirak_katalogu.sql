-- 2026 IBB Performans Programi, organizasyon semasi, basili s.19 / PDF s.21.
-- Esit dagilim (5 sirket / ajan). Web kaynaklari henuz dogrulanmadi.
create table if not exists public.ms_istirak_katalogu (
  company_code text primary key,
  company_name text not null unique,
  agent_code text not null references public.agents(code),
  roster_year integer not null default 2026,
  roster_source_url text not null default 'https://finansman.ibb.istanbul/wp-content/uploads/2025/12/2026PERFORMANSPROGRAMI-1.pdf#page=21',
  official_website text,
  source_status text not null default 'verification_pending'
    check (source_status in ('verification_pending','verified','pilot_passed')),
  check (source_status='verification_pending' or official_website is not null),
  created_at timestamptz not null default now()
);
alter table public.ms_istirak_katalogu enable row level security;
revoke all on public.ms_istirak_katalogu from public, anon, authenticated;
grant select on public.ms_istirak_katalogu to service_role;
create index if not exists ms_istirak_katalogu_agent_idx on public.ms_istirak_katalogu(agent_code);
insert into public.ms_istirak_katalogu(company_code,company_name,agent_code)
values
('BELBIM','BELBİM AŞ','IST-001'),
('BELTUR','BELTUR AŞ','IST-001'),
('BOGAZICI-YONETIM','BOĞAZİÇİ YÖNETİM AŞ','IST-001'),
('GUVEN-SU','GÜVEN SU AŞ','IST-001'),
('HAMIDIYE','HAMİDİYE SU AŞ','IST-001'),
('IGDAS','İGDAŞ','IST-002'),
('IPA','İPA STRATEJİK DANIŞMANLIK AŞ','IST-002'),
('ISBAK','İSBAK AŞ','IST-002'),
('ISETAS','İSETAŞ','IST-002'),
('ISFALT','İSFALT AŞ','IST-002'),
('ISPARK','İSPARK AŞ','IST-003'),
('ISPER','İSPER AŞ','IST-003'),
('ISTAC','İSTAÇ AŞ','IST-003'),
('AGAC','İSTANBUL AĞAÇ VE PEYZAJ AŞ','IST-003'),
('IST-ENERJI','İSTANBUL ENERJİ AŞ','IST-003'),
('HALK-EKMEK','İSTANBUL HALK EKMEK AŞ','IST-004'),
('IST-IMAR','İSTANBUL İMAR AŞ','IST-004'),
('SEHIR-HATLARI','İSTANBUL ŞEHİR HATLARI AŞ','IST-004'),
('IST-ULASIM','İSTANBUL ULAŞIM AŞ','IST-004'),
('ISTGUVEN','İSTGÜVEN AŞ','IST-004'),
('ISTON','İSTON AŞ','IST-005'),
('ISTTELKOM','İSTTELKOM AŞ','IST-005'),
('ISYON','İSYÖN AŞ','IST-005'),
('IYA','İYA DANIŞMANLIK AŞ','IST-005'),
('KIPTAS','KİPTAŞ','IST-005'),
('KULTUR','KÜLTÜR AŞ','IST-006'),
('MEDYA','MEDYA AŞ','IST-006'),
('METRO-ISTANBUL','METRO İSTANBUL AŞ','IST-006'),
('SPOR-ISTANBUL','SPOR İSTANBUL AŞ','IST-006'),
('UGETAM','UGETAM AŞ','IST-006')
on conflict (company_code) do nothing;
