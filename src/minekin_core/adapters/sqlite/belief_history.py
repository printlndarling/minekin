"""Beliefs, read deterministically from the ledger that recorded them.

Two callers read this ledger: the request builder, asking about one account that
just spoke, and the Dashboard, asking what the Kin concludes about anyone.

Slice C's person face of `docs/memory-gateway-implementation-plan.md`: when a known
account speaks again, the next request carries what the Kin concluded about that
account, each conclusion linked to the chat line it was drawn from and the time it
was recorded. The writer is the judging site (`domain.belief` plus the session
layer's own event), so this reader never judges; it carries, with references, and
refuses to invent.

The account key is the anchor, exactly as it is for chat history: two people who
share a display name are two memories, a renamed account keeps one memory, and a
line or conclusion that carried no stable key belongs to nobody this reader can be
asked about.

"Current" is derived, never stored as a mutable column: a recorded belief is
current unless a newer valid row for the same account names it in `supersedes_ref`.
The replaced row stays where it was; history is never rewritten to make a list
shorter. The record bound is the first form of forgetting — older conclusions fall
out of the window, and the packet counts what it left out.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from minekin_core.adapters.sqlite.connection import connect_reader
from minekin_core.adapters.sqlite.session_log import BELIEF_RECORDED
from minekin_core.application.ports.event_store import JsonValue, payload_digest
from minekin_core.domain.belief import MAX_BELIEF_SUBJECT_CHARS
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.events import EventSource, TrustClass

#: How many of one account's belief rows one read may scan, and how many records
#: one packet may carry. The query returns only rows that already name this
#: account, so a quiet person's memories are not crowded out by other people's;
#: the bound counts that account's rows, not every belief in the ledger. A request
#: input, not an archive — the accounts say what the bound left out.
SCAN_LIMIT: int = 64
RECORD_LIMIT: int = 8
#: The longest conclusion a record carries forward. The writer already bounds at
#: `belief.MAX_BELIEF_STATEMENT_CHARS`; this is the reader's own ceiling for rows
#: that arrived another way, clipped with an ellipsis rather than dropped.
MAX_STATEMENT_CARRY_CHARS: int = 240
#: A reference is exact or it is nothing, so an overlong one is skipped like a
#: malformed row rather than carried clipped.
MAX_REF_CHARS: int = 128


def read_actor_beliefs(
    database: Path,
    *,
    kin_id: str,
    sender_id: str,
    limit: int = RECORD_LIMIT,
) -> dict[str, object]:
    """One account's current beliefs, newest first, with their citations.

    The current run's own rows are included on purpose: a mind that re-reads its
    request mid-run sees what it concluded three steps ago, and the row's `run_id`
    is what tells it apart from an older session's.
    """

    packet: dict[str, object] = {
        "retriever_version": "beliefs-v1",
        "status": "not_retrieved",
        "freshness": "historical",
        # The reading rule the offer's discipline is written against: a belief is
        # the Kin's own past conclusion, not a fact about the world or a permission.
        "reading_rule": "kin_conclusion_not_world_fact",
        "anchor": {"kind": "actor_key", "value": sender_id},
        "scan_limit": SCAN_LIMIT,
        "record_limit": limit,
        "records_omitted_within_scan": 0,
        "skipped_unreadable": 0,
        "records": [],
    }
    if not sender_id:
        # No key is no anchor: a recall must not be asked for "whoever shares a
        # name with nobody in particular".
        packet["status"] = "no_anchor"
        return packet
    if not database.is_file():
        packet["status"] = "ledger_missing"
        return packet
    try:
        connection = connect_reader(database)
        try:
            rows = connection.execute(
                "SELECT position,event_id,run_id,observed_at_utc,source,trust_class,"
                "substr(payload_json,1,4097) AS payload_json,payload_hash "
                "FROM event WHERE kin_id=? AND event_type=? "
                "AND CASE WHEN json_valid(payload_json) "
                "THEN json_extract(payload_json,'$.subject') END = ? "
                "ORDER BY position DESC LIMIT ?",
                (kin_id, BELIEF_RECORDED, sender_id, SCAN_LIMIT),
            ).fetchall()
        finally:
            connection.close()
    except (sqlite3.Error, MinekinError, OSError):
        packet["status"] = "ledger_unavailable"
        return packet
    recorded: list[tuple[dict[str, object], str]] = []
    replaced: set[str] = set()
    skipped = 0
    mismatched = 0
    for row in rows:
        decoded = _record(row)
        if decoded is None:
            skipped += 1
            continue
        record, supersedes_ref = decoded
        if record["subject"] != sender_id:
            # SQLite reads the first of duplicate JSON keys and the decoder the
            # last; the exact check keeps a crafted payload from being carried as
            # this account's conclusion.
            mismatched += 1
            continue
        recorded.append((record, supersedes_ref))
        if supersedes_ref:
            replaced.add(supersedes_ref)
    records: list[dict[str, object]] = []
    omitted = 0
    for record, _ in recorded:
        if record["event_id"] in replaced:
            continue
        if len(records) >= limit:
            omitted += 1
            continue
        records.append(record)
    packet["records"] = records
    packet["records_omitted_within_scan"] = omitted + mismatched
    packet["skipped_unreadable"] = skipped
    if records:
        packet["status"] = "found"
    return packet


def read_recent_beliefs(
    database: Path,
    *,
    kin_id: str,
    limit: int = RECORD_LIMIT,
) -> dict[str, object]:
    """Every account's current beliefs, newest first, for a view that names them all.

    The per-account reader exists for one request's speakers; this one is for an
    operator asking what the Kin thinks of anyone. The shared window is the
    difference that needs care: a revision may only hide the row it names when
    that row belongs to the same subject, otherwise one account's conclusion
    could erase another's from the list. The records carry the subject so a
    panel can group them without knowing who was asked about.
    """

    packet: dict[str, object] = {
        "retriever_version": "beliefs-overview-v1",
        "status": "not_retrieved",
        "freshness": "historical",
        "reading_rule": "kin_conclusion_not_world_fact",
        "scan_limit": SCAN_LIMIT,
        "record_limit": limit,
        "records_omitted_within_scan": 0,
        "skipped_unreadable": 0,
        "records": [],
    }
    if not database.is_file():
        packet["status"] = "ledger_missing"
        return packet
    try:
        connection = connect_reader(database)
        try:
            rows = connection.execute(
                "SELECT position,event_id,run_id,observed_at_utc,source,trust_class,"
                "substr(payload_json,1,4097) AS payload_json,payload_hash "
                "FROM event WHERE kin_id=? AND event_type=? "
                "ORDER BY position DESC LIMIT ?",
                (kin_id, BELIEF_RECORDED, SCAN_LIMIT),
            ).fetchall()
        finally:
            connection.close()
    except (sqlite3.Error, MinekinError, OSError):
        packet["status"] = "ledger_unavailable"
        return packet
    recorded: list[tuple[dict[str, object], str]] = []
    skipped = 0
    for row in rows:
        decoded = _record(row)
        if decoded is None:
            skipped += 1
            continue
        recorded.append(decoded)
    subject_by_event: dict[str, str] = {}
    for record, _ in recorded:
        event_id = record["event_id"]
        subject = record["subject"]
        if isinstance(event_id, str) and isinstance(subject, str):
            subject_by_event[event_id] = subject
    replaced = {
        supersedes_ref
        for record, supersedes_ref in recorded
        if supersedes_ref and subject_by_event.get(supersedes_ref) == record["subject"]
    }
    records: list[dict[str, object]] = []
    omitted = 0
    for record, _ in recorded:
        if record["event_id"] in replaced:
            continue
        if len(records) >= limit:
            omitted += 1
            continue
        records.append(record)
    packet["records"] = records
    packet["records_omitted_within_scan"] = omitted
    packet["skipped_unreadable"] = skipped
    if records:
        packet["status"] = "found"
    return packet


def _checked_payload(row: sqlite3.Row) -> dict[str, JsonValue] | None:
    """The checks every belief row shares: writer, digest, and a JSON object."""

    # Core is the judging writer. Accepted remote text remains MODEL_SUGGESTED:
    # its digest must not promote player testimony or another writer's row.
    if row["source"] != EventSource.CORE.value or row["trust_class"] not in (
        TrustClass.CORE.value,
        TrustClass.MODEL_SUGGESTED.value,
    ):
        return None
    text = row["payload_json"]
    if not isinstance(text, str) or len(text) > 4096:
        return None
    try:
        value: object = json.loads(text)
        if not isinstance(value, dict):
            return None
        payload = cast("dict[str, JsonValue]", value)
        if payload_digest(payload) != row["payload_hash"]:
            return None
    except (TypeError, ValueError, UnicodeError):
        return None
    return payload


def _record(row: sqlite3.Row) -> tuple[dict[str, object], str] | None:
    """One bounded record and the row it replaces, or None for a row not carried.

    The checks are the ledger's own: bounded payload, digest match, and only the
    fields this packet promises, each held to a length. Free text is clipped with
    an ellipsis rather than rejected — a long conclusion is still a conclusion.
    """

    payload = _checked_payload(row)
    if payload is None:
        return None
    fields: dict[str, str] = {}
    for key in ("subject", "statement", "evidence_ref", "observation_ref", "supersedes_ref"):
        field = payload.get(key, "")
        if not isinstance(field, str):
            return None
        fields[key] = field
    if (
        not fields["subject"]
        or not fields["statement"]
        or not fields["evidence_ref"]
        or len(fields["subject"]) > MAX_BELIEF_SUBJECT_CHARS
    ):
        return None
    carried_statement = (
        fields["statement"]
        if len(fields["statement"]) <= MAX_STATEMENT_CARRY_CHARS
        else fields["statement"][: MAX_STATEMENT_CARRY_CHARS - 1] + "…"
    )
    for key in ("evidence_ref", "observation_ref", "supersedes_ref"):
        if len(fields[key]) > MAX_REF_CHARS:
            return None
    for key in ("event_id", "run_id"):
        reference = row[key]
        if reference is not None and (not isinstance(reference, str) or len(reference) > 128):
            return None
    when = row["observed_at_utc"]
    if not isinstance(when, str) or len(when) > 40:
        return None
    record: dict[str, object] = {
        "event_id": row["event_id"],
        "event_position": row["position"],
        "run_id": row["run_id"],
        "observed_at_utc": row["observed_at_utc"],
        "source": row["source"],
        "trust_class": row["trust_class"],
        "subject": fields["subject"],
        "statement": carried_statement,
        "evidence_ref": fields["evidence_ref"],
        "observation_ref": fields["observation_ref"],
    }
    return record, fields["supersedes_ref"]
