"""PhoneResearch v4 price comparison. Pure calculation, no I/O or profile persistence.

An offer has one SKU, price currency, condition and seller. `market` is the verified
device region. `import_offer` and `sales_market` describe the sale, not the device.
`orderable` confirms a route to Ukraine independently of stock. `price_verified`
and timezone-aware `checked_at` refer to this price, not to a model search.

Rates are UAH per single currency unit, optionally accompanied by 'date'. The
customs estimate covers one ordinary personal postal/express shipment. The
27 Dec 2026 rules are versioned separately from the price observation. Do not
activate future changes on an assumed date. See Ukrainian Customs and Tax Code
articles 191, 193, https://customs.gov.ua/en/mitnitsia-i-poshta .
"""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    _KYIV = ZoneInfo("Europe/Kyiv")
except ZoneInfoNotFoundError:  # Minimal Windows installations may have no IANA data.
    _KYIV = None


_D = Decimal
_CENT = _D("0.01")
_ZERO = _D(0)
_RULE = "UA-post-personal-2026-12-27"
_ALIASES = {
    "CHINA": "CN", "КИТАЙ": "CN", "PRC": "CN",
    "УКРАИНА": "UA", "УКРАЇНА": "UA", "UKRAINE": "UA",
    "EUROPE": "EU", "ЕВРОПА": "EU", "ЄВРОПА": "EU", "EUROPEAN": "EU",
    "USA": "US", "США": "US", "INDIA": "IN", "ИНДИЯ": "IN", "ІНДІЯ": "IN",
    "ГЛОБАЛЬНАЯ": "GLOBAL", "GLO": "GLOBAL",
}


def _number(value, maximum=10**12):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    s = str(value).strip()
    if len(s) > 40:
        return None
    try:
        x = _D(s)
    except InvalidOperation:
        return None
    if not x.is_finite() or not 0 <= x <= maximum or x.as_tuple().exponent < -15:
        return None
    return x


def _money(x):
    return x.quantize(_CENT, rounding=ROUND_HALF_UP)


def _public(x):
    return float(_money(x)) if x is not None else None


def _parse(value):
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.utcoffset() is not None else None


