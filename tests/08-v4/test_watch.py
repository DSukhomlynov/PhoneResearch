"""Tests for 26–30. Fake transports only, no real notifications or network calls."""
import copy
import json
import os
import unittest
from unittest.mock import patch

from backend.v4 import channels, watch


def row(**changes):
    return dict(dict(id="o1", model_id="m1", model="Example 5", version_id="v1",
                     region="EU", ram_gb=8, storage_gb=256, seller="Store",
                     seller_key="store.example::store", seller_rating=4.5,
                     platform="store.example", condition="new", available=True,
                     eligible=True, price_uah=20000, checked_at="2026-12-27T15:00:00Z",
                     screen=6.5, shape="Плоский", battery=6500, width=70, weight=175,
                     seller_favorite=True), **changes)


def rule(**changes):
    return dict(dict(id="w1", kind="search", filters={}, triggers=["new"]), **changes)


def events(before, after, *rules, **kwargs):
    return watch.evaluate(before, after, {"watches": list(rules or [rule()])}, **kwargs)


class Watches(unittest.TestCase):
    def test_model_includes_new_version(self):
        old = row()
        other = row(id="o2", version_id="v2", region="CN")
        notice, = events([old], [old, other, row(id="o3", model_id="m2")],
                         rule(kind="model", model_id="m1"))
        self.assertEqual(notice["offer_id"], "o2")

    def test_variant_is_one_combination_across_sellers(self):
        rows = [row(id="o2", version_id="v2"), row(id="o3", ram_gb=4),
                row(id="o4", storage_gb=128), row(id="o5", seller_key="second")]
        notice, = events([], rows, rule(kind="variant", version_id="v1", ram_gb=8, storage_gb=256))
        self.assertEqual(notice["offer_id"], "o5")
        self.assertFalse(events([], rows, rule(kind="offer", offer_id="o1")))

    def test_saved_search_works_for_new_models_and_strict_condition(self):
        filters = dict(budget=20000, ram=[8, 12], storage=[256], q="example 8/256 евро",
                       condition="new", screen_min=6.5, screen_max=6.5, width_max=70,
                       weight_max=175, battery_min=6500, region=["EU"], brand=["EXAMPLE"],
                       shape="flat_micro", seller=["store.example::store"], seller_rating_min=4.5)
        bad = [row(id=str(i), **change) for i, change in enumerate((
            dict(condition="used"), dict(condition=None), dict(condition="refurbished"),
            dict(ram_gb=4), dict(storage_gb=128), dict(width=71), dict(screen=6.4),
            dict(weight=177), dict(battery=6499), dict(region="CN"), dict(screen=None),
            dict(shape=None), dict(price_uah=20001), dict(seller_rating=None)))]
        notice, = events([], bad + [row(model_id="never-seen-before")], rule(filters=filters))
        self.assertEqual(notice["offer_id"], "o1")
        self.assertEqual(notice["channels"], ["site"])

    def test_frontend_saved_filter_shape(self):
        filters = dict(storage=["256"], ram=["8"], version=["Европа"],
                       platform=["store.example"], battery=6500, rating=4.5,
                       only_favorite_sellers=True)
        rs = [row(), row(id="o2", seller_favorite=False), row(id="o3", region="UA"),
              row(id="o4", battery=None)]
        self.assertEqual([e["offer_id"] for e in events([], rs, rule(filters=filters))], ["o1"])

    def test_overlapping_criteria_and_replay(self):
        old, new = row(price_uah=22000, available=False), row()
        target = rule(triggers=["target", "drop", "return"], target=20000, drop=9)
        second = rule(id="w2", kind="offer", offer_id="o1", triggers=["target"], target=21000)
        hit, = events([old], [new, new], target, second, now="2026-12-27T15:10:00Z")
        self.assertEqual(hit["watch_ids"], ["w1", "w2"])
        self.assertEqual(hit["reasons"], ["return", "target", "drop"])
        self.assertFalse(events([old], [new], target, second, seen=[hit]))
        self.assertFalse(events([old], [new], target, seen=[hit["id"]]))
        self.assertFalse(events([new], [row(checked_at="2026-12-28T05:00:00Z")], target))
        self.assertTrue(events([old], [row(checked_at="2026-12-28T05:00:00Z")], target, seen=[hit]))

    def test_return_requires_actual_stock_transition(self):
        rule_return = rule(triggers=["return"])
        self.assertFalse(events([row(available=None)], [row()], rule_return))
        self.assertFalse(events([row(stale=True)], [row()], rule_return))
        self.assertTrue(events([row(available=False)], [row()], rule_return))
        self.assertFalse(events([row(available=False)], [row()], rule()))

    def test_independent_thresholds_inclusive_and_no_triggers_outside_filters(self):
        a = rule(triggers=["drop"], drop=5)
        b = rule(id="w2", triggers=["target"], target=18000)
        c = rule(id="w3", triggers=["drop"], drop=1, enabled=False)
        d = rule(id="w4", triggers=["drop"], drop=1, filters={"ram": [16]})
        hit, = events([row()], [row(price_uah=19000)], a, b, c, d)
        self.assertEqual(hit["watch_ids"], ["w1"])
        self.assertEqual(hit["reasons"], ["drop"])
        self.assertFalse(events([row()], [row(price_uah=19000.01)], a))
        self.assertTrue(events([row(price_uah=100)], [row(price_uah=99.9)],
                               rule(triggers=["drop"], drop=0.1)))

    def test_replacement_not_a_price_drop(self):
        for change in (dict(condition="used"), dict(seller_key="other"), dict(storage_gb=512)):
            self.assertFalse(events([row()], [row(price_uah=14000, **change)],
                                    rule(triggers=["drop"], drop=5)))

    def test_recovery_after_failed_check_uses_last_real_quote_without_realerting(self):
        stale = row(price_uah=None, stale=True, eligible=False)
        r = rule(triggers=["target", "drop", "new"], target=20000, drop=5,
                 filters={"budget": 20000})
        self.assertEqual(events([stale], [row()], r), [])
        self.assertEqual(events([stale], [row()], r, history=[row(), stale]), [])
        self.assertEqual(events([stale], [row()], r, history=[row(price_uah=25000, ram_gb=4)]), [])
        hit, = events([stale], [row()], r, history=[row(price_uah=25000), stale])
        self.assertEqual(hit["reasons"], ["new", "target", "drop"])
        self.assertIsNone(stale["price_uah"])

    def test_crossing_budget_and_unchanged_target(self):
        saved = rule(filters={"budget": 20000}, triggers=["new", "target"], target=20000)
        notice, = events([row(price_uah=20001)], [row()], saved)
        self.assertEqual(notice["reasons"], ["new", "target"])
        self.assertFalse(events([row()], [row(price_uah=19999)], saved))
        self.assertFalse(events([row()], [row()], saved))

    def test_strict_is_per_watch_and_evaluation_cannot_approve_purchase(self):
        a = rule(triggers=["drop"], drop=5)
        b = rule(id="strict", strict=True, triggers=["drop"], drop=5)
        current = row(price_uah=15000, purchase="review", warnings=["Проверить память"])
        untouched = copy.deepcopy(current)
        hit, = events([row()], [current], a, b)
        self.assertEqual(hit["watch_ids"], ["w1"])
        self.assertIn("замеров связи", hit["text"])
        self.assertIn("Проверить память", hit["text"])
        self.assertEqual(current, untouched)
        risk, = events([], [row(signal_issue=True)])
        self.assertIn("проблема со связью", risk["warnings"][0])
        verified, = events([row()], [row(price_uah=15000, fully_verified=True, network_score=8)], a, b)
        self.assertEqual(verified["watch_ids"], ["w1", "strict"])
        self.assertEqual(verified["warnings"], [])

    def test_no_price_no_access_no_signal(self):
        for change in (dict(available=None), dict(available=False), dict(stale=True),
                       dict(orderable=False), dict(eligible=False), dict(conflict=True),
                       dict(seller_blocked=True), dict(price_uah=float("nan")), dict(price_uah=None)):
            with self.subTest(change=change):
                self.assertFalse(events([], [row(**change)]))

    def test_missing_or_invalid_input_does_not_broaden_search(self):
        bad = [rule(kind="offer"), rule(kind="model"), rule(kind="variant"), rule(kind="other"),
               rule(interval=0), rule(interval=True), rule(strict="false"), rule(triggers=[]),
               rule(triggers=["drop"], drop=float("inf")), rule(triggers=["target"], target=-1),
               rule(filters={"ram": 8}), rule(filters={"battery_min": "5000"}),
               rule(filters={"xyz": 12}), rule(filters={"screen_min": 7, "screen_max": 6})]
        for w in bad:
            with self.subTest(w=w), self.assertRaises(ValueError):
                watch.validate({"watches": [w]})
        with self.assertRaises(ValueError):
            watch.validate({"watches": [rule(), rule()]})
        with self.assertRaises(ValueError):
            watch.validate({"channels": {"email": "yes"}})

    def test_permissions_and_adaptive_intervals(self):
        direct = dict(id="store", mode="direct", allowed=True, min_interval=1861)
        rules = [rule(kind="offer", offer_id="o1", interval=15),
                 rule(id="other", kind="model", model_id="m2", interval=120)]
        prefs = dict(allowed_sources=["store"], watches=rules)
        self.assertIsNone(watch.interval_minutes(row(), {}, direct))
        self.assertEqual(watch.interval_minutes(row(), prefs, direct), 32)
        second = row(id="o2", model_id="m2")
        self.assertEqual(watch.interval_minutes(second, prefs, direct), 120)
        rules[0]["interval"] = 90
        self.assertEqual(watch.interval_minutes(row(), prefs, direct), 90)
        self.assertEqual(watch.interval_minutes(second, prefs, direct), 120)
        self.assertEqual(watch.interval_minutes(row(id="x"), prefs, direct), 720)
        self.assertIsNone(watch.interval_minutes(row(), prefs, dict(direct, mode="link")))
        self.assertIsNone(watch.interval_minutes(row(), prefs, dict(direct, mode="partner")))
        self.assertIsNone(watch.interval_minutes(row(), prefs, dict(direct, allowed=False)))
        self.assertEqual(watch.interval_minutes(None, prefs, dict(direct, mode="rate", auto=True)), 1440)
        self.assertIsNone(watch.interval_minutes(row(), prefs, dict(allowed=True)))
        self.assertEqual(watch.interval_minutes(row(available=False, price_uah=35000),
                                               {"watches": [rule(filters={"budget": 20000})]},
                                               dict(allowed=True, min_interval_minutes=10)), 60)


