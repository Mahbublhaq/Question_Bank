"""Times are stored in UTC and shown in Bangladesh time (UTC+6, no daylight saving)."""
from datetime import datetime, timedelta, timezone

DHAKA = timezone(timedelta(hours=6))


def as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:          # some databases return naive datetimes
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_dhaka_local(text):
    """'2026-12-01T14:30' (typed in Bangladesh time) -> UTC datetime. Empty -> None."""
    text = (text or "").strip()
    if not text:
        return None
    local = datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=DHAKA)
    return local.astimezone(timezone.utc)


def fmt_dhaka(dt, fmt="%Y-%m-%d %H:%M"):
    dt = as_utc(dt)
    return dt.astimezone(DHAKA).strftime(fmt) if dt else "-"
