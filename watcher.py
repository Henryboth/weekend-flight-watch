#!/usr/bin/env python3
"""Watch Friday-out / Sunday-back return fares on several routes and ping your phone on a deal.

Each route in config.toml gets its own ntfy topic, so each one shows up as its own
list ("tab") in the ntfy app.

Usage:
  python watcher.py               check fares, alert on deals, save history
  python watcher.py --summary     send each route a digest of the cheapest weekends (no searches used)
  python watcher.py --dry-run     use tests/sample_response.json, print instead of notifying

Environment:
  SERPAPI_KEY                     SerpApi key (Google Flights engine)
  NTFY_TOPIC                      base ntfy topic; route topics are <base>-<route key>
  NTFY_SERVER                     optional, defaults to https://ntfy.sh
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID   optional second channel (one chat, route name in each message)
  PUSH_OUTBOX                     file to queue phone alerts in (one JSON per line) for push/send.mjs
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tomllib
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "data" / "state.json"
SAMPLE_FILE = ROOT / "tests" / "sample_response.json"
SAST = timezone(timedelta(hours=2))
EMPTY_TO_DORMANT = 3  # this many empty searches in a row, with no recent prices, puts a route to sleep


# ---------- dates and scheduling ----------

def upcoming_weekends(today: date, count: int) -> list[tuple[date, date]]:
    """Next `count` Friday/Sunday pairs, starting with the first Friday after today."""
    days_to_friday = (4 - today.weekday()) % 7 or 7
    first = today + timedelta(days=days_to_friday)
    return [(first + timedelta(weeks=i), first + timedelta(weeks=i, days=2)) for i in range(count)]


def _age_days(iso: str | None, now: datetime) -> float:
    return float("inf") if iso is None else (now - datetime.fromisoformat(iso)).total_seconds() / 86400


def due_for_route(route_key: str, rstate: dict, weekends, now: datetime, watch: dict) -> list[tuple]:
    """(score, -days_out, route_key, fri, sun) for every weekend of this route that's due."""
    if rstate.get("status") == "no_flights":
        # Sleeping route: one search a week on the furthest weekend, to spot flights coming back.
        if _age_days(rstate.get("last_dormant_check"), now) >= watch["dormant_check_days"] - 0.1:
            fri, sun = weekends[-1]
            return [(1.0, -(fri - now.date()).days, route_key, fri, sun)]
        return []
    out = []
    for fri, sun in weekends:
        days_out = (fri - now.date()).days
        interval = watch["near_interval_days"] if days_out <= watch["near_window_days"] else watch["far_interval_days"]
        age = _age_days(rstate["last_checked"].get(fri.isoformat()), now)
        score = age / (interval - 0.1)  # small slack so a daily cron that drifts doesn't skip a day
        if score >= 1:
            out.append((score, -days_out, route_key, fri, sun))
    return out


def pick_due(candidates: list[tuple], limit: int) -> list[tuple]:
    """Most overdue first; ties go to the nearest weekend."""
    return sorted(candidates, key=lambda c: (c[0], c[1]), reverse=True)[:limit]


# ---------- data source ----------

def search_serpapi(route: dict, fri: date, sun: date, api_key: str) -> dict:
    params = {
        "engine": "google_flights",
        "departure_id": route["origin"],
        "arrival_id": route["destination"],
        "type": "1",
        "outbound_date": fri.isoformat(),
        "return_date": sun.isoformat(),
        "currency": "ZAR",
        "gl": "za",
        "hl": "en",
        "adults": str(route.get("adults", 1)),
        "stops": "1" if route.get("nonstop_only", True) else "0",
        "api_key": api_key,
    }
    for key in ("outbound_times", "return_times"):
        if route.get(key):
            params[key] = route[key]
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=90) as resp:
        return json.load(resp)


def cheapest_option(resp: dict) -> dict | None:
    """Cheapest round trip in a Google Flights response, with the outbound details."""
    options = [o for o in resp.get("best_flights", []) + resp.get("other_flights", []) if o.get("price")]
    if not options:
        return None
    best = min(options, key=lambda o: o["price"])
    legs = best.get("flights", [])
    first = legs[0] if legs else {}
    insights = resp.get("price_insights", {})
    return {
        "price": int(best["price"]),
        "airline": ", ".join(sorted({leg.get("airline", "?") for leg in legs})) or "?",
        "flight": first.get("flight_number", ""),
        "departs": first.get("departure_airport", {}).get("time", ""),
        "price_level": insights.get("price_level"),
        "typical_range": insights.get("typical_price_range"),
    }


# ---------- deal logic ----------

def baseline_price(observations: list[dict], now: datetime, days: int) -> tuple[float | None, int]:
    cutoff = now - timedelta(days=days)
    prices = [o["price"] for o in observations if datetime.fromisoformat(o["checked_at"]) >= cutoff]
    return (statistics.median(prices) if prices else None), len(prices)


