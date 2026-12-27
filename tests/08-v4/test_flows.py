"""End-to-end local checks. All stores are disposable and delivery is intercepted."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.v4 import state


def sku(age=60, amount=21500, **extra):
    at = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=age)
    return dict(dict(platform="seller.example", seller="Store A", model="Sample 17",
                     external_id="item-123", part_number="F-1", ram_gb=8, storage_gb=256,
                     condition="new", currency="UAH", amount=amount, available=True,
                     url="https://seller.example/item-123", checked_at=at.isoformat(),
                     import_offer=False, delivery_ua=True), **extra)


def watch(key="search", **changes):
    return dict(dict(id=key, kind="search", filters={"condition": "new", "ram": [8], "storage": [256]},
                     triggers=["new", "target", "drop", "return"], target=20000, drop=5), **changes)


def feed(db, *rows):
    return db.ingest("supplier", json.dumps(rows), "json")


class LocalFlows(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.delivery = self._mock(state.channels, "deliver", return_value={"site": "ok"})
        self.network = self._mock(state.feeds, "refresh", side_effect=AssertionError("Network forbidden"))
        self.rates = self._mock(state.feeds, "nbu_rates", side_effect=AssertionError("Network forbidden"))

    def _mock(self, module, name, **options):
        context = patch.object(module, name, **options)
        self.addCleanup(context.stop)
        return context.start()

    def db(self, name="db", seed=None, scheduler=False):
        return closing(state.Storage(self.base / name, seed=seed, scheduler=scheduler))

    def test_one_snapshot_per_observation_no_duplicates_on_reimport_or_restart(self):
        first, second = sku(65), sku(60)
        with self.db() as db:
            db.settings({"watches": [watch()]})
            feed(db, first, first)
            feed(db, first)
            snap = db.snapshot()
            self.assertEqual(len(snap["items"]), 1)
            self.assertEqual(len(snap["history"]), 1)
            self.assertEqual(len(snap["events"]), 1)
            for conflict in (dict(first, amount=14900), dict(first, available=False)):
                self.assertTrue(feed(db, conflict)["errors"])
                unchanged = db.snapshot()
                self.assertEqual(unchanged["history"], snap["history"])
                self.assertEqual(unchanged["events"], snap["events"])
                self.assertEqual(unchanged["items"][0]["amount"], first["amount"])
                self.assertTrue(unchanged["items"][0]["available"])
            feed(db, second)
            self.assertEqual(len(db.snapshot()["history"]), 2)
        with self.db() as db:
            feed(db, second)
            snap = db.snapshot()
            self.assertEqual(len(snap["history"]), 2)
            self.assertEqual(len(snap["events"]), 1)
            self.assertEqual(len(snap["items"]), 1)
        self.assertEqual(self.delivery.call_count, 1)

    def test_same_sku_multiple_sellers_and_conflict_in_one_file(self):
        row = sku()
        with self.db() as db:
            feed(db, row, dict(row, seller="Store B", amount=17200))
            before = db.snapshot()
            self.assertEqual(len({r["id"] for r in before["items"]}), 2)
            self.assertEqual(len({r["seller_key"] for r in before["items"]}), 2)
            db.settings({"blocked_sellers": ["seller.example::store b"],
                         "favorite_sellers": ["seller.example::store a"]})
            self.assertEqual([r["seller"] for r in db.snapshot()["items"] if r["eligible"]], ["Store A"])
            result = feed(db, sku(50, 17900), sku(50, 15000))
            self.assertTrue(result["errors"])
            self.assertEqual(db.snapshot()["history"], before["history"])
            self.assertEqual(len(db.snapshot()["items"]), 2)
        self.delivery.assert_not_called()

    def test_price_drop_return_and_duplicate_notifications(self):
        with self.db() as db:
            db.settings({"watches": [watch(), watch("strict", strict=True)]})
            r1 = sku(61)
            feed(db, r1)
            first = db.snapshot()
            self.assertEqual(first["events"][0]["watch_ids"], ["search"])
            self.assertIn("new", first["events"][0]["reasons"])
            self.assertTrue(first["events"][0]["warnings"])
            offer_id = first["items"][0]["id"]
            db.settings({"watches": [watch(), watch("offer", kind="offer", offer_id=offer_id),
                                      watch("strict", strict=True)]})
            feed(db, sku(59, 19400))
            events = db.snapshot()["events"]
            self.assertEqual(len(events), 2)
            self.assertCountEqual(events[-1]["watch_ids"], ["search", "offer"])
            self.assertCountEqual(events[-1]["reasons"], ["drop", "target"])
            self.assertEqual(events[-1]["price_uah"], 19400)
            feed(db, sku(55, 19400, available=False))
            self.assertFalse(db.snapshot()["items"][0]["eligible"])
            self.assertEqual(len(db.snapshot()["events"]), 2)
            feed(db, sku(53, 19400))
            feed(db, sku(50, 19400))
            snap = db.snapshot()
            self.assertEqual(len(snap["events"]), 3)
            self.assertIn("return", snap["events"][-1]["reasons"])
            self.assertEqual(len(snap["history"]), 5)
            self.assertEqual([p["available"] for p in snap["history"]], [True, True, False, True, True])
            self.assertEqual(len({p["id"] for p in snap["history"]}), 1)
            self.assertEqual(len({ev["id"] for ev in snap["events"]}), 3)
        self.assertEqual(self.delivery.call_count, 3)

    def test_saved_search_checks_the_whole_configuration_and_channel(self):
        with self.db() as db:
            db.settings({"watches": [watch()]})
            feed(db, sku(storage_gb=128), sku(external_id="2", ram_gb=4),
                 sku(external_id="3", condition="used"), sku(external_id="4", delivery_ua=False),
                 sku(external_id="5", available=None), sku(external_id="6", condition=None),
                 sku(external_id="7", age=2000))
            self.assertFalse(db.snapshot()["events"])
            db.settings({"channels": dict(site=False, browser=False, telegram=False, email=False)})
            feed(db, sku(external_id="8"))
            self.assertFalse(db.snapshot()["events"])
        self.delivery.assert_not_called()

    def test_blacklist_cancels_match_and_failed_update_keeps_history(self):
        with self.db() as db:
            db.settings({"blocked_sellers": ["seller.example::store a"], "watches": [watch()]})
            feed(db, sku(60))
            feed(db, sku(58, 18200))
            before = db.snapshot()
            self.assertFalse(before["events"])
            self.assertEqual(before["items"][0]["amount"], 18200)
            for bad in (sku(90, 10000), sku(55, 10000, ram_gb=16), sku(54, 10000, min_quantity=20)):
                result = feed(db, bad)
                self.assertTrue(result["errors"])
                self.assertEqual(db.snapshot()["history"], before["history"])
            self.assertEqual(db.snapshot()["items"][0]["amount"], 18200)
        self.delivery.assert_not_called()

    def test_rates_recalculate_without_price_drop_notification(self):
        with self.db() as db:
            db.settings({"watches": [watch()]})
            feed(db, sku(amount=300, currency="EUR", import_offer=True, taxes_included=False))
            self.assertFalse(db.snapshot()["items"][0]["eligible"])
            for rate in (70, 50):
                db.apply({"items": db.data["items"], "status": "ok"},
                         source="bank.gov.ua", rates={"EUR": rate})
                self.assertEqual(db.snapshot()["items"][0]["price_uah"], 348 * rate)
            self.assertFalse(db.snapshot()["events"])
        self.delivery.assert_not_called()

    def test_settings_persist_reject_invalid_changes_and_lock_database(self):
        prefs = {"ui": {"layout": "table", "profiles": [{"key": "A"}]},
                 "catalog_interval": 240, "budget": 18000, "programs": ["A"]}
        with self.db() as db:
            with self.assertRaises(ValueError):
                with self.db():
                    self.fail("Concurrent writer opened an active store")
            db.settings(prefs)
            revision = db.snapshot()["revision"]
            for patch_value in ({"budget": -1}, {"budget": True}, {"channels": {"wrong": True}},
                                {"allowed_sources": ["not-a-source"]}, {"watches": [watch(), watch()]}):
                with self.assertRaises(ValueError):
                    db.settings(patch_value)
                self.assertEqual(db.snapshot()["revision"], revision)
        with self.db() as db:
            for k, value in prefs.items():
                self.assertEqual(db.snapshot()["settings"][k], value)
        self.delivery.assert_not_called()

    def test_backup_restore_preserves_preferences_and_does_not_replay(self):
        archive = self.base / "backup.json"
        row = sku(amount=18700)
        with self.db(scheduler=True) as db:
            db.settings({"watches": [watch()], "programs": ["A"], "ui": {"profile": "A"},
                         "favorite_sellers": ["seller.example::store a"], "schedule_enabled": True})
            feed(db, row)
            self.assertEqual(self.delivery.call_count, 1)
            before = db.snapshot()
            db.backup(archive, move=True)
            self.assertFalse(db.snapshot()["settings"]["schedule_enabled"])
            with self.assertRaises((FileExistsError, ValueError)):
                db.backup(archive)
        self.delivery.reset_mock()
        with self.db("destination", lambda: state.restore(archive)) as db:
            restored = db.snapshot()
            self.assertFalse(restored["settings"]["schedule_enabled"])
            for key in ("items", "history", "events", "rates", "defaults"):
                self.assertEqual(restored[key], before[key])
            for key in ("watches", "ui", "programs", "favorite_sellers"):
                self.assertEqual(restored["settings"][key], before["settings"][key])
            feed(db, row)
            self.assertEqual(db.snapshot()["events"], before["events"])
        with self.assertRaises(ValueError):
            with self.db("destination", lambda: state.restore(archive)):
                self.fail("Restored over existing database")
        damaged = json.loads(archive.read_text(encoding="utf-8"))
        damaged["payload"]["items"][0]["amount"] = 1
        archive.write_text(json.dumps(damaged), encoding="utf-8")
        with self.assertRaises(ValueError):
            state.restore(archive)
        self.delivery.assert_not_called()
        self.network.assert_not_called()
        self.rates.assert_not_called()

    def test_failed_move_preserves_schedule_and_existing_file(self):
        archive = self.base / "existing.json"
        archive.write_bytes(b"existing")
        with self.db(scheduler=True) as db:
            db.settings({"schedule_enabled": True})
            with self.assertRaises((FileExistsError, ValueError)):
                db.backup(archive, move=True)
            self.assertTrue(db.snapshot()["settings"]["schedule_enabled"])
        with self.db() as db:
            self.assertTrue(db.snapshot()["settings"]["schedule_enabled"])
        self.assertEqual(archive.read_bytes(), b"existing")

    def test_failed_store_refresh_suspends_affected_price_until_rechecked(self):
        row = sku(platform="moyo.ua", seller="MOYO", external_id="123",
                  url="https://www.moyo.ua/ua/model/123.html")
        with self.db() as db:
            feed(db, sku())
            db.ingest("moyo.ua", json.dumps([row]), "json")
            db.settings({"allowed_sources": ["moyo.ua"], "watches": [watch()]})
            before = db.snapshot()
            self.assertTrue(all(item["eligible"] for item in before["items"]))
            self.network.side_effect = TimeoutError("offline")
            self.assertEqual(db.refresh("moyo.ua")["status"], "error")
            after = db.snapshot()
            by_source = {r["platform"]: r for r in after["items"]}
            self.assertFalse(by_source["moyo.ua"]["eligible"])
            self.assertTrue(by_source["moyo.ua"]["stale"])
            self.assertTrue(by_source["seller.example"]["eligible"])
            self.assertEqual(after["history"], before["history"])
            checked = dict(row, checked_at=sku(age=55)["checked_at"])
            db.ingest("moyo.ua", json.dumps([checked]), "json")
            recovered = db.snapshot()
            self.assertTrue(all(item["eligible"] for item in recovered["items"]))
            self.assertFalse(recovered["events"])
        self.delivery.assert_not_called()

    def test_rejected_source_disallowed_schedule_and_rate_limit(self):
        with self.db() as db:
            with self.assertRaises(ValueError):
                db.refresh("hotline.ua")
            self.assertIsNone(db.refresh("bank.gov.ua", automatic=True))
            with self.assertRaises(ValueError):
                db.refresh("moyo.ua")
            self.network.assert_not_called()
            self.rates.assert_not_called()
            self.rates.side_effect = TimeoutError("offline")
            self.assertEqual(db.refresh("bank.gov.ua")["status"], "error")
            with self.assertRaises(ValueError):
                db.refresh("bank.gov.ua")
            self.assertEqual(self.rates.call_count, 1)
        self.delivery.assert_not_called()

    def test_workspace_fixture_keeps_old_history_and_ignores_unconfirmed_price(self):
        base = self.base / "fixture"
        a = dict(sku(), id="a", sales_market="UA", price_verified=True, route_id="r")
        b = dict(a, id="b", conflict=True)
        c = dict(a, id="c", external_id="3")
        snapshots = [{"id": k, "amount": 21200, "time": a["checked_at"], "currency": "UAH",
                      "available": True} for k in ("a", "b")]
        fixtures = {"exports/08-v3/offers.json": {"items": [a, b]},
                    "data/verified/07-v3/history.json": snapshots,
                    "data/verified/07-v4/offers.json": [c]}
        for name, data in fixtures.items():
            path = base / name
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        with self.db(seed=lambda: state.workspace(base)) as db:
            snapshot = db.snapshot()
            self.assertEqual(len(snapshot["items"]), 3)
            self.assertEqual(len(snapshot["history"]), 3)
            historical = {e["id"]: e["price_uah"] for e in snapshot["history"]}
            self.assertEqual(historical, {"a": 21200, "b": None, "c": 21500})
            self.assertFalse(snapshot["events"])
        (base / "data/verified/07-v4/offers.json").write_text(json.dumps([a]), encoding="utf-8")
        with self.assertRaises(ValueError):
            state.workspace(base)
        self.delivery.assert_not_called()

    def test_local_workspace_if_present_without_importing_private_preferences(self):
        old = state.ROOT / "exports/08-v3/offers.json"
        history = state.ROOT / "data/verified/07-v3/history.json"
        if not old.exists() or not history.exists():
            self.skipTest("Optional prior research data not installed")
        read = state.read

        def public_input_only(path):
            return {} if Path(path).name == "preferences.json" else read(path)

        with patch.object(state, "read", side_effect=public_input_only), self.db(seed=state.workspace) as db:
            snapshot = db.snapshot()
            ids = {e["id"] for e in snapshot["items"]}
            self.assertEqual(len(ids), len(snapshot["items"]))
            self.assertTrue({e["id"] for e in read(old)["items"]} <= ids)
            self.assertTrue({e["id"] for e in snapshot["history"]} <= ids)
            self.assertFalse(snapshot["defaults"])
            self.assertFalse(snapshot["events"])
            self.assertFalse(snapshot["settings"]["schedule_enabled"])
            self.assertFalse(any(i["eligible"] for i in snapshot["items"] if i["stale"]))
        self.delivery.assert_not_called()


if __name__ == "__main__":
    unittest.main()
