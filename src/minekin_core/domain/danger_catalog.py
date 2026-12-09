"""The transitional curated roster of hostile types — the LOCAL backstop's knowledge.

A small table, not a claim about every hostile in the game — the same boundary the food
catalog keeps: names come from the client's own report (`EntityCandidate.entity_type` on a
visible, in-sight entity), never from a hidden entity list, and an entity this table does
not name is simply not treated as a threat, never guessed into or out of one. The roster
grows one data row at a time; no code below it names an entity type.

What this table is NOT: the gate on what may be done about a rendered entity. Recognition
is generic (`domain.visible_entities`: every rendered body with its type, distance and
line of sight), the generic behaviors take any named target, and what an entity MEANS for
this moment — hit it, leave it, keep working — is the deciding layer's judgement (the
model's when one is configured). This roster only teaches the no-model reflex which
rendered bodies to flinch from; it narrows nothing the model is shown or may choose.

The range is the melee reach a hostile closes in a few seconds, measured against the run
that motivated the table: run-89 (2026-10-05), where a night slime slew the Kin nine times
before it had any response at all. A threat beyond the range is a fact for the summary,
not a reason to stop working.
"""

from __future__ import annotations

import math
from typing import Final

from minekin_core.domain.perception import EntityCandidate, WorldObservationValue
from minekin_core.domain.visible_entities import nearest_visible, rendered_entities

#: Entity types (the game's own namespaced ids) whose visible presence near the Kin stops
#: stand-still work. Curated, version-agnostic at the id level: an id no world uses is
#: simply never matched.
HOSTILE_ENTITY_TYPES: Final = frozenset(
    {
        "minecraft:slime",
        "minecraft:magma_cube",
        "minecraft:zombie",
        "minecraft:husk",
        "minecraft:drowned",
        "minecraft:zombified_piglin",
        "minecraft:skeleton",
        "minecraft:stray",
        "minecraft:creeper",
        "minecraft:spider",
        "minecraft:cave_spider",
        "minecraft:witch",
        "minecraft:enderman",
        "minecraft:silverfish",
        "minecraft:phantom",
        "minecraft:pillager",
        "minecraft:vindicator",
        "minecraft:ravager",
        "minecraft:blaze",
        "minecraft:ghast",
    }
)

#: Horizontal reach, in blocks, for a visible hostile to count as a threat to the body.
THREAT_RANGE_BLOCKS: Final = 8.0

#: How far a swing can land, in blocks: the survival attack range a player's arm has. A
#: hostile inside the threat range but outside this one is a reason to move, not to swing.
ATTACK_REACH_BLOCKS: Final = 3.0


def nearest_hostile(reading: WorldObservationValue) -> tuple[EntityCandidate, float] | None:
    """The nearest visible, in-sight hostile within range: the reported entity and its
    horizontal distance.

    The generic scan (`domain.visible_entities`) with this table's roster as the kinds
    filter — one reader of the rendered list, and the roster is this catalog's whole
    contribution. None when no such entity is visible; the entity travels with the answer
    because a retreat needs its reported offset.
    """

    return nearest_visible(
        reading,
        kinds=HOSTILE_ENTITY_TYPES,
        within=THREAT_RANGE_BLOCKS,
    )


def attackable_hostile(reading: WorldObservationValue) -> tuple[EntityCandidate, float] | None:
    """The nearest visible hostile a swing could land on, for the LOCAL backstop.

    The same scan as `nearest_hostile`, narrowed to attack reach. The model's fight offer
    does NOT come from here — it is generic (`nearest_visible` over any body), because what
    may be hit is the model's judgement; this name exists so the no-model reflex does not
    punch a passing pig.
    """

    return nearest_visible(
        reading,
        kinds=HOSTILE_ENTITY_TYPES,
        within=ATTACK_REACH_BLOCKS,
    )


#: The one reading-level reason a wait or a step names when the body died. The same
#: word the step's outcome uses, so the caller sees one name in both places.
DANGER_BODY_DEAD: Final = "PLAYER_DEAD"

#: A health lower than the earlier reading's: damage arrived that the earlier reading
#: did not carry.
DAMAGE_TAKEN: Final = "DAMAGE_TAKEN"

#: A hostile inside swing reach that the earlier reading did not have. The identifier
#: is the client's own, so the same body moving nearer is still the same body.
HOSTILE_CLOSED_IN: Final = "HOSTILE_CLOSED_IN"


def _attackable_hostile_ids(reading: WorldObservationValue) -> frozenset[str]:
    """The rendered hostiles a swing could reach, by the client's own identifiers."""

    return frozenset(
        entity.observation_id
        for entity in rendered_entities(reading)
        if entity.entity_type in HOSTILE_ENTITY_TYPES
        and entity.line_of_sight
        and math.hypot(entity.relative_x, entity.relative_z) <= ATTACK_REACH_BLOCKS
    )


def hostiles_closed_in(
    decided_on: WorldObservationValue | None,
    latest: WorldObservationValue | None,
) -> frozenset[str]:
    """The hostiles a swing could reach that the earlier reading did not have, by id.

    Split out of `danger_reason` because one caller needs this fact on its own: the
    answer window tolerates the bodies it has already let pass, so it needs the
    identifiers rather than a yes or no, and a newer reading names only one reason, so
    damage and a closing body arriving together would otherwise hide the body. A
    generation change is the loop's own invalidation, not this fact.
    """

    if decided_on is None or latest is None:
        return frozenset()
    if latest.generation != decided_on.generation:
        return frozenset()
    return _attackable_hostile_ids(latest) - _attackable_hostile_ids(decided_on)


def hostile_closed_in(
    decided_on: WorldObservationValue | None,
    latest: WorldObservationValue | None,
) -> bool:
    """Whether a hostile a swing could reach was not on the earlier reading."""

    return bool(hostiles_closed_in(decided_on, latest))


def danger_reason(
    decided_on: WorldObservationValue | None,
    latest: WorldObservationValue | None,
) -> str:
    """Which danger a newer reading shows that the earlier one did not, or the empty string.

    The reading-level facts, in one place because two different waits ask about them:
    the model wait hands the yes/no to a provider, and a step in flight files the word.
    A death is `DANGER_BODY_DEAD`; a health lower than the earlier reading's is
    `DAMAGE_TAKEN`; a hostile inside swing reach that was not there is
    `HOSTILE_CLOSED_IN`. A hostile already on the earlier reading is the deciding
    layer's choice, not a reason to cut a wait, and a generation change is the loop's
    own invalidation rather than danger. A dead earlier reading answers nothing: the
    only step a dead body can take is respawn, and no newer hit makes that less true.
    """

    if decided_on is None or latest is None:
        return ""
    if latest.generation != decided_on.generation:
        return ""
    if not decided_on.self_state.alive:
        return ""
    if not latest.self_state.alive:
        return DANGER_BODY_DEAD
    if latest.self_state.health < decided_on.self_state.health:
        return DAMAGE_TAKEN
    if hostile_closed_in(decided_on, latest):
        return HOSTILE_CLOSED_IN
    return ""


def danger_since(
    decided_on: WorldObservationValue | None,
    latest: WorldObservationValue | None,
) -> bool:
    """Whether a newer reading shows danger the earlier one did not.

    The watch the loop hands the provider while the model answers: the body is dead
    now, the health fell, or a hostile came inside swing reach. The names and the
    boundaries live in `danger_reason`; this is the yes/no the provider is given.
    """

    return danger_reason(decided_on, latest) != ""