def deal_reasons(opt: dict, baseline: float | None, n_hist: int, cfg: dict) -> list[str]:
    price = opt["price"]
    reasons = []
    if cfg["alert_below"] and price <= cfg["alert_below"]:
        reasons.append(f"under your R{cfg['alert_below']:,} target")
    rng = opt.get("typical_range")
    if cfg["use_google_rating"] and opt.get("price_level") == "low" and rng and price < rng[0]:
        reasons.append(f"Google rates it low (usually R{rng[0]:,}-R{rng[1]:,})")
    if baseline and n_hist >= cfg["min_history"]:
        drop = (1 - price / baseline) * 100
        if drop >= cfg["history_drop_pct"]:
            reasons.append(f"{drop:.0f}% below the usual R{baseline:,.0f}")
    return reasons


def should_alert(fri_key: str, price: int, alerts: dict, realert_drop: int) -> bool:
    last = alerts.get(fri_key)
    return last is None or price <= last - realert_drop


def route_deal_cfg(config: dict, route: dict) -> dict:
    """Global [deal] settings with any per-route overrides (e.g. alert_below) applied."""
    return {**config["deal"], **{k: route[k] for k in config["deal"] if k in route}}


# ---------- notifications ----------

def flights_link(route: dict, fri: date, sun: date) -> str:
    stops = " nonstop" if route.get("nonstop_only", True) else ""
    q = f"Flights from {route['origin']} to {route['destination']} on {fri} through {sun}{stops}"
    return "https://www.google.com/travel/flights?" + urllib.parse.urlencode({"q": q, "curr": "ZAR"})


def notify(route: dict, title: str, body: str, link: str | None, dry_run: bool) -> None:
    if dry_run:
        print(f"\n[{route['name']}] {title}\n{body}\n{link or ''}\n")
        return
    sent = False
    outbox = os.environ.get("PUSH_OUTBOX")
    if outbox:  # phone alerts: push/send.mjs sends these after the run
        tag = f"{route['key']}:{link}" if link else f"{route['key']}:summary"
        with open(outbox, "a", encoding="utf-8") as f:
            f.write(json.dumps({"title": title, "body": body, "url": link, "tag": tag}) + "\n")
        sent = True
    base = os.environ.get("NTFY_TOPIC")
    if base:
        server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        headers = {"Title": title.encode("utf-8"), "Tags": "airplane"}
        if link:
            headers["Click"] = link
        req = urllib.request.Request(f"{server}/{base}-{route['key']}", data=body.encode("utf-8"), headers=headers)
        urllib.request.urlopen(req, timeout=30).close()
        sent = True
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if token and chat:
        text = f"*{route['name']}*\n{title}\n{body}" + (f"\n[Open in Google Flights]({link})" if link else "")
        data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "Markdown"}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30).close()
        sent = True
    if not sent:
        print(f"No notification channel set. [{route['name']}] {title}\n{body}")


# ---------- state ----------

def new_route_state() -> dict:
    return {"observations": [], "last_checked": {}, "alerts": {}, "status": None,
            "empty_streak": 0, "last_dormant_check": None}


def load_state(routes: list[dict]) -> dict:
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    state.setdefault("usage", {})
    state.setdefault("routes", {})
    if "observations" in state:  # history from the single-route version belongs to the first route
        first = state["routes"].setdefault(routes[0]["key"], new_route_state())
        for k in ("observations", "last_checked", "alerts"):
            first[k] = state.pop(k, first[k])
    for r in routes:
        rs = state["routes"].setdefault(r["key"], new_route_state())
        for k, v in new_route_state().items():
            rs.setdefault(k, v)
    return state


def save_state(state: dict, now: datetime) -> None:
    today = now.date().isoformat()
    for rs in state["routes"].values():  # forget past weekends; keep observations for the baseline
        for key in ("last_checked", "alerts"):
            rs[key] = {k: v for k, v in rs[key].items() if k >= today}
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))


def fmt_weekend(fri: date, sun: date) -> str:
    return f"Fri {fri.day} {fri:%b} - Sun {sun.day} {sun:%b}"


# ---------- main flows ----------

