// Flight watch push subscriptions. A tiny Cloudflare Worker that keeps the list of phones that
// tapped "Turn on alerts". It stores push addresses only: no names, no tracking.
//
//   POST   /subscribe          from the page: { subscription }
//   POST   /unsubscribe        from the page: { endpoint }
//   GET    /subscriptions      from GitHub Actions (Bearer ADMIN_TOKEN): the list to send to
//   DELETE /subscriptions/:id  from GitHub Actions: forget a phone that unsubscribed

const PUSH_HOSTS = [/\.googleapis\.com$/, /\.push\.apple\.com$/, /\.mozilla\.com$/, /\.mozaws\.net$/, /\.notify\.windows\.com$/];
const isPushEndpoint = url => {
  try { const u = new URL(url); return u.protocol === 'https:' && PUSH_HOSTS.some(r => r.test(u.hostname)); } catch { return false; }
};
const B64U = /^[A-Za-z0-9_-]+={0,2}$/;

async function idFor(endpoint) {
  const h = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint));
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
}

function cors(env, req) {
  const origin = req.headers.get('Origin');
  const allowed = (env.ALLOWED_ORIGIN || '').split(',').map(s => s.trim()).filter(Boolean);
  return origin && allowed.includes(origin) ? {
    'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400', Vary: 'Origin'
  } : null;
}
const json = (body, status = 200, headers = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

async function listAll(env) {
  const out = [];
  let cursor;
  do {
    const page = await env.SUBS.list({ cursor });
    for (const k of page.keys) {
      const sub = k.metadata || JSON.parse(await env.SUBS.get(k.name) || 'null');
      if (sub) out.push({ id: k.name, ...sub });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  return out;
}

export async function handle(req, env) {
  const url = new URL(req.url);
  const path = url.pathname.replace(/\/+$/, '') || '/';

  // From the page
  if (path === '/subscribe' || path === '/unsubscribe') {
    const headers = cors(env, req);
    if (!headers) return json({ error: 'origin not allowed' }, 403);
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers });
    if (req.method !== 'POST') return json({ error: 'method' }, 405, headers);
    const text = await req.text();
    if (text.length > 4000) return json({ error: 'too big' }, 413, headers);
    let body; try { body = JSON.parse(text); } catch { return json({ error: 'bad json' }, 400, headers); }

    if (path === '/unsubscribe') {
      if (typeof body.endpoint === 'string') await env.SUBS.delete(await idFor(body.endpoint));
      return json({ ok: true }, 200, headers);
    }
    const s = body.subscription || {};
    const p256dh = s.keys?.p256dh, auth = s.keys?.auth;
    if (!isPushEndpoint(s.endpoint) || s.endpoint.length > 800 || !B64U.test(p256dh || '') || !B64U.test(auth || '') ||
        p256dh.length > 100 || auth.length > 40) return json({ error: 'bad subscription' }, 400, headers);
    const id = await idFor(s.endpoint);
    const existing = await env.SUBS.get(id);
    if (!existing) {
      const max = +(env.MAX_SUBSCRIPTIONS || 300);
      if ((await listAll(env)).length >= max) return json({ error: 'full' }, 507, headers);
    }
    const sub = { endpoint: s.endpoint, keys: { p256dh, auth }, added: new Date().toISOString().slice(0, 10) };
    const meta = JSON.stringify(sub).length < 1000 ? sub : undefined;
    await env.SUBS.put(id, JSON.stringify(sub), { metadata: meta });
    return json({ ok: true, id }, existing ? 200 : 201, headers);
  }

  // From GitHub Actions
  if (path.startsWith('/subscriptions')) {
    if (!env.ADMIN_TOKEN || req.headers.get('Authorization') !== `Bearer ${env.ADMIN_TOKEN}`) return json({ error: 'unauthorised' }, 401);
    if (req.method === 'GET' && path === '/subscriptions') return json(await listAll(env));
    const m = path.match(/^\/subscriptions\/([0-9a-f]{64})$/);
    if (req.method === 'DELETE' && m) { await env.SUBS.delete(m[1]); return json({ ok: true }); }
    return json({ error: 'not found' }, 404);
  }

  if (path === '/') return new Response('Flight watch push service\n', { headers: { 'Content-Type': 'text/plain' } });
  return json({ error: 'not found' }, 404);
}

export default { fetch: handle };
