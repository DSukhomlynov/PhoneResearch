"""Price observations and local supplier feeds for PhoneResearch.

Network access is opt-in per direct merchant. The server owns scheduling,
authorization, persistence and history. Importing a file never opens its URLs.
"""
import csv
import hashlib
import http.client
import io
import ipaddress
import json
import math
import queue
import re
import socket
import ssl
import threading
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

UTC = timezone.utc
MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 5000
MAX_BODY = 10 * 1024 * 1024
MAX_PAGES = 12
CURRENCIES = frozenset("UAH USD EUR PLN CNY GBP HKD CZK RON JPY CHF CAD KRW INR TRY SEK HUF AED".split())
_DEFAULTS = {
    "direct": "Проверка прямой карточки только после разрешения площадки. Без разрешения доступны ссылки и согласованный прайс.",
    "link": "Только переход к продавцу или его разрешённый прайс. Автосбор с сайта не подключён.",
    "partner": "Нужен доступ партнёра. Поддержан импорт разрешённого прайса, авторизованный API не подключён.",
}
_SOURCES = {row["id"]: row for row in json.loads(Path(__file__).with_name("sources.json").read_text("utf-8"))}


def registry():
    """Return display records. allowed is capability, not proof of consent."""
    result = []
    for row in _SOURCES.values():
        mode = row["mode"]
        interval = row.get("interval")
        result.append(dict(
            row, url=row.get("url"), terms_url=row.get("terms_url"),
            terms=row.get("terms") or _DEFAULTS.get(mode), auto=mode == "rate",
            allowed=mode in ("rate", "direct"),
            min_interval=interval * 60 if interval else None,
            min_interval_minutes=interval,
            file=row.get("file", mode != "rate"),
        ))
    return result


def _time(value=None):
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            raise ValueError("Нужна дата проверки в формате ISO с часовым поясом.") from None
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Нужна дата проверки с часовым поясом.")
    try:
        return value.astimezone(UTC)
    except OverflowError:
        raise ValueError("Дата вне допустимого диапазона.") from None


def _keyed(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Поле в прайсе указано дважды.")
        out[key] = value
    return out


def _json(s):
    def invalid(_):
        raise ValueError("Недопустимое число JSON.")
    try:
        return json.loads(s, object_pairs_hook=_keyed, parse_constant=invalid)
    except (ValueError, RecursionError):
        raise ValueError("Некорректный JSON или повторяющиеся поля.") from None


def _xml(s):
    # Reject DTDs and processing instructions (no entities, file or URL loading).
    if re.search(r"<!\s*(?:ENTITY|DOCTYPE)|<\?(?!xml\s)", s, re.I) or "\0" in s:
        raise ValueError("В прайсе запрещены DTD, сущности и инструкции обработки.")
    tag = lambda e: e.tag.rsplit("}", 1)[-1]
    try:
        rows, depth, fields = [], 0, 0
        for event, el in ET.iterparse(io.StringIO(s), events=("start", "end")):
            if event == "start":
                fields += 1
                depth += 1
                if depth > 18 or fields > 100000:
                    raise ValueError("Превышена сложность XML.")
                continue
            depth -= 1
            if tag(el) in ("offer", "item", "product", "entry"):
                parts = list(el.attrib.items())
                parts.extend((tag(x), x.text) for x in el
                             if tag(x) not in ("picture", "param", "image_link", "additional_image_link", "description"))
                rows.append(_keyed(parts))
                el.clear()
    except (ET.ParseError, LookupError):
        raise ValueError("Не удалось разобрать XML.") from None
    return rows


def _read_feed(content, fmt):
    if not isinstance(content, (str, bytes)) or len(content) > MAX_BYTES:
        raise ValueError("Нужен прайс UTF-8 до 4 МиБ.")
    try:
        if isinstance(content, bytes):
            content = content.decode("utf-8-sig")
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Прайс больше 4 МиБ.")
    except UnicodeError:
        raise ValueError("Сохраните прайс в UTF-8.") from None
    content = content.removeprefix("\ufeff").strip()
    if not content or "\0" in content:
        raise ValueError("Пустой прайс или двоичные данные.")
    fmt = str(fmt).lower().lstrip(".")
    if fmt == "json":
        rows = _json(content)
        if isinstance(rows, dict):
            rows = rows.get("items", rows.get("offers"))
    elif fmt in ("xml", "yml"):
        rows = _xml(content)
    elif fmt in ("csv", "tsv"):
        try:
            first = content.split("\n", 1)[0]
            delim = max(",;\t", key=first.count)
            iterator = csv.reader(io.StringIO(content, newline=""), delimiter=delim, strict=True)
            header = [f.strip() for f in next(iterator)]
            if len(header) > 120 or "" in header or len(header) != len(set(header)):
                raise ValueError("Проверьте заголовок CSV.")
            rows = []
            for row in iterator:
                if row:
                    rows.append(dict(zip(header, row)) if len(row) == len(header) else None)
                if len(rows) > MAX_ROWS:
                    break
        except (csv.Error, StopIteration):
            raise ValueError("Не удалось разобрать CSV.") from None
    else:
        raise ValueError("Нужен CSV, JSON или XML.")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("Прайс должен содержать от 1 до 5000 строк.")
    return rows


def _str(value, size=160):
    if value is None or value == "":
        return ""
    if type(value) not in (str, int):
        raise ValueError("Ожидался текст или целое число.")
    value = " ".join(str(value).split())
    if len(value) > size or re.search(r"^[=+@-]|[<>\x00-\x1f\x7f\ud800-\udfff]", value):
        raise ValueError("Недопустимая подпись, артикул или название.")
    return value


def _number(value):
    s = re.sub(r"[ \xa0\u202f]", "", str(value)).replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2}0{0,4})?", s) or Decimal(s) <= 0:
        raise ValueError("Нужна положительная цена выбранной комплектации.")
    return float(s)


