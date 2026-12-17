// Fervor · Edge Function "aviso-semana"
// Segunda-feira às 09h (Brasília), pelo pg_cron: "B6: Programação da Semana" para quem ativou o aviso semanal.
import webpush from "npm:web-push@3.6.7";
import { createClient } from "npm:@supabase/supabase-js@2";

const SITE = "https://fervor.website/";
const VAPID_PUB = "BD98SIeJx249KaMZa_KDzXDSX_gH9PnS0VRD1zNbRFe4XDEjP0gsG7Jo8zX_TOENMMUSXhV64Qu9Yd02U7YKl4E";
const WD = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const limpa = (s: unknown) => String(s ?? "").replace(/^\s*[A-Za-z_]+\s*=\s*/, "").replace(/[\s"']/g, "").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
const dia = (d: string) => WD[new Date(d + "T12:00:00Z").getUTCDay()] + " " + d.slice(8, 10) + "/" + d.slice(5, 7);

Deno.serve(async (req) => {
  try {
    const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
    const { data: seg } = await db.from("segredos").select("valor").eq("chave", "cron").maybeSingle();
    const chave = req.headers.get("x-cron-key") || "";
    if (!seg || !chave || chave !== seg.valor) return json({ erro: "sem permissão" }, 403);
    webpush.setVapidDetails(SITE, VAPID_PUB, limpa(Deno.env.get("VAPID_PRIVATE_KEY")));

    const hoje = new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10);
    const fim = new Date(Date.now() - 3 * 3600e3 + 7 * 86400e3).toISOString().slice(0, 10);
    const { data: rows } = await db.from("pub").select("id,j").like("id", "l\\_%");
    const ens: { k: string; t: string }[] = [], cul: { k: string; t: string }[] = [];
    for (const r of rows ?? []) {
      let o: Record<string, any>;
      try { o = JSON.parse(r.j as string); } catch { continue; }
      if (o.ensData && o.ensData >= hoje && o.ensData < fim) {
        ens.push({ k: o.ensData + (o.ensHora || ""), t: dia(o.ensData) + (o.ensHora ? ", " + o.ensHora : "") + (o.ensLocal ? "\n" + o.ensLocal : "") });
      }
      if (o.date && o.date >= hoje && o.date < fim) {
        const turno = o.turno ? " (" + String(o.turno).toLowerCase() + ")" : "";
        cul.push({ k: o.date + (o.hBanda || ""), t: dia(o.date) + turno + (o.hBanda ? ", banda às " + o.hBanda : "") + (o.place ? "\n" + o.place : "") });
      }
    }
    ens.sort((a, b) => a.k.localeCompare(b.k)); cul.sort((a, b) => a.k.localeCompare(b.k));
    const linhas = [...ens.map((e) => "🎸 Ensaio: " + e.t), ...cul.map((c) => "⛪ Culto: " + c.t)];
    if (!linhas.length) return json({ enviados: 0, motivo: "nada na semana" });
    const payload = JSON.stringify({ title: "B6: Programação da Semana", body: linhas.join("\n"), url: SITE, tag: "semana-" + hoje });

    const { data: subs } = await db.from("push_subs").select("endpoint,p256dh,auth").eq("semana", true);
    // o mesmo texto também vai para a caixa de avisos de quem ativou o aviso semanal
    const { data: ms } = await db.from("push_subs").select("membro_id").eq("semana", true);
    const ids = [...new Set((ms ?? []).map((x) => x.membro_id).filter(Boolean))];
    if (ids.length) {
      const { data: us } = await db.from("membros").select("user_id").in("id", ids).not("user_id", "is", null);
      const rowsN = (us ?? []).map((u) => ({ user_id: u.user_id, titulo: "B6: Programação da Semana", corpo: linhas.join("\n"), push_enviado: true }));
      if (rowsN.length) await db.from("notificacoes").insert(rowsN);
    }
    let ok = 0, falhas = 0;
    for (const s of subs ?? []) {
      try {
        await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, payload, { TTL: 86400 });
        ok++;
      } catch (e) {
        falhas++;
        const st = (e as { statusCode?: number }).statusCode;
        if (st === 404 || st === 410) await db.from("push_subs").delete().eq("endpoint", s.endpoint);
      }
    }
    return json({ enviados: ok, falhas, aparelhos: (subs ?? []).length, texto: linhas });
  } catch (e) {
    return json({ erro: String((e as Error)?.message ?? e) }, 500);
  }
});
