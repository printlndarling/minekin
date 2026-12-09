"""The day-cycle bands the mind and its answerer share.

The input is the client's day clock (`ClientWorld.getTimeOfDay()`, 0 to 23999),
never the world age (`getTime()`): `/time set` moves the sky without moving the
age, so a band computed from the age can name `day` in a world the server set
to night.
"""

import pytest

from minekin_core.domain.daylight import time_of_day


@pytest.mark.parametrize(
    ("tick", "band"),
    [
        (0, "day"),
        (1_000, "day"),
        (11_999, "day"),
        (12_000, "sunset"),
        (12_999, "sunset"),
        (13_000, "night"),
        (15_000, "night"),
        (22_999, "night"),
        (23_000, "sunrise"),
        (23_999, "sunrise"),
        (24_000, "day"),
    ],
)
def test_the_bands_meet_at_their_vanilla_ticks(tick: int, band: str) -> None:
    assert time_of_day(tick) == band


def test_a_day_clock_with_whole_days_added_reads_by_the_skys_own_wrap() -> None:
    """The client's day clock is 0 to 23999; a caller that adds a whole cycle names the same
    phase, and the band is the same band. This is the sky's wrap, not a licence to pass a
    world age instead of the day clock."""
    assert time_of_day(2 * 24_000 + 15_000) == "night"
    assert time_of_day(24_000 + 15_000) == time_of_day(15_000)


def test_a_reading_that_never_happened_has_no_band() -> None:
    assert time_of_day(None) is None
