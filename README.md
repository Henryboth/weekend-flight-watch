# Weekend flight watch

Checks Friday-out, Sunday-back return fares between Cape Town and George and sends a notification to your phone when one is properly cheap. Runs free on GitHub Actions, GitHub Pages and a tiny Cloudflare Worker. No server, no extra app.

Page: https://henryboth.github.io/weekend-flight-watch/

| Route | Notes |
|---|---|
| Cape Town to George (`cpt-grj`) | FlySafair and Airlink, nonstop |
| George to Cape Town (`grj-cpt`) | same flights, starting in George |

## Phone alerts

The page is a home-screen web app, the same way Dive Call works:

1. Open the page in Safari, tap **Share > Add to Home Screen**.
2. Open **Flights** from your home screen and tap **Turn on alerts**. Allow notifications when asked.

Any phone can do this. To test it: Actions tab > Weekend flight watch > Run workflow, tick **Only send a test notification**.

How it fits together: `watcher.py` queues each alert in an outbox file, `push/send.mjs` sends them as Web Push messages to every phone on the list, and the list of phones lives in a Cloudflare Worker (`worker/`, the `flight-watch-push` worker on Cloudflare's free plan). The signing keys are GitHub secrets (`VAPID_PRIVATE_KEY`, `PUSH_ADMIN_TOKEN`), with a local copy in `.secrets/push.json` (never committed). The worker address is the `PUSH_API` repo variable.

## What it does

- Tracks the next 10 Fri-Sun weekends on each route.
- Weekends in the next 4 weeks get checked every 2 days, further ones every 4 days.
- All routes share SerpApi's free 250 searches a month. The script spreads them evenly over the month and stops at 240, so it can't overrun.
- Every price it sees goes into `data/state.json`, so it learns what normal looks like on each route separately.
- Mondays each route sends a short summary of its 5 cheapest weekends, which also tells you it's still running.
- If a route finds nothing on sale 3 times in a row, it goes to sleep and only spends 1 search a week, and tells you when flights are back.

## When does it alert?

Any one of these:

1. **Your target**: the return fare is at or below `alert_below` (R1,300 by default).
2. **Google's view**: Google Flights rates the price "low" *and* it's below the bottom of Google's typical range for that trip.
3. **Its own history**: once it has 20+ prices on that route, a fare at least 20% below the median of the last 120 days.

It won't spam you about the same weekend. It only alerts again if that weekend drops by another R100. Tap the notification and it opens Google Flights on those dates.

## Secrets and settings

| Name | What |
|---|---|
| `SERPAPI_KEY` (secret) | SerpApi key, free plan |
| `VAPID_PRIVATE_KEY`, `PUSH_ADMIN_TOKEN` (secrets) | phone alerts |
| `PUSH_API` (variable) | the Cloudflare worker address |
| `NTFY_TOPIC`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (secrets) | optional extra channels, not used |

Every push to `main` rebuilds the page without spending any searches. The price check runs itself at 07:23 every morning.

**Tune it** (in `config.toml`)
- `alert_below`: what counts as a steal. Set it under `[deal]` for all routes, or inside a single `[[routes]]` block for just that one.
- `outbound_times` / `return_times`: e.g. only flights leaving Friday after 14:00. Worth setting, otherwise a cheap 06:00 Friday flight counts.
- Adding a route: copy a `[[routes]]` block and give it a new `key`.

## Run it on your laptop

Needs Python 3.11+, no packages to install.

```
python watcher.py --dry-run           # uses a made-up sample response, prints instead of notifying
python page_data.py                   # writes web/data.json for the page
python -m unittest discover -s tests  # tests
SERPAPI_KEY=... python watcher.py
```

## Notes

- Prices are for 1 adult, economy, in rand, as Google Flights shows them (gl=za). Bags aren't included.
- GitHub's scheduled runs can start 10-30 minutes late at busy times. Doesn't matter for this.
