"""Goal-anchored recall reads the ledger's own anchors and never invents a story."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

import pytest

from minekin_core.adapters.sqlite.connection import migrate
from minekin_core.adapters.sqlite.goal_history import (
    MAX_REASON_CHARS,
    RECORD_LIMIT,
    SCAN_LIMIT,
    recall_goal_history,
)
from minekin_core.adapters.sqlite.session_log import SKILL_STEP_RECORDED
from minekin_core.application.ports.event_store import JsonValue, payload_digest
from minekin_core.cli.session import mind_for_run


def _database(tmp_path: Path) -> Path:
    path = tmp_path / "kin.sqlite3"
    with sqlite3.connect(path, isolation_level=None) as connection:
        migrate(connection)
    return path


def _step(
    database: Path,
    *,
    position_hint: int,
    run_id: str = "old-run",
    kin_id: str = "kin-one",
    product_id: str = "minecraft:wooden_pickaxe",
    skill: str = "craft_take_result",
    result: str = "CONFIRMED",
    reason: str = "",
    goal_product_id: str = "",
    goal: str = "",
    corrupt: bool = False,
    source: str = "CORE",
    trust_class: str = "CORE",
    omit_product: bool = False,
    survival_phase: object = None,
    include_survival_phase: bool = False,
) -> None:
    del position_hint
    payload: dict[str, JsonValue] = {
        "skill": skill,
        "result": result,
        "reason": reason,
        "product_id": product_id,
        "goal_product_id": goal_product_id,
        "goal": goal,
    }
    if include_survival_phase:
        payload["survival_phase"] = cast("JsonValue", survival_phase)
    if omit_product:
        # A step written before the product anchor existed has no key at all,
        # not an empty one; the two are different facts on the ledger.
        payload.pop("product_id")
    digest = "0" * 64 if corrupt else payload_digest(payload)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO event(event_id,event_type,schema_version,kin_id,run_id,sequence,"
            "correlation_id,monotonic_ns,observed_at_utc,source,trust_class,"
            "payload_json,payload_hash) "
            "VALUES (?, ?, 1, ?, ?, '1', 'test', 0, "
            "'2026-10-03T00:00:00+00:00', ?, ?, ?, ?)",
            (
                f"event-{abs(hash((run_id, skill, result, reason))) % 10**12}",
                SKILL_STEP_RECORDED,
                kin_id,
                run_id,
                source,
                trust_class,
                json.dumps(payload),
                digest,
            ),
        )


@pytest.mark.parametrize(
    "source,trust_class",
    [
        ("BRIDGE", "CORE"),
        ("CORE", "MODEL_SUGGESTED"),
        ("CORE", "UNTRUSTED_WORLD_CONTENT"),
        ("LAUNCHER", "CORE"),
    ],
)
def test_goal_recall_does_not_turn_other_sources_into_executed_steps(
    tmp_path: Path, source: str, trust_class: str
) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="actual-step")
    _step(database, position_hint=2, run_id="not-a-step", source=source, trust_class=trust_class)
    before = database.read_bytes()
    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")
    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["actual-step"]
    assert packet["skipped_unreadable"] == 1
    assert packet["records_omitted_within_scan"] == 0
    resumed = mind_for_run(
        "kin-one", {"MINEKIN_GOAL_PRODUCT": "minecraft:wooden_pickaxe"}, kin_dir=database.parent
    )
    assert resumed.session_history["goal_history"] == packet
    assert database.read_bytes() == before


def test_recall_returns_anchored_steps_newest_first_with_sources(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-a", skill="break_seen_block", result="CONFIRMED")
    _step(database, position_hint=2, run_id="run-b", result="INTERRUPTED", reason="PLAYER_DEAD")
    _step(database, position_hint=3, run_id="run-c", product_id="minecraft:stick")

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    assert packet["status"] == "found"
    records = cast("list[dict[str, object]]", packet["records"])
    # Newest first: run-b's interruption sits above run-a's break, and the
    # stick's step is not this anchor's business.
    assert [record["run_id"] for record in records] == ["run-b", "run-a"]
    assert records[0]["result"] == "INTERRUPTED"
    assert records[0]["reason"] == "PLAYER_DEAD"
    assert records[0]["source"] == "CORE"
    assert records[0]["trust_class"] == "CORE"
    # The stick's step names another goal, so the query does not return it; the
    # omitted count is for rows that matched but did not fit the packet.
    assert packet["records_omitted_within_scan"] == 0


def test_a_goal_step_carries_the_body_condition_its_decision_read(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-hungry",
        survival_phase="hungry",
        include_survival_phase=True,
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert records[0]["survival_phase"] == "hungry"


def test_a_goal_step_without_a_decision_reading_says_so(tmp_path: Path) -> None:
    """A scripted step or a decision made without a reading writes an empty
    member; that is a recorded fact about the decision, different from an old
    row that predates the member."""

    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-scripted",
        survival_phase="",
        include_survival_phase=True,
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert records[0]["survival_phase"] == ""


def test_a_goal_row_older_than_the_member_stays_readable_with_no_condition(
    tmp_path: Path,
) -> None:
    """Rows written before the field existed have no key at all. The absence is
    carried as null rather than guessed into a phase or counted as damage."""

    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-old")

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    assert packet["status"] == "found"
    records = cast("list[dict[str, object]]", packet["records"])
    assert records[0]["survival_phase"] is None
    assert packet["skipped_unreadable"] == 0


@pytest.mark.parametrize("phase", [7, {"phase": "hungry"}, "x" * 33])
def test_a_malformed_body_condition_skips_the_row_instead_of_guessing(
    tmp_path: Path, phase: object
) -> None:
    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-bad-phase",
        survival_phase=phase,
        include_survival_phase=True,
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    assert packet["status"] == "not_retrieved"
    assert packet["records"] == []
    assert packet["skipped_unreadable"] == 1


def test_the_anchor_scopes_the_goal_not_only_its_final_product(tmp_path: Path) -> None:
    """A run toward the pickaxe spends its steps on logs, planks and the table —
    the goal's episodes are those steps, not only a pickaxe craft that may not
    exist yet. Scoped by the goal the step was taken under, the recall answers
    "what have I tried toward this goal"; steps of other runs answer only for
    their own goals.
    """

    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-toward",
        product_id="minecraft:oak_planks",
        goal_product_id="minecraft:wooden_pickaxe",
    )
    _step(
        database,
        position_hint=2,
        run_id="run-other",
        product_id="minecraft:oak_planks",
        goal_product_id="minecraft:oak_planks",
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-toward"]
    assert records[0]["product_id"] == "minecraft:oak_planks"


def test_a_goal_label_written_before_the_explicit_field_still_matches(tmp_path: Path) -> None:
    """Rows written before the explicit goal field exist could only name their
    goal the way the mind wrote it then (`hold_<product>`); the reader honors
    that label for exactly one product, so the recall is not blind to its own
    near past."""

    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-legacy",
        product_id="minecraft:oak_planks",
        goal="hold_wooden_pickaxe",
    )
    _step(
        database,
        position_hint=2,
        run_id="run-other-goal",
        product_id="minecraft:stick",
        goal="hold_wooden_sword",
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-legacy"]


def test_recall_concludes_not_retrieved_without_an_anchor_or_a_hit(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, product_id="minecraft:stick")

    no_anchor = recall_goal_history(database, kin_id="kin-one", product_id="")
    assert no_anchor["status"] == "no_anchor"
    assert no_anchor["records"] == []

    no_hit = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")
    assert no_hit["status"] == "not_retrieved"
    assert no_hit["records"] == []

    missing = recall_goal_history(
        tmp_path / "absent.sqlite3", kin_id="kin-one", product_id="minecraft:wooden_pickaxe"
    )
    assert missing["status"] == "ledger_missing"


def test_unreadable_rows_are_skipped_and_counted_not_trusted(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-bad", corrupt=True)
    _step(database, position_hint=2, run_id="run-good")

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    assert packet["status"] == "found"
    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-good"]
    assert packet["skipped_unreadable"] == 1


def test_recall_is_scoped_by_kin_and_excludes_the_current_run(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="other-kin", kin_id="kin-two")
    _step(database, position_hint=2, run_id="this-run")
    _step(database, position_hint=3, run_id="old-run")

    packet = recall_goal_history(
        database,
        kin_id="kin-one",
        product_id="minecraft:wooden_pickaxe",
        exclude_run_id="this-run",
    )

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["old-run"]


def test_a_goal_step_is_found_behind_unrelated_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scan bound counts rows for this goal, not every step in the ledger."""

    from minekin_core.adapters.sqlite import goal_history as module

    monkeypatch.setattr(module, "SCAN_LIMIT", 3)
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-goal")
    for index in range(5):
        _step(
            database,
            position_hint=2 + index,
            run_id=f"run-noise-{index}",
            product_id="minecraft:stick",
        )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert packet["status"] == "found"
    assert [record["run_id"] for record in records] == ["run-goal"]


