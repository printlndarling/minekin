"""Deterministic goal-anchored recall over the step ledger.

The memory contract's first slice (docs/memory-gateway-implementation-plan.md):
"what have I recently tried for this product, and where did it stop?" — answered
from the same append-only ledger the other retrievers read, keyed on a value the
step wrote itself (`product_id`, see `SkillStep`), never guessed from reasons or
skill names. Like the sibling retrievers this packet carries evidence with its
sources and refuses to invent: no anchor, no ledger, or no hit all read as such,
and a row whose payload does not survive its own digest is skipped and counted
rather than silently dropped or trusted. A step that decided from a body reading
carries that condition (`survival_phase`) beside its outcome, so a past attempt
says what the body looked like when it was chosen, not what it looked like after
later readings judged the result.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from minekin_core.adapters.sqlite.connection import connect_reader
from minekin_core.adapters.sqlite.session_log import SKILL_STEP_RECORDED
from minekin_core.application.ports.event_store import JsonValue, payload_digest
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.events import EventSource, TrustClass

#: How many ledger rows that name this goal one recall may read, and how many
#: records one packet may carry. A step names a goal by its product, by the goal
#: it was taken under, or by the old goal label; rows that name none of these are
#: not this goal's history and do not use up the window. SQLite may examine more
#: rows than the bound to find them. A recall is a summary input, not a replay
#: archive, and the accounts say what the bound left out.
SCAN_LIMIT: int = 64
RECORD_LIMIT: int = 8
#: The longest reason a record may carry forward. A step's reason is free text,
#: so a longer one is clipped with an ellipsis rather than dropped — found live:
#: skipping long-reason rows loses whole runs of real history to a display bound
#: (the first recall scan lost 45), and the row's position still finds the full
#: text for anyone who wants it.
MAX_REASON_CHARS: int = 240
#: The longest body-condition token a step may carry. It is a Core phase name,
#: not free text; a longer or non-string value is malformed and its row is
#: skipped rather than clipped into something that looks like a phase.
MAX_SURVIVAL_PHASE_CHARS: int = 32


def recall_goal_history(
    database: Path,
    *,
    kin_id: str,
    product_id: str,
    exclude_run_id: str = "",
    limit: int = RECORD_LIMIT,
) -> dict[str, object]:
    """Recent steps anchored on one product, newest first, with their sources."""

    packet: dict[str, object] = {
        "retriever_version": "goal-history-v1",
        "status": "not_retrieved",
        "freshness": "historical",
        "current_world_applicability": "unknown",
        "anchor": {"kind": "goal_scope", "value": product_id},
        "scan_limit": SCAN_LIMIT,
        "record_limit": limit,
        "records_omitted_within_scan": 0,
        "skipped_unreadable": 0,
        "records": [],
    }
    if not product_id:
        # Nothing was asked for, so nothing is claimed about it.
        packet["status"] = "no_anchor"
        return packet
    if not database.is_file():
        packet["status"] = "ledger_missing"
        return packet
    # The query asks for the rows that name this goal instead of taking the
    # newest steps and hoping; otherwise a run's unrelated steps fill the window
    # and the goal's own history never reaches the reader.
    predicate = (
        "CASE WHEN json_valid(payload_json) THEN ("
        "json_extract(payload_json,'$.product_id')=? "
        "OR json_extract(payload_json,'$.goal_product_id')=?"
    )
    parameters: list[object] = [kin_id, exclude_run_id, SKILL_STEP_RECORDED, product_id, product_id]
    label = _legacy_label(product_id)
    if label:
        predicate += " OR json_extract(payload_json,'$.goal')=?"
        parameters.append(label)
    predicate += ") END "
    parameters.append(SCAN_LIMIT)
    try:
        connection = connect_reader(database)
        try:
            rows = connection.execute(
                "SELECT position,event_id,run_id,observed_at_utc,source,trust_class,"
                "substr(payload_json,1,4097) AS payload_json,payload_hash "
                "FROM event WHERE kin_id=? AND run_id<>? AND event_type=? "
                "AND " + predicate + "ORDER BY position DESC LIMIT ?",
                parameters,
            ).fetchall()
        finally:
            connection.close()
    except (sqlite3.Error, MinekinError, OSError):
        packet["status"] = "ledger_unavailable"
        return packet
    records: list[dict[str, object]] = []
    skipped = 0
    omitted = 0
    for row in rows:
        decoded = _record(row)
        if decoded is None:
            skipped += 1
            continue
        association = _scopes_the_goal(decoded, product_id)
        if association is None:
            omitted += 1
            continue
        if len(records) >= limit:
            omitted += 1
            continue
        records.append({**cast("dict[str, object]", decoded["record"]), "association": association})
    packet["records"] = records
    packet["records_omitted_within_scan"] = omitted
    packet["skipped_unreadable"] = skipped
    if records:
        packet["status"] = "found"
    return packet


def _record(row: sqlite3.Row) -> dict[str, object] | None:
    """One bounded record with its reference, or None for a row not carried.

    A None is not a verdict about history — the caller counts it as unreadable —
    and the checks are the ledger's own: bounded payload, digest match, and only
    the fields this packet promises, each held to a length.
    """

    # A matching digest proves payload integrity, not an executed Core step.
    if row["source"] != EventSource.CORE.value or row["trust_class"] != TrustClass.CORE.value:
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
        # A step written before the product anchor existed has no key at all;
        # that absence is a fact about the row, not damage to it. It stays
        # readable and can still belong through the goal it recorded.
        anchor = payload.get("product_id", "")
        if not isinstance(anchor, str) or len(anchor) > 128:
            return None
        scopes: dict[str, str] = {}
        for key in ("goal_product_id", "goal"):
            value = payload.get(key, "")
            if not isinstance(value, str) or len(value) > 128:
                return None
            scopes[key] = value
        for key in ("skill", "result"):
            field = payload.get(key, "")
            if not isinstance(field, str) or len(field) > MAX_REASON_CHARS:
                return None
        reason = payload.get("reason", "")
        if not isinstance(reason, str):
            return None
        clipped_reason = (
            reason if len(reason) <= MAX_REASON_CHARS else reason[: MAX_REASON_CHARS - 1] + "…"
        )
        # A row written before the field existed has no key; that is carried as
        # None ("not recorded"), not guessed into a phase. An empty string is a
        # written fact: the decision had no body reading.
        survival_phase = payload.get("survival_phase")
        if survival_phase is not None and (
            not isinstance(survival_phase, str) or len(survival_phase) > MAX_SURVIVAL_PHASE_CHARS
        ):
            return None
        for key in ("event_id", "run_id"):
            reference = row[key]
            if reference is not None and (not isinstance(reference, str) or len(reference) > 128):
                return None
        when = row["observed_at_utc"]
        if not isinstance(when, str) or len(when) > 40:
            return None
    except (TypeError, ValueError, UnicodeError):
        return None
    return {
        "anchor": anchor,
        "goal_product_id": scopes["goal_product_id"],
        "goal": scopes["goal"],
        "record": {
            "event_id": row["event_id"],
            "event_position": row["position"],
            "run_id": row["run_id"],
            "observed_at_utc": row["observed_at_utc"],
            "source": row["source"],
            "trust_class": row["trust_class"],
            "skill": payload["skill"],
            "result": payload["result"],
            "reason": clipped_reason,
            "product_id": anchor,
            "survival_phase": survival_phase,
        },
    }


def _legacy_label(product_id: str) -> str:
    """The old goal label for this product, or "" when the label cannot name it.

    The label dropped the namespace, so it can only answer for `minecraft` or
    unnamed products; a modded product with the same short name would be a guess
    about which product the old step was written for.
    """

    namespace, separator, short = product_id.rpartition(":")
    if separator and namespace != "minecraft":
        return ""
    return f"hold_{short}"


def _scopes_the_goal(decoded: dict[str, object], product_id: str) -> str | None:
    """Which recorded fact links one row to the asked-for goal, or None.

    Three facts can carry the link: the step made the goal's product, the step
    was taken under the goal the mind recorded explicitly, or, for rows written
    before that field existed, the goal label the mind wrote then
    (`hold_<product>`). The query already selected only rows that name one of
    these; this check says which fact linked the row so a consumer can weigh a
    label differently from a product anchor.
    """

    if decoded.get("anchor") == product_id:
        return "product"
    if decoded.get("goal_product_id") == product_id:
        return "goal_product"
    label = _legacy_label(product_id)
    if label and decoded.get("goal") == label:
        return "legacy_goal_label"
    return None
