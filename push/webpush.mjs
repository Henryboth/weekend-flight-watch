// Web Push sender with no dependencies: VAPID signing (RFC 8292) and aes128gcm encryption (RFC 8291).
import crypto from 'node:crypto';

export const b64u = buf => Buffer.from(buf).toString('base64url');
export const unb64u = s => Buffer.from(s.replace(/\s+/g, ''), 'base64url');

// Push services we're willing to post to. Anything else in the subscription list is ignored.
const PUSH_HOSTS = [/\.googleapis\.com$/, /\.push\.apple\.com$/, /\.mozilla\.com$/, /\.mozaws\.net$/, /\.notify\.windows\.com$/];
export const isPushEndpoint = url => {
  try { const u = new URL(url); return u.protocol === 'https:' && PUSH_HOSTS.some(r => r.test(u.hostname)); } catch { return false; }
};

// New VAPID key pair: public key as an uncompressed P-256 point, private key as the 32-byte scalar
export function makeVapidKeys() {
  const ecdh = crypto.createECDH('prime256v1');
  ecdh.generateKeys();
  return { publicKey: b64u(ecdh.getPublicKey()), privateKey: b64u(ecdh.getPrivateKey()) };
}

const hkdf = (ikm, salt, info, len) => Buffer.from(crypto.hkdfSync('sha256', ikm, salt, info, len));

// Encrypt a payload for one subscription. `test` lets the tests fix the server key and salt.
export function encrypt(payload, keys, test = {}) {
  const uaPublic = unb64u(keys.p256dh), auth = unb64u(keys.auth);
  const ecdh = crypto.createECDH('prime256v1');
  if (test.asPrivate) ecdh.setPrivateKey(unb64u(test.asPrivate)); else ecdh.generateKeys();
  const asPublic = ecdh.getPublicKey();
  const secret = ecdh.computeSecret(uaPublic);
  const ikm = hkdf(secret, auth, Buffer.concat([Buffer.from('WebPush: info\0'), uaPublic, asPublic]), 32);
  const salt = test.salt ? unb64u(test.salt) : crypto.randomBytes(16);
  const cek = hkdf(ikm, salt, Buffer.from('Content-Encoding: aes128gcm\0'), 16);
  const nonce = hkdf(ikm, salt, Buffer.from('Content-Encoding: nonce\0'), 12);
  const cipher = crypto.createCipheriv('aes-128-gcm', cek, nonce);
  const body = Buffer.concat([cipher.update(Buffer.concat([Buffer.from(payload), Buffer.from([2])])), cipher.final(), cipher.getAuthTag()]);
  const header = Buffer.alloc(21);
  salt.copy(header, 0);
  header.writeUInt32BE(4096, 16);
  header[20] = asPublic.length;
  return Buffer.concat([header, asPublic, body]);
}

// "Authorization: vapid t=<JWT>, k=<public key>" for one push service
export function vapidHeader(endpoint, vapid, subject, now = Date.now()) {
  const pub = unb64u(vapid.publicKey);
  const key = crypto.createPrivateKey({ format: 'jwk', key: {
    kty: 'EC', crv: 'P-256', d: vapid.privateKey, x: b64u(pub.subarray(1, 33)), y: b64u(pub.subarray(33, 65))
  } });
  const head = b64u(JSON.stringify({ typ: 'JWT', alg: 'ES256' }));
  const claims = b64u(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(now / 1000) + 12 * 3600, sub: subject }));
  const sig = crypto.sign('sha256', Buffer.from(`${head}.${claims}`), { key, dsaEncoding: 'ieee-p1363' });
  return `vapid t=${head}.${claims}.${b64u(sig)}, k=${vapid.publicKey}`;
}

// Send one notification. Returns { ok, gone, status }. `gone` means the phone unsubscribed; delete it.
export async function sendPush(sub, payload, vapid, subject, ttl = 24 * 3600) {
  if (!isPushEndpoint(sub.endpoint)) return { ok: false, gone: true, status: 0 };
  const res = await fetch(sub.endpoint, {
    method: 'POST',
    headers: {
      Authorization: vapidHeader(sub.endpoint, vapid, subject),
      'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream',
      TTL: String(ttl), Urgency: 'high'
    },
    body: encrypt(typeof payload === 'string' ? payload : JSON.stringify(payload), sub.keys),
    signal: AbortSignal.timeout(20000)
  });
  return { ok: res.ok, gone: res.status === 404 || res.status === 410, status: res.status };
}
