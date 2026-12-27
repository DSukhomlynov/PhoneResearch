"""Offline acceptance tests. No credentials, network access or private fixtures."""
import json
import math
import socket
import unittest
from datetime import datetime
from unittest.mock import patch

from backend.v4 import feeds as f

NOW = "2026-12-27T13:00:00+00:00"
LATER = "2026-12-27T14:00:00+00:00"
MOYO = dict(id="m1", seller="MOYO", platform="moyo.ua", external_id="789123",
            part_number="PHN-256", model="Test 1", title="Test 1 8/256", amount=14500,
            currency="UAH", available=True, condition="new", orderable=True,
            url="https://www.moyo.ua/ua/smartfon-test/789123.html", ram_gb=8, storage_gb=256,
            market="EU", checked_at=NOW)


def microdata(url=MOYO["url"], price=14000, availability="InStock", mpn="PHN-256"):
    return f"""<html><head><link rel="canonical" href="{url}"></head>
    <body><h1>Phone</h1><meta itemprop="sku" content="{mpn}">
    <meta itemprop="price" content="{price}">
    <meta itemprop="priceCurrency" content="UAH">
    <meta itemprop="availability" href="https://schema.org/{availability}"></body></html>"""


def ld(data):
    return '<script type="application/ld+json">' + json.dumps(data) + "</script>"


def feed(**kw):
    return dict(dict(platform="shop.example", seller="Shop", sku="00001", model="Test 2", price=17500,
                     currency="UAH", import_offer=False, available=True, delivery_ua=True), **kw)


def ingest(*data, items=None, now=NOW):
    return f.import_feed(items or [], "supplier", json.dumps(list(data)), "json", now)


class RegistryTest(unittest.TestCase):
    def test_catalog_has_modes_and_intervals(self):
        rows = f.registry()
        self.assertGreater(len(rows), 40)
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        self.assertEqual({r["id"] for r in rows if r["auto"]}, {"bank.gov.ua"})
        for record in rows:
            self.assertTrue(record["terms"])
            if record["allowed"]:
                self.assertGreater(record["min_interval_minutes"], 0)
                self.assertEqual(record["min_interval"], record["min_interval_minutes"] * 60)
        self.assertEqual({r["id"] for r in rows if r["mode"] == "direct"}, set(f._PAGES))
        rows[0]["id"] = "modified"
        self.assertNotEqual(f.registry()[0]["id"], "modified")

    def test_network_prohibited_for_unapproved_or_link_sources(self):
        def forbidden(_):
            raise AssertionError("Must not be called")
        for platform in ("moyo.ua", "hotline.ua", "ek.ua", "OLX", "amazon.com", "taobao.com",
                         "aliexpress.com", "prom.ua", "ebay.com", "shop.example", "supplier"):
            result = f.refresh([dict(MOYO, platform=platform)], platform,
                               allowed=platform != "moyo.ua", fetcher=forbidden)
            self.assertEqual(result["status"], "blocked")
            self.assertNotIn("stale", result["items"][0])

    def test_banned_feed_cannot_be_disguised_as_supplier(self):
        for platform in ("amazon.com", "www.amazon.com", "m.amazon.com", "ebay.com", "bank.gov.ua"):
            self.assertEqual(ingest(feed(platform=platform))["status"], "error")


