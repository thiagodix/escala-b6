// Fervor · Edge Function "notif-enviar"
// Manda no celular os avisos de mudança do repertório que o banco acabou de criar (public.notificacoes, push_enviado = false).
// Chamada por public.rep_despachar() (pg_cron, a cada minuto). Protegida pela chave interna de public.segredos.
// O texto completo fica na caixa de avisos do app; aqui vai um resumo de até 6 linhas.
import webpush from "npm:web-push@3.6.7";
import { createClient } from "npm:@supabase/supabase-js@2";

const SITE = "https://fervor.website/";
const VAPID_PUB = "BD98SIeJx249KaMZa_KDzXDSX_gH9PnS0VRD1zNbRFe4XDEjP0gsG7Jo8zX_TOENMMUSXhV64Qu9Yd02U7YKl4E";
const limpa = (s: unknown) => String(s ?? "").replace(/^\s*[A-Za-z_]+\s*=\s*/, "").replace(/[\s"']/g, "").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });

Deno.serve(async (req) => {
  try {
    const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
    const { data: seg } = await db.from("segredos").select("valor").eq("chave", "cron").maybeSingle();
    const chave = req.headers.get("x-cron-key") || "";
    if (!seg || !chave || chave !== seg.valor) return json({ erro: "sem permissão" }, 403);
    try { webpush.setVapidDetails(SITE, VAPID_PUB, limpa(Deno.env.get("VAPID_PRIVATE_KEY"))); }
    catch (e) { return json({ erro: "chave VAPID inválida: " + String((e as Error)?.message ?? e) }, 500); }

    const desde = new Date(Date.now() - 6 * 3600e3).toISOString();
    const { data: avisos } = await db.from("notificacoes").select("id,user_id,culto_id,titulo,corpo").eq("push_enviado", false).gte("criado_em", desde).limit(200);
    if (!avisos || !avisos.length) return json({ enviados: 0 });

    const users = [...new Set(avisos.map((a) => a.user_id))];
    const { data: mem } = await db.from("membros").select("id,user_id").in("user_id", users);
    const membroDe = new Map((mem ?? []).map((m) => [m.user_id, m.id]));
    const { data: subs } = await db.from("push_subs").select("endpoint,p256dh,auth,membro_id").in("membro_id", [...membroDe.values()]);

    let enviados = 0;
    for (const a of avisos) {
      const mid = membroDe.get(a.user_id);
      const linhas = String(a.corpo).split("\n");
      const corpo = linhas.length > 6 ? linhas.slice(0, 6).join("\n") + "\n… e mais " + (linhas.length - 6) : a.corpo;
      const payload = JSON.stringify({ title: a.titulo, body: corpo, url: SITE + "#avisos", tag: "rep-" + (a.culto_id ?? a.id) });
      for (const s of (subs ?? []).filter((x) => x.membro_id === mid)) {
        try {
          await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, payload, { TTL: 86400 });
          enviados++;
        } catch (e) {
          const st = (e as { statusCode?: number }).statusCode;
          if (st === 404 || st === 410) await db.from("push_subs").delete().eq("endpoint", s.endpoint);
        }
      }
    }
    await db.from("notificacoes").update({ push_enviado: true }).in("id", avisos.map((a) => a.id));
    return json({ avisos: avisos.length, enviados });
  } catch (e) {
    return json({ erro: String((e as Error)?.message ?? e) }, 500);
  }
});