def test_a_payload_that_is_not_json_does_not_fail_the_whole_recall(tmp_path: Path) -> None:
    """The query reads the goal's anchors out of the payload, so it must not
    assume the text is JSON. A row that cannot be parsed names no goal; it is
    outside the candidate set and is not counted as unreadable, because no
    claimed anchor failed to decode."""

    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-good")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO event(event_id,event_type,schema_version,kin_id,run_id,sequence,"
            "correlation_id,monotonic_ns,observed_at_utc,source,trust_class,"
            "payload_json,payload_hash) "
            "VALUES ('event-not-json', ?, 1, 'kin-one', 'run-a', '1', 'test', 0, "
            "'2026-10-03T00:00:00+00:00', 'CORE', 'CORE', '{not json', ?)",
            (SKILL_STEP_RECORDED, "0" * 64),
        )
    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")
    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-good"]
    assert packet["skipped_unreadable"] == 0


def test_the_record_bound_is_stated_and_never_silently_exceeded(tmp_path: Path) -> None:
    database = _database(tmp_path)
    for index in range(RECORD_LIMIT + 3):
        _step(database, position_hint=index, run_id=f"run-{index:02d}")

    packet = recall_goal_history(
        database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe", limit=RECORD_LIMIT
    )

    records = cast("list[dict[str, object]]", packet["records"])
    assert len(records) == RECORD_LIMIT
    assert packet["records_omitted_within_scan"] == 3
    assert packet["scan_limit"] == SCAN_LIMIT