class ImportTest(unittest.TestCase):
    def test_csv_from_unlisted_merchant_no_link(self):
        blob = ("\ufeffplatform;seller;sku;price;currency;available;model;import_offer;delivery_ua;market;condition\n"
                "shop.example;Handsets;00051;18 000,50;UAH;в наявності;Phone;0;так;CN;new\n")
        result = f.import_feed([], "supplier", blob.encode(), "csv", NOW)
        item = result["items"][0]
        self.assertEqual(result["candidates"], result["changes"])
        self.assertIsNone(item["market"])
        self.assertEqual(item["seller_market_claim"], "CN")
        self.assertEqual(item["external_id"], "00051")
        self.assertEqual(item["amount"], 18000.5)
        self.assertEqual(item["purchase"], "review")
        self.assertIsNone(item["url"])
        self.assertIs(item["orderable"], True)
        self.assertFalse(item["import_offer"])

    def test_json_updates_once_and_isolated_sellers(self):
        source = [feed(), feed(seller="Other"), feed(seller="Shop", platform="other.example")]
        first = ingest(*source)
        self.assertEqual(len(first["items"]), 3)
        update = feed(seller="SHOP", price=16999, available=False)
        second = ingest(update, update, items=first["items"], now=LATER)
        self.assertEqual([x["amount"] for x in second["items"]], [16999, 17500, 17500])
        self.assertIs(second["items"][0]["available"], False)
        self.assertEqual(len(second["changes"]), 1)
        self.assertEqual(second["candidates"], [])
        self.assertEqual(first["items"][0]["amount"], 17500)
        self.assertEqual(first["items"][0]["id"], second["items"][0]["id"])
        third = ingest(feed(price=18800), items=second["items"], now="2026-12-27T15:00:00Z")
        self.assertTrue(third["items"][0]["available"])

    def test_yml_id_and_xml_namespace(self):
        data = """<?xml version="1.0" encoding="utf-8"?>
        <yml_catalog><shop><offers><offer id="X-500" available="true">
        <name>Model 1</name><price>999.95</price><currencyId>UAH</currencyId>
        <picture>A</picture><picture>B</picture></offer></offers></shop></yml_catalog>"""
        row = f.import_feed([], "moyo.ua", data, "xml", NOW)["items"][0]
        self.assertEqual((row["seller"], row["external_id"], row["amount"]), ("MOYO", "X-500", 999.95))
        self.assertIsNone(row["condition"])
        self.assertNotIn("orderable", row)
        data = """<rss xmlns:g="http://base.google.com/ns/1.0"><channel><item>
        <g:id>V234</g:id><g:title>Test</g:title><g:price>999.95 UAH</g:price>
        <g:availability>out_of_stock</g:availability></item></channel></rss>"""
        row = f.import_feed([], "moyo.ua", data, "xml", NOW)["items"][0]
        self.assertEqual((row["currency"], row["available"]), ("UAH", False))

    def test_bad_feed_encoding_shapes_and_size(self):
        for fmt, body in [
            ("json", b"\xff"), ("json", ""), ("csv", "seller,seller\ns1,s2\n"),
            ("xml", "<!DOCTYPE foo><offers/>"), ("xml", "<p>"),
            ("xml", "<a>" * 24 + "</a>" * 24), ("json", '{"items":[]}'),
            ("json", '[{"amount":1,"amount":2}]'), ("json", "[NaN]"),
            ("exe", "ok"), ("csv", "x" * (f.MAX_BYTES + 1)),
        ]:
            with self.subTest(fmt=fmt), self.assertRaises(ValueError):
                f.import_feed([], "supplier", body, fmt)

    def test_mixed_rows_do_not_pollute_valid_results(self):
        inputs = [feed(**x) for x in [
            dict(seller=None), dict(sku=""), dict(model="=1+1"), dict(price=0),
            dict(price="100–200"), dict(currency="???"), dict(sku="@cmd"),
            dict(price=1.001), dict(condition="as new"), dict(ram_gb=-1),
            dict(checked_at=LATER), dict(checked_at="2026-12-25"), dict(min_quantity=5),
        ]]
        result = ingest(feed(sku="good"), *inputs)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["errors"]), len(inputs))
        self.assertEqual(len(result["items"]), 1)

    def test_conflicting_price_memory_condition_region_and_currency(self):
        for attrs in [dict(ram_gb=4), dict(storage_gb=512), dict(condition="used"),
                      dict(market="CN"), dict(currency="USD"), dict(part_number="BAD")]:
            request = dict(platform="moyo.ua", seller="MOYO", external_id="789123",
                           amount=15000, currency="UAH", available=True)
            result = ingest(dict(request, **attrs), items=[MOYO], now=LATER)
            self.assertEqual(result["items"], [MOYO])
            self.assertEqual(result["status"], "error")
        self.assertEqual(ingest(feed(), feed(price=2))["items"], [])
        self.assertEqual(ingest(feed(), feed(sku="new", price=12), feed(price=2))["status"], "partial")

    def test_invalid_public_address(self):
        for url in ["http://shop.example/p", "https://shop.example:443/p", "https://shop.example/../a",
                    "https://user@shop.example/p", "https://other.example/p", "https://shop.example/p?token=7",
                    "https://127.0.0.1/p", "file:///stdin", "https://[::1]/safe", "https://shop.example/p#x"]:
            self.assertEqual(ingest(feed(url=url))["status"], "error")

    def test_unknown_conditions_and_stock_remain_unknown(self):
        item = ingest(feed(available="preorder", import_offer=True))["items"][0]
        self.assertIsNone(item["available"])
        self.assertIsNone(item["condition"])
        self.assertNotIn("taxes_included", item)
        self.assertNotIn("wallet_ua", item)
        self.assertNotIn("score", item)

    def test_newer_observation_is_not_overwritten(self):
        before = ingest(feed(), now=LATER)["items"]
        result = ingest(feed(price=500), items=before)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["items"], before)
        stale = ingest(feed(checked_at="2026-12-20T12:00:00Z"))
        self.assertTrue(stale["items"][0]["stale"])

    def test_same_explicit_timestamp_with_different_price_or_stock_fails(self):
        rows = ingest(feed(checked_at=NOW))["items"]
        for change in (dict(available=False), dict(price=100)):
            result = ingest(feed(checked_at=NOW, **change), items=rows, now=LATER)
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["items"], rows)
        live = ingest(feed(price=99), items=rows, now=LATER)
        self.assertEqual(live["items"][0]["amount"], 99)

    def test_can_supply_ratings_discounts_without_overwriting_evaluation(self):
        raw = feed(seller_rating_url="https://shop.example/public-ratings", seller_rating=89,
                   seller_rating_scale=100, seller_review_count=12, negative_reviews=2,
                   seller_since="2016", discounts=[dict(program="Test", price=17000,
                                                      until="2027-01-01", verified=True)],
                   screen=6.8, weight=187, battery=6000, purchase="pass", score=10,
                   network_score=10, approved=True, internal_id="danger", verified=True)
        item = ingest(raw)["items"][0]
        self.assertEqual(item["seller_rating"], 89)
        self.assertEqual(item["seller_reviews"], 12)
        self.assertEqual(item["negative_reviews"], 2)
        self.assertEqual(item["discounts"][0]["price"], 17000)
        self.assertEqual((item["screen"], item["battery"]), (6.8, 6000))
        self.assertFalse(item["verified"])
        self.assertEqual(item["purchase"], "review")
        for field in ("score", "network_score", "approved", "internal_id"):
            self.assertNotIn(field, item)
        self.assertEqual(ingest(dict(raw, seller_rating=102))["status"], "error")
        self.assertEqual(ingest(dict(raw, negative_reviews=13))["status"], "error")
        self.assertEqual(ingest(dict(raw, seller_rating_url="file:///test"))["status"], "error")
        self.assertEqual(ingest(dict(raw, discounts=[{"label": "test"}]))["status"], "error")
        refreshed = ingest(feed(price=12345), items=[item], now=LATER)["items"][0]
        self.assertNotIn("discounts", refreshed)

    def test_xml_cannot_omit_seller_on_marketplace(self):
        blob = '<offers><offer id="P01"><name>Phone</name><price>999 UAH</price></offer></offers>'
        with self.assertRaises(ValueError):
            f.import_feed([], "amazon.com", blob, "xml", NOW)
        self.assertEqual(f.import_feed([], "prom.ua", blob, "xml", NOW)["status"], "error")