def _bool(value):
    if value in (None, ""):
        return None
    text = str(value).split("/")[-1].strip().casefold().replace("_", " ")
    if text in ("1", "true", "yes", "да", "так", "instock", "in stock", "в наличии", "в наявності"):
        return True
    if text in ("0", "false", "no", "нет", "ні", "outofstock", "out of stock", "soldout",
                "discontinued", "нет в наличии", "немає в наявності"):
        return False
    if text in ("unknown", "preorder", "backorder", "pre order", "под заказ", "уточнить", "неизвестно"):
        return None
    raise ValueError("Непонятное значение наличия или признака.")


def _domain(s):
    s = s.lower().removeprefix("www.")
    if s in ("olx", "olx.ua"):
        return "OLX"
    if (len(s) > 200 or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}", s)
            or s.endswith((".internal", ".local", ".localhost", ".lan", ".home", ".onion"))):
        raise ValueError("Нужен публичный домен магазина.")
    return s


def _link(url):
    if not isinstance(url, str) or len(url) > 800 or re.search(r"[\s@#\\<>\"\x00-\x1f\ud800-\udfff]", url):
        raise ValueError("Проверьте адрес карточки.")
    u = urlsplit(url)
    if (u.scheme != "https" or u.netloc.lower() != u.hostname or not u.path
            or re.search(r"[\x00-\x1f\\]|(?:^|/)\.\.(?:/|$)", unquote(u.path))):
        raise ValueError("Нужна HTTPS-ссылка без авторизации и порта.")
    _domain(u.hostname)
    keys = parse_qsl(u.query, strict_parsing=True, max_num_fields=6)
    if len(dict(keys)) != len(keys) or any(k not in ("id", "itemId", "sku", "skuId", "sku_id", "variant", "color", "ramrom")
                                            or not re.fullmatch(r"[\w +.,/-]{1,90}", v) for k, v in keys):
        raise ValueError("Уберите метки и личные параметры из ссылки.")
    return u


def _first(data, *names):
    return next((data[k] for k in names if data.get(k) not in (None, "")), None)


