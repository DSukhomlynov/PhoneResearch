"""Offline acceptance cases for the comparison price. No private fixtures or network."""
import copy
import unittest
from datetime import datetime, timezone

from backend.v4.pricing import enrich


NOW = "2026-12-27T18:00:00+02:00"
RATES = {"EUR": 50, "USD": 40, "date": "2026-12-27"}
LOCAL = dict(id="one", seller="Store", platform="Shop", condition="new",
             price_verified=True, checked_at=NOW, available=True, amount=19990,
             currency="UAH", import_offer=False, sales_market="UA", orderable=True)
IMPORT = dict(LOCAL, amount=300, currency="EUR", import_offer=True, taxes_included=False)
READY = dict(LOCAL, market="EU", exact=True, network_score=8.5, score=9.2,
             purchase="pass", technical="pass", scope_match=True)
PROGRAM = dict(program="Bank", price=19500, verified=True, until="2026-12-28",
               label="Скидка банка")


def item(base=LOCAL, *, settings=None, rates=RATES, now=NOW, **fields):
    return enrich([dict(base, **fields)], settings or {"budget": 20000}, rates, now)[0]


class ComparisonPrice(unittest.TestCase):
    def test_uncertain_personal_shipment_is_an_estimate_only(self):
        row=item(READY,amount=300,currency='EUR',import_offer=True,
                 taxes_included=False,personal_shipment=None)
        self.assertEqual(row['price_uah'],17400)
        self.assertTrue(row['price_estimated'])
        self.assertIsNone(row['verified_total'])
        self.assertFalse(row['fully_verified'])
        self.assertTrue(any('личной посылки' in w for w in row['warnings']))

    def test_immutable_input(self):
        rows = [dict(LOCAL, discounts=[PROGRAM], total=20140), IMPORT]
        before = copy.deepcopy(rows)
        result = enrich(rows, {"budget": 20000}, RATES, NOW)
        self.assertEqual(rows, before)
        self.assertIsNot(rows[0], result[0])
        self.assertEqual([x["total"] for x in result], [19990, 17400])

    def test_local_delivery_and_estimates_do_not_shift_budget(self):
        row = item(cost_shipping=150, cost_duty=300, cost_agent=400, cost_other=500,
                   total=21340, original_total=21340, estimate_active=True)
        self.assertEqual(row["price_uah"], 19990)
        self.assertTrue(row["in_budget"])
        self.assertEqual(row["customs_uah"], 0)
        self.assertFalse(item(amount=20000.01)["in_budget"])
        self.assertTrue(item(amount=20000)["in_budget"])
        self.assertFalse(row["price_estimated"])

    def test_device_region_independent_of_firmware_and_marketplace(self):
        for name, code in [("China", "CN"), ("EU", "EU"), ("UA", "UA"), ("US", "US"),
                           ("India", "IN"), ("Global", "GLOBAL"), ("JP", "JP"),
                           ("EU/GLO", None), ("Неизвестно", None), (None, None)]:
            row = item(market=name, firmware="Global ROM", seller_market_claim="EU",
                       source_market="EU", candidate_market="UA")
            self.assertEqual(row["region"], code)
            self.assertEqual(row["channel"], "ua")
        self.assertIsNone(item(market="CN", conflict_fields=["market"])["region"])
        self.assertEqual(item(IMPORT, market="UA")["channel"], "import")

    def test_route_and_stock_are_distinct(self):
        for known in (False, None):
            for offer in (LOCAL, IMPORT):
                row = item(offer, orderable=known)
                self.assertFalse(row["eligible"])
                self.assertIsNone(row["price_uah"])
                self.assertEqual(row["orderable"], known)
                self.assertIsNotNone(row["regular_uah"])
                self.assertFalse(item(offer, available=known)["eligible"])
        self.assertFalse(item(import_offer=None)["eligible"])
        self.assertFalse(item(sales_market=None)["eligible"])
        self.assertTrue(item(IMPORT, sales_market="UA")["price_estimated"])

    def test_v3_route_compatibility(self):
        old = dict(LOCAL)
        del old["orderable"]
        self.assertFalse(item(old)["eligible"])
        self.assertTrue(item(old, route_id="r1")["eligible"])
        self.assertFalse(item(old, route_id="r1", routes_historical=True)["eligible"])
        self.assertTrue(item(old, delivery_ua=True)["eligible"])
        self.assertFalse(item(old, route_id="r1", delivery_ua=False)["eligible"])
        self.assertFalse(item(old, import_offer=True, taxes_included=True, route_id="r1")["eligible"])

    def test_import_thresholds_and_rounding(self):
        for euros, total in [(149.99, 149.99), (150, 150), (200, 216), (300, 348), (10000, 13152)]:
            with self.subTest(amount=euros):
                row = item(IMPORT, amount=euros, cost_shipping=400, cost_fees=250)
                self.assertEqual(row["price_uah"], round(total * 50, 2))
                self.assertTrue(row["price_estimated"])
                self.assertEqual(row["rate_date"], RATES["date"])
                self.assertIsNone(row["verified_total"])
        row = item(IMPORT)
        self.assertEqual((row["duty_uah"], row["vat_uah"], row["customs_uah"]), (750, 1650, 2400))
        self.assertEqual(item(IMPORT, amount=150.01)["customs_uah"], 0.16)
        self.assertEqual(item(IMPORT, currency="USD", amount=375)["price_uah"], 17400)
        self.assertEqual(item(IMPORT, currency="UAH", amount=15000)["price_uah"], 17400)
        self.assertEqual(item(IMPORT, invoice_amount=200)["customs_uah"], 800)

    def test_import_included_once_or_explicitly_unknown(self):
        self.assertEqual(item(IMPORT, taxes_included=True)["price_uah"], 15000)
        self.assertEqual(item(IMPORT, taxes_included=True, currency="UAH", rates={})["price_uah"], 300)
        for changes in [dict(taxes_included=None), dict(taxes_included="yes"), dict(amount=10000.01),
                        dict(combined_shipment=True), dict(personal_shipment=False), dict(invoice_amount=0),
                        dict(invoice_currency="USD")]:
            row = item(IMPORT, **changes)
            self.assertIsNone(row["price_uah"])
            self.assertFalse(row["eligible"])
            self.assertTrue(row["price_reason"])

    def test_rates_and_amount_validation(self):
        for invalid in [True, 0, -12, "NaN", "1e1000", [], None, "inf", float("nan")]:
            with self.subTest(value=invalid):
                self.assertFalse(item(amount=invalid)["eligible"])
                self.assertFalse(item(IMPORT, rates={"EUR": invalid})["eligible"])
        self.assertFalse(item(IMPORT, rates={})["eligible"])
        self.assertFalse(item(IMPORT, rates={"USD": 40}, currency="USD")["eligible"])
        for day in ("2026-12-21", "2026-12-28", "bad"):
            self.assertFalse(item(IMPORT, rates={"EUR": 50, "date": day})["eligible"])
            self.assertTrue(item(LOCAL, rates={"date": day})["eligible"])

    def test_exact_timestamp_freshness(self):
        now = datetime(2026, 12, 27, 16, tzinfo=timezone.utc)
        self.assertTrue(item(now=now, checked_at="2026-12-26T16:00:00Z")["eligible"])
        for stamp in ("2026-12-26T15:59:59Z", "2026-12-27T16:00:01Z", "bad", None,
                      "2026-12-26T16:00:00"):
            row = item(READY, checked_at=stamp, last_success=NOW)
            self.assertTrue(row["stale"])
            self.assertFalse(row["eligible"])
            self.assertFalse(row["fully_verified"])
            self.assertIsNone(row["price_uah"])
            self.assertNotEqual(row["purchase"], "pass")
        self.assertFalse(item(fresh_hours=6, checked_at="2026-12-27T11:59:59+02:00")["eligible"])

    def test_removal_stale_conflict_and_old_status_never_eligible(self):
        for changes in [dict(price_verified=False), dict(expired=True), dict(stale=True),
                        dict(archived_copy=True), dict(replaced_by="new"), dict(explicit_removed=True),
                        dict(last_error="403"), dict(refresh_error="403"), dict(check_failed=True), dict(conflict=True),
                        dict(conflict_fields=["ram_gb"]), dict(listing_active=False),
                        dict(catalog_status="before_2024")]:
            row = item(READY, **changes)
            self.assertFalse(row["eligible"])
            self.assertFalse(row["in_budget"])
            self.assertFalse(row["fully_verified"])
            self.assertIsNone(row["total"])
            self.assertNotEqual(row["purchase"], "pass")
            self.assertTrue(row["price_reason"])

    def test_seller_identity_blacklist_and_missing_rating(self):
        s = item(seller_rating=9, seller_rating_scale=10)
        self.assertEqual(s["seller_rating"], 4.5)
        self.assertEqual(s["seller_key"], "shop::store")
        conf = {"blocked_sellers": ["Shop::Store"], "favorite_sellers": ["Shop::Store", "Shop::Other"]}
        self.assertFalse(item(settings=conf)["eligible"])
        self.assertFalse(item(settings=conf)["seller_favorite"])
        second = item(settings=conf, seller="Other")
        self.assertTrue(second["eligible"])
        self.assertTrue(second["seller_favorite"])
        self.assertIsNone(second["seller_rating"])
        self.assertTrue(item(settings=conf, platform="Elsewhere")["eligible"])
        self.assertIsNone(item(seller_rating=6)["seller_rating"])

    def test_bank_program_is_optional_and_per_profile(self):
        offer = dict(LOCAL, amount=21000, discounts=[PROGRAM])
        regular = item(offer)
        self.assertEqual(regular["price_uah"], 21000)
        self.assertFalse(regular["in_budget"])
        self.assertEqual(regular["discount_options"][0]["price_uah"], 19500)
        self.assertTrue(regular["discount_options"][0]["reason"])
        reduced = item(offer, settings={"budget": 20000, "programs": ["bank"]})
        self.assertTrue(reduced["in_budget"])
        self.assertEqual(reduced["regular_uah"], 21000)
        self.assertEqual(reduced["price_uah"], 19500)
        self.assertEqual(reduced["discount_uah"], 1500)
        self.assertEqual(reduced["discount_label"], PROGRAM["label"])

    def test_only_best_eligible_discount_no_stacking(self):
        base = dict(program="Bank", verified=True, until="2026-12-27")
        options = [dict(base, amount=200), dict(base, percent=10), dict(base, price=19100)]
        row = item(settings={"programs": ["Bank"]}, amount=20000, discounts=options)
        self.assertEqual(row["price_uah"], 18000)
        for changes in [dict(verified=False), dict(percent=25), dict(kind="cashback"),
                        dict(until="2026-12-26"), dict(until=NOW), dict(until=None),
                        dict(currency="EUR"), {"from": "2026-12-30"}, dict(price=-1),
                        dict(price=21000), dict(program="Other")]:
            r = item(amount=20000, settings={"programs": ["Bank"]},
                     discounts=[dict(PROGRAM, **changes)])
            self.assertEqual(r["price_uah"], 20000)
            self.assertTrue(r["discount_options"][0]["reason"])

    def test_import_discount_uses_current_invoice(self):
        row = item(IMPORT, settings={"programs": ["Bank"]}, discounts=[dict(PROGRAM, price=200)])
        self.assertEqual(row["price_uah"], 10800)
        self.assertEqual(row["discount_uah"], 5000)
        self.assertEqual(row["benefit_uah"], 6600)
        self.assertEqual(row["regular_total_uah"], 17400)

    def test_undated_display_only_price(self):
        row = item(conditional_price_uah=17500, discount_terms="Картой магазина")
        self.assertEqual(row["price_uah"], 19990)
        self.assertEqual(row["discount_options"][0]["price_uah"], 17500)
        self.assertFalse(row["discount_options"][0]["applicable"])
        self.assertEqual(row["discount_uah"], 0)

    def test_signal_penalty_and_unknowns(self):
        for status in ("lab", "owner", "unknown", None):
            self.assertFalse(item(warning_type=status)["signal_issue"])
        self.assertTrue(item(READY)["fully_verified"])
        self.assertEqual(item(READY)["rank_score"], 9.2)
        self.assertIsNone(item()["rank_score"])
        self.assertTrue(item()["eligible"])
        self.assertFalse(item()["fully_verified"])
        self.assertEqual(item(READY, signal_issue=True, signal_severity="critical")["rank_score"], 3)
        issue = item(READY, warning_type="confirmed")
        self.assertTrue(issue["eligible"])
        self.assertFalse(issue["fully_verified"])
        self.assertEqual(issue["rank_score"], 5)
        self.assertTrue(issue["warnings"])
        self.assertFalse(item(READY, warning_type="confirmed", context_warning=True)["signal_issue"])
        self.assertEqual(item(READY, network_score=None)["rank_score"], 9.2)


if __name__ == "__main__":
    unittest.main()
