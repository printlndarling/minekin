"""Everything the Kin currently concludes about everyone, read back for a panel.

The per-account reader answers one question a request asks: what do I think of
this speaker. The Dashboard asks the other one: what do I think of anyone. It is
the same ledger and the same rules, with one difference that matters — the
window is shared by every account, so a revision may only hide a row about the
same account it revises, and the bound must report what it left out rather than
let one busy account crowd the rest out unseen.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from minekin_core.adapters.sqlite.belief_history import RECORD_LIMIT, read_recent_beliefs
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
    event_id: str,
    kin_id: str = "kin-one",
    run_id: str = "run-a",
    subject: str = "key-1",
    statement: str = "Alex keeps their word",
    evidence_ref: str = "event-line-1",
    supersedes_ref: str = "",
    trust_class: str = "MODEL_SUGGESTED",
    source: str = "CORE",
) -> str:
    body: dict[str, JsonValue] = {
        "subject": subject,
        "statement": statement,
        "evidence_ref": evidence_ref,
        "observation_ref": "tick=650;generation=3",
        "supersedes_ref": supersedes_ref,
    }
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO event(event_id,event_type,schema_version,kin_id,run_id,sequence,"
            "correlation_id,monotonic_ns,observed_at_utc,source,trust_class,"
            "payload_json,payload_hash) "
            "VALUES (?, ?, 1, ?, ?, '1', 'test', 0, "
            "'2026-12-06T00:00:00+00:00', ?, ?, ?, ?)",
            (
                event_id,
                BELIEF_RECORDED,
                kin_id,
                run_id,
                source,
                trust_class,
                json.dumps(body),
                payload_digest(body),
            ),
        )
    return event_id


def _records(packet: dict[str, object]) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", packet["records"])


def test_the_overview_carries_every_accounts_belief_newest_first(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _event(database, event_id="event-alex", subject="key-1", statement="Alex keeps their word")
    _event(database, event_id="event-bo", subject="key-2", statement="Bo trades fairly")

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert packet["retriever_version"] == "beliefs-overview-v1"
    assert packet["status"] == "found"
    assert packet["freshness"] == "historical"
    assert packet["reading_rule"] == "kin_conclusion_not_world_fact"
    assert [(record["subject"], record["statement"]) for record in _records(packet)] == [
        ("key-2", "Bo trades fairly"),
        ("key-1", "Alex keeps their word"),
    ]


def test_a_revision_replaces_the_same_accounts_row_and_the_old_row_stays(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    _event(database, event_id="event-old", subject="key-1", statement="Alex keeps their word")
    _event(
        database,
        event_id="event-new",
        subject="key-1",
        statement="Alex keeps their word unless it costs them",
        supersedes_ref="event-old",
    )
    before = database.read_bytes()

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert [record["event_id"] for record in _records(packet)] == ["event-new"]
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM event").fetchone() == (2,)


def test_a_row_about_one_account_cannot_hide_another_accounts_belief(
    tmp_path: Path,
) -> None:
    """The shared window must not become a way to erase someone: only a row about
    the same subject may replace the row it names."""

    database = _database(tmp_path)
    _event(database, event_id="event-alex", subject="key-1", statement="Alex keeps their word")
    _event(
        database,
        event_id="event-bo",
        subject="key-2",
        statement="Bo never listens",
        supersedes_ref="event-alex",
    )

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert [record["event_id"] for record in _records(packet)] == ["event-bo", "event-alex"]


def test_the_overview_reports_what_its_bound_left_out(tmp_path: Path) -> None:
    database = _database(tmp_path)
    for index in range(RECORD_LIMIT + 2):
        _event(database, event_id=f"event-{index}", statement=f"belief {index}")

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert len(_records(packet)) == RECORD_LIMIT
    assert packet["records_omitted_within_scan"] == 2
    assert _records(packet)[0]["statement"] == f"belief {RECORD_LIMIT + 1}"


def test_only_this_kins_rows_are_read(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _event(database, event_id="event-mine", kin_id="kin-one")
    _event(database, event_id="event-theirs", kin_id="kin-two")

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert [record["event_id"] for record in _records(packet)] == ["event-mine"]


def test_a_row_from_another_writer_is_skipped_and_counted(tmp_path: Path) -> None:
    database = _database(tmp_path)
    _event(database, event_id="event-core", trust_class="CORE")
    _event(database, event_id="event-bridge", source="BRIDGE", trust_class="PLAYER_CHAT")

    packet = read_recent_beliefs(database, kin_id="kin-one")

    assert [record["event_id"] for record in _records(packet)] == ["event-core"]
    assert packet["skipped_unreadable"] == 1


def test_an_empty_or_missing_ledger_is_named_rather_than_empty(tmp_path: Path) -> None:
    empty = _database(tmp_path)

    packet = read_recent_beliefs(empty, kin_id="kin-one")
    missing = read_recent_beliefs(tmp_path / "absent.sqlite3", kin_id="kin-one")

    assert packet["status"] == "not_retrieved"
    assert _records(packet) == []
    assert missing["status"] == "ledger_missing"