def _extras(data, row):
    # Only seller-provided dimensions and merchant terms are importable. Reject
    # attempts to supply a recommendation, a device score or a verified region
    # by simply ignoring fields outside the allowlist.
    for key in ("brand", "shape", "processor", "display_type"):
        value = _str(data.get(key), 80)
        if value:
            row[key] = value
    for key, limit in (("screen", 25), ("width", 300), ("height", 500), ("weight", 5000),
                       ("battery", 100000), ("refresh_hz", 1000)):
        if data.get(key) not in (None, ""):
            value = _number(data[key])
            if value > limit:
                raise ValueError("Проверьте единицы измерения характеристик.")
            row[key] = int(value) if value.is_integer() else value
    if data.get("seller_rating_url"):
        _link(data["seller_rating_url"])
        row["seller_rating_url"] = data["seller_rating_url"]
        if data.get("seller_rating") not in (None, ""):
            scale = _number(data.get("seller_rating_scale") or 5)
            rating = 0 if str(data["seller_rating"]) in ("0", "0.0") else _number(data["seller_rating"])
            if rating > scale or scale > 100:
                raise ValueError("Рейтинг вне указанной шкалы.")
            row.update(seller_rating=rating, seller_rating_scale=scale)
        for key in ("seller_reviews", "negative_reviews"):
            value = (_first(data, "seller_reviews", "seller_review_count")
                     if key == "seller_reviews" else data.get(key))
            if value not in (None, ""):
                if not re.fullmatch(r"[0-9]{1,9}", str(value)):
                    raise ValueError("Нужно количество отзывов.")
                row[key] = int(value)
        if row.get("negative_reviews", 0) > row.get("seller_reviews", 10**9):
            raise ValueError("Количество негативных отзывов больше общего числа.")
        if data.get("seller_since"):
            value = _str(data["seller_since"], 10)
            if not re.fullmatch(r"(?:19|20)[0-9]{2}(?:-[01][0-9]-[0-3][0-9])?", value):
                raise ValueError("Дату открытия указывайте годом или в формате YYYY-MM-DD.")
            if len(value) == 10:
                date.fromisoformat(value)
            row["seller_since"] = value
    if "discounts" not in data or data["discounts"] in (None, ""):
        return
    discounts = data["discounts"]
    if isinstance(discounts, str):
        discounts = _json(discounts)
    if not isinstance(discounts, list) or len(discounts) > 20:
        raise ValueError("Нужен список до 20 условий скидок.")
    row["discounts"] = []
    for d in discounts:
        if not isinstance(d, dict) or not d.get("program"):
            raise ValueError("Укажите программу скидки.")
        parts = [name for name in ("price", "amount", "percent") if name in d]
        if len(parts) != 1:
            raise ValueError("Укажите одно из полей скидки — price, amount или percent.")
        offer = {parts[0]: _number(d[parts[0]]), "verified": d.get("verified") is True}
        for key in ("label", "program", "currency", "kind", "from", "until"):
            if d.get(key):
                offer[key] = _str(d[key])
        if "kind" not in offer and d.get("type"):
            offer["kind"] = _str(d["type"])
        row["discounts"].append(offer)


