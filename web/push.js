/* "Turn on alerts": subscribes this phone to flight watch push notifications.
   Needs push-config.json (written during setup). Without it the button stays hidden. */
{
const box = document.getElementById('alerts');
const SYNC_KEY = 'flightwatch-push-synced';
const store = {
  get: k => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} }
};
const keyBytes = s => { const b = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)); return Uint8Array.from(b, c => c.charCodeAt(0)); };
const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;

let cfg = null;

function show(html) { box.innerHTML = html; box.hidden = false; }

async function api(path, body) {
  const res = await fetch(cfg.api.replace(/\/$/, '') + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

async function currentSub() {
  const reg = await navigator.serviceWorker.ready;
  return reg.pushManager.getSubscription();
}

async function render() {
  if (!supported) {
    if (isIOS && !standalone) show('<p><b>Want alerts on your iPhone?</b> Tap the Share button, then <b>Add to Home Screen</b>. Open Flight Watch from your Home Screen and turn alerts on there.</p>');
    return;
  }
  if (Notification.permission === 'denied') {
    show('<p>Notifications are blocked for Flight Watch. Allow them in your phone or browser settings to get alerts.</p>');
    return;
  }
  const sub = await currentSub();
  if (sub) {
    show('<p><b>Alerts are on for this device.</b> You’ll get a notification when a weekend fare is a deal.</p><button type="button" class="link" data-off>Turn off</button>');
    // Re-send once a day so the server list heals itself if it ever loses this phone
    const today = new Date().toISOString().slice(0, 10);
    if (store.get(SYNC_KEY) !== today) api('/subscribe', { subscription: sub.toJSON() }).then(() => store.set(SYNC_KEY, today)).catch(() => {});
  } else {
    show('<button type="button" class="on" data-on>Turn on alerts</button><p>Get a notification when a weekend fare is a deal.</p>');
  }
  box.querySelector('[data-on]')?.addEventListener('click', turnOn);
  box.querySelector('[data-off]')?.addEventListener('click', turnOff);
}

async function turnOn() {
  const btn = box.querySelector('[data-on]');
  btn.disabled = true; btn.textContent = 'Turning on…';
  try {
    if (await Notification.requestPermission() !== 'granted') return render();
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(cfg.vapidPublicKey) });
    await api('/subscribe', { subscription: sub.toJSON() });
    store.set(SYNC_KEY, new Date().toISOString().slice(0, 10));
    render();
  } catch (e) {
    show(`<p>Couldn’t turn alerts on (${String(e.message || e).slice(0, 80).replace(/[<>&]/g, '')}). Check your connection and try again.</p><button type="button" class="on" data-on>Try again</button>`);
    box.querySelector('[data-on]').addEventListener('click', turnOn);
  }
}

async function turnOff() {
  try {
    const sub = await currentSub();
    if (sub) { await api('/unsubscribe', { endpoint: sub.endpoint }).catch(() => {}); await sub.unsubscribe(); }
  } finally { render(); }
}

fetch('push-config.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : null).then(c => {
  if (!c || !c.api || !c.vapidPublicKey) return;
  cfg = c;
  render().catch(() => {});
}).catch(() => {});
}
