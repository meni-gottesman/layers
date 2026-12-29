"""
The shop's dates and times: the small helpers every date-driven feature
shares (announcement, specials, events), so they all agree on what "today"
means — the shop's local date in Berkeley — and how a time is written.

The site no longer publishes opening hours (Dec 2026): every "hours" link
goes to Layers on Google Maps (Business details › Current hours link), which
the owner keeps current, so the times can never disagree.
"""
import datetime as dt
from zoneinfo import ZoneInfo

SHOP_TZ = ZoneInfo("America/Los_Angeles")


def shop_today():
    """Today's date in Berkeley (the build server may run in UTC)."""
    return dt.datetime.now(SHOP_TZ).date()


def parse_time(s):
    """'09:00' -> minutes after midnight; None when empty or malformed."""
    try:
        h, m = str(s).split(":")
        if len(m) != 2 or not (h.isdigit() and m.isdigit()):
            return None
        h, m = int(h), int(m)
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


def parse_date(s):
    """'2026-11-26' -> date; None when empty or malformed."""
    try:
        return dt.date.fromisoformat(str(s)) if s else None
    except ValueError:
        return None


def in_window(today, starts="", ends=""):
    """True when today is within [starts, ends]; an empty end is open-ended."""
    a, b = parse_date(starts), parse_date(ends)
    return (a is None or a <= today) and (b is None or today <= b)


def t12(t):
    """'09:00' -> '9am', '18:30' -> '6:30pm'."""
    mins = parse_time(t)
    h, m = divmod(mins, 60)
    suf = "am" if h < 12 else "pm"
    h = h % 12 or 12
    return f"{h}{suf}" if m == 0 else f"{h}:{m:02d}{suf}"
