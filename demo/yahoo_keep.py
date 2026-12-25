"""Yahoo answers a throttled request with an empty result, not an error. Nothing that was known
is ever replaced by nothing: these helpers carry it over to the new file."""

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
    return new
