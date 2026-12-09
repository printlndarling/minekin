"""Time-of-day names over the client's day clock.

The input is `WorldObservation.day_time` (`ClientWorld.getTimeOfDay()`, 0 to 23999): the
sky's own phase of the day, which `/time set` moves. It is deliberately not `game_tick` (the
world age, `getTime()`): the age keeps counting through a `/time set`, so a band computed
from it named `day` in a world the server had set to night (run `f0dd2397…`, 2026-12-08).
A reading that never reported the day clock gets no band; the age is not a stand-in.

The bands are the vanilla sky's own: full day until 12000, dusk to 13000 (shade is already dark
enough for hostiles to spawn in it), night to 23000, dawn back to day at 24000/0. These are
named bands, not spawn guarantees: spawning is the client's light-level decision, and this
module refuses to guess it from the clock alone. A survival behaviour treats "night" as "the
outdoors is a place where threats may appear unseen", never as "a monster exists now".
"""

from __future__ import annotations

from typing import Final

DAY_CYCLE_TICKS: Final = 24_000
SUNSET_START_TICK: Final = 12_000
NIGHT_START_TICK: Final = 13_000
DAWN_START_TICK: Final = 23_000


def time_of_day(day_time: int | None) -> str | None:
    """The named band this day-clock tick falls in, or None when the sky was never read.

    The day clock is the sky's 0-to-23999 cycle; a value with whole cycles added is taken
    modulo, which is the sky's own wrap rather than a licence to pass a world age.
    """
    if day_time is None:
        return None
    phase = day_time % DAY_CYCLE_TICKS
    if phase < SUNSET_START_TICK:
        return "day"
    if phase < NIGHT_START_TICK:
        return "sunset"
    if phase < DAWN_START_TICK:
        return "night"
    return "sunrise"