def test_a_legacy_row_without_a_product_anchor_still_matches_its_goal_label(
    tmp_path: Path,
) -> None:
    """The rows this path exists for have no `product_id` key at all.

    A step written before the product field was added cannot carry it. The
    reader used to treat that absence as an unreadable row, so the legacy path
    it documents could never see the very rows it was written for. The label is
    still evidence of the goal the mind wrote, and the record says which fact
    linked it so a later consumer can weigh that differently from a product
    field.
    """

    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-legacy",
        product_id="",
        goal="hold_wooden_pickaxe",
        omit_product=True,
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-legacy"]
    assert records[0]["association"] == "legacy_goal_label"
    assert records[0]["product_id"] == ""
    assert packet["skipped_unreadable"] == 0


def test_a_legacy_label_is_not_borrowed_across_namespaces(tmp_path: Path) -> None:
    """The old label dropped the namespace, so it cannot answer for a modded one.

    `hold_wooden_pickaxe` was written when the mind named vanilla products only.
    Matching it for `modded:wooden_pickaxe` would be a guess about which product
    the old step was about; the recall refuses the guess and says no hit.
    """

    database = _database(tmp_path)
    _step(
        database,
        position_hint=1,
        run_id="run-legacy",
        product_id="",
        goal="hold_wooden_pickaxe",
        omit_product=True,
    )

    vanilla = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")
    modded = recall_goal_history(database, kin_id="kin-one", product_id="modded:wooden_pickaxe")

    assert [record["run_id"] for record in cast("list[dict[str, object]]", vanilla["records"])] == [
        "run-legacy"
    ]
    assert modded["records"] == []
    assert modded["status"] == "not_retrieved"


def test_each_record_says_which_fact_linked_it_to_the_goal(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="made-the-product")
    _step(
        database,
        position_hint=2,
        run_id="taken-under-the-goal",
        product_id="minecraft:oak_planks",
        goal_product_id="minecraft:wooden_pickaxe",
    )

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["association"] for record in records] == ["goal_product", "product"]
    assert [record["run_id"] for record in records] == ["taken-under-the-goal", "made-the-product"]


def test_a_reason_past_the_bound_is_carried_clipped(tmp_path: Path) -> None:
    """A long reason is clipped, not dropped.

    Found live: the first recall scan skipped 45 rows as "unreadable" because
    their free-text reasons exceeded the bound — real history lost to a display
    limit. The bound still holds (the reader caps the text), but the row is
    carried with an ellipsis and its references, so a reader can find the full
    row by position.
    """

    database = _database(tmp_path)
    _step(database, position_hint=1, run_id="run-loud", reason="x" * (MAX_REASON_CHARS + 100))

    packet = recall_goal_history(database, kin_id="kin-one", product_id="minecraft:wooden_pickaxe")

    records = cast("list[dict[str, object]]", packet["records"])
    assert [record["run_id"] for record in records] == ["run-loud"]
    reason = records[0]["reason"]
    assert isinstance(reason, str)
    assert len(reason) == MAX_REASON_CHARS
    assert reason.endswith("…")
    assert packet["skipped_unreadable"] == 0
