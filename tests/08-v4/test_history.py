"""History must describe actual observations, never rate refreshes."""

from copy import deepcopy
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.v4 import pricing, state
from backend.v4.history import fill_rates


DAY = "2026-12-27"
CHECKED = DAY + "T00:15:00+02:00"
NOW = DAY + "T00:30:00+02:00"
FX = {"date": DAY, "EUR": 50, "USD": 40}
OFFER = dict(id="a", platform="example", seller="Shop A", condition="new",
             price_verified=True, checked_at=CHECKED, available=True, amount=300,
             currency="EUR", import_offer=True, delivery_ua=True, taxes_included=False,
             ram_gb=8, storage_gb=256, version_id="EU-1", color="blue")


def history_of(items, now=NOW):
    return [state.hist(r) for r in pricing.enrich(items, {}, {}, now)]


class History(unittest.TestCase):
    def test_first_rate_survives_restart_without_an_event_or_an_extra_check(self):
        real_enrich = pricing.enrich

        def at_fixed_time(items, settings, rates):
            return real_enrich(items, settings, rates, NOW)

        with TemporaryDirectory() as folder, patch.object(pricing, "enrich", at_fixed_time), \
                patch.object(state.channels, "deliver") as delivery:
            with closing(state.Storage(Path(folder))) as db:
                db.settings({"watches": [dict(id="w", kind="search", filters={},
                                               triggers=["new", "target"], target=20000)]})
                db.apply(dict(items=[OFFER], candidates=[OFFER], status="ok"))
                before = db.snapshot()["history"]
                self.assertEqual([p["price_uah"] for p in before], [None])
                for fx in (FX, dict(FX, EUR=55)):
                    log = db.apply(dict(items=db.data["items"], status="ok"), "bank.gov.ua", fx)
                    self.assertEqual(log["changed"], 0)
            with closing(state.Storage(Path(folder))) as db:
                snap = db.snapshot()
                self.assertEqual(snap["items"][0]["price_uah"], 19140)
                self.assertEqual(snap["history"], [dict(before[0], price_uah=17400)])
                self.assertFalse(snap["events"])
            delivery.assert_not_called()

    def test_first_rate_fills_only_the_missing_amount_without_writing_inputs(self):
        history = history_of([OFFER])
        rows = pricing.enrich([OFFER], {}, FX, NOW)
        original = deepcopy((history, rows, FX))
        self.assertIsNone(history[0]["price_uah"])
        filled = fill_rates(history, rows, FX)
        self.assertEqual(filled, [dict(history[0], price_uah=17400)])
        self.assertEqual((history, rows, FX), original)
        self.assertEqual(fill_rates([], rows, FX), [])
        self.assertEqual(fill_rates(history, [], FX), history)

    def test_another_fx_rate_does_not_change_a_known_price_or_insert_a_point(self):
        history = history_of([OFFER])
        filled = fill_rates(history, pricing.enrich([OFFER], {}, FX, NOW), FX)
        later = dict(FX, EUR=55)
        current = pricing.enrich([OFFER], {}, later, NOW)
        self.assertEqual(current[0]["price_uah"], 19140)
        self.assertEqual(fill_rates(filled, current, later), [dict(history[0], price_uah=17400)])

    def test_day_in_kyiv_and_same_instant_across_offsets(self):
        for when, check, earlier, now in (
            (DAY, "2026-12-26T22:15:00Z", "2026-12-26T21:59:59Z", NOW),
            ("2026-07-01", "2026-06-30T21:15:00Z", "2026-06-30T20:59:59Z",
             "2026-07-01T00:30:00+03:00"),
        ):
            with self.subTest(day=when):
                fx = dict(FX, date=when)
                today = dict(OFFER, checked_at=check)
                yesterday = dict(OFFER, id="b", checked_at=earlier)
                history = history_of([today, yesterday], now)
                history[0]["time"] = now.replace("00:30", "00:15")
                rows = pricing.enrich([today, yesterday], {}, fx, now)
                self.assertTrue(all(r["eligible"] for r in rows))
                filled = fill_rates(history, rows, fx)
                self.assertEqual([h["price_uah"] for h in filled], [17400, None])

    def test_unconfirmed_or_mismatched_observations_stay_unknown(self):
        point = history_of([OFFER])[0]
        history = [dict(point, **change) for change in (
            dict(id="b"), dict(amount=301), dict(currency="USD"), dict(available=False),
            dict(stale=True), dict(channel="ua"), dict(version_id="CN-1"),
            dict(color="red"), dict(condition="used"), dict(ram_gb=12), dict(storage_gb=128),
            dict(seller="Shop B"), dict(seller_key="example::other"), dict(platform="other"),
            dict(time=DAY + "T00:15:00.000001+02:00"), dict(time=DAY + "T00:15:00"),
            dict(time="bad"), dict(time=None),
        )]
        rows = pricing.enrich([OFFER], {}, FX, NOW)
        self.assertEqual(fill_rates(history, rows, FX), history)
        for fx in (None, {}, dict(FX, date="bad"), dict(FX, date="2026-12-26")):
            self.assertEqual(fill_rates([point], rows, fx), [point])
            current = pricing.enrich([OFFER], {}, fx, NOW)
            self.assertEqual(fill_rates([point], current, fx), [point])

    def test_unavailable_unpriced_and_conflicting_offers_are_skipped(self):
        history = history_of([OFFER])
        for change in (dict(available=False), dict(price_verified=False), dict(stale=True),
                       dict(conflict=True), dict(taxes_included=None), dict(delivery_ua=False)):
            rows = pricing.enrich([dict(OFFER, **change)], {}, FX, NOW)
            self.assertEqual(fill_rates(history, rows, FX), history)

    def test_two_sellers_per_channel_and_a_cheaper_different_capacity(self):
        ua = dict(OFFER, import_offer=False, sales_market="UA", currency="UAH", amount=19990,
                  cost_shipping=150)
        items = [dict(ua, id="u1"), dict(ua, id="u2", seller="Shop B", amount=20000),
                 OFFER, dict(OFFER, id="b", seller="Shop B", amount=310),
                 dict(OFFER, id="c", amount=200, storage_gb=128)]
        history = history_of(items)
        rows = pricing.enrich(items, {}, FX, NOW)
        filled = fill_rates(history, rows, FX)
        self.assertEqual([p["price_uah"] for p in filled], [19990, 20000, 17400, 18060, 10800])
        self.assertEqual(filled[:2], history[:2])
        self.assertEqual([p["id"] for p in filled], [r["id"] for r in rows])


if __name__ == "__main__":
    unittest.main()
