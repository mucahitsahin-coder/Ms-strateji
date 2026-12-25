begin;
create or replace function public.ms_pdf_arsiv_kapasite()
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
 select jsonb_build_object(
   'db_bytes', pg_database_size(current_database()),
   'storage_bytes', case when count(*) filter (where metadata->>'size' is null or metadata->>'size' !~ '^[0-9]+$') = 0
      then coalesce(sum(case when metadata->>'size' ~ '^[0-9]+$' then (metadata->>'size')::bigint else 0 end),0)
      else null end
 )
 from storage.objects;
$$;
revoke all on function public.ms_pdf_arsiv_kapasite() from public, anon, authenticated;
grant execute on function public.ms_pdf_arsiv_kapasite() to service_role;
commit;
