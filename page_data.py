#!/usr/bin/env python3
"""Write web/data.json for the home-screen page: the latest price seen for each upcoming weekend.

  python page_data.py
"""
from __future__ import annotations

import json
import tomllib
from datetime import datetime

import watcher

OUT = watcher.ROOT / "web" / "data.json"


def build(config: dict, state: dict, now: datetime) -> dict:
    weekends = watcher.upcoming_weekends(now.date(), config["watch"]["weekends_ahead"])
    routes = []
    for route in config["routes"]:
        rs = state["routes"].get(route["key"], watcher.new_route_state())
        latest = {}
        for obs in rs["observations"]:
            latest[obs["friday"]] = obs  # in time order, so the last one wins
        rows = []
        for fri, sun in weekends:
            o = latest.get(fri.isoformat())
            checked = rs["last_checked"].get(fri.isoformat())
            row = {"friday": fri.isoformat(), "label": watcher.fmt_weekend(fri, sun),
                   "link": watcher.flights_link(route, fri, sun), "checked": checked}
            if o and checked and o["checked_at"] >= checked[:19]:
                row.update(price=o["price"], airline=o["airline"], flight=o["flight"], departs=o["departs"],
                           level=o.get("price_level"), typical=o.get("typical_range"))
            elif o:  # older price, the newest search found nothing
                row.update(price=None, last_price=o["price"])
            rows.append(row)
        baseline, n = watcher.baseline_price(rs["observations"], now, config["deal"]["history_days"])
        routes.append({"key": route["key"], "name": route["name"], "status": rs.get("status"),
                       "target": watcher.route_deal_cfg(config, route)["alert_below"],
                       "usual": round(baseline) if baseline else None, "usual_n": n, "weekends": rows})
    month = now.strftime("%Y-%m")
    checks = [t for rs in state["routes"].values() for t in rs["last_checked"].values()]
    updated = max(checks, default=None) or now.isoformat(timespec="minutes")  # when prices were last checked
    return {"updated": updated, "routes": routes,
            "searches": {"used": state["usage"].get(month, 0), "max": config["watch"]["max_searches_per_month"]}}


def main() -> None:
    config = tomllib.loads((watcher.ROOT / "config.toml").read_text())
    state = watcher.load_state(config["routes"])
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(config, state, datetime.now(watcher.SAST)), indent=1))
    print(f"Wrote {OUT.relative_to(watcher.ROOT)}")


if __name__ == "__main__":
    main()
