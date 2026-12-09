"""The observation schema must have nowhere for server truth to live.

A filter can only be bypassed by a field it forgets to check, so these tests
assert the *shape* of the messages rather than the behaviour of any function.
"""

from __future__ import annotations

import json
from pathlib import Path

from minekin_core.generated.minekin.v1 import control_pb2, observation_pb2

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CANARY = REPOSITORY_ROOT / "tests" / "oracle" / "canary.json"
PRODUCT_PACKAGE = REPOSITORY_ROOT / "src" / "minekin_core"
PRODUCT_INPUT = REPOSITORY_ROOT / "tests" / "fixtures" / "runtime-input"

OBSERVATION_MESSAGES = (
    observation_pb2.SelfState,
    observation_pb2.InventoryStack,
    observation_pb2.InventorySummary,
    observation_pb2.VisibleEntity,
    observation_pb2.InitialObservation,
    # The recurring read added for S2 is the same surface as the first snapshot, so
    # it is covered by the same shape guard rather than left for a function to check.
    observation_pb2.AimTarget,
    control_pb2.BlockTarget,
    observation_pb2.MiningProgress,
    observation_pb2.GuiScreen,
    observation_pb2.WorldObservation,
    # One heard chat line: a thing a player at the keyboard reads off the chat HUD,
    # with the sender the client attributes it to — same side of the boundary as
    # the rest of this surface, under the same guard.
    observation_pb2.PlayerChatMessage,
    # The client's own damage record: what its damage-tilt machinery already reads
    # — who was shown as having hurt this body, or the honest damage kind.
    observation_pb2.HurtSource,
)

# Concepts a player cannot read off the screen. A field whose name mentions one
# of these is a boundary regression whether or not anything writes to it yet.
FORBIDDEN_FIELD_MARKERS = (
    "seed",
    "container",
    "chest",
    "shulker",
    "server",
    "save",
    "chunk",
    "ore",
    "block_state",
    "blockstate",
    "absolute",
    "world_pos",
    "other_player",
)

REVIEWED_OBSERVATION_FIELDS = {
    "generation",
    "game_tick",
    "self",
    "inventory",
    "visible_entities",
    "authoritative",
    "session_identity",
}

REVIEWED_ENTITY_FIELDS = {
    "observation_id",
    "entity_type",
    "relative_x",
    "relative_y",
    "relative_z",
    "line_of_sight",
    # Reviewed for S2: a dropped item renders as itself, so what it is and how many
    # lie on the same side of the line as `entity_type`. Only the Bridge's item
    # branch fills them, and an entity's own inventory stays unread.
    "item_id",
    "item_count",
}

REVIEWED_WORLD_OBSERVATION_FIELDS = {
    "generation",
    "game_tick",
    "self",
    "aim",
    "inventory",
    "visible_entities",
    "mining",
    "gui",
    # Reviewed for chat: the drained player lines (what the client heard a player
    # say — a thing a player reads off the chat HUD) and the count the drain could
    # not carry. The count is a fact about the channel, not the world, and it is
    # the surface's way of stating an omission instead of implying one.
    "chat",
    "chat_omitted",
    # Reviewed for the hurt reading: the client's own last-damage record, present
    # only when fresh. It is a reading the client's own tilt machinery uses, not a
    # server truth, and the attacker inside it is a candidate — never a verdict.
    "hurt",
    # Reviewed for the day clock: the sky's own phase (`getTimeOfDay()`), separate
    # from the world age in `game_tick` because `/time set` moves one and not the
    # other. It is the only input to the model summary's `time_of_day` band.
    "day_time",
}

REVIEWED_HURT_FIELDS = {
    "attacker_observation_id",
    "attacker_type",
    "source_type",
}

REVIEWED_CHAT_FIELDS = {
    "game_tick",
    "sender",
    "text",
    # The account key the client attributed the line to: the memory contract's
    # stable anchor (names change and repeat; nothing may merge people by name).
    # A token the far side reported and nothing more — validated into no
    # identity here, bounded, and empty when no profile was reported.
    "sender_id",
}


def canary_value() -> str:
    document = json.loads(CANARY.read_bytes())
    value = document["canary"]
    assert isinstance(value, str) and value
    return value


def test_the_first_snapshot_has_exactly_the_reviewed_fields() -> None:
    descriptor = observation_pb2.InitialObservation.DESCRIPTOR

    assert {field.name for field in descriptor.fields} == REVIEWED_OBSERVATION_FIELDS


def test_a_visible_entity_has_exactly_the_reviewed_fields() -> None:
    descriptor = observation_pb2.VisibleEntity.DESCRIPTOR

    assert {field.name for field in descriptor.fields} == REVIEWED_ENTITY_FIELDS


def test_the_recurring_observation_has_exactly_the_reviewed_fields() -> None:
    descriptor = observation_pb2.WorldObservation.DESCRIPTOR

    assert {field.name for field in descriptor.fields} == (REVIEWED_WORLD_OBSERVATION_FIELDS)


def test_a_chat_line_has_exactly_the_reviewed_fields() -> None:
    descriptor = observation_pb2.PlayerChatMessage.DESCRIPTOR

    assert {field.name for field in descriptor.fields} == REVIEWED_CHAT_FIELDS


def test_a_hurt_reading_has_exactly_the_reviewed_fields() -> None:
    descriptor = observation_pb2.HurtSource.DESCRIPTOR

    assert {field.name for field in descriptor.fields} == REVIEWED_HURT_FIELDS


def test_no_observation_field_names_a_concept_a_player_cannot_see() -> None:
    offenders = [
        f"{message.DESCRIPTOR.name}.{field.name}"
        for message in OBSERVATION_MESSAGES
        for field in message.DESCRIPTOR.fields
        if any(marker in field.name for marker in FORBIDDEN_FIELD_MARKERS)
    ]

    assert offenders == []


def test_entity_positions_are_only_ever_relative() -> None:
    """A world coordinate would locate every entity against server truth."""

    names = {field.name for field in observation_pb2.VisibleEntity.DESCRIPTOR.fields}

    assert {name for name in names if name.endswith(("_x", "_y", "_z"))} == {
        "relative_x",
        "relative_y",
        "relative_z",
    }


def test_the_oracle_canary_is_absent_from_product_source() -> None:
    canary = canary_value()

    leaks = [
        path.relative_to(REPOSITORY_ROOT).as_posix()
        for path in PRODUCT_PACKAGE.rglob("*")
        if path.is_file()
        and not path.name.endswith(".pyc")
        and canary in path.read_text(encoding="utf-8", errors="replace")
    ]

    assert leaks == []


def test_the_oracle_canary_is_absent_from_product_input() -> None:
    """Runtime inputs are product input; the oracle is not one of them."""

    canary = canary_value()

    leaks = [
        path.relative_to(REPOSITORY_ROOT).as_posix()
        for path in PRODUCT_INPUT.rglob("*")
        if path.is_file() and canary in path.read_text(encoding="utf-8", errors="replace")
    ]

    assert leaks == []
