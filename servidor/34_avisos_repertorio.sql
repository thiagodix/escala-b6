-- 34 · Avisos de mudança no repertório (notificação + caixa de avisos no app)
-- Como funciona:
--  1) Um gatilho em public.team compara o documento antigo com o novo e anota cada mudança (public.mudancas_rep):
--     música incluída/retirada/alterada, ensaio, tom, versão, mapa vocal e voz principal. Só cultos de hoje em diante.
--  2) A cada minuto, public.rep_despachar() procura cultos cuja ÚLTIMA mudança tem 10 minutos ou mais e cria UM aviso por pessoa
--     (public.notificacoes). Depois chama a função "notif-enviar", que manda a notificação no celular.
--  3) Quem recebe: ADMs (tudo), cantores escalados (tudo) e músicos escalados (tudo, exceto mapa vocal e voz principal, que são só de cantores: vm, vf, so, co, te).
--  4) O app mostra os avisos numa caixa (sino no topo), mesmo para quem não instalou o app ou não ativou a notificação.

create or replace function public.nz_txt(t text) returns text language sql immutable set search_path = public as $$
  select regexp_replace(lower(trim(translate(coalesce(t,''),
    'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑáàâãäéèêëíìîïóòôõöúùûüçñ','AAAAAEEEEIIIIOOOOOUUUUCNaaaaaeeeeiiiiooooouuuucn'))),'\s+',' ','g')
$$;

create or replace function public.nome_bate(p_nome text, p_v text) returns boolean language plpgsql immutable set search_path = public as $$
declare a text := nz_txt(p_nome); b text := nz_txt(p_v); w text[];
begin
  if b = '' then return false; end if;
  if a = b then return true; end if;
  w := string_to_array(a, ' ');
  return array_length(w,1) > 1 and b = w[1] || ' ' || left(w[array_length(w,1)],1) || '.';
end $$;

create table if not exists public.mudancas_rep (
  id bigserial primary key,
  culto_id text not null,
  tipo text not null check (tipo in ('musica_inc','musica_exc','musica_alt','ensaio','tom','versao','mapa','voz')),
  sid text, ant text, novo text, por text,
  criado_em timestamptz not null default now(),
  enviado boolean not null default false
);
create index if not exists mudancas_rep_pend_idx on public.mudancas_rep (culto_id) where not enviado;
alter table public.mudancas_rep enable row level security;

create table if not exists public.notificacoes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  culto_id text,
  titulo text not null,
  corpo text not null,
  criado_em timestamptz not null default now(),
  lida boolean not null default false,
  push_enviado boolean not null default false
);
create index if not exists notificacoes_user_idx on public.notificacoes (user_id, criado_em desc);
create index if not exists notificacoes_push_idx on public.notificacoes (criado_em) where not push_enviado;
alter table public.notificacoes enable row level security;
drop policy if exists notif_ver on public.notificacoes;
create policy notif_ver on public.notificacoes for select to authenticated using (user_id = (select auth.uid()));
drop policy if exists notif_ler on public.notificacoes;
create policy notif_ler on public.notificacoes for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
revoke all on public.notificacoes from anon, authenticated;
grant select on public.notificacoes to authenticated;
grant update (lida) on public.notificacoes to authenticated;
revoke all on public.mudancas_rep from anon, authenticated;

create or replace function public.rep_titulo(p_sid text) returns text language sql stable set search_path = public as $$
  select coalesce(nullif((select j::jsonb->>'title' from team where id = 's_' || p_sid),''), p_sid)
$$;

create or replace function public.rep_add(p_culto text, p_tipo text, p_sid text, p_ant text, p_novo text, p_por text) returns void
language sql security definer set search_path = public as $$
  insert into mudancas_rep (culto_id, tipo, sid, ant, novo, por) values (p_culto, p_tipo, p_sid, p_ant, p_novo, p_por)
$$;

