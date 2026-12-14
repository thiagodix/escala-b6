// Worker do Fervor: entrega (leitura pública) e recebe (escrita protegida) as faixas no bucket R2.
// Ligação necessária: R2 bucket binding com o nome BUCKET -> fervor-faixas
// Segredo necessário: UPLOAD_KEY (texto longo e aleatório; só quem escreve usa)
const CORS = {
  'access-control-allow-origin': '*',
  'access-control-allow-methods': 'GET, HEAD, PUT, OPTIONS',
  'access-control-allow-headers': 'x-key, content-type, range',
  'access-control-expose-headers': 'content-length, content-range, accept-ranges, etag',
};
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const key = decodeURIComponent(url.pathname.slice(1));
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
    if (!key) return new Response('Fervor faixas', { headers: CORS });
    if (req.method === 'PUT') {
      if (!env.UPLOAD_KEY || req.headers.get('x-key') !== env.UPLOAD_KEY) return new Response('no', { status: 401, headers: CORS });
      await env.BUCKET.put(key, req.body, { httpMetadata: { contentType: req.headers.get('content-type') || 'audio/mpeg' } });
      const h = await env.BUCKET.head(key);
      return new Response(JSON.stringify({ key, size: h ? h.size : 0 }), { headers: { ...CORS, 'content-type': 'application/json' } });
    }
    if (req.method !== 'GET' && req.method !== 'HEAD') return new Response('no', { status: 405, headers: CORS });
    const range = req.headers.get('range');
    const o = await env.BUCKET.get(key, range ? { range: req.headers } : undefined);
    if (!o) return new Response('not found', { status: 404, headers: CORS });
    const h = new Headers(CORS);
    o.writeHttpMetadata(h);
    h.set('etag', o.httpEtag);
    h.set('accept-ranges', 'bytes');
    h.set('cache-control', 'public, max-age=31536000, immutable');
    let status = 200;
    if (range && o.range) {
      const r = o.range, start = r.offset ?? 0, len = r.length ?? (o.size - start);
      h.set('content-range', `bytes ${start}-${start + len - 1}/${o.size}`);
      h.set('content-length', String(len));
      status = 206;
    } else h.set('content-length', String(o.size));
    return new Response(req.method === 'HEAD' ? null : o.body, { status, headers: h });
  },
};