def _normalize(data, source, at):
    if not isinstance(data, dict):
        raise ValueError("Ожидается строка с именованными полями.")
    original = data
    data = {str(k).strip().lower(): v for k, v in data.items()}
    if len(data) != len(original) or "" in data:
        raise ValueError("Повторяющиеся имена полей.")
    url = data.get("url") or data.get("link") or ""
    parsed = _link(url) if url else None
    platform = _str(data.get("platform")) or (source if source != "supplier" else parsed.hostname if parsed else "")
    platform = _domain(platform)
    if source not in (platform, "supplier"):
        raise ValueError("Платформа отличается от выбранного источника.")
    domain = "olx.ua" if platform == "OLX" else platform
    if parsed and parsed.hostname != domain and not parsed.hostname.endswith("." + domain):
        raise ValueError("Адрес предложения не принадлежит площадке.")
    meta = _SOURCES.get(platform, {})
    if (not meta.get("file", True) or meta.get("mode") == "rate"
            or domain.endswith((".amazon.com", ".amazon.de", ".ebay.com"))):
        raise ValueError("Для этой площадки импорт не разрешён.")
    seller = _str(data.get("seller"), 90)
    if not seller:
        if source == "supplier" or meta.get("marketplace"):
            raise ValueError("Укажите продавца предложения.")
        seller = meta["name"]
    external = _str(_first(data, "external_id", "sku", "id"), 120)
    if not external:
        raise ValueError("Нужен артикул продавца (external_id, sku или id).")
    raw = _first(data, "amount", "price")
    currency = _str(_first(data, "currency", "currencyid"), 3).upper()
    if isinstance(raw, str) and re.search(r"\s[A-Za-z]{3}$", raw):
        amount, unit = raw.rsplit(None, 1)
        if currency and currency != unit.upper():
            raise ValueError("В строке указаны разные валюты.")
        raw, currency = amount, unit.upper()
    if currency not in CURRENCIES:
        raise ValueError("Нужен код валюты цены.")
    if str(data.get("min_quantity", "1") or "1") != "1":
        raise ValueError("Оптовая партия не подтверждает цену одного телефона.")
    stamp = _time(data.get("checked_at") or at)
    if stamp > at:
        raise ValueError("Проверка датирована будущим.")
    available = _bool(_first(data, "available", "availability", "stock"))
    row = dict(platform=platform, seller=seller, external_id=external, amount=_number(raw),
               currency=currency, available=available, checked_at=stamp.isoformat(),
               last_attempt_at=at.isoformat(), price_verified=True,
               stale=at - stamp >= timedelta(days=1), refresh_error=None)
    if url:
        row["url"] = url
    for target, aliases in (("model", ("model",)), ("title", ("title", "name")),
                            ("part_number", ("part_number", "mpn", "vendorcode")),
                            ("color", ("color",)), ("seller_market_claim", ("market", "region"))):
        val = _str(_first(data, *aliases), 250 if target == "title" else 120)
        if val:
            row[target] = val
    for key in ("ram_gb", "storage_gb"):
        val = _str(data.get(key), 5)
        if val:
            if not val.isascii() or not val.isdigit() or not 0 < int(val) <= (128 if key == "ram_gb" else 16384):
                raise ValueError("Проверьте объём памяти в ГБ.")
            row[key] = int(val)
    condition = _str(data.get("condition")).split("/")[-1].lower().removesuffix("condition")
    if condition:
        if condition not in ("new", "used", "refurbished"):
            raise ValueError("Неизвестное состояние товара.")
        row["condition"] = condition
    for key in ("import_offer", "delivery_ua", "taxes_included"):
        if key in data and data[key] not in (None, ""):
            row[key] = _bool(data[key])
    if "delivery_ua" in row:
        row["orderable"] = row["delivery_ua"]
    if "import_offer" in row:
        row["sales_market"] = "UA" if row["import_offer"] is False else None
    _extras(data, row)
    return row


def _identity(item):
    return (str(item.get("platform") or "").casefold(), str(item.get("seller") or "").strip().casefold(),
            str(item.get("external_id") or "").strip())


def _update(old, row, explicit=False):
    if old.get("checked_at"):
        before, after = _time(old["checked_at"]), _time(row["checked_at"])
        if before > after:
            raise ValueError("Уже есть более свежая проверка.")
        if explicit and before == after and any(
                old.get(field) != row[field] for field in ("amount", "available", "currency")):
            raise ValueError("За это время уже записано другое наблюдение цены или наличия.")
    for field in ("part_number", "ram_gb", "storage_gb", "color", "condition", "model", "import_offer",
                  "brand", "screen", "width", "height", "weight", "battery", "shape"):
        a, b = old.get(field), row.get(field)
        if a is not None and b is not None and str(a).casefold() != str(b).casefold():
            raise ValueError("Артикул совпал, но изменились комплектация, состояние или поставка.")
    if old.get("market") and row.get("seller_market_claim") and old["market"] != row["seller_market_claim"]:
        raise ValueError("Заявленная версия расходится с проверенной.")
    if old.get("currency") and row.get("currency") != old["currency"]:
        raise ValueError("Валюта позиции изменилась, нужна сверка.")
    if old.get("url") and row.get("url") and old["url"] != row["url"]:
        raise ValueError("Для этого артикула указан другой адрес.")
    new = {**old, **row}
    new["seller"] = old.get("seller") or row["seller"]
    if old.get("seller_rating_url") and old.get("seller_rating_url") != new.get("seller_rating_url"):
        for key in ("seller_rating", "seller_rating_scale", "seller_reviews", "seller_review_count",
                    "seller_since", "negative_reviews"):
            if key not in row:
                new.pop(key, None)
    if old.get("amount") != row["amount"]:
        for key in ("display_amount", "total", "verified_total", "amount_uah_ref", "price_uah",
                    "cost_price", "cost_coupon", "cost_discount", "cost_duty", "estimate_date",
                    "discounts", "conditional_price_uah", "discount_terms", "invoice_amount", "invoice_currency"):
            if key not in row:
                new.pop(key, None)
    return new


