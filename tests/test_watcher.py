import json
import sys
import tomllib
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import watcher  # noqa: E402

CONFIG = tomllib.loads((ROOT / "config.toml").read_text())
# Test-only sleeping route (no flights on sale) with its own price target, so the
# dormant-route and per-route-override logic stays covered whatever config.toml holds.
CONFIG["routes"] = [r for r in CONFIG["routes"] if r["key"] != "cpt-pbz"][:2] + [{
    "key": "cpt-pbz", "name": "Cape Town to Plett", "origin": "CPT", "destination": "PBZ",
    "nonstop_only": True, "adults": 1, "alert_below": 3000}]
WATCH = CONFIG["watch"]
DEAL = CONFIG["deal"]
NOW = datetime(2026, 12, 3, 7, 23, tzinfo=watcher.SAST)


def sample_opt():
    return watcher.cheapest_option(json.loads(watcher.SAMPLE_FILE.read_text()))


class Dates(unittest.TestCase):
    def test_weekends_start_next_friday(self):
        self.assertEqual(watcher.upcoming_weekends(date(2026, 12, 3), 2),
                         [(date(2026, 12, 4), date(2026, 12, 6)), (date(2026, 12, 11), date(2026, 12, 13))])

    def test_on_a_friday_skip_to_next_week(self):
        self.assertEqual(watcher.upcoming_weekends(date(2026, 12, 4), 1)[0][0], date(2026, 12, 11))

    def test_every_pair_is_friday_and_sunday(self):
        for fri, sun in watcher.upcoming_weekends(date(2026, 12, 7), 12):
            self.assertEqual((fri.weekday(), sun.weekday()), (4, 6))


class Scheduling(unittest.TestCase):
    def simulate_month(self, plett_has_flights: bool) -> tuple[int, dict]:
        """Run 31 daily checks across all configured routes with fake search results."""
        state = {"usage": {}, "routes": {r["key"]: watcher.new_route_state() for r in CONFIG["routes"]}}
        routes = {r["key"]: r for r in CONFIG["routes"]}
        used = 0
        for day in range(31):
            now = NOW + timedelta(days=day)
            wk = watcher.upcoming_weekends(now.date(), WATCH["weekends_ahead"])
            cands = []
            for k in routes:
                cands += watcher.due_for_route(k, state["routes"][k], wk, now, WATCH)
            for _, _, k, fri, sun in watcher.pick_due(cands, WATCH["searches_per_run"]):
                rs = state["routes"][k]
                if rs["status"] == "no_flights" and watcher._age_days(rs["last_dormant_check"], now) < 1:
                    continue
                used += 1
                rs["last_checked"][fri.isoformat()] = now.isoformat()
                opt = sample_opt() if (k != "cpt-pbz" or plett_has_flights) else None
                watcher.record_result(routes[k], rs, fri, sun, opt, CONFIG, now, dry_run=True)
        return used, state

    def test_month_fits_free_tier_with_plett_closed(self):
        used, state = self.simulate_month(plett_has_flights=False)
        self.assertLessEqual(used, WATCH["max_searches_per_month"])
        self.assertEqual(state["routes"]["cpt-pbz"]["status"], "no_flights")
        self.assertEqual(state["routes"]["cpt-grj"]["status"], "active")

    def test_sleeping_route_costs_about_one_search_a_week(self):
        state = {"usage": {}, "routes": {"cpt-pbz": watcher.new_route_state()}}
        route = next(r for r in CONFIG["routes"] if r["key"] == "cpt-pbz")
        rs, searches = state["routes"]["cpt-pbz"], 0
        for day in range(28):
            now = NOW + timedelta(days=day)
            wk = watcher.upcoming_weekends(now.date(), WATCH["weekends_ahead"])
            for _, _, _, fri, sun in watcher.pick_due(watcher.due_for_route("cpt-pbz", rs, wk, now, WATCH), 10):
                if rs["status"] == "no_flights" and watcher._age_days(rs["last_dormant_check"], now) < 1:
                    continue
                searches += 1
                rs["last_checked"][fri.isoformat()] = now.isoformat()
                watcher.record_result(route, rs, fri, sun, None, CONFIG, now, dry_run=True)
        self.assertLessEqual(searches, 3 + 4)  # 3 to notice, then weekly

    def test_busy_route_with_a_sold_out_weekend_stays_active(self):
        route = CONFIG["routes"][0]
        rs = watcher.new_route_state()
        fri, sun = watcher.upcoming_weekends(NOW.date(), 1)[0]
        watcher.record_result(route, rs, fri, sun, sample_opt(), CONFIG, NOW, dry_run=True)
        for _ in range(5):
            watcher.record_result(route, rs, fri, sun, None, CONFIG, NOW, dry_run=True)
        self.assertEqual(rs["status"], "active")

    def test_flights_coming_back_wakes_route(self):
        route = CONFIG["routes"][2]
        rs = {**watcher.new_route_state(), "status": "no_flights"}
        fri, sun = watcher.upcoming_weekends(NOW.date(), 1)[0]
        watcher.record_result(route, rs, fri, sun, sample_opt(), CONFIG, NOW, dry_run=True)
        self.assertEqual(rs["status"], "active")