create or replace function public.rep_diff_lista(p_id text, o jsonb, n jsonb, p_por text) returns void
language plpgsql security definer set search_path = public as $$
declare oa text[]; na text[]; rem text[]; adi text[]; usados text[] := '{}'; x text; par text; k text; ov text; nv text;
begin
  oa := array(select jsonb_array_elements_text(coalesce(o->'songIds','[]'::jsonb)));
  na := array(select jsonb_array_elements_text(coalesce(n->'songIds','[]'::jsonb)));
  adi := array(select unnest(na) except select unnest(oa));
  rem := array(select unnest(oa) except select unnest(na));
  foreach x in array adi loop
    par := null;
    select r into par from unnest(rem) r
      where r <> all(usados) and nz_txt(rep_titulo(r)) = nz_txt(rep_titulo(x)) limit 1;
    if par is not null then
      usados := usados || par;
      perform rep_add(p_id, 'versao', x, par, x, p_por);
    else
      perform rep_add(p_id, 'musica_inc', x, null, null, p_por);
    end if;
  end loop;
  foreach x in array rem loop
    if x <> all(usados) then perform rep_add(p_id, 'musica_exc', x, null, null, p_por); end if;
  end loop;
  -- tom (por culto) e voz principal
  for k in select distinct kk from (
      select jsonb_object_keys(coalesce(o->'keys','{}'::jsonb)) kk union select jsonb_object_keys(coalesce(n->'keys','{}'::jsonb))) q loop
    if k = any(na) and k = any(oa) then
      ov := coalesce(o->'keys'->>k, (select j::jsonb->>'key' from team where id = 's_' || k));
      nv := coalesce(n->'keys'->>k, (select j::jsonb->>'key' from team where id = 's_' || k));
      if ov is distinct from nv then perform rep_add(p_id, 'tom', k, ov, nv, p_por); end if;
    end if;
  end loop;
  for k in select distinct kk from (
      select jsonb_object_keys(coalesce(o->'cant','{}'::jsonb)) kk union select jsonb_object_keys(coalesce(n->'cant','{}'::jsonb))) q loop
    if k = any(na) and k = any(oa) then
      ov := coalesce(o->'cant'->>k,''); nv := coalesce(n->'cant'->>k,'');
      if ov <> nv then perform rep_add(p_id, 'voz', k, ov, nv, p_por); end if;
    end if;
  end loop;
  if coalesce(o->>'ensData','') <> coalesce(n->>'ensData','') or coalesce(o->>'ensHora','') <> coalesce(n->>'ensHora','')
     or coalesce(o->>'ensLocal','') <> coalesce(n->>'ensLocal','') or coalesce(o->>'semEns','') <> coalesce(n->>'semEns','') then
    perform rep_add(p_id, 'ensaio', null, null, null, p_por);
  end if;
end $$;

create or replace function public.rep_diff_musica(p_sid text, o jsonb, n jsonb, p_por text) returns void
language plpgsql security definer set search_path = public as $$
declare hoje text := to_char(now() at time zone 'America/Sao_Paulo','YYYY-MM-DD'); r record; f text;
  alt boolean := false; tomchg boolean := (o->>'key') is distinct from (n->>'key'); mapa boolean := (o->'vmap') is distinct from (n->'vmap');
begin
  foreach f in array array['title','artist','cifra','bpm','capo','tun','sig','link','linkV','mlinks','medleys','parts','nota'] loop
    if (o->f) is distinct from (n->f) then alt := true; end if;
  end loop;
  if not (alt or tomchg or mapa) then return; end if;
  for r in select id, j::jsonb jj from team
           where id ~ '^l_' and coalesce(j::jsonb->>'date','') >= hoje and jsonb_exists(j::jsonb->'songIds', p_sid) loop
    if alt then perform rep_add(r.id, 'musica_alt', p_sid, null, null, p_por); end if;
    if mapa then perform rep_add(r.id, 'mapa', p_sid, null, null, p_por); end if;
    if tomchg and (r.jj->'keys'->>p_sid) is null then perform rep_add(r.id, 'tom', p_sid, o->>'key', n->>'key', p_por); end if;
  end loop;
end $$;

