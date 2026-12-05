"""Beliefs about one account, read back from the ledger that recorded them.

Slice C's consumer half: when a known account speaks again, the request carries what
the Kin concluded about that account in earlier sessions, with the line each
conclusion was drawn from and when it was recorded. The reader is deterministic and
exact on the account key, like the sibling retrievers: it never merges two accounts
by display name, never rewrites a superseded row, and reports what its window left
out instead of silently truncating.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

import pytest

from minekin_core.adapters.sqlite.belief_history import (
    MAX_STATEMENT_CARRY_CHARS,
    RECORD_LIMIT,
    read_actor_beliefs,
)
from minekin_core.adapters.sqlite.connection import migrate
from minekin_core.adapters.sqlite.session_log import BELIEF_RECORDED
from minekin_core.application.ports.event_store import JsonValue, payload_digest


def _database(tmp_path: Path) -> Path:
    path = tmp_path / "kin.sqlite3"
    with sqlite3.connect(path, isolation_level=None) as connection:
        migrate(connection)
    return path


def _event(
    database: Path,
    *,
    event_id: str | None = None,
    kin_id: str = "kin-one",
    run_id: str = "run-a",
    payload: dict[str, JsonValue] | None = None,
    trust_class: str = "MODEL_SUGGESTED",
    source: str = "CORE",
    corrupt: bool = False,
) -> str:
    default: dict[str, JsonValue] = {
        "subject": "key-1",
        "statement": "Alex keeps their word",
        "evidence_ref": "event-line-1",
        "observation_ref": "tick=650;generation=3",
        "supersedes_ref": "",
    }
    body: dict[str, JsonValue] = payload if payload is not None else default
    digest = "0" * 64 if corrupt else payload_digest(body)
    identifier = (
        event_id
        if event_id is not None
        else f"event-{abs(hash((run_id, json.dumps(body, sort_keys=True)))) % 10**12}"
    )
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO event(event_id,event_type,schema_version,kin_id,run_id,sequence,"
            "correlation_id,monotonic_ns,observed_at_utc,source,trust_class,"
            "payload_json,payload_hash) "
            "VALUES (?, ?, 1, ?, ?, '1', 'test', 0, "
            "'2026-12-06T00:00:00+00:00', ?, ?, ?, ?)",
            (
                identifier,
                BELIEF_RECORDED,
                kin_id,
                run_id,
                source,
                trust_class,
                json.dumps(body),
                digest,
            ),
        )
    return identifier


def _record(packet: dict[str, object]) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", packet["records"])


def test_a_belief_reads_back_with_its_line_and_the_time_it_was_recorded(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    event_id = _event(database)

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert packet["retriever_version"] == "beliefs-v1"
    assert packet["status"] == "found"
    assert packet["freshness"] == "historical"
    assert packet["reading_rule"] == "kin_conclusion_not_world_fact"
    assert packet["anchor"] == {"kind": "actor_key", "value": "key-1"}
    assert _record(packet) == [
        {
            "event_id": event_id,
            "event_position": 1,
            "run_id": "run-a",
            "observed_at_utc": "2026-12-06T00:00:00+00:00",
            "source": "CORE",
            "trust_class": "MODEL_SUGGESTED",
            "subject": "key-1",
            "statement": "Alex keeps their word",
            "evidence_ref": "event-line-1",
            "observation_ref": "tick=650;generation=3",
        }
    ]


def test_only_the_named_account_is_read_even_when_a_display_name_matches(
    tmp_path: Path,
) -> None:
    """The key is the identity: two accounts that both call themselves Alex are two
    memories, and asking about one must never borrow the other's conclusion."""

    database = _database(tmp_path)
    _event(
        database,
        payload={
            "subject": "key-1",
            "statement": "the first Alex keeps their word",
            "evidence_ref": "event-line-1",
            "observation_ref": "tick=1;generation=1",
            "supersedes_ref": "",
        },
    )
    _event(
        database,
        payload={
            "subject": "key-2",
            "statement": "the second Alex does not",
            "evidence_ref": "event-line-2",
            "observation_ref": "tick=2;generation=1",
            "supersedes_ref": "",
        },
    )

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert [record["statement"] for record in _record(packet)] == [
        "the first Alex keeps their word"
    ]