def _date(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _key(value):
    return " ".join(str(value or "").casefold().split())


def _keys(value):
    if isinstance(value, str):
        value = [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return {_key(x) for x in value if isinstance(x, str) and _key(x)}
    return set()


def _region(row):
    # ROM, origin claimed in a title and inferred candidate codes are never proof.
    if "market" in _keys(row.get("conflict_fields")):
        return None
    code = _key(row.get("market", row.get("region"))).upper()
    code = _ALIASES.get(code, code)
    if code in ("GLOBAL", "EURASIA") or re.fullmatch("[A-Z]{2}", code):
        return code
    return None


def _channel(row):
    if row.get("import_offer") is True:
        return "import"
    if row.get("import_offer") is False and _key(row.get("sales_market")) == "ua":
        return "ua"
    return "unknown"


def _orderable(row, channel):
    for name in ("orderable", "delivery_ua"):
        if name in row:
            return row[name] if isinstance(row[name], bool) else None
    # Old domestic snapshots store a confirmed pickup/shipping route, not a flag.
    if channel == "ua" and row.get("route_id") and not row.get("routes_historical"):
        return True
    return None


def _seller(row, settings):
    platform = _key(row.get("platform"))
    seller = _key(row.get("seller_id") or row.get("seller"))
    key = platform + "::" + (seller or "offer:" + _key(row.get("id")))
    rating = _number(row.get("seller_rating"))
    scale = _number(row.get("seller_rating_scale", 5))
    normalized = (_public(rating * 5 / scale)
                  if rating is not None and scale and rating <= scale else None)
    blocked = key in _keys(settings.get("blocked_sellers"))
    return dict(seller_key=key, seller_blocked=blocked,
                seller_favorite=not blocked and key in _keys(settings.get("favorite_sellers")),
                seller_rating=normalized, seller_rating_scale=5)


def _expired(row, settings, now):
    t = _parse(row.get("checked_at"))
    ttl = min(_number(settings.get("fresh_hours")) or _D(24),
              _number(row.get("fresh_hours")) or _D(24), _D(24))
    if not t or not timedelta(0) <= now - t <= timedelta(hours=float(ttl)):
        return True
    return any(row.get(key) for key in
               ("stale", "expired", "archived_copy", "replaced_by", "explicit_removed",
                "check_failed", "last_error", "refresh_error"))


def _rate(rates, code):
    if code == "UAH":
        return _D(1)
    if not re.fullmatch("[A-Z]{3}", code):
        return None
    return _number(rates.get(code), 10**6) or None


def _quote(amount, fx, euro, imported, row):
    """Return product, duty, VAT and comparison sum in UAH or a refusal reason."""
    price = _money(amount * fx)
    if price <= 0:
        return None, "Не подтверждена цена товара."
    duty = vat = _ZERO
    if imported and row.get("taxes_included") is not True:
        if row.get("taxes_included") is not False:
            return None, "Неизвестно, включены ли таможенные платежи."
        if not euro:
            return None, "Для расчёта растаможки нужен курс евро."
        if row.get("combined_shipment") or row.get("personal_shipment") is False:
            return None, "Для этого отправления требуется отдельный расчёт."
        # An explicit customs invoice can differ from the charge on a bank card.
        declared = _number(row.get("invoice_amount", amount))
        if not declared or row.get("invoice_currency", row.get("currency")) != row.get("currency"):
            return None, "Уточните сумму и валюту счёта для таможни."
        base = declared * fx
        if base > euro * 10000:
            return None, "Для суммы свыше 10 000 € требуется отдельный расчёт."
        excess = max(base - euro * 150, _ZERO)
        duty = _money(excess * _D("0.10"))
        vat = _money((excess + duty) * _D("0.20"))
    return (price, duty, vat, price + duty + vat), ""


def _time_problem(offer, now):
    for key in ("until", "from"):
        raw = offer.get(key)
        if raw is None:
            if key == "until":
                return "Не указан срок действия."
            continue
        day, stamp = _date(raw), _parse(raw)
        if day is not None:
            over, early = now.date() > day, now.date() < day
        elif stamp is not None:
            over, early = now >= stamp, now < stamp
        else:
            return "Некорректный срок действия."
        if key == "until" and over:
            return "Срок действия истёк."
        if key == "from" and early:
            return "Акция ещё не началась."
    return ""


def _discount_price(offer, amount):
    fields = [name for name in ("price", "amount", "percent") if name in offer]
    if len(fields) != 1:
        return None
    value = _number(offer[fields[0]])
    if not value:
        return None
    if fields[0] == "amount":
        value = amount - value
    elif fields[0] == "percent":
        value = amount * (100 - value) / 100
    return value if 0 < value < amount else None


def _discounts(row, amount, programs, now, quote):
    # One best verified program. Never stack promotions or deduct future rewards.
    options, best = [], None
    discounts = row.get("discounts")
    for d in discounts if isinstance(discounts, list) else ():
        if not isinstance(d, dict):
            continue
        program = str(d.get("program") or "").strip()
        label = str(d.get("label") or program)
        value = _discount_price(d, amount)
        candidate = None
        if d.get("verified") is not True:
            reason = "Условия скидки не подтверждены."
        elif _key(d.get("kind") or d.get("type")) in ("cashback", "кешбэк", "кэшбэк", "bonus", "installment"):
            reason = "Предложение не уменьшает сумму оплаты."
        elif d.get("currency", row.get("currency")) != row.get("currency") or not value:
            reason = "Уточните сумму скидки и валюту."
        else:
            reason = _time_problem(d, now)
            if not reason:
                candidate, reason = quote(value)
                if not reason and _key(program) not in programs:
                    reason = "Программа не выбрана в профиле."
        option = dict(program=program, label=label, until=d.get("until"), applicable=not reason,
                      reason=reason, price_uah=_public(candidate[3]) if candidate else None)
        options.append(option)
        if not reason and (best is None or candidate[3] < best[0][3]):
            best = candidate, option
    return options, best


def _prices(row, rates, programs, now):
    currency = _key(row.get("currency")).upper()
    amount = _number(row.get("amount"))
    imported = row["channel"] == "import"
    rate = _rate(rates, currency)
    euro = _rate(rates, "EUR")
    date_raw = rates.get("date")
    rate_date = _date(date_raw)
    needs_rate = currency != "UAH" or (imported and row.get("taxes_included") is not True)
    result = dict(regular_uah=None, regular_total_uah=None, price_uah=None, product_uah=None,
                  discount_uah=0, discount_label=None, discount_options=[], benefit_uah=0,
                  duty_uah=None, vat_uah=None, customs_uah=None, price_estimated=False,
                  rate_date=rate_date.isoformat() if needs_rate and rate_date else None,
                  rate_used=float(rate) if rate and currency != "UAH" else None,
                  rate_eur=float(euro) if imported and euro else None,
                  customs_rule=_RULE if imported else None)
    if row["stale"]:
        return result, "Требуется повторная проверка цены и наличия."
    if not amount or row.get("price_verified") is not True:
        return result, "Не подтверждена цена выбранной комплектации."
    if not rate:
        return result, "Нет курса валюты предложения."
    if needs_rate and date_raw is not None and rate_date != now.date():
        return result, "Уточните курс на дату расчёта."
    result["regular_uah"] = _public(amount * rate)
    if row["channel"] == "unknown":
        return result, "Не установлено, откуда отправляется заказ."
    if row["orderable"] is not True:
        return result, ("Заказ в Украину недоступен." if row["orderable"] is False
                        else "Возможность получения в Украине не подтверждена.")
    def quote(value):
        return _quote(value, rate, euro, imported, row)
    full, reason = quote(amount)
    if reason:
        return result, reason
    options, best = _discounts(row, amount, programs, now, quote)
    # A displayed bank price with no verified expiry is useful as context only.
    conditional = _number(row.get("conditional_price_uah"))
    if (not imported and not options and row.get("discount_terms")
            and conditional and conditional < full[0]):
        options.append(dict(program="", label=str(row["discount_terms"]),
                            price_uah=_public(conditional), applicable=False, until=None,
                            reason="Для автоматического расчёта нужен подтверждённый срок."))
    chosen = best[0] if best else full
    product, duty, vat, price = chosen
    result.update(regular_total_uah=_public(full[3]), product_uah=_public(product),
                  discount_uah=_public(full[0] - product), discount_options=options,
                  discount_label=best[1]["label"] if best else None, benefit_uah=_public(full[3] - price),
                  duty_uah=_public(duty), vat_uah=_public(vat), customs_uah=_public(duty + vat),
                  price_uah=_public(price), price_estimated=needs_rate)
    return result, ""


def _quality(row):
    # Use the existing severity limits; absence of measurements is not a defect.
    issue = row.get("signal_issue") is True or (
        row.get("warning_type") == "confirmed" and not row.get("context_warning"))
    score = _number(row.get("score", row.get("overall")), maximum=10)
    limit = _number(row.get("score_cap"), maximum=10)
    if issue:
        limit = min(limit if limit is not None else _D(10),
                    _D(3) if row.get("signal_severity") == "critical" else _D(5))
    if limit is not None and score is not None:
        score = min(score, limit)
    return issue, _public(score)


def _finish(row, settings, reason):
    issue, rank = _quality(row)
    problems = []
    if row["seller_blocked"]:
        problems.append("Продавец в чёрном списке.")
    if reason:
        problems.append(reason)
    if row.get("conflict") or row.get("conflict_fields"):
        problems.append("Характеристики предложения противоречат друг другу.")
    if row.get("catalog_status") == "before_2024":
        problems.append("Модель выпущена до 2024 года.")
    if row.get("available") is False or row.get("listing_active") is False:
        problems.append("Нет в продаже.")
    elif row.get("available") is not True:
        problems.append("Наличие не подтверждено.")
    eligible = not problems and row["price_uah"] is not None
    warnings = list(problems)
    if (row.get("channel") == "import" and row.get("price_estimated")
            and row.get("taxes_included") is False and row.get("personal_shipment") is None):
        warnings.append("Расчёт для личной посылки. Уточните способ ввоза и сумму счёта.")
    if issue:
        warnings.insert(0, "Подтверждена проблема со связью.")
    elif _number(row.get("network_score"), maximum=10) is None:
        warnings.append("Нет подтверждённых замеров связи.")
    if not row.get("region"):
        warnings.append("Версия телефона не подтверждена.")
    if row.get("full_ru") is False:
        warnings.append("Нет полного русского интерфейса.")
    if row.get("wallet_ua") is False:
        warnings.append("Оплата через Google Wallet не работает.")
    if row.get("condition") not in ("new", "used", "refurbished"):
        warnings.append("Уточните состояние.")
    if row.get("exact") is not True:
        warnings.append("Уточните код и память конкретной версии.")
    fully = (eligible and not warnings and row.get("purchase") == "pass"
             and row.get("technical") == "pass" and row.get("scope_match") is True)
    if not fully and not warnings:
        warnings.append("Проверка телефона не завершена.")
    budget = _number(settings.get("budget"))
    row.update(eligible=eligible, price_reason=problems[0] if problems else "",
               warnings=warnings, fully_verified=fully, signal_issue=issue, rank_score=rank,
               total=row["price_uah"] if eligible else None,
               verified_total=row["price_uah"] if eligible and not row["price_estimated"] else None,
               in_budget=eligible and (not budget or _D(str(row["price_uah"])) <= budget))
    if not fully and row.get("purchase") == "pass":
        row["purchase"] = "review"


def enrich(items, settings, rates, now=None):
    """Return one new row per original offer; filtering and grouping follow this step.

    Inputs use aware timestamps. A verified discount provides a program name,
    until (exclusive timestamp or inclusive calendar date), and exactly one of
    price (promotional amount), amount (amount off) or percent (percent off).
    All amount fields on input are in the original offer currency.
    """
    timestamp = datetime.now().astimezone() if now is None else _parse(now)
    if timestamp is None:
        raise ValueError("Укажите время расчёта с часовым поясом.")
    if _KYIV is not None:
        timestamp = timestamp.astimezone(_KYIV)
    settings = settings or {}
    rates = rates or {}
    programs = _keys(settings.get("programs"))
    output = []
    for original in items:
        row = dict(original)
        channel = _channel(row)
        row.update(region=_region(row), channel=channel, orderable=_orderable(row, channel),
                   stale=_expired(row, settings, timestamp), **_seller(row, settings))
        prices, reason = _prices(row, rates, programs, timestamp)
        row.update(prices)
        _finish(row, settings, reason)
        output.append(row)
    return output