class RefreshTest(unittest.TestCase):
    def check_one(self, item, html):
        return f.refresh([item], item["platform"], allowed=True, now=LATER, fetcher=lambda url: html)

    def test_moyo_markup_and_stock_changes(self):
        first = self.check_one(MOYO, microdata(availability="OutOfStock"))
        item = first["changes"][0]
        self.assertEqual(item["amount"], 14000)
        self.assertIs(item["available"], False)
        self.assertEqual(item["market"], "EU")
        self.assertEqual(item["checked_at"], LATER)
        second = self.check_one(item, microdata(price=14025))
        self.assertTrue(second["items"][0]["available"])
        self.assertEqual(MOYO["amount"], 14500)

    def test_moyo_conflicting_data_not_used(self):
        for body in [microdata(mpn="WRONG"), microdata(price=0), microdata(availability="PreOrder"),
                     microdata(url="https://www.moyo.ua/ua/a/111111.html"),
                     microdata() + '<meta itemprop="price" content="14">', "<html>404</html>"]:
            output = self.check_one(MOYO, body)
            self.assertTrue(output["items"][0]["stale"])
            self.assertTrue(output["items"][0]["available"])
            self.assertEqual(output["items"][0]["amount"], 14500)
            self.assertEqual(output["items"][0]["checked_at"], NOW)
            self.assertEqual(output["changes"], [])

    def test_errors_are_isolated_by_id(self):
        other = dict(MOYO, id="m2", external_id="456789", url=MOYO["url"].replace("789123", "456789"))
        def get(url):
            if url == MOYO["url"]:
                raise TimeoutError()
            return microdata(url)
        result = f.refresh([MOYO, other], "moyo.ua", now=LATER, allowed=True, fetcher=get)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["changes"][0]["id"], "m2")
        self.assertEqual(result["errors"][0]["id"], "m1")
        self.assertIsNotNone(result["items"][0]["refresh_error"])
        self.assertIsNone(self.check_one(result["items"][0], microdata())["items"][0]["refresh_error"])
        by_id = f.refresh([MOYO, other], "moyo.ua", now=LATER, allowed=True, ids=["m2"], fetcher=get)
        self.assertEqual(by_id["status"], "ok")
        self.assertEqual(by_id["items"][0], MOYO)

    def test_patifon_visible_code_and_price(self):
        item = dict(MOYO, platform="patifon.ua", seller="Patifon", url="https://patifon.ua/product/phone-2")
        page = "<h1>Phone</h1><p>Код товару: 789123</p><div>В наявності 19 000 грн 18 000 грн В кошик</div>"
        self.assertEqual(self.check_one(item, page)["items"][0]["amount"], 18000)
        self.assertEqual(self.check_one(item, page.replace("789123", "789777"))["status"], "error")

    def test_json_ld_exact_variant_and_seller(self):
        item = dict(MOYO, platform="luckylink.kiev.ua", seller="LuckyLink",
                    url="https://luckylink.kiev.ua/ua/phone-2")
        offer = dict(url=item["url"], seller={"name": "LuckyLink"}, priceCurrency="UAH",
                     price="16000", availability="https://schema.org/InStock")
        obj = {"@type": "Product", "model": "789123", "offers": [offer]}
        self.assertEqual(self.check_one(item, ld(obj))["items"][0]["amount"], 16000)
        for change in [dict(url="https://luckylink.kiev.ua/ua/phone-3"), dict(seller={"name": "Other"}),
                       {"@type": "AggregateOffer"}, dict(priceCurrency="USD")]:
            self.assertEqual(self.check_one(item, ld(dict(obj, offers=dict(offer, **change))))["status"], "error")
        self.assertEqual(self.check_one(item, ld([obj, obj]))["status"], "error")
        foreign = dict(item, platform="liaow.com", seller="Liaow", currency="USD",
                       url="https://liaow.com/model-a.html?color=Black&ramrom=8GB%2B256GB")
        variant = {"sku": "789123", "name": "model-a",
                   "offers": dict(offer, seller="Liaow", priceCurrency="USD", url=foreign["url"])}
        data = {"@graph": [{"@type": "ProductGroup", "hasVariant": [variant]}]}
        self.assertEqual(self.check_one(foreign, ld(data))["status"], "ok")
        self.assertEqual(self.check_one(foreign, ld(data).replace("Black", "Blue"))["status"], "error")

    def test_stop_on_block_and_honour_backoff(self):
        other = dict(MOYO, id="m2", external_id="456789", url=MOYO["url"].replace("789123", "456789"))
        def denied(url):
            raise f._Denied(7000)
        blocked = f.refresh([MOYO, other], "moyo.ua", fetcher=denied, allowed=True)
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["retry_after"], 7000)
        self.assertEqual(blocked["deferred"], ["m2"])
        self.assertEqual(self.check_one(MOYO, "<title>Robot check</title>")["status"], "blocked")

    def test_outside_direct_route_is_never_requested(self):
        called = []
        for url in [MOYO["url"].replace("www.", "mirror."), MOYO["url"].replace("789", "133"),
                    MOYO["url"].replace("https:", "http:"), MOYO["url"] + "?color=test"]:
            output = f.refresh([dict(MOYO, url=url)], "moyo.ua", allowed=True, fetcher=called.append)
            self.assertEqual(output["status"], "error")
        self.assertFalse(called)

    def test_bounded_batches_preserve_deferred_and_oldest_first(self):
        def make(i):
            sku = str(100000 + i)
            return dict(MOYO, id=str(i), external_id=sku, url=MOYO["url"].replace("789123", sku))
        rows = [make(i) for i in range(15)]
        rows[-1]["checked_at"] = "2026-12-27T14:00:00+02:00"
        a = f.refresh(rows, "moyo.ua", now=LATER, allowed=True, fetcher=microdata)
        self.assertEqual(len(a["changes"]), f.MAX_PAGES)
        self.assertEqual(a["changes"][0]["id"], "14")
        self.assertEqual(len(a["deferred"]), len(rows) - f.MAX_PAGES)
        b = f.refresh(a["items"], "moyo.ua", now=LATER, allowed=True, fetcher=microdata)
        self.assertEqual([i["id"] for i in b["changes"][:3]], a["deferred"])

    def test_each_unique_link_fetched_once(self):
        touched = []
        def get(url):
            touched.append(url)
            return microdata(url)
        output = f.refresh([MOYO, dict(MOYO, id="clone")], "moyo.ua", now=LATER, allowed=True, fetcher=get)
        self.assertEqual(output["status"], "ok")
        self.assertEqual(touched, [MOYO["url"]])

    def test_no_local_dns_addresses(self):
        for ip in ("127.0.0.1", "10.20.30.40", "::1", "::ffff:127.0.0.1", "169.254.11.22"):
            addr = (socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443))
            with patch.object(socket, "getaddrinfo", return_value=[addr]), self.assertRaises(ValueError):
                f._resolve("example.test", math.inf)

    def test_nbu_uses_requested_day_and_rejects_partial_response(self):
        day = "27.12.2026"
        eur = dict(cc="EUR", exchangedate=day, rate=40.25)
        usd = dict(cc="USD", exchangedate=day, rate=39.1)
        seen = []
        def get(url):
            seen.append(url)
            return json.dumps([eur, usd]).encode()
        rates = f.nbu_rates(now=datetime.fromisoformat(NOW), fetcher=get)
        self.assertEqual(rates["rates"], {"EUR": 40.25, "USD": 39.1, "UAH": 1})
        self.assertEqual(rates["date"], "2026-12-27")
        self.assertEqual(seen, ["https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?date=20261227&json"])
        for rows in ([eur], [usd], [eur, dict(usd, exchangedate="26.12.2026")],
                     [eur, usd, dict(eur, rate=4)], [eur, dict(usd, rate=0)]):
            with self.assertRaises(ValueError):
                f.nbu_rates(now=NOW, fetcher=lambda _: json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