class Deals(unittest.TestCase):
    def test_picks_cheapest(self):
        opt = sample_opt()
        self.assertEqual((opt["price"], opt["airline"]), (1190, "FlySafair"))

    def test_target_and_google_rules(self):
        self.assertEqual(len(watcher.deal_reasons(sample_opt(), None, 0, DEAL)), 2)

    def test_per_route_override(self):
        plett = next(r for r in CONFIG["routes"] if r["key"] == "cpt-pbz")
        self.assertEqual(watcher.route_deal_cfg(CONFIG, plett)["alert_below"], 3000)
        self.assertEqual(watcher.route_deal_cfg(CONFIG, CONFIG["routes"][0])["alert_below"], 1300)

    def test_history_rule_needs_enough_data(self):
        opt = {**sample_opt(), "price": 1900, "price_level": "typical"}
        self.assertEqual(watcher.deal_reasons(opt, 2600, 5, DEAL), [])
        self.assertEqual(len(watcher.deal_reasons(opt, 2600, 25, DEAL)), 1)

    def test_normal_price_is_not_a_deal(self):
        opt = {**sample_opt(), "price": 2300, "price_level": "typical"}
        self.assertEqual(watcher.deal_reasons(opt, 2400, 50, DEAL), [])

    def test_no_repeat_alert_unless_cheaper(self):
        alerts = {"2027-01-15": 1390}
        self.assertFalse(watcher.should_alert("2027-01-15", 1350, alerts, 100))
        self.assertTrue(watcher.should_alert("2027-01-15", 1290, alerts, 100))
        self.assertTrue(watcher.should_alert("2027-01-22", 1500, alerts, 100))

    def test_empty_response(self):
        self.assertIsNone(watcher.cheapest_option({"best_flights": [], "other_flights": []}))


class OldStateMigration(unittest.TestCase):
    def test_single_route_history_moves_to_first_route(self):
        old = {"observations": [{"price": 1}], "last_checked": {"2026-12-11": "x"}, "alerts": {}, "usage": {"2026-12": 5}}
        path = watcher.STATE_FILE
        backup = path.read_text() if path.exists() else None
        try:
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(old))
            state = watcher.load_state(CONFIG["routes"])
            self.assertEqual(state["routes"]["cpt-grj"]["observations"], [{"price": 1}])
            self.assertEqual(state["usage"], {"2026-12": 5})
            self.assertNotIn("observations", state)
        finally:
            if backup is None:
                path.unlink()
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
            else:
                path.write_text(backup)


if __name__ == "__main__":
    unittest.main()
