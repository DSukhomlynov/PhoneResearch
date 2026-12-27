"""Complete existing observations when their first same-day FX quote arrives."""

from . import pricing


def fill_rates(history, rows, fx):
    """Fill only the missing comparison price of the same checked offer.

    Rows have already been enriched with fx. A rate update is not a price
    observation. Keep the exact check time, original amount and all other data.
    """
    day = pricing._date((fx or {}).get("date"))
    if day is None:
        return list(history)

    candidates = {}
    for row in rows:
        if (not row.get("id") or row.get("eligible") is not True
                or row.get("price_estimated") is not True
                or row.get("rate_date") != day.isoformat()
                or not pricing._number(row.get("price_uah"))):
            continue
        checked = pricing._parse(row.get("checked_at"))
        if not checked or checked.astimezone(pricing._KYIV).date() != day:
            continue
        candidates[row["id"]] = (checked, row)

    # Older rows may share the same ID, date or even price. Compare the
    # observation instant across offsets and guard against a changed SKU.
    fields = ("amount", "currency", "channel", "seller_key", "platform", "seller",
              "version_id", "ram_gb", "storage_gb", "color", "condition")
    result = []
    for point in history:
        candidate = candidates.get(point.get("id"))
        if (candidate and point.get("price_uah") is None
                and point.get("available") is True and not point.get("stale")):
            checked, row = candidate
            if (pricing._parse(point.get("time")) == checked
                    and all(point.get(k) == row.get(k) for k in fields)):
                point = dict(point, price_uah=row["price_uah"])
        result.append(point)
    return result
