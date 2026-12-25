BEGIN;
CREATE FUNCTION public.ms_arsiv_kapasite()
RETURNS bigint LANGUAGE sql STABLE SECURITY INVOKER SET search_path TO 'pg_catalog' AS $$
  SELECT pg_database_size(current_database())
$$;
REVOKE ALL ON FUNCTION public.ms_arsiv_kapasite() FROM PUBLIC, anon, authenticated, ms_runner;
GRANT EXECUTE ON FUNCTION public.ms_arsiv_kapasite() TO service_role;
COMMIT;
