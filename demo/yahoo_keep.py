"""Yahoo answers a throttled request with an empty result, not an error. Nothing that was known
is ever replaced by nothing: these helpers carry it over to the new file."""

from datetime import date

PROFILE = ("industry", "market_cap", "multiples", "y_revenue", "y_debt", "y_ttm", "profile_ok", "profile_date")


def empty(key: str, v) -> bool:
    if key == "analysts":
        return not (v or {}).get("n")
    if key == "next":
        return not (v or {}).get("date")
    if key == "multiples":
        return not any(x is not None for x in (v or {}).values())
    if key == "sector":
        return v in (None, "", "Autre")
    return v in (None, "", [], {}, False)


def keep(new: dict, old: dict, keys=("analysts", "surprises", "next", "spot", "sector", "quarters", "balance") + PROFILE) -> dict:
    for k in keys:
        if k in old and not empty(k, old[k]) and empty(k, new.get(k)):
            new[k] = old[k]
    # The ratings came back without the price target: the one read before stays for two weeks.
    a, b = new.get("analysts") or {}, old.get("analysts") or {}
    if a.get("n") and not (a.get("target") or {}).get("mean") and (b.get("target") or {}).get("mean"):
        since = b.get("target_from") or str(old.get("fetched"))[:10]
        if (date.today() - date.fromisoformat(since)).days <= 14:
            new["analysts"] = {**a, "target": b["target"], "target_from": since}
    return new
