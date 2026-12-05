# Weekend flight watch

Checks Friday-out, Sunday-back return fares on three routes and sends a push notification to your phone when one is properly cheap. Runs free on GitHub Actions, no server needed.

| Tab in ntfy | Route | Notes |
|---|---|---|
| `<topic>-cpt-grj` | Cape Town to George | FlySafair and Airlink, nonstop |
| `<topic>-grj-cpt` | George to Cape Town | same flights, starting in George |
| `<topic>-cpt-pbz` | Cape Town to Plett | Plett airport has had no scheduled flights since mid-2024, so this one sleeps (see below) |

Each route sends to its own ntfy topic, so in the ntfy app each one is a separate list you can open, mute or delete on its own.

## What it does

- Tracks the next 10 Fri-Sun weekends on each route.
- Weekends in the next 4 weeks get checked every 2 days, further ones every 4 days.
- All routes share SerpApi's free 250 searches a month. The script spreads them evenly over the month and stops at 240, so it can't overrun.
- Every price it sees goes into `data/state.json`, so it learns what normal looks like on each route separately.
- Mondays each tab gets a short summary of its 5 cheapest weekends, which also tells you it's still running.

### The Plett tab

If a route finds nothing on sale 3 times in a row (and has had no prices in the last 2 weeks), it goes to sleep and only spends 1 search a week, on the furthest-out weekend. The day flights appear again you get a "Flights are back" notification and it goes back to normal checks.

If Plett does reopen, the three routes together want about 300 searches a month. The script will still work on the free plan, just checking a bit less often. If you want the full rate, SerpApi's $25 plan gives you 1,000 a month: change `max_searches_per_month` to 990.

## When does it alert?

Any one of these:

1. **Your target**: the return fare is at or below `alert_below` (R1,300 for the George routes, R3,000 for Plett).
2. **Google's view**: Google Flights rates the price "low" *and* it's below the bottom of Google's typical range for that trip.
3. **Its own history**: once it has 20+ prices on that route, a fare at least 20% below the median of the last 120 days.

It won't spam you about the same weekend. It only alerts again if that weekend drops by another R100. Tap the notification and it opens Google Flights on those dates.

## Setup (about 15 minutes)

**1. SerpApi key** (the price data)
Sign up at serpapi.com, free plan. Copy your API key from the dashboard.

**2. ntfy on your phone** (the notifications)
Install the ntfy app (Android or iOS). Pick a base name nobody would guess, like `henry-flights-8f3k2q`. Then tap + three times and subscribe to:
- `henry-flights-8f3k2q-cpt-grj`
- `henry-flights-8f3k2q-grj-cpt`
- `henry-flights-8f3k2q-cpt-pbz`

You can rename each subscription in the app to something friendlier like "CPT to George". Anyone who knows the names can read them, so keep the random bit.

**3. GitHub repo**
Create a new **private** repo and upload everything in this folder (keep the `.github/workflows` folder structure).
Then go to Settings > Secrets and variables > Actions > New repository secret and add:

| Secret | Value |
|---|---|
| `SERPAPI_KEY` | your SerpApi key |
| `NTFY_TOPIC` | the base name only, e.g. `henry-flights-8f3k2q` |

Optional, if you also want Telegram: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (one chat, with the route name at the top of each message).

**4. First run**
Actions tab > Weekend flight watch > Run workflow. The log shows one line per search. After that it runs itself at 07:23 every morning.

**5. Tune it** (in `config.toml`)
- `alert_below`: what counts as a steal. Set it under `[deal]` for all routes, or inside a single `[[routes]]` block for just that one.
- `outbound_times` / `return_times`: e.g. only flights leaving Friday after 14:00. Worth setting, otherwise a cheap 06:00 Friday flight counts.
- Adding a route: copy a `[[routes]]` block, give it a new `key`, and subscribe to `<base>-<key>` in ntfy.

## Run it on your laptop

Needs Python 3.11+, no packages to install.

```
python watcher.py --dry-run           # uses a made-up sample response, prints instead of notifying
python -m unittest discover -s tests  # tests
SERPAPI_KEY=... NTFY_TOPIC=... python watcher.py
```

## Notes

- Prices are for 1 adult, economy, in rand, as Google Flights shows them (gl=za). Bags aren't included.
- George is about 100 km from Plett, so the Cape Town to George tab is the practical way to Plett by air for now.
- GitHub's scheduled runs can start 10-30 minutes late at busy times. Doesn't matter for this.