def record_result(route: dict, rstate: dict, fri: date, sun: date, opt: dict | None,
                  config: dict, now: datetime, dry_run: bool) -> None:
    key = fri.isoformat()
    if opt is None:
        rstate["empty_streak"] += 1
        recent, _ = baseline_price(rstate["observations"], now, 14)
        if rstate["status"] != "no_flights" and rstate["empty_streak"] >= EMPTY_TO_DORMANT and recent is None:
            rstate["status"] = "no_flights"
            print(f"  {route['name']}: no flights on sale, checking once a week from now on")
        if rstate["status"] == "no_flights":
            rstate["last_dormant_check"] = now.isoformat(timespec="seconds")
        print(f"  {route['name']} {key}: no flights found")
        return

    if rstate["status"] == "no_flights":
        notify(route, f"Flights are back: {route['name']}",
               f"{opt['airline']} is selling {route['origin']}-{route['destination']} again. "
               f"{fmt_weekend(fri, sun)} return: R{opt['price']:,}. Back to regular price checks.",
               flights_link(route, fri, sun), dry_run)
    rstate["status"], rstate["empty_streak"] = "active", 0

    deal = route_deal_cfg(config, route)
    baseline, n_hist = baseline_price(rstate["observations"], now, deal["history_days"])
    reasons = deal_reasons(opt, baseline, n_hist, deal)
    rstate["observations"].append({"checked_at": now.isoformat(timespec="seconds"), "friday": key, **opt})
    print(f"  {route['name']} {key}: R{opt['price']:,} {opt['airline']} ({opt['price_level'] or 'no rating'})"
          + (f" -> DEAL: {'; '.join(reasons)}" if reasons else ""))

    if reasons and should_alert(key, opt["price"], rstate["alerts"], deal["realert_drop"]):
        depart_time = opt["departs"][-5:] if opt["departs"] else "?"
        title = f"R{opt['price']:,} return {route['origin']}-{route['destination']}, {fmt_weekend(fri, sun)}"
        body = f"{opt['airline']} {opt['flight']}, leaves Friday {depart_time}.\nWhy: {'; '.join(reasons)}."
        notify(route, title, body, flights_link(route, fri, sun), dry_run)
        rstate["alerts"][key] = opt["price"]


def run_check(config: dict, now: datetime, dry_run: bool) -> None:
    watch, routes = config["watch"], {r["key"]: r for r in config["routes"]}
    state = load_state(config["routes"])
    month = now.strftime("%Y-%m")
    budget_left = watch["max_searches_per_month"] - state["usage"].get(month, 0)
    if budget_left <= 0:
        print("Monthly search budget used up. Skipping.")
        return

    weekends = upcoming_weekends(now.date(), watch["weekends_ahead"])
    candidates = []
    for key in routes:
        candidates += due_for_route(key, state["routes"][key], weekends, now, watch)
    # Pace the budget so the month doesn't run dry early: never take more than a fair daily share.
    next_month = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
    days_left = (next_month.date() - now.date()).days
    daily_share = -(-budget_left // days_left)  # ceiling division
    due = pick_due(candidates, min(watch["searches_per_run"], daily_share))
    print(f"{len(due)} search(es) due; {budget_left} left this month.")
    api_key = os.environ.get("SERPAPI_KEY", "")
    if not dry_run and not api_key:
        sys.exit("SERPAPI_KEY is not set.")

    for _, _, rkey, fri, sun in due:
        route, rstate = routes[rkey], state["routes"][rkey]
        if rstate["status"] == "no_flights" and _age_days(rstate.get("last_dormant_check"), now) < 1:
            continue  # route went to sleep earlier in this run
        try:
            resp = json.loads(SAMPLE_FILE.read_text()) if dry_run else search_serpapi(route, fri, sun, api_key)
        except Exception as exc:  # network or API error: log and move on
            print(f"  {route['name']} {fri}: search failed: {exc}")
            continue
        state["usage"][month] = state["usage"].get(month, 0) + 1
        rstate["last_checked"][fri.isoformat()] = now.isoformat(timespec="seconds")
        if resp.get("error") and "hasn't returned any results" not in resp["error"]:
            print(f"  {route['name']} {fri}: API said: {resp['error']}")
            continue
        record_result(route, rstate, fri, sun, cheapest_option(resp), config, now, dry_run)

    if not dry_run:
        save_state(state, now)


def run_summary(config: dict, now: datetime, dry_run: bool) -> None:
    state = load_state(config["routes"])
    used = state["usage"].get(now.strftime("%Y-%m"), 0)
    for route in config["routes"]:
        rstate = state["routes"][route["key"]]
        if rstate["status"] == "no_flights":
            notify(route, f"{route['name']}: still no flights",
                   "Nothing on sale yet. Checking once a week and I'll tell you when that changes.", None, dry_run)
            continue
        latest: dict[str, dict] = {}
        for obs in rstate["observations"]:
            if obs["friday"] > now.date().isoformat():
                latest[obs["friday"]] = obs  # observations are in time order, so the last one wins
        if not latest:
            notify(route, f"{route['name']}: no data yet", "No upcoming weekends checked yet.", None, dry_run)
            continue
        lines = []
        for o in sorted(latest.values(), key=lambda o: o["price"])[:5]:
            fri = date.fromisoformat(o["friday"])
            lines.append(f"{fmt_weekend(fri, fri + timedelta(days=2))}: R{o['price']:,} ({o['airline']})")
        baseline, n = baseline_price(rstate["observations"], now, config["deal"]["history_days"])
        if baseline:
            lines.append(f"Usual price lately: R{baseline:,.0f} (from {n} checks)")
        lines.append(f"Searches used this month (all routes): {used}/{config['watch']['max_searches_per_month']}")
        notify(route, f"Cheapest weekends: {route['name']}", "\n".join(lines), None, dry_run)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    config = tomllib.loads((ROOT / "config.toml").read_text())
    now = datetime.now(SAST)
    if args.summary:
        run_summary(config, now, args.dry_run)
    else:
        run_check(config, now, args.dry_run)


if __name__ == "__main__":
    main()