def _candidate(row):
    if not (row.get("model") or row.get("title")):
        raise ValueError("Для новой позиции требуется модель или название.")
    key = json.dumps(_identity(row), ensure_ascii=False).encode("utf-8")
    result = dict(id="feed-" + hashlib.sha256(key).hexdigest()[:24],
                  model=row.get("model") or row["title"], title=row.get("title") or row["model"],
                  url=None, market=None, condition=None, ram_gb=None, storage_gb=None,
                  model_id=None, version_id=None, candidate=True, verified=False, conflict=False,
                  catalog_status="check_identity", purchase="review", technical="review")
    source = _SOURCES.get(row["platform"], {})
    if "import_offer" not in row:
        if source.get("region") == "UA" and not source.get("marketplace"):
            result.update(import_offer=False, sales_market="UA")
        elif source.get("region") not in (None, "UA", "any"):
            result["import_offer"] = True
        else:
            raise ValueError("Укажите import_offer для нового продавца или маркетплейса.")
    result.update(row)
    return result


def _summary(items, changes, candidates, errors, at, retry=0):
    status = "blocked" if retry else "partial" if errors and changes else "error" if errors else "ok"
    return dict(items=items, changes=changes, candidates=candidates, errors=errors,
                checked_at=at.isoformat(), status=status, retry_after=retry)


def import_feed(items, source_id, content, fmt, now=None):
    """Update exact merchant IDs from a local file. Bad rows are isolated.

    Changes include accepted candidates. Absence from a file is not a stock signal.
    """
    if source_id not in _SOURCES or source_id == "bank.gov.ua" or not _SOURCES[source_id].get("file", True):
        raise ValueError("Для этого источника импорт недоступен.")
    at, result = _time(now), [dict(r) for r in items]
    changes, candidates, errors, incoming = [], [], [], {}
    indexes = defaultdict(list)
    for pos, item in enumerate(result):
        indexes[_identity(item)].append(pos)
    dated = set()
    for n, raw in enumerate(_read_feed(content, fmt), 1):
        try:
            row = _normalize(raw, source_id, at)
            key = _identity(row)
            if any(str(k).strip().lower() == "checked_at" and v for k, v in raw.items()):
                dated.add(key)
            if key in incoming:
                if incoming[key][1] != row:
                    incoming[key] = n, None
                    raise ValueError("В прайсе расходятся строки одного артикула продавца.")
                continue
            incoming[key] = n, row
        except ValueError as exc:
            errors.append(dict(id=str(n), message=str(exc)))
    for key, (n, row) in incoming.items():
        if row is None:
            continue
        try:
            matches = indexes[key]
            if len(matches) > 1:
                raise ValueError("Артикул соответствует нескольким предложениям.")
            if matches:
                pos = matches[0]
                item = _update(result[pos], row, explicit=key in dated)
                result[pos] = item
            else:
                item = _candidate(row)
                candidates.append(item)
                result.append(item)
            changes.append(item)
        except ValueError as exc:
            errors.append(dict(id=str(n), message=str(exc)))
    return _summary(result, changes, candidates, errors, at)


_PAGES = {
    "moyo.ua": ("www.moyo.ua", r"/ua/[\w-]+/(\d{3,12})\.html"),
    "luckylink.kiev.ua": ("luckylink.kiev.ua", r"/ua/[\w-]+-[\w-]+/?"),
    "patifon.ua": ("patifon.ua", r"/product/[\w-]+/?"),
    "liaow.com": ("liaow.com", r"/[\w-]+-[\w-]+\.html"),
}