create or replace function public.rep_registrar() returns trigger language plpgsql security definer set search_path = public as $$
declare o jsonb; n jsonb; hoje text := to_char(now() at time zone 'America/Sao_Paulo','YYYY-MM-DD');
begin
  begin o := old.j::jsonb; n := new.j::jsonb; exception when others then return new; end;
  if new.id ~ '^l_' then
    if coalesce(n->>'date','') >= hoje then perform rep_diff_lista(new.id, o, n, new."by"); end if;
  elsif new.id ~ '^s_' then
    perform rep_diff_musica(substr(new.id, 3), o, n, new."by");
  end if;
  return new;
exception when others then
  return new; -- nunca impede o salvamento
end $$;

drop trigger if exists team_rep_mudancas on public.team;
create trigger team_rep_mudancas after update on public.team
  for each row when (old.j is distinct from new.j and (new.id ~ '^l_' or new.id ~ '^s_'))
  execute function public.rep_registrar();

create or replace function public.rep_despachar_culto(p_culto text) returns int
language plpgsql security definer set search_path = public as $$
declare d jsonb; hoje text := to_char(now() at time zone 'America/Sao_Paulo','YYYY-MM-DD');
  wd text[] := array['dom','seg','ter','qua','qui','sex','sáb'];
  linhas jsonb := '[]'::jsonb; r record; u record; t text; atual text[]; ignora text[]; n int := 0;
  titulo text; corpo text; sel jsonb; tot int;
begin
  select j::jsonb into d from team where id = p_culto;
  if d is null or coalesce(d->>'date','') < hoje then
    update mudancas_rep set enviado = true where culto_id = p_culto and not enviado;
    return 0;
  end if;
  atual := array(select jsonb_array_elements_text(coalesce(d->'songIds','[]'::jsonb)));
  -- músicas novas e versões novas já dizem tudo sobre elas: não repete tom/voz/mapa/alteração
  ignora := array(select sid from mudancas_rep where culto_id = p_culto and not enviado and tipo in ('musica_inc','versao'));

  if exists (select 1 from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'ensaio') then
    if coalesce(d->>'semEns','') in ('1','true') or coalesce(d->>'ensData','') = '' then
      t := 'Ensaio: sem ensaio marcado';
    else
      t := 'Ensaio: ' || wd[extract(dow from (d->>'ensData')::date)::int + 1] || ' ' || to_char((d->>'ensData')::date,'DD/MM')
           || coalesce(' · ' || nullif(d->>'ensHora',''),'') || coalesce(' · ' || nullif(d->>'ensLocal',''),'');
    end if;
    linhas := linhas || jsonb_build_object('t', t, 'v', false);
  end if;
  for r in select distinct sid from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'musica_inc' and sid = any(atual) loop
    linhas := linhas || jsonb_build_object('t', 'Música incluída: ' || rep_titulo(r.sid), 'v', false);
  end loop;
  for r in select distinct sid from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'musica_exc' and sid <> all(atual) loop
    linhas := linhas || jsonb_build_object('t', 'Música retirada: ' || rep_titulo(r.sid), 'v', false);
  end loop;
  for r in select distinct on (nz_txt(rep_titulo(sid))) sid from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'versao' and sid = any(atual) loop
    linhas := linhas || jsonb_build_object('t', 'Versão trocada: ' || rep_titulo(r.sid), 'v', false);
  end loop;
  for r in select sid, (array_agg(ant order by id))[1] a, (array_agg(novo order by id desc))[1] b
           from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'tom' and sid = any(atual) and sid <> all(ignora) group by sid loop
    if r.a is distinct from r.b then
      linhas := linhas || jsonb_build_object('t', 'Tom de ' || rep_titulo(r.sid) || ': ' || coalesce(r.a,'?') || ' → ' || coalesce(r.b,'?'), 'v', false);
    end if;
  end loop;
  for r in select distinct sid from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'mapa' and sid = any(atual) and sid <> all(ignora) loop
    linhas := linhas || jsonb_build_object('t', 'Mapa vocal alterado: ' || rep_titulo(r.sid), 'v', true);
  end loop;
  for r in select sid, (array_agg(ant order by id))[1] a, (array_agg(novo order by id desc))[1] b
           from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'voz' and sid = any(atual) and sid <> all(ignora) group by sid loop
    if r.a is distinct from r.b then
      linhas := linhas || jsonb_build_object('t', 'Voz principal de ' || rep_titulo(r.sid) || ': ' || coalesce(nullif(r.a,''),'—') || ' → ' || coalesce(nullif(r.b,''),'—'), 'v', true);
    end if;
  end loop;
  for r in select distinct sid from mudancas_rep where culto_id = p_culto and not enviado and tipo = 'musica_alt' and sid = any(atual) and sid <> all(ignora) loop
    linhas := linhas || jsonb_build_object('t', 'Música alterada: ' || rep_titulo(r.sid), 'v', false);
  end loop;

  if jsonb_array_length(linhas) > 0 then
    titulo := 'Repertório alterado · ' || coalesce(nullif(d->>'name',''),'Culto') || ', ' || wd[extract(dow from (d->>'date')::date)::int + 1] || ' '
              || to_char((d->>'date')::date,'DD/MM') || coalesce(' (' || lower(nullif(d->>'turno','')) || ')','');
    for u in
      select user_id, bool_or(adm) adm, bool_or(voz) voz from (
        select a.user_id, true adm, false voz from admins a
        union all
        select m.user_id, false,
               exists (select 1 from jsonb_each_text(coalesce(d->'banda','{}'::jsonb)) e(k,v) where e.k = any(array['vm','vf','so','co','te']) and nome_bate(m.nome, e.v))
          from membros m
         where m.ativo and m.user_id is not null
           and exists (select 1 from jsonb_each_text(coalesce(d->'banda','{}'::jsonb)) e(k,v) where nome_bate(m.nome, e.v))
      ) q where user_id is not null group by user_id
    loop
      select coalesce(jsonb_agg(x), '[]'::jsonb) into sel from jsonb_array_elements(linhas) x where u.adm or u.voz or not (x->>'v')::boolean;
      tot := jsonb_array_length(sel);
      if tot = 0 then continue; end if;
      select string_agg(x->>'t', E'\n') into corpo from jsonb_array_elements(sel) x;
      insert into notificacoes (user_id, culto_id, titulo, corpo) values (u.user_id, p_culto, titulo, corpo);
      n := n + 1;
    end loop;
  end if;
  update mudancas_rep set enviado = true where culto_id = p_culto and not enviado;
  return n;
