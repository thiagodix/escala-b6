-- 33 · Limpeza de 15/12: remove o que nada usa mais (aplicado no Supabase como migração "limpeza_15dez_sobras").
-- Cópias de segurança antigas de novembro (hoje há backup diário na tabela public.backups e histórico em team_hist),
-- e o lembrete de disponibilidade, que deixou de existir (os avisos automáticos são só 3: ver LEIAME).
drop table if exists public.bkp_team_20261112;
drop table if exists public.bkp_pub_20261112;
drop table if exists public.bkp_urls_github;
drop function if exists public.total_lembretes_disp();
drop table if exists public.lembretes_disp;