TEST_ENV = {"PHONES_ALLOW_EXTERNAL": "1", "PHONES_TELEGRAM_TOKEN": "42:" + "test" * 5,
            "PHONES_TELEGRAM_CHAT_ID": "123", "PHONES_SMTP_HOST": "smtp.example.invalid",
            "PHONES_SMTP_USER": "from@example.invalid", "PHONES_SMTP_PASSWORD": "placeholder",
            "PHONES_SMTP_TO": "to@example.invalid"}


@patch.dict(os.environ, dict.fromkeys(TEST_ENV, ""))
class Delivery(unittest.TestCase):
    def setUp(self):
        self.cfg = {"watches": [rule()], "channels": dict.fromkeys(watch.CHANNELS, True)}
        self.event, = watch.evaluate([], [row()], self.cfg)

    def test_all_disabled_independent_enabling_and_settings_revocation(self):
        off = dict(self.cfg, channels={})
        self.assertFalse(watch.evaluate([], [row()], off))
        self.assertEqual(channels.deliver(self.event, off), {})
        with patch.object(channels, "_telegram") as telegram, patch.object(channels, "_email") as email:
            for k in watch.CHANNELS:
                one = {"channels": {k: True}}
                self.assertEqual(list(channels.deliver(self.event, one)), [k])
            self.assertEqual(channels.status()["telegram"], "disabled")
            self.assertEqual(channels.status()["email"], "disabled")
            os.environ["PHONES_ALLOW_EXTERNAL"] = "1"
            self.assertEqual(channels.status()["telegram"], "missing")
            self.assertEqual(channels.status()["email"], "missing")
            email.assert_not_called()
            telegram.assert_not_called()

    @patch.dict(os.environ, TEST_ENV)
    def test_telegram_https_smtp_ssl_no_private_data(self):
        with patch.object(channels.http.client, "HTTPSConnection") as https, \
                patch.object(channels.smtplib, "SMTP_SSL") as smtp:
            conn = https.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = b'{"ok":true}'
            sender = smtp.return_value.__enter__.return_value
            sender.send_message.return_value = {}
            result = channels.deliver(dict(self.event, private="private-query"), self.cfg)
            self.assertEqual(result, {"site": "recorded", "browser": "queued",
                                      "telegram": "sent", "email": "sent"})
            conn.request.assert_called_once()
            self.assertEqual(https.call_args.args[0], "api.telegram.org")
            data = json.loads(conn.request.call_args.args[2])
            self.assertTrue(data["link_preview_options"]["is_disabled"])
            self.assertNotIn("private-query", data["text"])
            self.assertNotIn("testtest", str(result))
            sender.send_message.assert_called_once()
            sender.starttls.assert_not_called()

    @patch.dict(os.environ, TEST_ENV)
    def test_channel_failure_independent_and_no_cleartext_fallback(self):
        os.environ["PHONES_SMTP_PORT"] = "587"
        with patch.object(channels, "_telegram", side_effect=RuntimeError("secret-token")), \
                patch.object(channels.smtplib, "SMTP") as smtp:
            client = smtp.return_value.__enter__.return_value
            client.send_message.return_value = {}
            result = channels.deliver(self.event, self.cfg)
            self.assertEqual(result["telegram"], "failed")
            self.assertNotIn("secret", str(result))
            self.assertEqual(result["email"], "sent")
            client.starttls.assert_called_once()
            client.reset_mock()
            client.starttls.side_effect = OSError("down")
            self.assertEqual(channels.deliver(self.event, self.cfg)["email"], "failed")
            client.login.assert_not_called()
            client.send_message.assert_not_called()

    @patch.dict(os.environ, TEST_ENV)
    def test_recipient_injection_is_not_accepted(self):
        os.environ["PHONES_SMTP_TO"] = "user@example.invalid\r\nBcc: other@example.invalid"
        self.assertEqual(channels.status()["email"], "missing")
        self.assertEqual(channels.status()["telegram"], "ready")


if __name__ == "__main__":
    unittest.main()
