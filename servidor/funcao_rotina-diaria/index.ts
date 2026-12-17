// Fervor · Edge Function "rotina-diaria"
// Chamada todo dia às 08h (horário de Brasília) pelo agendamento do banco (pg_cron).
// Avisos automáticos do Fervor: Programação da Semana (segunda, função aviso-semana), Ensaio hoje e Culto hoje (esta função). Todos também entram na caixa de avisos do app.
// Quem recebe é só quem está escalado no culto. Não há aviso de erros.
// Protegida por uma chave interna guardada em public.segredos (não é chamada pelo app).
import webpush from "npm:web-push@3.6.7";
import { createClient } from "npm:@supabase/supabase-js@2";

const SITE = "https://fervor.website/";
const VAPID_PUB = "BD98SIeJx249KaMZa_KDzXDSX_gH9PnS0VRD1zNbRFe4XDEjP0gsG7Jo8zX_TOENMMUSXhV64Qu9Yd02U7YKl4E";
const BR: Record<string, string> = { vm: "Masculina", vf: "Feminina", so: "Soprano", co: "Contralto", te: "Tenor", bt: "Bateria", bx: "Baixo", tc: "Teclado", gt: "Guitarra", vi: "Violão" };
const nz = (s: unknown): string =>
  String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
const nomeBate = (nome: string, v: unknown) => {
  const a = nz(nome), b = nz(v);
  if (!b) return false;
  if (a === b) return true;
  const w = a.split(/\s+/);
  return w.length > 1 && b === w[0] + " " + w[w.length - 1][0] + ".";
};
// a chave pode ter sido colada com o nome ("VAPID_PRIVATE_KEY=..."), espaços, aspas ou "=" no fim
const limpa = (s: unknown) => String(s ?? "").replace(/^\s*[A-Za-z_]+\s*=\s*/, "").replace(/[\s"']/g, "").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });

Deno.serve(async (req) => {
  try {
    const url = Deno.env.get("SUPABASE_URL")!;
    const db = createClient(url, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
    const { data: seg } = await db.from("segredos").select("valor").eq("chave", "cron").maybeSingle();
    const chave = req.headers.get("x-cron-key") || "";
    if (!seg || !chave || chave !== seg.valor) return json({ erro: "sem permissão" }, 403);
    const corpo = await req.json().catch(() => ({}));
    const simular = corpo && corpo.simular === true;
    const vpriv = limpa(Deno.env.get("VAPID_PRIVATE_KEY"));
    if (!vpriv && !simular) return json({ erro: "falta a chave privada VAPID" }, 500);
    let vapidOk = true, vapidMsg = "";
    try { webpush.setVapidDetails(SITE, VAPID_PUB, vpriv); } catch (e) {
      vapidOk = false; vapidMsg = String((e as Error)?.message ?? e);
    }

    const previa: unknown[] = [];
    const enviar = async (membroIds: string[], payload: Record<string, string>) => {
      if (simular) { previa.push({ para: membroIds, ...payload }); return 0; }
      if (!vapidOk || !membroIds.length) return 0;
      const { data: subs } = await db.from("push_subs").select("endpoint,p256dh,auth,membro_id").in("membro_id", membroIds);
      let n = 0;
      for (const s of subs ?? []) {
        try {
          await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, JSON.stringify({ ...payload, url: SITE }), { TTL: 86400 });
          n++;
        } catch (e) {
          const st = (e as { statusCode?: number }).statusCode;
          if (st === 404 || st === 410) await db.from("push_subs").delete().eq("endpoint", s.endpoint);
        }
      }
      return n;
    };

    // hoje no horário de Brasília (a data pode ser forçada só na simulação)
    const hoje = simular && typeof corpo.data === "string" ? corpo.data : new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10);
    const { data: rows } = await db.from("pub").select("id,j");
    const { data: membros } = await db.from("membros").select("id,nome,user_id").eq("ativo", true);
    let ensaios = 0, cultos = 0, avisados = 0;
    for (const r of rows ?? []) {
      let o: Record<string, any>;
      try { o = JSON.parse(r.j as string); } catch { continue; }
      if (!/^[el]_/.test(String(r.id))) continue;
      const temEns = !!o.ensData && o.ensData === hoje && !o.semEns, temCulto = o.date === hoje;
      if (!temEns && !temCulto) continue;
      const banda = (o.banda ?? {}) as Record<string, unknown>;
      const cid = String(o.id ?? r.id);
      const nSongs = Array.isArray(o.songIds) ? o.songIds.length : 0;
      for (const m of membros ?? []) {
        const papeis = Object.entries(banda).filter(([, v]) => nomeBate(m.nome, v)).map(([k]) => BR[k] ?? k);
        if (!papeis.length) continue;
        const tipos: [string, boolean][] = [["ens", temEns], ["dia", temCulto]];
        for (const [tp, vale] of tipos) {
          if (!vale) continue;
          const chaveL = cid + "|" + tp + "|" + hoje;
          if (!simular) {
            const { data: ja } = await db.from("lembretes_culto").select("membro_id").eq("membro_id", m.id).eq("culto_id", chaveL).maybeSingle();
            if (ja) continue;
          }
          const p = tp === "ens"
            ? { title: "Ensaio hoje", body: (o.ensHora ? o.ensHora : "") + (o.ensLocal ? (o.ensHora ? " · " : "") + o.ensLocal : "") + ". Você: " + papeis.join(", ") + (nSongs ? ". " + nSongs + " músicas." : "."), tag: "ens-" + chaveL }
            : { title: "Culto hoje", body: (o.hBanda ? "Banda às " + o.hBanda : "") + (o.place ? (o.hBanda ? " · " : "") + o.place : "") + ". Você: " + papeis.join(", ") + ".", tag: "culto-" + chaveL };
          if (!simular && m.user_id) await db.from("notificacoes").insert({ user_id: m.user_id, culto_id: cid, titulo: p.title, corpo: p.body, push_enviado: true });
          const n = await enviar([m.id], p);
          if (tp === "ens") ensaios++; else cultos++;
          avisados += n;
          if (!simular) await db.from("lembretes_culto").upsert({ membro_id: m.id, culto_id: chaveL });
        }
      }
    }
    return json({ hoje, ensaios, cultos, avisados, simulacao: simular ? previa : undefined, vapid: vapidOk ? "ok" : vapidMsg });
  } catch (e) {
    return json({ erro: String((e as Error)?.message ?? e) }, 500);
  }
});