def _product_url(row):
    platform = row["platform"]
    host, path = _PAGES[platform]
    url = row.get("url")
    u = _link(url)
    match = re.fullmatch(path, u.path, flags=re.ASCII)
    if (u.hostname != host or not match or (platform != "liaow.com" and u.query)
            or re.search(r"/(?:login|cart|checkout|account|register|order|password)[-/]", u.path, re.I)):
        raise ValueError("Этот адрес не поддерживается для проверки товара.")
    if platform == "moyo.ua" and match[1] != str(row.get("external_id")):
        raise ValueError("Код в ссылке отличается от артикула.")
    if platform == "liaow.com":
        params = dict(parse_qsl(u.query))
        if set(params) != {"color", "ramrom"}:
            raise ValueError("Требуется ссылка на конкретный цвет и память.")
    if str(row.get("seller") or "").strip().casefold() != _SOURCES[platform]["name"].casefold():
        raise ValueError("Некорректный продавец прямой карточки.")
    return url


class _Denied(ValueError):
    def __init__(self, wait=3600):
        self.wait = max(3600, wait)
        super().__init__("Источник ограничил доступ. Проверка остановлена.")


def _resolve(host, deadline):
    # Bound DNS waits too, not just the subsequent socket reads.
    answers = queue.Queue(maxsize=1)
    def lookup():
        try:
            answers.put(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError:
            answers.put([])
    threading.Thread(target=lookup, daemon=True).start()
    try:
        values = answers.get(timeout=max(0, min(4, deadline - time.monotonic())))
    except queue.Empty:
        raise TimeoutError from None
    if not values:
        raise ValueError("Нет публичного адреса источника.")
    addresses = []
    for family, _, _, _, endpoint in values:
        ip = ipaddress.ip_address(endpoint[0])
        if (not ip.is_global or ip.is_reserved or ip.is_loopback or ip.is_private or ip.is_multicast
                or ip.is_unspecified or ip.is_link_local or
                (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                                      ip in ipaddress.ip_network("64:ff9b::/96")))):
            raise ValueError("Отклонён непубличный адрес.")
        addresses.append((family, endpoint))
    return min(addresses, key=lambda a: a[0] != socket.AF_INET)


class _PublicHTTPS(http.client.HTTPSConnection):
    """Connect to the vetted numeric address, authenticate the original host."""
    def connect(self):
        family, endpoint = _resolve(self.host, self.deadline)
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(endpoint)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _get(url):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc not in {v[0] for v in _PAGES.values()} | {"bank.gov.ua"}:
        raise ValueError("Неизвестный сетевой адрес.")
    conn = _PublicHTTPS(u.hostname, 443, timeout=5, context=ssl.create_default_context())
    conn.deadline = time.monotonic() + 14
    try:
        conn.request("GET", u.path + ("?" + u.query if u.query else ""),
                     headers={"User-Agent": "PhoneResearch/0.8-v4", "Accept-Encoding": "identity", "Connection": "close"})
        with conn.getresponse() as response:
            after = response.getheader("Retry-After", "").strip()
            if response.status in (401, 403, 406, 429, 451) or (response.status == 503 and after):
                try:
                    duration = int(after) if re.fullmatch(r"[0-9]{1,12}", after) else math.ceil(
                        parsedate_to_datetime(after).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError, OSError, AttributeError):
                    duration = 3600
                raise _Denied(duration)
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}. Наличие не подтверждено.")
            if (response.getheader("Content-Encoding", "identity").lower() != "identity"
                    or (response.length or 0) > MAX_BODY):
                raise ValueError("Источник вернул сжатый или слишком большой ответ.")
            body = bytearray()
            while time.monotonic() < conn.deadline:
                chunk = response.read1(65536)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > MAX_BODY:
                    raise ValueError("Ответ превышает 10 МиБ.")
            else:
                raise TimeoutError
            if response.length:
                raise ValueError("Получена часть ответа источника.")
            return bytes(body)
    finally:
        conn.close()


def _download(url, fetcher):
    try:
        data = (fetcher or _get)(url)
        if not isinstance(data, (str, bytes)) or len(data) > MAX_BODY:
            raise ValueError("Неверный формат или размер ответа.")
        return data.decode("utf-8-sig") if isinstance(data, bytes) else data
    except (TimeoutError, socket.timeout):
        raise ValueError("Истекло время ожидания. Последняя цена сохранена.") from None
    except (OSError, http.client.HTTPException, UnicodeError):
        raise ValueError("Ошибка соединения или кодировки. Последняя цена сохранена.") from None


