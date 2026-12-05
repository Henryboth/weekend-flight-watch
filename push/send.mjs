#!/usr/bin/env node
// Sends the alerts watcher.py queued in the outbox to every phone that turned alerts on.
//
//   node push/send.mjs           send whatever is in $PUSH_OUTBOX (one JSON message per line)
//   node push/send.mjs --test    send one test notification
//
// Env: PUSH_API (the Cloudflare worker), PUSH_ADMIN_TOKEN, VAPID_PRIVATE_KEY, PUSH_OUTBOX, PAGE_URL
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { sendPush } from './webpush.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const { PUSH_API, PUSH_ADMIN_TOKEN, VAPID_PRIVATE_KEY, PUSH_OUTBOX } = process.env;
const PAGE = process.env.PAGE_URL || 'https://henryboth.github.io/weekend-flight-watch/';

const messages = process.argv.includes('--test')
  ? [{ title: 'Test', body: 'Flight watch is connected.', tag: 'test' }]
  : PUSH_OUTBOX && existsSync(PUSH_OUTBOX)
    ? readFileSync(PUSH_OUTBOX, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l))
    : [];

if (!messages.length) { console.log('No phone alerts to send.'); process.exit(0); }
if (!PUSH_API || !PUSH_ADMIN_TOKEN || !VAPID_PRIVATE_KEY) {
  console.log(`Phone alerts not set up (PUSH_API, PUSH_ADMIN_TOKEN, VAPID_PRIVATE_KEY). ${messages.length} not sent.`);
  process.exit(0);
}

const { vapidPublicKey } = JSON.parse(readFileSync(path.join(ROOT, 'web/push-config.json'), 'utf8'));
const vapid = { publicKey: vapidPublicKey, privateKey: VAPID_PRIVATE_KEY };
const base = PUSH_API.replace(/\/$/, '');
const auth = { Authorization: `Bearer ${PUSH_ADMIN_TOKEN}` };

const res = await fetch(`${base}/subscriptions`, { headers: auth, signal: AbortSignal.timeout(20000) });
if (!res.ok) { console.error(`Couldn't get the phone list: HTTP ${res.status}`); process.exit(1); }
const subs = await res.json();
console.log(`${messages.length} alert(s) to ${subs.length} phone(s).`);

let failed = 0;
for (const sub of subs) {
  for (const m of messages) {
    const payload = { title: m.title, body: m.body, url: m.url || PAGE, tag: m.tag };
    const r = await sendPush(sub, payload, vapid, PAGE).catch(e => ({ ok: false, status: e.message }));
    if (r.ok) continue;
    if (r.gone) {
      await fetch(`${base}/subscriptions/${sub.id}`, { method: 'DELETE', headers: auth }).catch(() => {});
      console.log(`Phone ${sub.id.slice(0, 8)} turned alerts off; removed.`);
      break;
    }
    failed++;
    console.log(`Phone ${sub.id.slice(0, 8)}: push failed (${r.status}).`);
  }
}
if (failed) process.exitCode = 1;