end $$;

create or replace function public.rep_despachar() returns int
language plpgsql security definer set search_path = public as $$
declare c record; n int := 0; k text;
begin
  for c in select culto_id from mudancas_rep where not enviado group by culto_id
           having max(criado_em) <= now() - interval '10 minutes' loop
    n := n + rep_despachar_culto(c.culto_id);
  end loop;
  if n > 0 then
    select valor into k from segredos where chave = 'cron';
    perform net.http_post(url := 'https://hofrthndlstofytlapzk.supabase.co/functions/v1/notif-enviar',
      headers := jsonb_build_object('Content-Type','application/json','x-cron-key', k), body := '{}'::jsonb);
  end if;
  if extract(minute from now())::int = 7 then
    delete from notificacoes where criado_em < now() - interval '60 days';
    delete from mudancas_rep where enviado and criado_em < now() - interval '7 days';
  end if;
  return n;
end $$;

revoke execute on function public.rep_despachar() from public, anon, authenticated;
revoke execute on function public.rep_despachar_culto(text) from public, anon, authenticated;
revoke execute on function public.rep_diff_lista(text, jsonb, jsonb, text) from public, anon, authenticated;
revoke execute on function public.rep_diff_musica(text, jsonb, jsonb, text) from public, anon, authenticated;
revoke execute on function public.rep_add(text, text, text, text, text, text) from public, anon, authenticated;
revoke execute on function public.rep_registrar() from public, anon, authenticated;

select cron.schedule('fervor-avisos-repertorio', '* * * * *', 'select public.rep_despachar()');