def nbu_rates(*, now=None, fetcher=None):
    """Read rates in UAH per unit for the requested day, never silently roll forward."""
    at = _time(now)
    try:
        from zoneinfo import ZoneInfo
        day = at.astimezone(ZoneInfo("Europe/Kyiv")).date()
    except (KeyError, ImportError):
        day = at.astimezone().date()
    url = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?date=" + day.strftime("%Y%m%d") + "&json"
    data = _json(_download(url, fetcher))
    if not isinstance(data, list) or len(data) > 1000:
        raise ValueError("Не получена таблица курсов НБУ.")
    rates = {"UAH": 1}
    for row in data:
        if not isinstance(row, dict) or row.get("exchangedate") != day.strftime("%d.%m.%Y"):
            continue
        unit = row.get("cc")
        if not isinstance(unit, str) or unit not in CURRENCIES or unit == "UAH":
            continue
        amount = row.get("rate_per_unit", row.get("rate"))
        if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,14})?", str(amount)) or not 0 < float(amount) < 100000:
            raise ValueError("Неверный курс НБУ.")
        if unit in rates and rates[unit] != float(amount):
            raise ValueError("В ответе НБУ расходятся курсы одной валюты.")
        rates[unit] = float(amount)
    if not {"EUR", "USD"}.issubset(rates):
        raise ValueError("Не получены EUR и USD НБУ за выбранную дату.")
    return {"rates": rates, "date": day.isoformat(), "checked_at": at.isoformat()}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ld, self.text, self.headings = [], [], []
        self.meta = defaultdict(set)
        self.tag = ""
        self.collect = False
        self.denied = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id") == "challenge-form":
            self.denied = True
        if tag in ("script", "style", "title", "h1"):
            self.tag = tag
            self.collect = tag == "script" and (a.get("type") or "").split(";")[0].strip().lower() == "application/ld+json"
        if tag == "link" and a.get("rel") == "canonical":
            self.meta["canonical"].add(a.get("href"))
        if a.get("itemprop") in ("sku", "price", "priceCurrency", "availability", "itemCondition"):
            value = a.get("content") or a.get("href")
            if value:
                self.meta[a["itemprop"]].add(value)

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.tag = ""
            self.collect = False

    def handle_data(self, value):
        if self.collect and len(self.ld) < 64:
            self.ld.append(value)
        if self.tag in ("h1", "title"):
            self.headings.append(value)
        if self.tag not in ("style", "script") and value.strip():
            self.text.append(value.strip())

    def field(self, name):
        values = self.meta[name]
        return next(iter(values)) if len(values) == 1 else None


def _parts(page):
    for text in page.ld:
        try:
            root = _json(text)
        except ValueError:
            continue
        for block in root if isinstance(root, list) else [root]:
            if not isinstance(block, dict):
                continue
            graph = block.get("@graph")
            for obj in [block] + (graph if isinstance(graph, list) else []):
                if isinstance(obj, dict) and obj.get("@type") in ("Product", "ProductGroup"):
                    variants = obj.get("hasVariant") or [obj]
                    if isinstance(variants, list):
                        yield from (v for v in variants if isinstance(v, dict))