def test_another_accounts_revision_cannot_hide_this_accounts_belief(
    tmp_path: Path,
) -> None:
    """Supersession is read only inside the queried account's own rows. A row about
    Bo that names Alex's belief id is not Alex's revision, and must not make Alex's
    belief disappear from Alex's packet."""

    database = _database(tmp_path)
    alex = _event(database)
    _event(
        database,
        payload={
            "subject": "key-2",
            "statement": "Bo never listens",
            "evidence_ref": "event-line-3",
            "observation_ref": "tick=3;generation=1",
            "supersedes_ref": alex,
        },
    )

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert [record["event_id"] for record in _record(packet)] == [alex]


def test_a_revision_reads_as_the_new_belief_and_the_old_row_stays(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    old = _event(database, event_id="event-belief-old")
    new = _event(
        database,
        event_id="event-belief-new",
        run_id="run-b",
        payload={
            "subject": "key-1",
            "statement": "Alex keeps their word unless it costs them",
            "evidence_ref": "event-line-2",
            "observation_ref": "tick=700;generation=4",
            "supersedes_ref": old,
        },
    )
    before = database.read_bytes()

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert [record["event_id"] for record in _record(packet)] == [new]
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
        stored = connection.execute("SELECT COUNT(*) FROM event").fetchone()
    assert stored == (2,)


@pytest.mark.parametrize(
    "source,trust_class",
    [
        ("BRIDGE", "MODEL_SUGGESTED"),
        ("OPERATOR_CLI", "OPERATOR"),
        ("CORE", "PLAYER_CHAT"),
        ("CORE", "UNTRUSTED_WORLD_CONTENT"),
    ],
)
def test_belief_recall_requires_the_judging_writer_without_upgrading_model_text(
    tmp_path: Path, source: str, trust_class: str
) -> None:
    database = _database(tmp_path)
    _event(database, run_id="accepted-model", trust_class="MODEL_SUGGESTED")
    _event(database, run_id="core-conclusion", trust_class="CORE")
    _event(database, run_id="not-accepted", source=source, trust_class=trust_class)

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert [(record["run_id"], record["trust_class"]) for record in _record(packet)] == [
        ("core-conclusion", "CORE"),
        ("accepted-model", "MODEL_SUGGESTED"),
    ]
    assert packet["skipped_unreadable"] == 1


def test_a_row_that_does_not_survive_its_own_digest_is_skipped(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _event(database, corrupt=True)

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert packet["status"] == "not_retrieved"
    assert packet["skipped_unreadable"] == 1


def test_a_long_conclusion_is_carried_clipped_and_a_long_reference_is_skipped(
    tmp_path: Path,
) -> None:
    """Free text is clipped rather than dropped: a long belief is still a belief.
    A reference is exact or nothing, so an overlong one is skipped like a malformed
    row — a clipped identifier would point at no row at all."""

    database = _database(tmp_path)
    _event(
        database,
        payload={
            "subject": "key-1",
            "statement": "s" * (MAX_STATEMENT_CARRY_CHARS + 20),
            "evidence_ref": "event-line-1",
            "observation_ref": "tick=650;generation=3",
            "supersedes_ref": "",
        },
    )
    _event(
        database,
        payload={
            "subject": "key-1",
            "statement": "fine",
            "evidence_ref": "e" * 129,
            "observation_ref": "tick=650;generation=3",
            "supersedes_ref": "",
        },
    )

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    records = _record(packet)
    assert len(records) == 1
    assert cast("str", records[0]["statement"]).endswith("…")
    assert records[0]["evidence_ref"] == "event-line-1"
    assert packet["skipped_unreadable"] == 1


def test_the_record_bound_is_reported_rather_than_silently_truncating(tmp_path: Path) -> None:
    database = _database(tmp_path)
    for index in range(RECORD_LIMIT + 3):
        _event(
            database,
            event_id=f"event-belief-{index}",
            payload={
                "subject": "key-1",
                "statement": f"belief {index}",
                "evidence_ref": "event-line-1",
                "observation_ref": "tick=650;generation=3",
                "supersedes_ref": "",
            },
        )

    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="key-1")

    assert len(_record(packet)) == RECORD_LIMIT
    assert packet["records_omitted_within_scan"] == 3
    assert _record(packet)[0]["statement"] == f"belief {RECORD_LIMIT + 2}"


def test_no_account_key_and_a_missing_ledger_are_named(tmp_path: Path) -> None:
    missing = tmp_path / "absent.sqlite3"
    assert read_actor_beliefs(missing, kin_id="kin-one", sender_id="key-1")["status"] == (
        "ledger_missing"
    )
    database = _database(tmp_path)
    packet = read_actor_beliefs(database, kin_id="kin-one", sender_id="")
    assert packet["status"] == "no_anchor"
    assert _record(packet) == []
