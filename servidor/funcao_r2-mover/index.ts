import { createClient } from 'npm:@supabase/supabase-js@2';
// Move faixas novas do Storage do Supabase para o R2 (via Worker): copia, confere o tamanho, troca os links e só então apaga a origem.
// Só mexe em arquivos com mais de 3 horas (não atrapalha uma separação em andamento).
// Chamada a cada 30 minutos pelo pg_cron (veja 32_r2_faixas.sql).
const W = 'https://fervor-faixas.fervor.workers.dev/';
const PUB = 'https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/faixas-separadas/';
const enc = (n: string) => n.split('/').map(encodeURIComponent).join('/');
Deno.serve(async (req) => {
  const sb = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!);
  const { data: k } = await sb.from('segredos').select('valor').eq('chave', 'cron').maybeSingle();
  const key = req.headers.get('x-cron-key') || req.headers.get('x-key');
  if (!k || !key || key !== k.valor) return new Response('no', { status: 401 });
  const wk = Deno.env.get('R2_WORKER_KEY');
  if (!wk) return new Response(JSON.stringify({ erro: 'falta R2_WORKER_KEY' }), { status: 500 });
  const corpo = await req.json().catch(() => ({}));
  const horas = typeof corpo.horas === 'number' && corpo.horas >= 0 ? corpo.horas : 3;
  const prefixo = typeof corpo.prefixo === 'string' ? corpo.prefixo : '';
  const b = sb.storage.from('faixas-separadas');
  const achados: { nome: string; t: number }[] = [];
  const walk = async (p: string) => {
    const { data } = await b.list(p, { limit: 1000 });
    for (const o of data || []) {
      const f = p ? p + '/' + o.name : o.name;
      if (o.id) achados.push({ nome: f, t: new Date(o.created_at || o.updated_at || 0).getTime() }); else await walk(f);
    }
  };
  await walk('');
  const velhos = achados.filter((a) => Date.now() - a.t > horas * 3600 * 1000 && !a.nome.endsWith('.emptyFolderPlaceholder') && a.nome.startsWith(prefixo)).slice(0, 5);
  const log: unknown[] = [];
  for (const a of velhos) {
    try {
      const { data, error } = await b.download(a.nome);
      if (error || !data) { log.push({ nome: a.nome, erro: 'download ' + (error?.message || '') }); continue; }
      const buf = new Uint8Array(await data.arrayBuffer());
      const put = await fetch(W + enc(a.nome), { method: 'PUT', body: buf, headers: { 'x-key': wk, 'content-type': data.type || 'audio/mpeg' } });
      await put.text();
      if (!put.ok) { log.push({ nome: a.nome, erro: 'worker ' + put.status }); continue; }
      const head = await fetch(W + enc(a.nome), { method: 'HEAD' });
      if (Number(head.headers.get('content-length') || 0) !== buf.length) { log.push({ nome: a.nome, erro: 'tamanho diferente' }); continue; }
      const { data: n, error: e2 } = await sb.rpc('r2_trocar_url', { p_old: PUB + enc(a.nome), p_new: W + enc(a.nome) });
      if (enc(a.nome) !== a.nome) await sb.rpc('r2_trocar_url', { p_old: PUB + a.nome, p_new: W + a.nome });
      if (e2) { log.push({ nome: a.nome, erro: 'trocar link: ' + e2.message }); continue; }
      const rm = await b.remove([a.nome]);
      log.push({ nome: a.nome, movido: true, docs: n, apagado: !rm.error });
    } catch (e) { log.push({ nome: a.nome, erro: String(e) }); }
  }
  return new Response(JSON.stringify({ no_bucket: achados.length, elegiveis: velhos.length, log }), { headers: { 'content-type': 'application/json' } });
});