def _quote(page, old):
    platform, url, sku = old["platform"], old["url"], str(old.get("external_id") or "")
    if not sku:
        raise ValueError("Не указан артикул.")
    if platform == "moyo.ua":
        part = page.field("sku")
        if page.field("canonical") != url or not part or not old.get("part_number"):
            raise ValueError("Не подтверждены артикул и ссылка предложения.")
        return dict(amount=page.field("price"), currency=page.field("priceCurrency"), part_number=part,
                    available=page.field("availability"), condition=page.field("itemCondition"))
    if platform == "patifon.ua":
        text = " ".join(" ".join(page.text).split())
        found = set(re.findall(r"\bкод товару:\s*(\d{6})\b", text, re.I))
        prices = set(re.findall(r"\bв наявності (?:[\d ]{1,10} грн )?([\d ]{1,10}) грн в кошик\b", text, re.I))
        if found == {sku} and len(prices) == 1 and page.headings:
            return dict(amount=prices.pop(), currency="UAH", available=True)
        raise ValueError("Нет точного совпадения артикула, цены и наличия.")
    matches = []
    for part in _parts(page):
        code = part.get("model") if platform == "luckylink.kiev.ua" else (part.get("sku") or part.get("productID"))
        if str(code or "") != sku:
            continue
        offers = part.get("offers")
        for offer in offers if isinstance(offers, list) else [offers]:
            if not isinstance(offer, dict) or offer.get("url") != url or offer.get("@type") not in (None, "Offer"):
                continue
            seller = offer.get("seller")
            if isinstance(seller, dict):
                seller = seller.get("name")
            if seller is not None or platform == "luckylink.kiev.ua":
                if seller != old.get("seller"):
                    continue
            matches.append(dict(amount=offer.get("price"), currency=offer.get("priceCurrency"),
                                available=offer.get("availability"), condition=offer.get("itemCondition")))
    if len(matches) != 1:
        raise ValueError("Не найдена единственная цена точного артикула и продавца.")
    return matches[0]


def _observation(body, old, at):
    page = _Page()
    page.feed(body)
    page.close()
    if page.denied or re.search(r"captcha|challenge|access denied|robot check|just a moment|verify you|доступ заборонено",
                                " ".join(page.headings), re.I):
        raise _Denied()
    raw = _quote(page, old)
    raw.update(external_id=old.get("external_id"), seller=old.get("seller"), url=old.get("url"))
    row = _normalize(raw, old["platform"], at)
    if row["available"] is None:
        raise ValueError("Наличие точной комплектации не подтверждено.")
    return _update(old, row)


def refresh(items, source_id, *, allowed=False, ids=None, now=None, fetcher=None):
    """One bounded batch of authorized public product pages, oldest checks first.

    Caller must enforce source intervals and persist retry_after. Omitting allowed
    always prevents access. A supplied fetcher(url) -> UTF-8 text is for tests.
    """
    at, result = _time(now), [dict(r) for r in items]
    if allowed is not True or source_id not in _PAGES:
        return _summary(result, [], [], [dict(id=source_id, message="Автоматический доступ не разрешён.")], at, 3600)
    if ids is not None and (not isinstance(ids, (tuple, list, set)) or not all(isinstance(k, str) for k in ids)):
        raise ValueError("Укажите список идентификаторов предложений.")
    selected = None if ids is None else set(ids)
    targets = [i for i, row in enumerate(result) if row.get("platform") == source_id
               and (selected is None or row.get("id") in selected)]
    def oldest_first(pos):
        stamp = result[pos].get("last_attempt_at") or result[pos].get("checked_at")
        if stamp:
            try:
                return _time(stamp)
            except ValueError:
                pass
        return datetime.min.replace(tzinfo=UTC)
    targets.sort(key=oldest_first)
    changes, errors, seen, deferred = [], [], {}, []
    retry = 0
    start = time.monotonic()
    for pos in targets:
        old = result[pos]
        if retry or len(seen) >= MAX_PAGES or time.monotonic() - start > 25:
            deferred.append(old.get("id"))
            continue
        try:
            url = _product_url(old)
            if url not in seen:
                seen[url] = None
                seen[url] = _download(url, fetcher)
            if seen[url] is None:
                raise ValueError("Эта ссылка не ответила.")
            result[pos] = _observation(seen[url], old, at)
            changes.append(result[pos])
            continue
        except _Denied as exc:
            retry, message = exc.wait, str(exc)
        except ValueError as exc:
            message = str(exc)
        except Exception:
            message = "Не удалось разобрать карточку. Нужна ручная проверка."
        errors.append(dict(id=old.get("id"), message=message))
        result[pos] = dict(old, stale=True, last_attempt_at=at.isoformat(), refresh_error=message)
    if not targets:
        errors.append(dict(id=source_id, message="Нет карточек выбранного источника."))
    return dict(_summary(result, changes, [], errors, at, retry), deferred=deferred)
