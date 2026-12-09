-- 30 · histórico no servidor: toda alteração/exclusão em team guarda a versão anterior em team_hist (aplicado em 09/12/2026)
create table if not exists public.team_hist(hid bigserial primary key,id text not null,j text,ver int,by text,atualizado_em timestamptz,op text not null,guardado_em timestamptz not null default now());
create index if not exists team_hist_id on public.team_hist(id, guardado_em desc);
alter table public.team_hist enable row level security;
create policy team_hist_admin_le on public.team_hist for select to authenticated using (exists(select 1 from public.admins a where a.user_id=auth.uid()));
create or replace function public.team_hist_grava() returns trigger language plpgsql security definer set search_path=public as $$
begin
  begin
    if tg_op='UPDATE' and new.j is not distinct from old.j then return new; end if;
    -- "by" é palavra reservada: precisa de aspas (sem elas, toda gravação falhava com 400 em 09/12 11h–14h30)
    insert into public.team_hist(id,j,ver,"by",atualizado_em,op) values(old.id,old.j,old.ver,old."by"::text,old.atualizado_em,lower(tg_op));
  exception when others then
    raise warning 'team_hist: %', sqlerrm;  -- o histórico nunca pode impedir uma gravação
  end;
  if tg_op='DELETE' then return old; end if; return new;
end $$;
create trigger team_hist_t before update or delete on public.team for each row execute function public.team_hist_grava();
-- limpeza semanal (pg_cron): apaga o que tem mais de 120 dias, mas mantém sempre as 10 últimas versões de cada item

-- Segurança: estas funções só devem rodar pelo gatilho e pela rotina semanal (cron), nunca por chamada pública.
revoke execute on function public.team_hist_grava() from public, anon, authenticated;
revoke execute on function public.team_hist_limpa() from public, anon, authenticated;
