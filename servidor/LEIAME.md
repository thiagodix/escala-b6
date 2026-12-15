# Scripts do banco (Supabase)

Rode no SQL Editor, na ordem do número. Todos podem ser repetidos sem problema.
O script 25 cria a tabela `scripts_executados`; depois dele, todo script novo termina com
`select public.marcar_script(NN, 'nome');`. Para conferir o que já rodou:

    select * from public.scripts_executados order by numero;

Os scripts 01 a 09 são anteriores a esse controle e não aparecem na tabela.

## 27_login_obrigatorio.sql
Fecha o Fervor: sem login não se lê nada. Antes de rodar, todo integrante ativo precisa ter
acesso criado (Ajustes > Acessos > Criar acesso); o script para e lista quem falta. No fim,
mostra o que um visitante ainda alcança (só login, registro de erros e aviso no celular).

## Funções do servidor (Edge Functions) em uso
O código de cada uma fica em `servidor/funcao_<nome>/index.ts` (quem manda é o Supabase; aqui é a cópia documentada).

- `rotina-diaria` (todo dia 08h): avisos "Ensaio hoje" e "Culto hoje" só para quem está escalado.
- `aviso-semana` (segunda 09h): "Programação da Semana".
- `r2-mover` (a cada 30 min): leva faixas novas para o R2 (Worker `servidor/r2-worker/worker.js`) e troca os links.
- `chat-aviso`, `enviar-aviso`, `gerenciar-acesso`, `agenda`, `buscar-cifra`, `separar-faixas`: chamadas pelo app.

Os agendamentos (pg_cron) são: backup diário, rotina-diaria, aviso-semana, limpeza do histórico (domingo) e r2-mover.
Só existem esses 3 avisos automáticos; não há aviso de erros.

## 33_limpeza_15dez.sql
Remove backups antigos de novembro e o lembrete de disponibilidade.

