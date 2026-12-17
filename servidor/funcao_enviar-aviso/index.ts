// Fervor · Edge Function "enviar-aviso"
// Envia uma notificação para todos os celulares que ativaram os avisos (hoje: novo devocional) e grava na caixa de avisos de cada pessoa.
// Só administradores (logados no app) conseguem chamar.
import webpush from "npm:web-push@3.6.7";
import { createClient } from "npm:@supabase/supabase-js@2";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (o: unknown, status = 200) =>
  new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json" } });
const SITE = "https://fervor.website/";
const OLD = "https://thiagorgalvao-sketch.github.io/escala-b6/";
// a chave pode ter sido colada com o nome ("VAPID_PRIVATE_KEY=..."), espaços, aspas ou "=" no fim
const limpa = (s: unknown) => String(s ?? "").replace(/^\s*[A-Za-z_]+\s*=\s*/, "").replace(/[\s"']/g, "").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ erro: "use POST" }, 405);
  try {
    const url = Deno.env.get("SUPABASE_URL")!;
    const anon = Deno.env.get("SUPABASE_ANON_KEY")!;
    const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
    const pub = limpa(Deno.env.get("VAPID_PUBLIC_KEY"));
    const priv = limpa(Deno.env.get("VAPID_PRIVATE_KEY"));
    if (!pub || !priv) return json({ erro: "faltam as chaves VAPID nos segredos da função" }, 500);

    // quem chamou é administrador?
    const auth = req.headers.get("Authorization") ?? "";
    const quem = createClient(url, anon, { global: { headers: { Authorization: auth } } });
    const { data: ok } = await quem.rpc("is_admin");
    if (ok !== true) return json({ erro: "sem permissão" }, 403);

    const b = await req.json().catch(() => ({}));
    const titulo = String(b.titulo || "Fervor").slice(0, 80), texto = String(b.texto || "").slice(0, 240);
    const payload = JSON.stringify({
      title: titulo,
      body: texto,
      url: typeof b.url === "string" && b.url.startsWith(SITE) ? b.url : typeof b.url === "string" && b.url.startsWith(OLD) ? SITE + b.url.slice(OLD.length) : SITE,
      tag: String(b.tag || "fervor").slice(0, 60),
    });

    webpush.setVapidDetails(SITE, pub, priv);
    const db = createClient(url, service);
    // caixa de avisos do app: todos os membros ativos com conta
    const { data: us } = await db.from("membros").select("user_id").eq("ativo", true).not("user_id", "is", null);
    const linhas = (us ?? []).map((u) => ({ user_id: u.user_id, titulo, corpo: texto, push_enviado: true }));
    if (linhas.length) await db.from("notificacoes").insert(linhas);
    const { data: subs, error } = await db.from("push_subs").select("endpoint,p256dh,auth");
    if (error) return json({ erro: error.message }, 500);

    let enviados = 0, removidos = 0, falhas = 0;
    await Promise.all((subs ?? []).map(async (s) => {
      try {
        await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, payload, { TTL: 86400 });
        enviados++;
      } catch (e) {
        const st = (e as { statusCode?: number }).statusCode;
        if (st === 404 || st === 410) {
          removidos++;
          await db.from("push_subs").delete().eq("endpoint", s.endpoint);
        } else falhas++;
      }
    }));
    return json({ enviados, removidos, falhas, total: subs?.length ?? 0 });
  } catch (e) {
    return json({ erro: String((e as Error)?.message ?? e) }, 500);
  }
});
