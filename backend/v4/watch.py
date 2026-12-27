"""Offer watches for v4. No network, persistent state or scheduler threads here.

The server stores returned events and their IDs atomically with each snapshot.
Both snapshots must be enriched under the same settings and rate policy.
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import re


CHANNELS = ("site", "browser", "telegram", "email")
REASONS = {
    "new": "Новое предложение",
    "return": "Снова в продаже",
    "target": "Цена достигла цели",
    "drop": "Снижение цены",
}
_MULTI = ("ram", "storage", "region", "brand", "seller", "platform", "version")
_REGIONS = {
    "UA": "Украина", "EU": "Европа", "CN": "Китай", "GLOBAL": "Global",
    "US": "США", "IN": "Индия", "JP": "Япония", "KR": "Корея", "UK": "Великобритания",
    "TW": "Тайвань", "HK": "Гонконг", "UNKNOWN": "Версия неизвестна",
}
_LIMITS = {
    "budget": ("price_uah", "max"),
    "screen_min": ("screen", "min"),
    "screen_max": ("screen", "max"),
    "width_max": ("width", "max"),
    "weight_max": ("weight", "max"),
    "battery_min": ("battery", "min"),
    "battery": ("battery", "min"),
    "rating": ("seller_rating", "min"),
    "seller_rating_min": ("seller_rating", "min"),
}
_FILTERS = {*_LIMITS, *_MULTI, "q", "shape", "condition", "only_favorite_sellers"}


def _numeric(x):
    return type(x) in (int, float) and 0 <= x <= 1e12 and math.isfinite(x)


def _positive(x):
    return _numeric(x) and x > 0


def _text(x):
    return isinstance(x, str) and 0 < len(x) <= 512 and bool(x.strip())


def _interval(value):
    if type(value) is not int or not 1 <= value <= 10080:
        raise ValueError("Интервал должен составлять от 1 до 10 080 минут")
    return value


def _validate_filters(filters):
    if not isinstance(filters, dict) or set(filters) - _FILTERS:
        raise ValueError("Неизвестное условие сохранённого поиска")
    for field, value in filters.items():
        if value is None or value == "":
            continue
        if field in _MULTI:
            if not isinstance(value, list) or len(value) > 512:
                raise ValueError("Нужен список значений фильтра")
            memory = field in ("ram", "storage")
            for entry in value:
                if not (re.fullmatch(r"[1-9][0-9]{0,4}", str(entry)) if memory else _text(entry)):
                    raise ValueError("Некорректное значение фильтра")
        elif field in _LIMITS:
            if not _numeric(value) or (field in ("rating", "seller_rating_min") and value > 5):
                raise ValueError("Некорректная граница фильтра")
        elif field == "only_favorite_sellers":
            if type(value) is not bool:
                raise ValueError("Некорректный выбор продавцов")
        elif not _text(value):
            raise ValueError("Нужен текст фильтра")
    if filters.get("screen_max") and (filters.get("screen_min") or 0) > filters["screen_max"]:
        raise ValueError("Неверный диапазон диагонали")


def validate(settings):
    """Reject unsupported selectors rather than accidentally watching every offer."""
    if not isinstance(settings, dict):
        raise ValueError("Нужны настройки уведомлений")
    channels = settings.get("channels", {})
    if not isinstance(channels, dict) or set(channels) - set(CHANNELS) or any(
            type(x) is not bool for x in channels.values()):
        raise ValueError("Неверно выбраны каналы уведомлений")
    _interval(settings.get("catalog_interval", 720))
    watches = settings.get("watches", [])
    if not isinstance(watches, list) or len(watches) > 500:
        raise ValueError("Нужен список отслеживаний, не более 500")
    ids = set()
    for w in watches:
        if not isinstance(w, dict) or not _text(w.get("id")) or w["id"] in ids:
            raise ValueError("Нет уникального идентификатора отслеживания")
        ids.add(w["id"])
        if type(w.get("enabled", True)) is not bool or type(w.get("strict", False)) is not bool:
            raise ValueError("Некорректное состояние отслеживания")
        kind = w.get("kind")
        if kind == "offer":
            if not _text(w.get("offer_id")):
                raise ValueError("Не выбрано предложение")
        elif kind == "model":
            if not _text(w.get("model_id")):
                raise ValueError("Не выбрана модель")
        elif kind == "variant":
            if not _text(w.get("version_id")) or any(
                    type(w.get(k)) is not int or not 0 < w[k] < 100000
                    for k in ("ram_gb", "storage_gb")):
                raise ValueError("Укажите точную версию, ОЗУ и объём накопителя")
        elif kind != "search":
            raise ValueError("Неизвестный тип отслеживания")
        _validate_filters(w.get("filters", {}))
        _interval(w.get("interval", 60))
        triggers = w.get("triggers")
        if not isinstance(triggers, list) or not 1 <= len(triggers) <= len(REASONS) or any(
                not isinstance(x, str) or x not in REASONS for x in triggers):
            raise ValueError("Выберите события для отслеживания")
        if "target" in triggers and not _positive(w.get("target")):
            raise ValueError("Целевая цена должна быть положительной")
        if "drop" in triggers and (not _positive(w.get("drop")) or w["drop"] > 100):
            raise ValueError("Укажите процент снижения цены от 0 до 100, исключая ноль")


def _norm(s):
    return " ".join(str(s or "").casefold().split())


def _filters_match(f, row, planning=False):
    """Test all predicates on one SKU, keeping over-budget stock in the refresh queue."""
    region = (row.get("region") or row.get("market") or "UNKNOWN").upper()
    version = _REGIONS.get(region, region)
    brand = row.get("brand") or _norm(row.get("model")).partition(" ")[0]
    if f.get("q"):
        words = [brand, version, region, f"{row.get('ram_gb')}/{row.get('storage_gb')} ГБ"]
        words.extend(row.get(k) for k in ("model", "title", "part_number", "code", "external_id",
                                          "seller", "platform", "color", "public_codes"))
        haystack = _norm(" ".join(str(x or "") for x in words))
        if any(token not in haystack for token in _norm(f["q"]).split()):
            return False
    if f.get("only_favorite_sellers") and not row.get("seller_favorite"):
        return False
    if f.get("condition") and _norm(row.get("condition")) != _norm(f["condition"]):
        return False
    if f.get("shape"):
        name = _norm(row.get("shape"))
        shape = next((key for rx, key in ((r"микро|micro", "micro"), (r"изогн|curved|с изгиб", "curved"),
                                           (r"плоск|flat", "flat")) if re.search(rx, name)), "")
        if shape != f["shape"] and not (f["shape"] == "flat_micro" and shape in ("flat", "micro")):
            return False
    for key, field in (("ram", "ram_gb"), ("storage", "storage_gb")):
        if f.get(key) and str(row.get(field)) not in {str(x) for x in f[key]}:
            return False
    for field, value in (("brand", brand), ("region", region), ("version", version),
                         ("seller", row.get("seller_key")), ("platform", row.get("platform"))):
        if f.get(field) and _norm(value) not in {_norm(x) for x in f[field]}:
            return False
    for field, (key, op) in _LIMITS.items():
        bound = f.get(field)
        if not bound or (planning and field in ("budget", "seller_rating_min", "rating")):
            continue
        value = row.get(key)
        if not _positive(value) or (value > bound if op == "max" else value < bound):
            return False
    return True


def matches(w, row, *, planning=False):
    """Scope only. Eligibility and alert triggers are evaluated separately."""
    if not w.get("enabled", True) or row.get("seller_blocked"):
        return False
    kind = w.get("kind")
    if kind == "offer":
        ok = row.get("id") == w["offer_id"]
    elif kind == "model":
        ok = (row.get("model_id") or _norm(row.get("model"))) == w["model_id"]
    elif kind == "variant":
        ok = all(row.get(k) == w[k] for k in ("version_id", "ram_gb", "storage_gb"))
        if w.get("model_id"):
            ok = ok and row.get("model_id") == w["model_id"]
    else:
        ok = kind == "search"
    return ok and _filters_match(w.get("filters", {}), row, planning)


def interval_minutes(item, settings, source):
    """Return a policy-clamped interval, or None for an unapproved source.

    Starting a scheduled job also requires an explicit service-level opt-in.
    The minimum applies to manual and scheduled reads of a URL alike.
    """
    if not source or source.get("allowed") is False:
        return None
    mode = source.get("mode")
    if mode == "direct":
        if not source.get("id") or source["id"] not in settings.get("allowed_sources", []):
            return None
    elif mode == "rate":
        if source.get("auto") is not True:
            return None
    elif mode is not None or source.get("allowed") is not True:
        return None
    floor = source.get("min_interval_minutes")
    seconds = source.get("min_interval")
    if _positive(seconds):
        floor = max(math.ceil(seconds / 60), math.ceil(floor) if _positive(floor) else 0)
    if not _positive(floor):
        return None
    if mode == "rate":
        return max(math.ceil(floor), 1440)
    requested = [_interval(w.get("interval", 60)) for w in settings.get("watches", [])
                 if item and matches(w, item, planning=True)]
    return max(math.ceil(floor), min(requested) if requested else _interval(settings.get("catalog_interval", 720)))


def _stamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    elif type(value) in (int, float):
        value = datetime.fromtimestamp(value, tz=timezone.utc)
    elif value is None:
        value = datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _same_item(before, after):
    # Never present a replacement, a different seller or another condition as a discount.
    return before is not None and all(
        before.get(key) is None or after.get(key) is None or before[key] == after[key]
        for key in ("seller_key", "model_id", "version_id", "region", "condition",
                    "ram_gb", "storage_gb", "color", "part_number"))


def _triggers(w, before, after):
    if not matches(w, after) or (w.get("strict") and after.get("fully_verified") is not True):
        return set()
    current = after["price_uah"]
    previous = before.get("price_uah") if before else None
    old_known = _positive(previous) and not before.get("conflict")
    returned = bool(before and before.get("available") is False)
    # A timeout cannot manufacture a new listing, re-approval or a price crossing.
    # With no previous verified quote, wait for an actual observable transition.
    no_baseline = before and before.get("stale") and not old_known
    newly_matched = not before or (not no_baseline and not matches(w, before)) or (
        w.get("strict") and not before.get("stale") and before.get("fully_verified") is not True)
    triggered = set()
    if returned:
        triggered.add("return")
    elif newly_matched:
        triggered.add("new")
    if "target" in w["triggers"] and current <= w["target"] and (
            (not old_known and not no_baseline) or (old_known and previous > w["target"])
            or returned or newly_matched):
        triggered.add("target")
    if "drop" in w["triggers"] and old_known:
        prev, cur = Decimal(str(previous)), Decimal(str(current))
        if (prev - cur) * 100 >= prev * Decimal(str(w["drop"])):
            triggered.add("drop")
    return triggered.intersection(w["triggers"])


def _clean(value, limit=120):
    # Market data is untrusted. Channel payloads never contain URLs or private query text.
    text = re.sub(r"(?i)\S*(?:https?://|www\.|@)\S*", "", str(value or ""))
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:limit]


def _warnings(row):
    info = []
    if row.get("signal_issue"):
        info.append("Подтверждена проблема со связью.")
    elif row.get("network_score") is None:
        info.append("Нет подтверждённых замеров связи.")
    if row.get("price_estimated"):
        info.append("Цена ориентировочная")
    if not row.get("fully_verified"):
        info.append("Проверка телефона не завершена.")
    for item in row.get("warnings") or []:
        if isinstance(item, str) and (message := _clean(item)):
            if message not in info:
                info.append(message)
    return info[:8]


def _event_id(before, after):
    def point(row):
        if not row:
            return None
        return [row.get(k) for k in ("id", "seller_key", "version_id", "checked_at", "available",
                                     "price_uah", "fully_verified", "ram_gb", "storage_gb")]
    key = json.dumps([point(before), point(after)], ensure_ascii=False, default=str)
    return hashlib.sha256(key.encode()).hexdigest()


def _baselines(old_items, history):
    """Use only the most recent successful *same SKU* quote when the old row has expired."""
    prior = {r["id"]: r for r in old_items}
    unresolved = {k for k, row in prior.items() if row.get("stale") and not _positive(row.get("price_uah"))}
    if not unresolved:
        return prior
    for point in reversed(history):
        key = point.get("id")
        if key not in unresolved or point.get("stale") or not _positive(point.get("price_uah")):
            continue
        unresolved.remove(key)
        if _same_item(prior[key], point):
            prior[key] = dict(prior[key], price_uah=point["price_uah"])
        if not unresolved:
            break
    return prior


def evaluate(old_items, new_items, settings, seen=(), now=None, history=()):
    """Return fresh notifications. An unchanged observation, failed read or stale price is silent."""
    validate(settings)
    active = [w for w in settings.get("watches", []) if w.get("enabled", True)]
    selected = settings.get("channels", {"site": True})
    channels = [k for k in CHANNELS if selected.get(k) is True]
    if not active or not channels:
        return []
    at = _stamp(now)
    prior = _baselines(old_items, history)
    emitted = {x.get("id") if isinstance(x, dict) else x for x in seen}
    events = []
    for row in new_items:
        if (not row.get("id") or row.get("eligible") is not True or not _positive(row.get("price_uah"))
                or row.get("available") is not True or row.get("stale") or row.get("conflict")
                or row.get("seller_blocked") or row.get("orderable") is False):
            continue
        prior_row = prior.get(row["id"])
        before = prior_row if _same_item(prior_row, row) else None
        ids, reasons = [], set()
        for watch in active:
            fired = _triggers(watch, before, row)
            if fired:
                ids.append(watch["id"])
                reasons.update(fired)
        if not reasons:
            continue
        eid = _event_id(prior_row, row)
        if eid in emitted:
            continue
        emitted.add(eid)
        codes = [k for k in REASONS if k in reasons]
        labels = [REASONS[x] for x in codes]
        model = _clean(row.get("model") or row.get("title") or "Смартфон")
        seller = _clean(row.get("seller") or row.get("platform"))
        price = row["price_uah"]
        amount = f"{price:,.2f}".replace(",", " ").rstrip("0").rstrip(".").replace(".", ",")
        warnings = _warnings(row)
        variant = _clean(row.get("region"), 20)
        if row.get("ram_gb") and row.get("storage_gb"):
            variant += f" {row['ram_gb']}/{row['storage_gb']} ГБ"
        variant = _clean(variant, 50)
        title = f"{model} · {amount} ₴"
        text = " · ".join(filter(None, [variant, seller, ", ".join(labels), " ".join(warnings)]))
        events.append(dict(id=eid, at=at, offer_id=row["id"], model=model, seller=seller,
                           price_uah=price, reasons=codes, reason_labels=labels, warnings=warnings,
                           watch_ids=ids, channels=channels.copy(), title=title, text=text))
    return events
