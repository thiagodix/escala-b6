-- Faixas no R2 (14-15/12/2026)
-- Worker "fervor-faixas" (Cloudflare) entrega e recebe as faixas; ver servidor/r2-worker/worker.js
-- Segredos: UPLOAD_KEY (Worker) e R2_WORKER_KEY (Supabase, mesmo valor). Nunca versionar os valores.
create or replace function public.r2_trocar_url(p_old text, p_new text) returns int language plpgsql security definer set search_path to 'public' as $f$
declare n1 int; n2 int;
begin
  if length(p_old) < 40 or length(p_new) < 20 then raise exception 'parametros invalidos'; end if;
  update public.team set j = replace(j, p_old, p_new) where j like '%'||p_old||'%'; get diagnostics n1 = row_count;
  update public.pub set j = replace(j, p_old, p_new) where j like '%'||p_old||'%'; get diagnostics n2 = row_count;
  return n1 + n2;
end $f$;
revoke execute on function public.r2_trocar_url(text,text) from public, anon, authenticated;
grant execute on function public.r2_trocar_url(text,text) to service_role;
-- rotina a cada 30 minutos: move faixas novas (mais de 3 h) do Storage do Supabase para o R2
-- select cron.schedule('fervor-faixas-r2','*/30 * * * *', $$select net.http_post(url:='https://hofrthndlstofytlapzk.supabase.co/functions/v1/r2-mover', headers:=jsonb_build_object('Content-Type','application/json','x-cron-key',(select valor from public.segredos where chave='cron')), body:='{}'::jsonb, timeout_milliseconds:=140000)$$);
