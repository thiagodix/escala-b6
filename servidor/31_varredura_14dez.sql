-- Varredura 14/12/2026
-- 1) gatilho interno não deve ser chamável por anon/authenticated
revoke execute on function public.membros_guard() from public, anon, authenticated;
-- 2) índices em chaves estrangeiras
create index if not exists chat_mensagens_membro_id_idx on public.chat_mensagens(membro_id);
create index if not exists push_subs_membro_id_idx on public.push_subs(membro_id);
-- 3) auth.uid() avaliado uma vez por consulta (initplan)
alter policy chat_delete on public.chat_mensagens using (is_admin() or user_id = (select auth.uid()));
alter policy chat_insert on public.chat_mensagens with check (chat_ativo() and is_membro() and (is_admin() or membro_id in (select m.id from membros m where m.user_id = (select auth.uid()) and m.ativo)));
alter policy disp_all on public.disponibilidade using (is_lider() or membro_id in (select m.id from membros m where m.user_id = (select auth.uid()))) with check (is_lider() or membro_id in (select m.id from membros m where m.user_id = (select auth.uid())));
alter policy lideres_self on public.lideres using (user_id = (select auth.uid()));
alter policy membros_select on public.membros using (is_lider() or user_id = (select auth.uid()));
alter policy membros_update on public.membros using (is_admin() or user_id = (select auth.uid())) with check (is_admin() or user_id = (select auth.uid()));
alter policy pedidos_ins on public.pedidos with check (user_id = (select auth.uid()) and is_membro());
alter policy pedidos_sel on public.pedidos using (is_lider() or user_id = (select auth.uid()));
alter policy prefs_own on public.prefs_membro using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
alter policy team_hist_admin_le on public.team_hist using (exists (select 1 from admins a where a.user_id = (select auth.uid())));

-- 4) Último acesso dos usuários (tabela própria: não mexe em membros nem gera auditoria)
create table if not exists public.acessos (
  user_id uuid primary key references auth.users(id) on delete cascade,
  ultimo timestamptz not null default now(),
  aparelho text
);
alter table public.acessos enable row level security;
create policy acessos_admin_le on public.acessos for select to authenticated using (public.is_admin());
create or replace function public.registrar_acesso(p_aparelho text default null) returns void
language plpgsql security definer set search_path to 'public' as $$
begin
  if auth.uid() is null then return; end if;
  insert into public.acessos(user_id, ultimo, aparelho) values (auth.uid(), now(), left(p_aparelho,60))
  on conflict (user_id) do update set ultimo = now(), aparelho = left(p_aparelho,60)
  where public.acessos.ultimo < now() - interval '30 minutes';
end $$;
revoke execute on function public.registrar_acesso(text) from public, anon;
grant execute on function public.registrar_acesso(text) to authenticated;
