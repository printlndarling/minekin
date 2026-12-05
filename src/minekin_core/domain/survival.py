"""The body's condition, named once for every reader of the same reading.

Three questions were answered in three places: the safety tier turned health and food
into an ordering number, the danger summary told the model which hostile was rendered,
and the step after a respawn knew the ground had not been shown safe while the model
did not. Naming the condition here gives both consumers one vocabulary and one set of
thresholds, so the number that orders local actions and the phase the model reads can
never disagree about the same reading.

A phase is a reading, not an instruction. It says what the body is going through; what
to do about it — eat, leave, fight, keep working — remains the deciding layer's
judgement. The facts behind the phase travel with it in `because`, so a condition that
is not the most urgent one is still visible instead of being swallowed by the name.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from minekin_core.domain.danger_catalog import nearest_hostile
from minekin_core.domain.perception import WorldObservationValue

SURVIVAL_DEAD: Final = "dead"
SURVIVAL_IN_DANGER: Final = "in_danger"
SURVIVAL_STARVING: Final = "starving"
SURVIVAL_BADLY_HURT: Final = "badly_hurt"
SURVIVAL_HUNGRY: Final = "hungry"
SURVIVAL_HURT: Final = "hurt"
SURVIVAL_RECOVERING: Final = "recovering"
SURVIVAL_STABLE: Final = "stable"

#: The order the phases win in when several are true at once, most urgent first. The
#: order is about harm that is arriving or will arrive, not about which fact is easiest
#: to act on: death stops the reading, damage or a hostile in reach can hurt now,
#: starvation is already damaging, a half-empty health bar outranks a peckish one, and
#: a recovery note outranks only a body with nothing else to say.
SURVIVAL_PHASES: Final = (
    SURVIVAL_DEAD,
    SURVIVAL_IN_DANGER,
    SURVIVAL_STARVING,
    SURVIVAL_BADLY_HURT,
    SURVIVAL_HUNGRY,
    SURVIVAL_HURT,
    SURVIVAL_RECOVERING,
    SURVIVAL_STABLE,
)

#: The food and health lines the phases are read at. They are the numbers the safety
#: tier already ordered actions by; moving them here keeps the phase and the tier on
#: the same line instead of letting two copies drift apart.
STARVING_FOOD: Final = 2
HUNGRY_FOOD: Final = 6
BADLY_HURT_FRACTION: Final = 0.5
LOW_HEALTH_FRACTION: Final = 0.9

#: The safety tier each phase reads at. `recovering` stays at the ordinary tier because
#: the body itself is whole; the ground being unsafe is what the retreat offer carries,
#: not a change to how urgently the body needs care.
SAFETY_NEED_BY_PHASE: Final[Mapping[str, int]] = MappingProxyType(
    {
        SURVIVAL_DEAD: 9,
        SURVIVAL_IN_DANGER: 7,
        SURVIVAL_STARVING: 7,
        SURVIVAL_BADLY_HURT: 7,
        SURVIVAL_HUNGRY: 3,
        SURVIVAL_HURT: 3,
        SURVIVAL_RECOVERING: 1,
        SURVIVAL_STABLE: 1,
    }
)


def survival_phase(
    reading: WorldObservationValue,
    *,
    recent_damage: bool,
    just_respawned: bool,
) -> str:
    """The most urgent condition this reading and the last step show.

    The two keyword facts are about more than one reading: `recent_damage` is a health
    lower than the previous reading's, and `just_respawned` is a confirmed respawn the
    next confirmed step has not yet cleared. They are required rather than defaulted so
    a caller cannot forget the ground a respawn has not shown safe.
    """

    return _phase(_facts(reading, recent_damage=recent_damage, just_respawned=just_respawned))


def survival_reading(
    reading: WorldObservationValue,
    *,
    recent_damage: bool,
    just_respawned: bool,
) -> dict[str, object]:
    """The phase and every fact behind it, in the shape the model summary carries."""

    facts = _facts(reading, recent_damage=recent_damage, just_respawned=just_respawned)
    return {"phase": _phase(facts), "because": list(facts)}


def _facts(
    reading: WorldObservationValue,
    *,
    recent_damage: bool,
    just_respawned: bool,
) -> tuple[str, ...]:
    """Every condition this reading shows, in a fixed order, whether or not it wins.

    A dead body stops at death: the other facts are about a body that can still act,
    and listing them beside a phase that overrides all of them would invite a reader to
    look for a next step that does not exist.
    """

    state = reading.self_state
    if not state.alive:
        return ("not_alive",)
    facts: list[str] = []
    if recent_damage:
        facts.append("taking_damage")
    if nearest_hostile(reading) is not None:
        facts.append("hostile_nearby")
    if state.food <= STARVING_FOOD:
        facts.append(f"food_at_or_below_{STARVING_FOOD}")
    elif state.food <= HUNGRY_FOOD:
        facts.append(f"food_at_or_below_{HUNGRY_FOOD}")
    max_health = state.max_health or 1.0
    if state.health < max_health * BADLY_HURT_FRACTION:
        facts.append("health_below_half")
    elif state.health < max_health * LOW_HEALTH_FRACTION:
        facts.append("health_below_90_percent")
    if just_respawned:
        facts.append("just_respawned")
    return tuple(facts)


def _phase(facts: tuple[str, ...]) -> str:
    if "not_alive" in facts:
        return SURVIVAL_DEAD
    if "taking_damage" in facts or "hostile_nearby" in facts:
        return SURVIVAL_IN_DANGER
    if f"food_at_or_below_{STARVING_FOOD}" in facts:
        return SURVIVAL_STARVING
    if "health_below_half" in facts:
        return SURVIVAL_BADLY_HURT
    if f"food_at_or_below_{HUNGRY_FOOD}" in facts:
        return SURVIVAL_HUNGRY
    if "health_below_90_percent" in facts:
        return SURVIVAL_HURT
    if "just_respawned" in facts:
        return SURVIVAL_RECOVERING
    return SURVIVAL_STABLE
