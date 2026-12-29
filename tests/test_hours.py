"""The shop's dates and times (tools/hours.py), and that no opening hours are published."""
import datetime as dt

import hours
from conftest import ROOT



def test_no_opening_hours_anywhere():
    """The site lists no opening hours (Dec 2026): every hours link goes to
    Google Maps, so the times can never disagree with Google. The hours
    file, its CMS screen and the weekly-hours helpers are gone."""
    import content as C
    import render
    assert "hours" not in C.SCHEMAS and "hours" not in C.WHERE and "hours" not in render.CMS_FILES
    assert not (ROOT / "content" / "hours.json").exists()
    for gone in ("line", "groups", "meta", "jsonld", "table_rows", "upcoming_special", "special_rows"):
        assert not hasattr(hours, gone), gone
    assert C.SCHEMAS["site"]["business"].fields["hours_url"].required


def test_t12():
    assert hours.t12("09:00") == "9am"
    assert hours.t12("12:00") == "12pm"
    assert hours.t12("00:30") == "12:30am"
    assert hours.t12("18:30") == "6:30pm"


def test_parse_time_and_date():
    assert hours.parse_time("09:05") == 545
    for bad in ("9am", "24:00", "12:60", "", None, "9:5"):
        assert hours.parse_time(bad) is None, bad
    assert hours.parse_date("2026-11-26") == dt.date(2026, 11, 26)
    assert hours.parse_date("2026-02-30") is None
    assert hours.parse_date("") is None


def test_date_window_is_inclusive_and_open_ended():
    d = dt.date(2026, 11, 1)
    assert hours.in_window(d, "", "")
    assert hours.in_window(d, "2026-11-01", "2026-11-01")
    assert hours.in_window(d, "2026-10-01", "")
    assert hours.in_window(d, "", "2026-12-01")
    assert not hours.in_window(d, "2026-11-02", "")
    assert not hours.in_window(d, "", "2026-10-31")
